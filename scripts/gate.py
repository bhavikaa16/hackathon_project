from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _report(name: str, ok: bool, detail: str) -> bool:
    label = "PASS" if ok else "FAIL"
    print(f"[{label}] {name}: {detail}")
    return ok


def _run(cmd: list[str], timeout: int = 120, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def gate_0(offline: bool = False) -> bool:
    results: list[bool] = []

    # 1. .venv active on Python 3.12
    venv_dir = (REPO_ROOT / ".venv").resolve()
    prefix = Path(sys.prefix).resolve()
    exe = Path(sys.executable).resolve()
    is_py312 = sys.version_info[:2] == (3, 12)
    in_venv = (prefix == venv_dir) or (venv_dir in exe.parents)
    results.append(
        _report(
            "venv_python_312",
            is_py312 and in_venv,
            f"python={sys.version.split()[0]} executable={exe}",
        )
    )

    # 2. backend/requirements.lock exists
    lock_path = REPO_ROOT / "backend" / "requirements.lock"
    lock_ok = lock_path.is_file() and lock_path.stat().st_size > 0
    results.append(
        _report(
            "requirements_lock",
            lock_ok,
            f"{lock_path} ({lock_path.stat().st_size if lock_path.is_file() else 0} bytes)",
        )
    )

    # 3. Linux wheel cross-install check (no Docker needed)
    wheel_dir = REPO_ROOT / ".build" / "gate0_wheel_check"
    try:
        if wheel_dir.exists():
            shutil.rmtree(wheel_dir)
        wheel_dir.mkdir(parents=True, exist_ok=True)
        proc = _run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--quiet",
                "--disable-pip-version-check",
                "--platform",
                "manylinux2014_x86_64",
                "--platform",
                "manylinux_2_28_x86_64",
                "--implementation",
                "cp",
                "--python-version",
                "3.12",
                "--only-binary=:all:",
                "--target",
                str(wheel_dir),
                "cedarpy==4.12.2",
                "pydantic",
            ],
            timeout=180,
        )
        if proc.returncode != 0:
            results.append(
                _report(
                    "linux_wheel_cross_install",
                    False,
                    f"pip exit {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:240]}",
                )
            )
        else:
            so_files = list(wheel_dir.rglob("*.so"))
            pyd_files = list(wheel_dir.rglob("*.pyd"))
            ok = len(so_files) > 0 and len(pyd_files) == 0
            results.append(
                _report(
                    "linux_wheel_cross_install",
                    ok,
                    f"{len(so_files)} .so file(s), {len(pyd_files)} .pyd file(s)",
                )
            )
    except Exception as exc:
        results.append(_report("linux_wheel_cross_install", False, str(exc)))
    finally:
        if wheel_dir.exists():
            shutil.rmtree(wheel_dir, ignore_errors=True)

    # 4. cedar_smoke.py passes
    try:
        proc = _run([sys.executable, str(REPO_ROOT / "scripts" / "cedar_smoke.py")], timeout=60)
        mode_line = next(
            (ln for ln in proc.stdout.splitlines() if ln.startswith("ID_ANNOTATION_MODE:")),
            "",
        )
        ok = proc.returncode == 0
        detail = mode_line if (ok and mode_line) else ((proc.stdout + proc.stderr).strip()[:240])
        results.append(_report("cedar_smoke", ok, detail))
    except Exception as exc:
        results.append(_report("cedar_smoke", False, str(exc)))

    # 5. sam --version succeeds
    try:
        sam_bin = shutil.which("sam")
        if not sam_bin:
            results.append(_report("sam_cli", False, "sam not found on PATH"))
        else:
            proc = _run([sam_bin, "--version"], timeout=30)
            results.append(
                _report(
                    "sam_cli",
                    proc.returncode == 0,
                    (proc.stdout or proc.stderr).strip().splitlines()[0] if (proc.stdout or proc.stderr).strip() else f"exit {proc.returncode}",
                )
            )
    except Exception as exc:
        results.append(_report("sam_cli", False, str(exc)))

    # 6. aws sts get-caller-identity succeeds
    try:
        aws_bin = shutil.which("aws")
        if not aws_bin:
            results.append(_report("aws_identity", False, "aws not found on PATH"))
        else:
            proc = _run([aws_bin, "sts", "get-caller-identity", "--output", "json"], timeout=30)
            if proc.returncode == 0:
                ident = json.loads(proc.stdout)
                results.append(
                    _report(
                        "aws_identity",
                        True,
                        f"Account={ident.get('Account')} Arn={ident.get('Arn')}",
                    )
                )
            else:
                results.append(
                    _report(
                        "aws_identity",
                        False,
                        (proc.stderr or proc.stdout).strip()[:240],
                    )
                )
    except Exception as exc:
        results.append(_report("aws_identity", False, str(exc)))

    # 7. .preflight.json contains at least one working Bedrock model
    if offline:
        print("[SKIP] bedrock_preflight: skipped via --offline (AWS account verification pending)")
    else:
        preflight_path = REPO_ROOT / ".preflight.json"
        try:
            if not preflight_path.is_file():
                results.append(_report("bedrock_preflight", False, ".preflight.json missing"))
            else:
                data = json.loads(preflight_path.read_text(encoding="utf-8"))
                working = data.get("working_models") or []
                primary = data.get("primary")
                fallback = data.get("fallback")
                ok = bool(primary) and len(working) >= 1
                results.append(
                    _report(
                        "bedrock_preflight",
                        ok,
                        f"region={data.get('region')} primary={primary} fallback={fallback} working={len(working)}",
                    )
                )
        except Exception as exc:
            results.append(_report("bedrock_preflight", False, str(exc)))

    all_ok = all(results)
    mode_tag = " (OFFLINE)" if offline else ""
    print(f"\nGATE 0{mode_tag}: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_1() -> bool:
    import time as _time

    results: list[bool] = []
    backend_dir = REPO_ROOT / "backend"
    fixtures_data_dir = backend_dir / "aadesh" / "fixtures_data"
    expected_dir = backend_dir / "fixtures" / "expected"

    # 1. Rendered PNGs exist and each < 800 KB
    expected_pngs = [
        "f1_dm_circular.png",
        "f4_stale_forward.png",
        "f5_smudged_notice.png",
        "f6_dm_extension.png",
    ]
    png_issues: list[str] = []
    png_summary: list[str] = []
    for name in expected_pngs:
        p = fixtures_data_dir / name
        if not p.is_file():
            png_issues.append(f"missing {name}")
        else:
            sz = p.stat().st_size
            kb = sz / 1024.0
            png_summary.append(f"{name}={kb:.1f}KB")
            if sz == 0:
                png_issues.append(f"empty {name}")
            elif sz >= 800 * 1024:
                png_issues.append(f"too large {name} ({kb:.1f}KB >= 800KB)")
    results.append(
        _report(
            "rendered_pngs",
            not png_issues,
            ", ".join(png_summary) if not png_issues else "; ".join(png_issues),
        )
    )

    # 2. Text fixtures copied & expected JSONs present
    expected_txts = ["f2_caqm_grap4.txt", "f3_school_whatsapp.txt", "f4b_rwa_forward.txt"]
    expected_jsons = [
        "f1_dm_circular.json",
        "f2_caqm_grap4.json",
        "f3_school_whatsapp.json",
        "f4_stale_forward.json",
        "f4b_rwa_forward.json",
        "f5_smudged_notice.json",
        "f5_confirmed.json",
        "f6_dm_extension.json",
    ]
    missing_assets = [n for n in expected_txts if not (fixtures_data_dir / n).is_file()]
    missing_assets += [n for n in expected_jsons if not (expected_dir / n).is_file()]
    results.append(
        _report(
            "fixture_assets",
            not missing_assets,
            f"{len(expected_txts)} txt + {len(expected_jsons)} expected JSON"
            if not missing_assets
            else f"missing: {', '.join(missing_assets)}",
        )
    )

    # 3. Full offline pytest suite: pytest -q -m "not aws"
    try:
        proc = _run(
            [sys.executable, "-m", "pytest", "-q", "-m", "not aws"],
            timeout=180,
            cwd=backend_dir,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_offline", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_offline", False, str(exc)))

    # 4. P1 timing check: 1,000 shuffles in < 20s
    try:
        t0 = _time.perf_counter()
        proc = _run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "tests/test_property.py::test_shuffle_invariance_demo_ledger",
            ],
            timeout=60,
            cwd=backend_dir,
        )
        elapsed = _time.perf_counter() - t0
        ok = proc.returncode == 0 and elapsed < 20.0
        out = (proc.stdout + proc.stderr).strip()
        detail = f"{elapsed:.2f}s (limit 20.0s)" if proc.returncode == 0 else out[:240]
        results.append(_report("property_p1_timing", ok, detail))
    except Exception as exc:
        results.append(_report("property_p1_timing", False, str(exc)))

    all_ok = all(results)
    print(f"\nGATE 1: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_2() -> bool:
    import time as _time
    import uuid as _uuid

    import boto3
    import requests

    results: list[bool] = []
    backend_dir = REPO_ROOT / "backend"
    region = "ap-south-1"

    # Fetch live stack outputs directly from CloudFormation in ap-south-1.
    try:
        cfn = boto3.client("cloudformation", region_name=region)
        resp = cfn.describe_stacks(StackName="aadesh")
        outs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
        api_url = outs.get("ApiUrl", "").rstrip("/")
        table_name = outs.get("TableName", "")
        stream_fn = outs.get("StreamFlipFunctionName", "")
        if not (api_url and table_name and stream_fn):
            results.append(_report("stack_outputs", False, f"incomplete outputs: {outs}"))
            print(f"\nGATE 2: FAIL (0/5)")
            return False
    except Exception as exc:
        results.append(_report("stack_outputs", False, str(exc)))
        print(f"\nGATE 2: FAIL (0/5)")
        return False

    # 1. GET /health returns {"ok": true}
    try:
        scripts_dir = str(REPO_ROOT / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from race_replay import pin_reachable_ip  # type: ignore

        pin_reachable_ip(api_url)
        r = None
        for attempt in range(4):
            try:
                r = requests.get(f"{api_url}/health", timeout=(10, 20))
                break
            except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout):
                if attempt == 3:
                    raise
                pin_reachable_ip(api_url, force_reprobe=True)
                _time.sleep(0.5)
        assert r is not None
        ok = r.status_code == 200 and r.json() == {"ok": True}
        results.append(_report("live_health", ok, f"{r.status_code} {r.text[:120]}"))
    except Exception as exc:
        results.append(_report("live_health", False, str(exc)))

    # 2. Offline pytest regression check
    try:
        proc = _run(
            [sys.executable, "-m", "pytest", "-q", "-m", "not aws"],
            timeout=180,
            cwd=backend_dir,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_offline", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_offline", False, str(exc)))

    # 3. Live DynamoDB AWS tests (-m aws)
    try:
        import os as _os

        env = _os.environ.copy()
        env["TABLE_NAME"] = table_name
        env["AWS_REGION"] = region
        env["AWS_DEFAULT_REGION"] = region
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-m", "aws", "tests/test_ledger_aws.py"],
            cwd=str(backend_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_aws_ledger", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_aws_ledger", False, str(exc)))

    # 4. 20-concurrent race & replay harness
    try:
        proc = _run(
            [sys.executable, str(REPO_ROOT / "scripts" / "race_replay.py"), "--api", api_url, "--n", "20", "--seed", "7"],
            timeout=180,
        )
        out = (proc.stdout + proc.stderr).strip()
        ok = (
            proc.returncode == 0
            and "accepted 7" in out
            and "replays rejected 13" in out
            and "IDENTICAL" in out
        )
        summary = " | ".join(ln.strip() for ln in out.splitlines() if ln.strip() and not ln.startswith("[NET]"))
        results.append(_report("race_replay_20", ok, summary))
        if not ok:
            print(out)
    except Exception as exc:
        results.append(_report("race_replay_20", False, str(exc)))

    # 5. Live flip test via DynamoDB Streams -> CloudWatch Logs
    try:
        if str(backend_dir) not in sys.path:
            sys.path.insert(0, str(backend_dir))
        tests_dir = backend_dir / "tests"
        if str(tests_dir) not in sys.path:
            sys.path.insert(0, str(tests_dir))
        from helpers import load_expected  # type: ignore

        hh = f"gate2-flip-{_uuid.uuid4().hex[:8]}"
        start_ms = int(_time.time() * 1000) - 5000
        f1 = load_expected("f1_dm_circular").model_dump(mode="json")
        f6 = load_expected("f6_dm_extension").model_dump(mode="json")

        def _post_with_tls_retry(url: str, payload: dict):
            last_exc: Exception | None = None
            for attempt in range(4):
                try:
                    return requests.post(url, json=payload, timeout=(10, 30))
                except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout) as exc:
                    last_exc = exc
                    _time.sleep(1.0)
            assert last_exc is not None
            raise last_exc

        r1 = _post_with_tls_retry(f"{api_url}/households/{hh}/claims?suppress_alerts=false", f1)
        if r1.status_code != 201:
            results.append(_report("live_flip_stream", False, f"f1 POST returned {r1.status_code}: {r1.text[:200]}"))
        else:
            # Wait briefly so StreamFlipFunction sees f1 INSERT separately from f6 MODIFY.
            _time.sleep(5)
            r2 = _post_with_tls_retry(f"{api_url}/households/{hh}/claims?suppress_alerts=false", f6)
            if r2.status_code != 201:
                results.append(_report("live_flip_stream", False, f"f6 POST returned {r2.status_code}: {r2.text[:200]}"))
            else:
                logs = boto3.client("logs", region_name=region)
                log_group = f"/aws/lambda/{stream_fn}"
                diya_alert = False
                aarav_no_flip = False
                seen_events: list[str] = []
                deadline = _time.time() + 60
                while _time.time() < deadline and not (diya_alert and aarav_no_flip):
                    try:
                        resp = logs.filter_log_events(
                            logGroupName=log_group,
                            startTime=start_ms,
                            filterPattern=f'"{hh}"',
                        )
                        seen_events = []
                        for ev in resp.get("events", []):
                            msg = ev.get("message", "").strip()
                            for line in msg.splitlines():
                                line = line.strip()
                                if line.startswith("{") and line.endswith("}"):
                                    try:
                                        obj = json.loads(line)
                                    except Exception:
                                        continue
                                    if obj.get("household_id") != hh:
                                        continue
                                    ev_type = obj.get("event")
                                    mid = obj.get("member_id")
                                    seen_events.append(f"{mid}:{ev_type}")
                                    if mid == "diya" and ev_type == "ALERT_SENT":
                                        diya_alert = True
                                    if mid == "aarav" and ev_type == "NO_FLIP_ALERT_SUPPRESSED":
                                        aarav_no_flip = True
                    except logs.exceptions.ResourceNotFoundException:
                        pass
                    if not (diya_alert and aarav_no_flip):
                        _time.sleep(3)

                ok = diya_alert and aarav_no_flip
                detail = f"hh={hh} events={seen_events}"
                results.append(_report("live_flip_stream", ok, detail))
    except Exception as exc:
        results.append(_report("live_flip_stream", False, str(exc)))

    all_ok = all(results)
    print(f"\nGATE 2: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_3() -> bool:
    import os as _os
    import time as _time
    import uuid as _uuid

    import boto3
    import requests

    results: list[bool] = []
    backend_dir = REPO_ROOT / "backend"
    region = "ap-south-1"

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from race_replay import pin_reachable_ip  # type: ignore

    # 1. Offline pytest suite (including test_postprocess.py and test_purity.py)
    try:
        proc = _run(
            [sys.executable, "-m", "pytest", "-q", "-m", "not aws"],
            timeout=180,
            cwd=backend_dir,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_offline", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_offline", False, str(exc)))

    # Fetch live stack outputs
    try:
        cfn = boto3.client("cloudformation", region_name=region)
        resp = cfn.describe_stacks(StackName="aadesh")
        outs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
        api_url = outs.get("ApiUrl", "").rstrip("/")
        table_name = outs.get("TableName", "")
        extract_fn = outs.get("ExtractFunctionName", "")
        if not (api_url and table_name and extract_fn):
            results.append(_report("stack_outputs", False, f"incomplete outputs: {outs}"))
            print("\nGATE 3: FAIL")
            return False
    except Exception as exc:
        results.append(_report("stack_outputs", False, str(exc)))
        print("\nGATE 3: FAIL")
        return False

    pin_reachable_ip(api_url)

    def _req_retry(method: str, url: str, **kwargs):
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                return requests.request(method, url, timeout=(10, 30), **kwargs)
            except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout) as exc:
                last_exc = exc
                pin_reachable_ip(api_url, force_reprobe=True)
                _time.sleep(0.5)
        assert last_exc is not None
        raise last_exc

    # 2. GET /health returns 200 and ApiFunction package does NOT bundle strands
    try:
        r = _req_retry("GET", f"{api_url}/health")
        api_pkg = REPO_ROOT / ".build" / "lambda_pkg"
        has_strands = (api_pkg / "strands").exists()
        ok = r.status_code == 200 and r.json() == {"ok": True} and not has_strands
        results.append(
            _report(
                "health_and_no_strands_in_api",
                ok,
                f"health={r.status_code} strands_in_lambda_pkg={has_strands}",
            )
        )
    except Exception as exc:
        results.append(_report("health_and_no_strands_in_api", False, str(exc)))

    # 3. Seed cache + end-to-end fixture ingestion + confirm flow
    try:
        seed_proc = _run(
            [sys.executable, str(REPO_ROOT / "scripts" / "seed_cache.py"), "--all", "--table", table_name, "--region", region],
            timeout=120,
        )
        if seed_proc.returncode != 0:
            results.append(_report("fixture_pipeline_and_confirm", False, f"seed_cache failed: {seed_proc.stdout + seed_proc.stderr}"))
        else:
            hh = f"gate3-{_uuid.uuid4().hex[:8]}"
            fixtures = ["f1_dm_circular", "f2_caqm_grap4", "f3_school_whatsapp", "f5_smudged_notice"]
            job_results: dict[str, dict] = {}
            failed_msg = ""

            for fid in fixtures:
                ir = _req_retry("POST", f"{api_url}/households/{hh}/fixtures/{fid}/ingest?suppress_alerts=true")
                if ir.status_code != 202:
                    failed_msg = f"ingest {fid} returned {ir.status_code}: {ir.text[:200]}"
                    break
                job_id = ir.json()["job_id"]

                # Poll job status until terminal state
                deadline = _time.time() + 90
                terminal = None
                while _time.time() < deadline:
                    jr = _req_retry("GET", f"{api_url}/households/{hh}/jobs/{job_id}")
                    if jr.status_code == 200:
                        jdata = jr.json()
                        if jdata.get("status") in ("DONE", "NEEDS_CONFIRMATION", "FAILED"):
                            terminal = jdata
                            break
                    _time.sleep(2)
                if terminal is None:
                    failed_msg = f"job {fid} ({job_id[:12]}) timed out"
                    break
                if terminal.get("status") == "FAILED":
                    failed_msg = f"job {fid} FAILED: {terminal.get('error')}"
                    break
                job_results[fid] = terminal

            if failed_msg:
                results.append(_report("fixture_pipeline_and_confirm", False, failed_msg))
            else:
                f5_claim_id = job_results["f5_smudged_notice"]["claim_id"]
                vr1 = _req_retry("GET", f"{api_url}/households/{hh}/verdicts").json()
                diya1 = vr1["diya"]
                aarav1 = vr1["aarav"]
                if diya1["state"] != "UNCONFIRMED" or f5_claim_id not in (diya1.get("pending_claim_ids") or []):
                    results.append(
                        _report(
                            "fixture_pipeline_and_confirm",
                            False,
                            f"expected diya UNCONFIRMED with {f5_claim_id[:12]}, got state={diya1['state']} pending={diya1.get('pending_claim_ids')}",
                        )
                    )
                else:
                    cr = _req_retry(
                        "POST",
                        f"{api_url}/claims/{f5_claim_id}/confirm",
                        json={"household_id": hh, "field": "effective_from", "value": "2026-12-22"},
                    )
                    if cr.status_code != 201:
                        results.append(
                            _report("fixture_pipeline_and_confirm", False, f"confirm returned {cr.status_code}: {cr.text[:200]}")
                        )
                    else:
                        vr2 = _req_retry("GET", f"{api_url}/households/{hh}/verdicts").json()
                        diya2 = vr2["diya"]
                        aarav2 = vr2["aarav"]
                        ok = (
                            diya2["state"] == "OPEN_LATE"
                            and diya2.get("start_time") == "10:00:00"
                            and aarav2["state"] == "CLOSED"
                            and aarav1["state"] == "CLOSED"
                        )
                        results.append(
                            _report(
                                "fixture_pipeline_and_confirm",
                                ok,
                                f"hh={hh} before=(diya:{diya1['state']}) after=(aarav:{aarav2['state']}, diya:{diya2['state']}@{diya2.get('start_time')})",
                            )
                        )
    except Exception as exc:
        results.append(_report("fixture_pipeline_and_confirm", False, str(exc)))

    # 4. Live uncached extraction (if Bedrock unlocked or GEMINI_API_KEY set) else verify extract_pkg importability
    preflight_path = REPO_ROOT / ".preflight.json"
    preflight_primary = None
    if preflight_path.is_file():
        try:
            preflight_primary = json.loads(preflight_path.read_text(encoding="utf-8")).get("primary")
        except Exception:
            preflight_primary = None
    gemini_key = _os.environ.get("GEMINI_API_KEY", "").strip()

    if preflight_primary or gemini_key:
        try:
            from seed_cache import compute_source_sha  # type: ignore

            f1_sha = compute_source_sha("f1_dm_circular.png", "image")
            ddb = boto3.resource("dynamodb", region_name=region).Table(table_name)
            ddb.delete_item(Key={"PK": f"CACHE#{f1_sha}", "SK": "EXTRACT#v1"})

            hh_live = f"gate3-live-{_uuid.uuid4().hex[:8]}"
            ir = _req_retry("POST", f"{api_url}/households/{hh_live}/fixtures/f1_dm_circular/ingest?suppress_alerts=true")
            assert ir.status_code == 202, f"live ingest returned {ir.status_code}"
            job_id = ir.json()["job_id"]
            deadline = _time.time() + 120
            terminal = None
            while _time.time() < deadline:
                jr = _req_retry("GET", f"{api_url}/households/{hh_live}/jobs/{job_id}")
                if jr.status_code == 200:
                    jd = jr.json()
                    if jd.get("status") in ("DONE", "NEEDS_CONFIRMATION", "FAILED"):
                        terminal = jd
                        break
                _time.sleep(3)
            assert terminal is not None and terminal.get("status") != "FAILED", f"live extraction failed: {terminal}"
            steps = (terminal.get("trace") or {}).get("steps") or []
            kinds = {s.get("kind") for s in steps}
            ok = "model_call" in kinds and "validation" in kinds
            results.append(
                _report(
                    "live_model_extraction",
                    ok,
                    f"status={terminal.get('status')} kinds={sorted(kinds)}",
                )
            )
        except Exception as exc:
            results.append(_report("live_model_extraction", False, str(exc)))
    else:
        print("[SKIP] live_model_extraction (waiting on Bedrock verification or GEMINI_API_KEY)")
        extract_pkg = REPO_ROOT / ".build" / "extract_pkg"
        has_strands = (extract_pkg / "strands").is_dir()
        has_handler = (extract_pkg / "aadesh" / "handlers" / "extract.py").is_file()
        pyd_count = len(list(extract_pkg.rglob("*.pyd"))) if extract_pkg.is_dir() else -1
        # Confirm extract handler imports cleanly inside local venv (Strands lazy-imported only in agent.py)
        imp = _run([sys.executable, "-c", "import aadesh.handlers.extract; import strands; print('OK')"], cwd=backend_dir)
        ok = has_strands and has_handler and pyd_count == 0 and imp.returncode == 0
        results.append(
            _report(
                "extract_pkg_and_imports",
                ok,
                f"strands_in_extract_pkg={has_strands} handler={has_handler} pyd={pyd_count} import={imp.stdout.strip()}",
            )
        )

    all_ok = all(results)
    print(f"\nGATE 3: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_4() -> bool:
    import time as _time
    import uuid as _uuid

    import boto3
    import requests

    results: list[bool] = []
    backend_dir = REPO_ROOT / "backend"
    region = "ap-south-1"

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from race_replay import pin_reachable_ip  # type: ignore

    # 1. Offline pytest regression check
    try:
        proc = _run(
            [sys.executable, "-m", "pytest", "-q", "-m", "not aws"],
            timeout=180,
            cwd=backend_dir,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_offline", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_offline", False, str(exc)))

    # Fetch live stack outputs
    try:
        cfn = boto3.client("cloudformation", region_name=region)
        resp = cfn.describe_stacks(StackName="aadesh")
        outs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
        api_url = outs.get("ApiUrl", "").rstrip("/")
        digest_fn = outs.get("DigestFunctionName", "")
        if not (api_url and digest_fn):
            results.append(_report("stack_outputs", False, f"incomplete outputs: {outs}"))
            print("\nGATE 4: FAIL")
            return False
    except Exception as exc:
        results.append(_report("stack_outputs", False, str(exc)))
        print("\nGATE 4: FAIL")
        return False

    pin_reachable_ip(api_url)

    def _req_retry(method: str, url: str, **kwargs):
        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                return requests.request(method, url, timeout=(10, 30), **kwargs)
            except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout) as exc:
                last_exc = exc
                pin_reachable_ip(api_url, force_reprobe=True)
                _time.sleep(0.5)
        assert last_exc is not None
        raise last_exc

    # 2. Seed a temporary household with f1 so the digest has real stored verdicts
    try:
        if str(backend_dir) not in sys.path:
            sys.path.insert(0, str(backend_dir))
        tests_dir = backend_dir / "tests"
        if str(tests_dir) not in sys.path:
            sys.path.insert(0, str(tests_dir))
        from helpers import load_expected  # type: ignore

        hh = f"gate4-digest-{_uuid.uuid4().hex[:8]}"
        f1 = load_expected("f1_dm_circular").model_dump(mode="json")
        sr = _req_retry("POST", f"{api_url}/households/{hh}/claims?suppress_alerts=true", json=f1)
        if sr.status_code != 201:
            results.append(_report("schedule_digest", False, f"seed claim failed: {sr.status_code} {sr.text[:160]}"))
            print(f"\nGATE 4: FAIL ({sum(results)}/{len(results) + 1})")
            return False

        t0 = _time.perf_counter()
        start_ms = int(_time.time() * 1000) - 5000
        dr = _req_retry("POST", f"{api_url}/demo/simulate-digest", json={"household_id": hh})
        if dr.status_code != 200:
            results.append(_report("schedule_digest", False, f"simulate-digest returned {dr.status_code}: {dr.text[:200]}"))
            print(f"\nGATE 4: FAIL ({sum(results)}/{len(results) + 1})")
            return False

        djson = dr.json()
        sched_name = djson.get("schedule_name")
        fires_at = djson.get("fires_at_utc")
        ok_sched = bool(sched_name and fires_at)
        results.append(
            _report(
                "schedule_digest",
                ok_sched,
                f"schedule_name={sched_name} fires_at_utc={fires_at} hh={hh}",
            )
        )

        # 3. Poll CloudWatch Logs for DigestFunction up to 150s for DIGEST_SENT
        from botocore.config import Config as _BotoConfig
        from botocore.exceptions import BotoCoreError as _BotoCoreError

        pin_reachable_ip("https://logs.ap-south-1.amazonaws.com", force_reprobe=True)
        logs = boto3.client(
            "logs",
            region_name=region,
            config=_BotoConfig(connect_timeout=10, read_timeout=20, retries={"max_attempts": 2}),
        )
        log_group = f"/aws/lambda/{digest_fn}"
        digest_sent = False
        sns_msg_id = ""
        deadline = _time.time() + 150
        while _time.time() < deadline and not digest_sent:
            try:
                lresp = logs.filter_log_events(
                    logGroupName=log_group,
                    startTime=start_ms,
                    filterPattern=f'"{hh}"',
                )
                for ev in lresp.get("events", []):
                    for line in ev.get("message", "").splitlines():
                        line = line.strip()
                        if line.startswith("{") and line.endswith("}"):
                            try:
                                obj = json.loads(line)
                            except Exception:
                                continue
                            if obj.get("event") == "DIGEST_SENT" and obj.get("household_id") == hh:
                                digest_sent = True
                                sns_msg_id = str(obj.get("sns_message_id") or "")
            except logs.exceptions.ResourceNotFoundException:
                pass
            except _BotoCoreError:
                pin_reachable_ip("https://logs.ap-south-1.amazonaws.com", force_reprobe=True)
            if not digest_sent:
                _time.sleep(5)

        elapsed = _time.perf_counter() - t0
        results.append(
            _report(
                "digest_sent_cloudwatch",
                digest_sent,
                f"elapsed={elapsed:.1f}s hh={hh} sns_message_id={sns_msg_id}",
            )
        )
    except Exception as exc:
        results.append(_report("digest_sent_cloudwatch", False, str(exc)))

    all_ok = all(results)
    print(f"\nGATE 4: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_5() -> bool:
    import time as _time

    import boto3
    import requests

    results: list[bool] = []
    frontend_dir = REPO_ROOT / "frontend"
    region = "ap-south-1"

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from race_replay import pin_reachable_ip  # type: ignore

    # 1. npm run build exits 0 inside frontend/
    try:
        npm_bin = shutil.which("npm")
        if not npm_bin:
            results.append(_report("frontend_build", False, "npm not found on PATH"))
        else:
            proc = _run([npm_bin, "run", "build"], timeout=120, cwd=frontend_dir)
            out = (proc.stdout + proc.stderr).strip()
            last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
            results.append(_report("frontend_build", proc.returncode == 0, last_line))
            if proc.returncode != 0:
                print(out)
    except Exception as exc:
        results.append(_report("frontend_build", False, str(exc)))

    # 2. frontend/dist/index.html exists
    dist_index = frontend_dir / "dist" / "index.html"
    results.append(
        _report(
            "dist_index_exists",
            dist_index.is_file() and dist_index.stat().st_size > 0,
            f"{dist_index} ({dist_index.stat().st_size if dist_index.is_file() else 0} bytes)",
        )
    )

    # 3. Live GET /households/demo/timeline returns 17 valid snapshots (21:30..21:46 IST)
    try:
        import os as _os

        api_url = _os.environ.get("API_URL", "").strip().rstrip("/")
        if not api_url:
            env_local = frontend_dir / ".env.local"
            if env_local.is_file():
                for line in env_local.read_text(encoding="utf-8").splitlines():
                    if line.startswith("VITE_API_URL="):
                        api_url = line.split("=", 1)[1].strip().rstrip("/")
                        break
        if not api_url:
            from botocore.config import Config as _BotoConfig

            pin_reachable_ip(f"https://cloudformation.{region}.amazonaws.com", force_reprobe=True)
            cfn = boto3.client(
                "cloudformation",
                region_name=region,
                config=_BotoConfig(connect_timeout=10, read_timeout=20, retries={"max_attempts": 2}),
            )
            resp = cfn.describe_stacks(StackName="aadesh")
            outs = {o["OutputKey"]: o["OutputValue"] for o in resp["Stacks"][0].get("Outputs", [])}
            api_url = outs.get("ApiUrl", "").rstrip("/")
        pin_reachable_ip(api_url)
        url = (
            f"{api_url}/households/demo/timeline"
            "?from=2026-12-20T21:30:00%2B05:30&to=2026-12-20T21:46:00%2B05:30&step_minutes=1"
        )
        tr = None
        for attempt in range(4):
            try:
                tr = requests.get(url, timeout=(10, 30))
                break
            except (requests.exceptions.SSLError, requests.exceptions.ConnectTimeout, requests.exceptions.ReadTimeout):
                if attempt == 3:
                    raise
                pin_reachable_ip(api_url, force_reprobe=True)
                _time.sleep(0.5)
        assert tr is not None
        if tr.status_code != 200:
            results.append(_report("live_timeline_17", False, f"HTTP {tr.status_code}: {tr.text[:160]}"))
        else:
            snaps = tr.json()
            valid = (
                isinstance(snaps, list)
                and len(snaps) == 17
                and all(
                    isinstance(s, dict)
                    and "as_of" in s
                    and "verdicts" in s
                    and "aarav" in s["verdicts"]
                    and "diya" in s["verdicts"]
                    for s in snaps
                )
            )
            results.append(
                _report(
                    "live_timeline_17",
                    valid,
                    f"snapshots={len(snaps) if isinstance(snaps, list) else 'invalid'} "
                    f"first={snaps[0]['as_of'] if isinstance(snaps, list) and snaps else None} "
                    f"last={snaps[-1]['as_of'] if isinstance(snaps, list) and snaps else None}",
                )
            )
    except Exception as exc:
        results.append(_report("live_timeline_17", False, str(exc)))

    all_ok = all(results)
    print(f"\nGATE 5: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def gate_6() -> bool:
    import os as _os

    results: list[bool] = []
    backend_dir = REPO_ROOT / "backend"
    frontend_dir = REPO_ROOT / "frontend"
    region = "ap-south-1"

    # 1. Offline pytest suite
    try:
        proc = _run(
            [sys.executable, "-m", "pytest", "-q", "-m", "not aws"],
            timeout=180,
            cwd=backend_dir,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_offline", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_offline", False, str(exc)))

    # 2. Live DynamoDB AWS tests (-m aws)
    try:
        env = _os.environ.copy()
        env["TABLE_NAME"] = env.get("TABLE_NAME") or "AadeshTable"
        env["AWS_REGION"] = region
        env["AWS_DEFAULT_REGION"] = region
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-m", "aws", "tests/test_ledger_aws.py"],
            cwd=str(backend_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("pytest_aws_ledger", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("pytest_aws_ledger", False, str(exc)))

    # 3. Frontend production build
    try:
        npm_bin = shutil.which("npm")
        if not npm_bin:
            results.append(_report("frontend_build", False, "npm not found on PATH"))
        else:
            proc = _run([npm_bin, "run", "build"], timeout=120, cwd=frontend_dir)
            out = (proc.stdout + proc.stderr).strip()
            last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
            results.append(_report("frontend_build", proc.returncode == 0, last_line))
            if proc.returncode != 0:
                print(out)
    except Exception as exc:
        results.append(_report("frontend_build", False, str(exc)))

    # 4. Demo reset script (--seed-cache --exclude-cache f1_dm_circular)
    try:
        proc = _run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "reset_demo.py"),
                "--seed-cache",
                "--exclude-cache",
                "f1_dm_circular",
            ],
            timeout=120,
        )
        out = (proc.stdout + proc.stderr).strip()
        last_line = out.splitlines()[-1] if out else f"exit {proc.returncode}"
        results.append(_report("reset_demo", proc.returncode == 0, last_line))
        if proc.returncode != 0:
            print(out)
    except Exception as exc:
        results.append(_report("reset_demo", False, str(exc)))

    # 5. README disclosures + architecture docs + no untracked secrets + preflight.py removed
    try:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        arch_exists = (REPO_ROOT / "docs" / "architecture.md").is_file()
        preflight_gone = not (REPO_ROOT / "backend" / "aadesh" / "preflight.py").exists()
        has_disclosure = all(k in readme for k in ("Claude", "Antigravity", "Gemini", "AI Coding Tools Disclosure"))
        has_synthetic = "SYNTHETIC" in readme

        git_proc = _run(["git", "status", "--porcelain"], timeout=30)
        status_lines = git_proc.stdout.splitlines()
        leaked_secrets = [
            ln for ln in status_lines
            if any(bad in ln for bad in (".preflight.json", ".env.local", "credentials"))
        ]
        ok = arch_exists and preflight_gone and has_disclosure and has_synthetic and not leaked_secrets
        detail = (
            f"arch={arch_exists} preflight_deleted={preflight_gone} "
            f"disclosure={has_disclosure} synthetic={has_synthetic} leaked={leaked_secrets}"
        )
        results.append(_report("docs_and_hygiene", ok, detail))
    except Exception as exc:
        results.append(_report("docs_and_hygiene", False, str(exc)))

    all_ok = all(results)
    print(f"\nGATE 6: {'ALL PASS' if all_ok else 'FAIL'} ({sum(results)}/{len(results)})")
    return all_ok


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python scripts/gate.py <phase> [--offline]")
        return 2
    phase = sys.argv[1]
    flags = set(sys.argv[2:])
    if phase == "0":
        return 0 if gate_0(offline="--offline" in flags) else 1
    if phase == "1":
        return 0 if gate_1() else 1
    if phase == "2":
        return 0 if gate_2() else 1
    if phase == "3":
        return 0 if gate_3() else 1
    if phase == "4":
        return 0 if gate_4() else 1
    if phase == "5":
        return 0 if gate_5() else 1
    if phase == "6":
        return 0 if gate_6() else 1
    print(f"Gate {phase} is not implemented yet.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
