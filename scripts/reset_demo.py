from __future__ import annotations

import argparse
import sys
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from seed_cache import FIXTURES, compute_source_sha  # noqa: E402


def _delete_by_pk(table, pk: str) -> int:
    deleted = 0
    kwargs = {"KeyConditionExpression": Key("PK").eq(pk)}
    while True:
        resp = table.query(**kwargs)
        items = resp.get("Items", [])
        if items:
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
                    deleted += 1
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return deleted


def _delete_jobs(table, household_id: str) -> int:
    prefix = f"JOB#{household_id}#"
    deleted = 0
    kwargs = {"FilterExpression": Attr("PK").begins_with(prefix)}
    while True:
        resp = table.scan(**kwargs)
        items = resp.get("Items", [])
        if items:
            with table.batch_writer() as batch:
                for item in items:
                    batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
                    deleted += 1
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return deleted


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset Aadesh demo household state between recording takes.")
    parser.add_argument("--table", default="AadeshTable")
    parser.add_argument("--region", default="ap-south-1")
    parser.add_argument("--household", default="demo")
    parser.add_argument("--seed-cache", action="store_true", help="Refresh CACHE#* items from expected fixtures")
    parser.add_argument(
        "--exclude-cache",
        nargs="*",
        default=[],
        help="Fixture IDs to exclude from cache (and delete if currently cached), e.g. f1_dm_circular",
    )
    parser.add_argument("--keep-cache", action="store_true", help="Leave existing CACHE#* entries untouched")
    args = parser.parse_args()

    ddb = boto3.resource(
        "dynamodb",
        region_name=args.region,
        config=Config(connect_timeout=10, read_timeout=20, retries={"max_attempts": 3}),
    )
    table = ddb.Table(args.table)

    hh_deleted = _delete_by_pk(table, f"HH#{args.household}")
    alert_deleted = _delete_by_pk(table, f"ALERT#{args.household}")
    job_deleted = _delete_jobs(table, args.household)

    cache_removed = 0
    cache_seeded = 0
    exclude = list(args.exclude_cache or [])

    if not args.keep_cache and exclude:
        for fid in exclude:
            if fid not in FIXTURES:
                print(f"[WARN] Unknown fixture id in --exclude-cache: {fid}")
                continue
            fname, stype = FIXTURES[fid]
            sha = compute_source_sha(fname, stype)
            table.delete_item(Key={"PK": f"CACHE#{sha}", "SK": "EXTRACT#v1"})
            cache_removed += 1

    if args.seed_cache and not args.keep_cache:
        import subprocess

        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "seed_cache.py"),
            "--all",
            "--table",
            args.table,
            "--region",
            args.region,
        ]
        if exclude:
            cmd += ["--exclude", *exclude]
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            print(proc.stdout + proc.stderr)
            return proc.returncode
        for line in proc.stdout.splitlines():
            if line.startswith("[SEEDED]"):
                cache_seeded += 1
        print(proc.stdout.strip())

    print(
        f"RESET_DEMO COMPLETE | table={args.table} ({args.region}) hh={args.household} | "
        f"deleted: HH={hh_deleted}, ALERT={alert_deleted}, JOB={job_deleted}, CACHE_EXCLUDED={cache_removed} | "
        f"seeded_cache={cache_seeded} | excluded_for_live={exclude}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
