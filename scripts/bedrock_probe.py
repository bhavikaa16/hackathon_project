from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

REPO_ROOT = Path(__file__).resolve().parent.parent
PREFLIGHT_PATH = REPO_ROOT / ".preflight.json"

DEFAULT_REGION = "ap-south-1"

PRIMARY_CANDIDATES = [
    "apac.amazon.nova-pro-v1:0",
    "apac.amazon.nova-lite-v1:0",
    "global.amazon.nova-2-lite-v1:0",
    "apac.anthropic.claude-sonnet-4-5-20250929-v1:0",
]

BACKUP_CANDIDATES = [
    "global.anthropic.claude-sonnet-4-5-20250929-v1:0",
    "global.anthropic.claude-haiku-4-5-20251001-v1:0",
    "global.anthropic.claude-sonnet-4-6",
    "apac.anthropic.claude-sonnet-4-20250514-v1:0",
    "apac.anthropic.claude-3-5-sonnet-20241022-v2:0",
    "apac.amazon.nova-micro-v1:0",
    "amazon.nova-pro-v1:0",
    "amazon.nova-lite-v1:0",
]

PROBE_TEXT = (
    'Reply with JSON only: {"ok": true, "class": 4, "effect": "CLOSED"}. '
    "Input: आदेश संख्या SYNTH-1: कक्षा 4 बंद रहेगी (Class 4 shall remain closed)."
)


def probe_model(client, model_id: str) -> dict:
    started = time.perf_counter()
    try:
        resp = client.converse(
            modelId=model_id,
            messages=[
                {
                    "role": "user",
                    "content": [{"text": PROBE_TEXT}],
                }
            ],
            inferenceConfig={"maxTokens": 64, "temperature": 0.0},
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "".join(b.get("text", "") for b in blocks if "text" in b).strip()
        usage = resp.get("usage", {})
        return {
            "model_id": model_id,
            "ok": True,
            "latency_ms": elapsed_ms,
            "stop_reason": resp.get("stopReason"),
            "input_tokens": usage.get("inputTokens"),
            "output_tokens": usage.get("outputTokens"),
            "sample": text[:200],
            "error": None,
        }
    except ClientError as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        err = exc.response.get("Error", {})
        return {
            "model_id": model_id,
            "ok": False,
            "latency_ms": elapsed_ms,
            "error": f"{err.get('Code', 'ClientError')}: {err.get('Message', str(exc))}",
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "model_id": model_id,
            "ok": False,
            "latency_ms": elapsed_ms,
            "error": f"{type(exc).__name__}: {exc}",
        }


def discover_extra_candidates(region: str, seen: set[str]) -> list[str]:
    extras: list[str] = []
    try:
        bedrock = boto3.client(
            "bedrock",
            region_name=region,
            config=Config(read_timeout=20, retries={"max_attempts": 1}),
        )
        resp = bedrock.list_inference_profiles(typeEquals="SYSTEM_DEFINED")
        for prof in resp.get("inferenceProfileSummaries", []):
            pid = prof.get("inferenceProfileId", "")
            status = prof.get("status", "")
            if status != "ACTIVE" or pid in seen:
                continue
            if not pid.startswith(("apac.", "global.")):
                continue
            if any(k in pid for k in ("nova", "claude-sonnet", "claude-haiku")):
                extras.append(pid)
    except Exception as exc:
        print(f"  [WARN] list_inference_profiles failed: {type(exc).__name__}: {exc}")
    return extras


def main() -> int:
    region = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or DEFAULT_REGION
    print(f"Probing Bedrock Converse API in region: {region}")

    client = boto3.client(
        "bedrock-runtime",
        region_name=region,
        config=Config(read_timeout=30, retries={"max_attempts": 1}),
    )

    results: list[dict] = []
    working: list[str] = []
    seen: set[str] = set()

    for model_id in PRIMARY_CANDIDATES:
        seen.add(model_id)
        res = probe_model(client, model_id)
        results.append(res)
        status = "OK" if res["ok"] else "FAIL"
        print(
            f"  [{status}] {model_id} ({res['latency_ms']} ms) "
            f"{res.get('sample') if res['ok'] else res['error']}"
        )
        if res["ok"]:
            working.append(model_id)

    if len(working) < 2:
        for model_id in BACKUP_CANDIDATES:
            if len(working) >= 2:
                break
            if model_id in seen:
                continue
            seen.add(model_id)
            res = probe_model(client, model_id)
            results.append(res)
            status = "OK" if res["ok"] else "FAIL"
            print(
                f"  [{status}] {model_id} ({res['latency_ms']} ms) "
                f"{res.get('sample') if res['ok'] else res['error']}"
            )
            if res["ok"]:
                working.append(model_id)

    if len(working) < 2:
        for model_id in discover_extra_candidates(region, seen):
            if len(working) >= 2:
                break
            seen.add(model_id)
            res = probe_model(client, model_id)
            results.append(res)
            status = "OK" if res["ok"] else "FAIL"
            print(
                f"  [{status}] {model_id} ({res['latency_ms']} ms) "
                f"{res.get('sample') if res['ok'] else res['error']}"
            )
            if res["ok"]:
                working.append(model_id)

    primary = working[0] if len(working) >= 1 else None
    fallback = working[1] if len(working) >= 2 else primary

    payload = {
        "region": region,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "primary": primary,
        "fallback": fallback,
        "working_models": working,
        "results": results,
    }
    PREFLIGHT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {PREFLIGHT_PATH}")
    print(f"primary={primary} fallback={fallback}")

    if not working:
        print("BEDROCK_PROBE: FAIL (no working models)")
        return 1

    print("BEDROCK_PROBE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
