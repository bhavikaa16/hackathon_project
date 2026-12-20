from __future__ import annotations

import base64
import json
import os
import re
import time
from collections.abc import AsyncIterable, Callable
from datetime import datetime
from typing import Any

from aadesh.config import (
    get_bedrock_model_fallback,
    get_bedrock_model_primary,
    get_bedrock_region,
    get_model_profile,
)
from aadesh.extraction.postprocess import RawExtraction
from aadesh.extraction.prompts import (
    REEXTRACT_PROMPT_TEMPLATE,
    SYSTEM_PROMPT,
    USER_PROMPT_TEMPLATE,
)
from aadesh.models import ExtractionTrace, IST, TraceStep

MAX_TOOL_CALLS = 6
MAX_REEXTRACTS_PER_FIELD = 2

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def _extract_json_object(text: str) -> str:
    cleaned = text.strip()
    m = _FENCE_RE.search(cleaned)
    if m:
        cleaned = m.group(1).strip()
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def _now_ist() -> datetime:
    return datetime.now(IST)


def _make_step(
    trace: ExtractionTrace,
    kind: str,
    name: str,
    started_at: datetime,
    duration_ms: int,
    summary: str,
    payload: dict[str, Any] | None = None,
    on_step: Callable[[ExtractionTrace], None] | None = None,
) -> None:
    step = TraceStep(
        step=len(trace.steps) + 1,
        kind=kind,  # type: ignore[arg-type]
        name=name,
        started_at=started_at,
        duration_ms=max(0, int(duration_ms)),
        summary=summary,
        payload=payload or {},
    )
    trace.steps.append(step)
    if on_step is not None:
        on_step(trace)


def _build_gemini_model(api_key: str, model_id: str):
    """Minimal Strands-compatible Gemini REST Model adapter using httpx (zero extra deps)."""
    import httpx
    from strands.models.model import Model

    class _GeminiRestModel(Model):
        def __init__(self, key: str, model_name: str) -> None:
            self._config: dict[str, Any] = {"model_id": model_name, "api_key": key}

        def get_config(self) -> dict[str, Any]:
            return {"model_id": self._config["model_id"]}

        def update_config(self, **model_config: Any) -> None:
            self._config.update(model_config)

        def _convert_messages(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
            contents: list[dict[str, Any]] = []
            for msg in messages:
                role = "model" if msg.get("role") == "assistant" else "user"
                parts: list[dict[str, Any]] = []
                for block in msg.get("content", []):
                    if "text" in block:
                        parts.append({"text": block["text"]})
                    elif "image" in block:
                        img = block["image"]
                        fmt = img.get("format", "png")
                        raw_bytes = img.get("source", {}).get("bytes", b"")
                        parts.append(
                            {
                                "inline_data": {
                                    "mime_type": f"image/{fmt}",
                                    "data": base64.b64encode(raw_bytes).decode("ascii"),
                                }
                            }
                        )
                    elif "toolUse" in block:
                        tu = block["toolUse"]
                        parts.append(
                            {
                                "functionCall": {
                                    "name": tu["name"],
                                    "args": tu.get("input", {}),
                                }
                            }
                        )
                    elif "toolResult" in block:
                        tr = block["toolResult"]
                        res_text = ""
                        for c in tr.get("content", []):
                            if "text" in c:
                                res_text += c["text"]
                            elif "json" in c:
                                res_text += json.dumps(c["json"], ensure_ascii=False)
                        parts.append(
                            {
                                "functionResponse": {
                                    "name": tr.get("name") or tr.get("toolUseId", "tool"),
                                    "response": {"result": res_text},
                                }
                            }
                        )
                if parts:
                    contents.append({"role": role, "parts": parts})
            return contents

        def _convert_tools(self, tool_specs: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
            if not tool_specs:
                return None
            decls = []
            for spec in tool_specs:
                schema = spec.get("inputSchema", {}).get("json", {"type": "object", "properties": {}})
                decls.append(
                    {
                        "name": spec["name"],
                        "description": spec.get("description", ""),
                        "parameters": schema,
                    }
                )
            return [{"functionDeclarations": decls}]

        async def stream(
            self,
            messages: list[dict[str, Any]],
            tool_specs: list[dict[str, Any]] | None = None,
            system_prompt: str | None = None,
            **kwargs: Any,
        ) -> AsyncIterable[dict[str, Any]]:
            model_name = self._config["model_id"]
            key = self._config["api_key"]
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model_name}:generateContent?key={key}"
            )
            body: dict[str, Any] = {
                "contents": self._convert_messages(messages),
                "generationConfig": {"temperature": 0.0, "maxOutputTokens": 2048},
            }
            if system_prompt:
                body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
            tools = self._convert_tools(tool_specs)
            if tools:
                body["tools"] = tools

            t0 = time.perf_counter()
            async with httpx.AsyncClient(timeout=45.0) as client:
                resp = await client.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()
            latency_ms = int((time.perf_counter() - t0) * 1000)

            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            has_tool_use = False
            yield {"messageStart": {"role": "assistant"}}
            for idx, part in enumerate(parts):
                if "functionCall" in part:
                    has_tool_use = True
                    fc = part["functionCall"]
                    tu_id = f"gemini-tu-{idx}-{fc.get('name', 'tool')}"
                    yield {
                        "contentBlockStart": {
                            "contentBlockIndex": idx,
                            "start": {"toolUse": {"toolUseId": tu_id, "name": fc["name"]}},
                        }
                    }
                    yield {
                        "contentBlockDelta": {
                            "contentBlockIndex": idx,
                            "delta": {"toolUse": {"input": json.dumps(fc.get("args", {}), ensure_ascii=False)}},
                        }
                    }
                    yield {"contentBlockStop": {"contentBlockIndex": idx}}
                elif "text" in part:
                    yield {"contentBlockStart": {"contentBlockIndex": idx, "start": {}}}
                    yield {
                        "contentBlockDelta": {
                            "contentBlockIndex": idx,
                            "delta": {"text": part["text"]},
                        }
                    }
                    yield {"contentBlockStop": {"contentBlockIndex": idx}}

            stop_reason = "tool_use" if has_tool_use else "end_turn"
            yield {"messageStop": {"stopReason": stop_reason}}
            usage = data.get("usageMetadata", {})
            yield {
                "metadata": {
                    "usage": {
                        "inputTokens": int(usage.get("promptTokenCount", 0)),
                        "outputTokens": int(usage.get("candidatesTokenCount", 0)),
                        "totalTokens": int(usage.get("totalTokenCount", 0)),
                    },
                    "metrics": {"latencyMs": latency_ms},
                }
            }

        async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
            raise NotImplementedError("structured_output is not used by Aadesh extraction agent")

    return _GeminiRestModel(api_key, model_id)


