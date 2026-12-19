from __future__ import annotations

import os
from datetime import date

from aadesh.households import TARGET_DATE


def get_aws_region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-south-1"


def get_bedrock_region() -> str:
    return os.environ.get("BEDROCK_REGION") or get_aws_region()


def get_table_name() -> str:
    return os.environ.get("TABLE_NAME", "")


def get_orders_bucket() -> str:
    return os.environ.get("ORDERS_BUCKET", "")


def get_alert_topic_arn() -> str:
    return os.environ.get("ALERT_TOPIC_ARN", "")


def get_extract_function_name() -> str:
    return os.environ.get("EXTRACT_FUNCTION_NAME", "")


def get_digest_function_arn() -> str:
    return os.environ.get("DIGEST_FUNCTION_ARN", "")


def get_scheduler_role_arn() -> str:
    return os.environ.get("SCHEDULER_ROLE_ARN", "")


def get_model_profile() -> str:
    return os.environ.get("AADESH_MODEL_PROFILE", "primary")


def get_bedrock_model_primary() -> str:
    return os.environ.get("BEDROCK_MODEL_PRIMARY", "apac.amazon.nova-pro-v1:0")


def get_bedrock_model_fallback() -> str:
    return os.environ.get("BEDROCK_MODEL_FALLBACK", "apac.amazon.nova-lite-v1:0")


def get_ollama_host() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434")


def get_ollama_model() -> str:
    return os.environ.get("OLLAMA_MODEL", "")


def is_local_dev() -> bool:
    return os.environ.get("LOCAL_DEV", "0") == "1"


def get_target_date() -> date:
    raw = os.environ.get("SCENARIO_TARGET_DATE", "").strip()
    if raw:
        return date.fromisoformat(raw)
    return TARGET_DATE


def get_extractor_version() -> str:
    return os.environ.get("EXTRACTOR_VERSION", "v1")
