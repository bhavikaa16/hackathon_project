from __future__ import annotations

import argparse
import random
import socket
import ssl
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlparse

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
TESTS_DIR = BACKEND_DIR / "tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from aadesh.households import M_AARAV, M_DIYA  # noqa: E402
from aadesh.resolver import resolve  # noqa: E402
from helpers import T, load_expected  # noqa: E402

FIXTURE_NAMES = (
    "f1_dm_circular",
    "f2_caqm_grap4",
    "f3_school_whatsapp",
    "f4_stale_forward",
    "f4b_rwa_forward",
    "f5_smudged_notice",
    "f6_dm_extension",
)

DUP_COUNTS = {
    "f1_dm_circular": 3,
    "f6_dm_extension": 3,
    "f3_school_whatsapp": 2,
    "f2_caqm_grap4": 2,
    "f5_smudged_notice": 2,
    "f4b_rwa_forward": 1,
}


_ORIG_GETADDRINFO = socket.getaddrinfo


def pin_reachable_ip(base_url: str, *, force_reprobe: bool = False) -> str | None:
    """If a multi-A-record endpoint has a blackholed IP on the local network, pin a healthy one.

    Keeps full TLS certificate verification, SNI, and HTTP Host headers unchanged.
    """
    parsed = urlparse(base_url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if not host:
        return None
    try:
        infos = _ORIG_GETADDRINFO(host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
    except OSError:
        return None
    ips = list(dict.fromkeys(info[4][0] for info in infos))
    if not ips:
        return None

    ctx = ssl.create_default_context() if parsed.scheme == "https" else None
    reachable: list[str] = []
    unreachable: list[str] = []
    for ip in ips:
        try:
            with socket.create_connection((ip, port), timeout=3) as raw_sock:
                if ctx is not None:
                    with ctx.wrap_socket(raw_sock, server_hostname=host):
                        reachable.append(ip)
                else:
                    reachable.append(ip)
        except OSError:
            unreachable.append(ip)

    if (unreachable or force_reprobe) and reachable:
        chosen = reachable[0]

        def _pinned_getaddrinfo(h, p, family=0, type=0, proto=0, flags=0):
            if h == host and int(p or 0) == port:
                return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (chosen, port))]
            return _ORIG_GETADDRINFO(h, p, family, type, proto, flags)

        socket.getaddrinfo = _pinned_getaddrinfo  # type: ignore[assignment]
        print(
            f"[NET] DNS returned TLS-unreachable IP(s) {unreachable}; "
            f"routing {host}:{port} to reachable IP {chosen} (TLS/SNI verified)."
        )
        return chosen
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Concurrent race & replay harness for Aadesh.")
    parser.add_argument("--api", required=True, help="Base API URL (e.g. https://...execute-api...amazonaws.com)")
    parser.add_argument("--n", type=int, default=20, help="Total concurrent requests (default 20)")
    parser.add_argument("--seed", type=int, default=7, help="Shuffle seed (default 7)")
    args = parser.parse_args()

    if args.n != 20:
        print(f"Note: spec expects n=20 (7 unique + 13 duplicates); got n={args.n}")

    base = args.api.rstrip("/")
    pin_reachable_ip(base)
    hh = f"race-{uuid.uuid4().hex[:8]}"

    unique_claims = {name: load_expected(name) for name in FIXTURE_NAMES}
    submissions = [unique_claims[name] for name in FIXTURE_NAMES]
    for name, count in DUP_COUNTS.items():
        for _ in range(count):
            submissions.append(unique_claims[name])

    if args.n < len(submissions):
        submissions = submissions[: args.n]
    elif args.n > len(submissions):
        rng_extra = random.Random(args.seed + 1)
        while len(submissions) < args.n:
            submissions.append(unique_claims[rng_extra.choice(FIXTURE_NAMES)])

    random.Random(args.seed).shuffle(submissions)
    barrier = threading.Barrier(len(submissions))
    url = f"{base}/households/{hh}/claims?suppress_alerts=true"

    def submit(idx: int, claim_payload: dict) -> dict:
        session = requests.Session()
        # Pre-warm TLS connection before the barrier so all 20 POSTs fire together.
        try:
            session.get(f"{base}/health", timeout=(6, 15))
        except Exception:
            pass
        barrier.wait(timeout=60)
        throttled_retries = 0
        max_retries = 6
        resp = None
        for attempt in range(max_retries + 1):
            try:
                resp = session.post(url, json=claim_payload, timeout=(20, 60), verify=True)
            except (
                requests.exceptions.SSLError,
                requests.exceptions.ConnectTimeout,
                requests.exceptions.ReadTimeout,
                requests.exceptions.ConnectionError,
            ):
                if attempt < max_retries:
                    throttled_retries += 1
                    import time as _t
                    _t.sleep(min(1.5, 0.15 * (2 ** attempt)) + random.uniform(0.05, 0.25))
                    continue
                raise
            # Brand-new AWS accounts default to Lambda ConcurrentExecutions=10,
            # so API Gateway may return 503 before invoking Lambda at 20x concurrency.
            if resp.status_code == 503 and attempt < max_retries:
                throttled_retries += 1
                import time as _t
                _t.sleep(min(1.0, 0.08 * (2 ** attempt)) + random.uniform(0.05, 0.2))
                continue
            break
        assert resp is not None
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return {
            "idx": idx,
            "status": resp.status_code,
            "body": body,
            "throttled_retries": throttled_retries,
        }

    payloads = [c.model_dump(mode="json") for c in submissions]
    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=len(submissions)) as pool:
        futs = [pool.submit(submit, i, p) for i, p in enumerate(payloads)]
        for fut in as_completed(futs):
            results.append(fut.result())

    accepted = sum(1 for r in results if r["status"] == 201)
    replays = sum(
        1
        for r in results
        if r["status"] == 409
        and r["body"].get("aws_error_code") == "ConditionalCheckFailedException"
    )
    other = [r for r in results if r["status"] not in (201, 409)]
    throttled_retries = sum(int(r.get("throttled_retries", 0)) for r in results)
    occ_conflicts = 0
    for r in results:
        if r["status"] == 201:
            recomp = r["body"].get("recompute") or {}
            for m_res in recomp.values():
                occ_conflicts += int(m_res.get("occ_conflicts", 0))

    retry_note = f" | 503/TLS retries: {throttled_retries}" if throttled_retries else ""
    print(
        f"submitted {len(submissions)} | accepted {accepted} | "
        f"replays rejected {replays} (ConditionalCheckFailedException) | "
        f"OCC conflicts retried: {occ_conflicts}{retry_note}"
    )
    if other:
        print(f"Unexpected responses ({len(other)}): {other[:3]}")

    # Fetch remote verdicts and compare against local pure resolver.
    v_resp = None
    for attempt in range(5):
        try:
            v_resp = requests.get(f"{base}/households/{hh}/verdicts", timeout=(10, 30))
            break
        except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout):
            if attempt == 4:
                raise
            import time as _t
            pin_reachable_ip(base, force_reprobe=True)
            _t.sleep(0.5)
    assert v_resp is not None
    v_resp.raise_for_status()
    remote_verdicts = v_resp.json()

    all_seven = [unique_claims[name] for name in FIXTURE_NAMES]
    mismatches: list[str] = []
    for member in (M_AARAV, M_DIYA):
        local = resolve(all_seven, member, target_date=T, as_of=None, household_id=hh)
        rem = remote_verdicts.get(member.member_id, {})
        local_tup = (
            local.state,
            str(local.start_time) if local.start_time is not None else None,
            sorted(local.determining_claim_ids),
        )
        rem_tup = (
            rem.get("state"),
            rem.get("start_time"),
            sorted(rem.get("determining_claim_ids") or []),
        )
        print(f"  {member.member_id}: local={local_tup} remote={rem_tup}")
        if local_tup != rem_tup:
            mismatches.append(f"{member.member_id}: local={local_tup} != remote={rem_tup}")

    if mismatches:
        print("MISMATCH \u2718")
        for m in mismatches:
            print("  " + m)
        return 1

    print("IDENTICAL \u2714")
    if accepted != 7 or replays != 13 or other:
        print(f"FAIL: expected accepted=7, replays=13, other=0; got accepted={accepted}, replays={replays}, other={len(other)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