def _create_model(profile: str) -> tuple[Any, str]:
    """Lazily import Strands model backends ONLY inside extraction."""
    if profile == "primary":
        from botocore.config import Config
        from strands.models import BedrockModel

        model_id = get_bedrock_model_primary()
        model = BedrockModel(
            model_id=model_id,
            region_name=get_bedrock_region(),
            boto_client_config=Config(read_timeout=45, retries={"max_attempts": 2}),
            temperature=0.0,
            max_tokens=2048,
        )
        return model, model_id

    if profile == "fallback":
        from botocore.config import Config
        from strands.models import BedrockModel

        model_id = get_bedrock_model_fallback()
        model = BedrockModel(
            model_id=model_id,
            region_name=get_bedrock_region(),
            boto_client_config=Config(read_timeout=45, retries={"max_attempts": 2}),
            temperature=0.0,
            max_tokens=2048,
        )
        return model, model_id

    if profile == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("AADESH_MODEL_PROFILE=gemini requires GEMINI_API_KEY")
        model_id = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        return _build_gemini_model(api_key, model_id), model_id

    raise RuntimeError(f"Unsupported AADESH_MODEL_PROFILE: {profile}")


def _direct_reextract_call(
    profile: str,
    model_id: str,
    source_type: str,
    source_bytes: bytes | None,
    source_text: str | None,
    field_name: str,
) -> str:
    """Perform a focused single-field re-extraction call without passing pixels in tool args."""
    prompt = REEXTRACT_PROMPT_TEMPLATE.format(field_name=field_name)
    if profile in ("primary", "fallback"):
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "bedrock-runtime",
            region_name=get_bedrock_region(),
            config=Config(read_timeout=45, retries={"max_attempts": 2}),
        )
        content: list[dict[str, Any]] = []
        if source_type == "image" and source_bytes is not None:
            content.append({"image": {"format": "png", "source": {"bytes": source_bytes}}})
        elif source_text is not None:
            content.append({"text": source_text})
        content.append({"text": prompt})
        resp = client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": 256, "temperature": 0.0},
        )
        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        return "".join(b.get("text", "") for b in blocks if "text" in b).strip()

    if profile == "gemini":
        import httpx

        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        parts: list[dict[str, Any]] = []
        if source_type == "image" and source_bytes is not None:
            parts.append(
                {
                    "inline_data": {
                        "mime_type": "image/png",
                        "data": base64.b64encode(source_bytes).decode("ascii"),
                    }
                }
            )
        elif source_text is not None:
            parts.append({"text": source_text})
        parts.append({"text": prompt})
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_id}:generateContent?key={api_key}"
        )
        resp = httpx.post(
            url,
            json={"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.0, "maxOutputTokens": 256}},
            timeout=45.0,
        )
        resp.raise_for_status()
        data = resp.json()
        c_parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in c_parts if "text" in p).strip()

    return json.dumps({"field": field_name, "value": None, "status": "missing", "confidence": 0.0})


def run_extraction_agent(
    *,
    source_sha256: str,
    source_type: str,
    source_bytes: bytes | None,
    source_text: str | None,
    trace: ExtractionTrace,
    on_step: Callable[[ExtractionTrace], None] | None = None,
    profile_override: str | None = None,
) -> tuple[RawExtraction, str, int]:
    """Run Strands extraction agent with closure tools over source bytes/text.

    Returns (RawExtraction, model_id, total_latency_ms).
    """
    profile = profile_override or get_model_profile()
    if profile == "cache_only":
        raise RuntimeError("NOT_IN_CACHE")

    # Lazy-import Strands ONLY inside this function.
    from strands import Agent, tool

    t_overall = time.perf_counter()
    model, model_id = _create_model(profile)
    trace.model_profile = profile
    trace.model_id = model_id

    counters: dict[str, Any] = {"total": 0, "per_field": {}}

    @tool
    def validate_claim_json(candidate_json: str) -> str:
        """Validate a candidate RawExtraction JSON string against the Pydantic schema."""
        started = _now_ist()
        t0 = time.perf_counter()
        counters["total"] += 1
        if counters["total"] > MAX_TOOL_CALLS:
            return "ERROR: max tool call budget (6) exceeded; emit your best validated JSON now."
        try:
            raw_str = _extract_json_object(candidate_json)
            RawExtraction.model_validate_json(raw_str)
            elapsed = int((time.perf_counter() - t0) * 1000)
            _make_step(
                trace,
                "validation",
                "validate_claim_json",
                started,
                elapsed,
                "Candidate RawExtraction JSON passed schema validation.",
                {"valid": True},
                on_step,
            )
            return "VALID"
        except Exception as exc:
            elapsed = int((time.perf_counter() - t0) * 1000)
            msg = str(exc)[:400]
            trace.validation_errors.append(msg)
            _make_step(
                trace,
                "validation",
                "validate_claim_json",
                started,
                elapsed,
                f"Schema validation error: {msg[:120]}",
                {"valid": False, "error": msg},
                on_step,
            )
            return f"INVALID: {msg}"

    @tool
    def reextract_field(field_name: str) -> str:
        """Re-examine the source document specifically for one missing or low-confidence field."""
        started = _now_ist()
        t0 = time.perf_counter()
        counters["total"] += 1
        if counters["total"] > MAX_TOOL_CALLS:
            return json.dumps({"error": "MAX_TOOL_CALLS_EXCEEDED"})
        count = int(counters["per_field"].get(field_name, 0)) + 1
        if count > MAX_REEXTRACTS_PER_FIELD:
            return json.dumps({"error": f"MAX_REEXTRACTS_EXCEEDED for {field_name}"})
        counters["per_field"][field_name] = count

        try:
            out = _direct_reextract_call(
                profile, model_id, source_type, source_bytes, source_text, field_name
            )
            elapsed = int((time.perf_counter() - t0) * 1000)
            _make_step(
                trace,
                "retry",
                f"reextract_field({field_name})",
                started,
                elapsed,
                f"Re-extracted field '{field_name}' (attempt {count}/{MAX_REEXTRACTS_PER_FIELD}).",
                {"field": field_name, "attempt": count, "response": out[:200]},
                on_step,
            )
            return out
        except Exception as exc:
            elapsed = int((time.perf_counter() - t0) * 1000)
            _make_step(
                trace,
                "error",
                f"reextract_field({field_name})",
                started,
                elapsed,
                f"Re-extract failed for '{field_name}': {type(exc).__name__}",
                {"error": str(exc)[:200]},
                on_step,
            )
            return json.dumps({"field": field_name, "value": None, "status": "missing", "confidence": 0.0})

    agent = Agent(
        model=model,
        system_prompt=SYSTEM_PROMPT,
        tools=[validate_claim_json, reextract_field],
        callback_handler=None,
    )

    content_blocks: list[dict[str, Any]] = []
    if source_type == "image" and source_bytes is not None:
        content_blocks.append({"image": {"format": "png", "source": {"bytes": source_bytes}}})
    elif source_text is not None:
        content_blocks.append({"text": f"SOURCE TEXT:\n{source_text}"})
    content_blocks.append({"text": USER_PROMPT_TEMPLATE.format(source_type=source_type)})

    started_call = _now_ist()
    t_call = time.perf_counter()
    _make_step(
        trace,
        "model_call",
        f"strands_agent({model_id})",
        started_call,
        0,
        f"Invoking Strands extraction agent via {profile} ({model_id}).",
        {"source_type": source_type, "source_sha256": source_sha256},
        on_step,
    )

    result = agent(content_blocks)
    call_ms = int((time.perf_counter() - t_call) * 1000)
    raw_text = _extract_json_object(str(result))

    _make_step(
        trace,
        "model_call",
        "strands_agent_complete",
        _now_ist(),
        call_ms,
        f"Extraction agent finished in {call_ms} ms.",
        {"model_id": model_id, "tool_calls": counters["total"]},
        on_step,
    )

    parsed = RawExtraction.model_validate_json(raw_text)
    total_ms = int((time.perf_counter() - t_overall) * 1000)
    return parsed, model_id, total_ms
