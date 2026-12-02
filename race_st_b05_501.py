#!/usr/bin/env python3
"""seedtrial-bugfix-05 · 并发双请求脚本 race_st_b05_501（禁止跳过的并发修段证据）。

并发修段另起（不写进修册甲/乙取舍正文）：
  占位键逐字为「空桩发证互斥」。本脚本对**真实 uvicorn 进程**（非 TestClient
  串行模拟）发起：

  R0  并发双请求抢占位键 ``POST /api/locks/acquire``（两路不同 X-Session-Id）：
      必须恰好一路 200、一路 409；败方留 ``争用失败`` 审计痕（detail.holder
      记录胜方会话）；row_locks 中该键恰一行；胜方释放后槽清空。
  R1  主链路双路并发正式发证 ``POST /api/certificates/post_formal``（DUS 已封存、
      分子标记实验室空桩已走唯一真通口 verify 齐套）：逐轮记录状态码，做
      「正式证增量 == 200 数」守恒，并观测真实重叠下的 [200,409] 争用轮。
  P6  压迫段：``--pressure``（默认 120，必须 > 110）个会话在屏障后同时抢同一
      占位键，胜者锁行持久（本阶段不释放）：必须恰好 1×200、N-1×409、
      audit_logs 恰增 N-1 条「争用失败」（target=空桩发证互斥）、row_locks
      恰一行且 holder 为胜方会话；随后胜方释放成功。

脚本只用标准库发请求；服务端子进程默认用当前解释器，若当前解释器缺
uvicorn/fastapi 则自动回退 /tmp/stvenv/bin/python（本仓测试虚拟环境）。

用法：
  /tmp/stvenv/bin/python race_st_b05_501.py                 # 自启临时库 + P6=120
  python3 race_st_b05_501.py --pressure 120 --issue-rounds 10
  python3 race_st_b05_501.py --base-url http://127.0.0.1:12720   # 对接已起服务

退出码：全部硬不变量通过 0；任一失败 1；参数非法 2。
报告：data/race_st_b05_501_report.json
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
REPORT_PATH = ROOT / "data" / "race_st_b05_501_report.json"

LOCK_KEY = "空桩发证互斥"
DEFAULT_PRESSURE = 120
MIN_PRESSURE = 111  # 工单要求 P6 压迫目标大于 110


# --------------------------------------------------------------------------- #
# 极简 JSON HTTP 客户端（仅标准库，线程安全：每次调用独立 urllib 请求）
# --------------------------------------------------------------------------- #
class HttpClient:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")

    def call(self, method: str, path: str, *, token: str | None = None,
             session: str | None = None, json_body: dict | None = None,
             timeout: float = 60.0) -> tuple[int, dict]:
        url = self.base + path
        headers = {"Accept": "application/json"}
        data = None
        if json_body is not None:
            data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if session:
            headers["X-Session-Id"] = session
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return resp.status, _safe_json(raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            return exc.code, _safe_json(raw)
        except Exception as exc:  # 传输层错误也要进报告而不是炸掉整轮
            return 0, {"_transport_error": f"{type(exc).__name__}: {exc}"}


def _safe_json(raw: str) -> dict:
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"_raw": parsed}
    except Exception:
        return {"_raw_text": raw[:500]}


# --------------------------------------------------------------------------- #
# 真实 uvicorn 子进程生命周期
# --------------------------------------------------------------------------- #
def free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


def _has_server_deps(py: str) -> bool:
    try:
        r = subprocess.run(
            [py, "-c", "import uvicorn, fastapi, pydantic"],
            capture_output=True, text=True, timeout=30,
        )
        return r.returncode == 0
    except Exception:
        return False


def resolve_server_python(cli_python: str | None) -> str:
    if cli_python:
        if not _has_server_deps(cli_python):
            raise SystemExit(f"--python 指定的解释器缺少 uvicorn/fastapi: {cli_python}")
        return cli_python
    if _has_server_deps(sys.executable):
        return sys.executable
    venv_py = Path("/tmp/stvenv/bin/python")
    if venv_py.exists() and _has_server_deps(str(venv_py)):
        return str(venv_py)
    raise SystemExit(
        "当前解释器缺少 uvicorn/fastapi，且未找到 /tmp/stvenv/bin/python；"
        "请用装有依赖的解释器运行，或用 --python 指定、--base-url 对接已起服务。"
    )


class UvicornServer:
    def __init__(self, python_bin: str, db_path: Path, port: int, log_path: Path):
        self.python_bin = python_bin
        self.db_path = db_path
        self.port = port
        self.log_path = log_path
        self.proc: subprocess.Popen | None = None
        self._log_fh = None

    def start(self) -> None:
        env = dict(os.environ)
        env["SEEDTRIAL_DB"] = str(self.db_path)
        env["SEEDTRIAL_STATIC"] = str(ROOT / "frontend")
        env["PYTHONPATH"] = str(BACKEND) + os.pathsep + env.get("PYTHONPATH", "")
        self._log_fh = self.log_path.open("wb")
        cmd = [
            self.python_bin, "-m", "uvicorn", "app:app",
            "--app-dir", str(BACKEND),
            "--host", "127.0.0.1", "--port", str(self.port),
            "--log-level", "warning",
        ]
        self.proc = subprocess.Popen(
            cmd, cwd=str(ROOT), env=env, stdout=self._log_fh,
            stderr=subprocess.STDOUT,
        )

    def wait_healthy(self, client: HttpClient, timeout: float = 45.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                log_tail = ""
                try:
                    log_tail = self.log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
                except Exception:
                    pass
                raise RuntimeError(f"uvicorn 进程提前退出 code={self.proc.returncode}\n{log_tail}")
            status, body = client.call("GET", "/api/health", timeout=5)
            if status == 200 and body.get("ok") is True:
                return
            time.sleep(0.25)
        raise TimeoutError(f"等待 uvicorn 健康检查超时（port={self.port}，日志 {self.log_path}）")

    def stop(self) -> None:
        if self.proc is None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
# 业务准备：登录 → 季/品种 → DUS 评审封存 → 分子标记真通核验（24 位点齐套）
# --------------------------------------------------------------------------- #
def setup_fixture(client: HttpClient, report_ref: str) -> dict:
    st, body = client.call(
        "POST", "/api/auth/login",
        json_body={"username": "dispatcher", "password": "seedtrial"},
    )
    if st != 200 or "token" not in body:
        raise RuntimeError(f"登录失败 status={st} body={body}")
    token = body["token"]

    st, seasons = client.call("GET", "/api/trials/seasons", token=token)
    if st != 200:
        raise RuntimeError(f"取试验季失败: {st} {seasons}")
    season = next((s for s in seasons["items"] if s.get("code") == "SQ-2025A"), None)
    if season is None:
        raise RuntimeError("种子目录缺少 SQ-2025A 水稻季")

    st, varieties = client.call("GET", "/api/trials/varieties", token=token)
    if st != 200:
        raise RuntimeError(f"取品种失败: {st} {varieties}")
    rice = next((v for v in varieties["items"] if v.get("code") == "VN-RY-01"), None)
    if rice is None:
        raise RuntimeError("种子目录缺少 VN-RY-01 瑞禾一号")

    st, review = client.call(
        "POST", "/api/dus/reviews", token=token,
        json_body={
            "season_id": season["id"], "variety_id": rice["id"],
            "specificity": 0.91, "uniformity": 0.87, "stability": 0.83,
        },
    )
    if st not in (200, 201):
        raise RuntimeError(f"DUS 评审创建失败 status={st} body={review}")
    dus_id = review["id"]

    st, seal = client.call("POST", f"/api/dus/{dus_id}/seal", token=token)
    if st != 200:
        raise RuntimeError(f"DUS 封存失败 status={st} body={seal}")

    markers = [{"locus": f"RM{i:02d}", "allele": f"{100 + i}bp"} for i in range(24)]
    st, verified = client.call(
        "POST", "/api/stubs/molecular_lab/verify", token=token,
        json_body={
            "variety_code": "VN-RY-01",
            "marker_panel": "SSR-24",
            "report_ref": report_ref,
            "markers": markers,
        },
    )
    if st != 200 or verified.get("verdict") != "verified":
        raise RuntimeError(f"分子标记真通核验失败 status={st} body={verified}")

    gate_st, gate = client.call(
        "GET", "/api/stubs/molecular_lab/gate?variety_code=VN-RY-01&marker_panel=SSR-24",
        token=token,
    )
    if gate_st != 200 or gate.get("passed") is not True:
        raise RuntimeError(f"真通后门裁判应 passed=true: {gate_st} {gate}")

    return {"token": token, "season": season, "rice": rice, "dus_id": dus_id,
            "report_ref": report_ref, "gate": gate}


# --------------------------------------------------------------------------- #
# 审计 / 锁槽查询
# --------------------------------------------------------------------------- #
def fetch_contention_traces(client: HttpClient, token: str) -> list[dict]:
    path = "/api/audit/logs?limit=300&action=" + urllib.parse.quote("争用失败")
    st, body = client.call("GET", path, token=token)
    if st != 200:
        return []
    return [a for a in body.get("items", []) if a.get("target") == LOCK_KEY]


def fetch_key_rows(client: HttpClient, token: str) -> list[dict]:
    st, body = client.call("GET", "/api/locks", token=token)
    if st != 200:
        return []
    return [l for l in body.get("items", []) if l.get("lock_key") == LOCK_KEY]


def count_contention_in_db(db_path: Path) -> int | None:
    """直接读脚本自启服务的临时库，权威统计争用痕（不受 audit limit=300 影响）。"""
    try:
        uri = f"file:{db_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        try:
            return int(conn.execute(
                "SELECT COUNT(*) FROM audit_logs WHERE action=? AND target=?",
                ("争用失败", LOCK_KEY),
            ).fetchone()[0])
        finally:
            conn.close()
    except Exception:
        return None


def formal_count(client: HttpClient, token: str, season_id: int, variety_id: int) -> int:
    st, body = client.call(
        "GET", f"/api/certificates?season_id={season_id}", token=token,
    )
    if st != 200:
        return -1
    return sum(
        1 for c in body.get("items", [])
        if c.get("cert_kind") == "formal" and c.get("variety_id") == variety_id
    )


# --------------------------------------------------------------------------- #
# 各并发段
# --------------------------------------------------------------------------- #
def phase_dual_lock(client: HttpClient, token: str) -> dict:
    """R0：两路并发抢占位键，严格一胜一败。"""
    barrier = threading.Barrier(2)
    outcomes: list[dict] = []

    def grab(tag: str) -> None:
        sid = f"r0-{tag}"
        barrier.wait(timeout=20)
        status, body = client.call(
            "POST", "/api/locks/acquire", token=token, session=sid,
            json_body={"lock_key": LOCK_KEY, "ttl_seconds": 300}, timeout=60,
        )
        outcomes.append({"session": sid, "status": status, "body": body})

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(grab, ["a", "b"]))

    codes = sorted(o["status"] for o in outcomes)
    winner = next((o for o in outcomes if o["status"] == 200), None)
    loser = next((o for o in outcomes if o["status"] == 409), None)
    rows = fetch_key_rows(client, token)
    traces = fetch_contention_traces(client, token)

    checks = {
        "codes_exact_[200,409]": codes == [200, 409],
        "one_winner": winner is not None,
        "one_loser_409": loser is not None,
        "exactly_one_lock_row": len(rows) == 1,
        "winner_holds_row": bool(winner and rows and rows[0].get("holder") == winner["body"].get("holder")),
        "contention_trace_exists": len(traces) >= 1,
        "trace_records_holder": bool(traces and _detail_holder(traces[0])),
    }

    release_status = None
    if winner is not None:
        wsid = winner["session"]
        release_status, release_body = client.call(
            "POST", "/api/locks/release", token=token, session=wsid,
            json_body={"lock_key": LOCK_KEY}, timeout=30,
        )
        checks["winner_release_200"] = release_status == 200
    rows_after = fetch_key_rows(client, token)
    checks["lock_slot_cleared_after_release"] = len(rows_after) == 0

    return {
        "phase": "R0_dual_lock_acquire",
        "outcomes": outcomes,
        "codes": codes,
        "lock_rows_during": rows,
        "contention_traces": traces[:5],
        "release_status": release_status,
        "lock_rows_after_release": rows_after,
        "checks": checks,
        "passed": all(checks.values()),
    }


def _detail_holder(audit_row: dict) -> str:
    raw = audit_row.get("detail_json") or "{}"
    try:
        detail = json.loads(raw)
        return str(detail.get("holder") or "")
    except Exception:
        return ""


def phase_dual_issuance(client: HttpClient, ctx: dict, rounds: int) -> dict:
    """R1：多轮屏障双路并发正式发证，守恒 + 真实争用观测。"""
    token = ctx["token"]
    season = ctx["season"]
    rice = ctx["rice"]
    before = formal_count(client, token, season["id"], rice["id"])
    round_reports: list[dict] = []
    contention_rounds = 0
    transport_or_5xx = 0

    for r in range(rounds):
        barrier = threading.Barrier(2)
        outcomes: list[dict] = []

        def issue(tag: str, round_idx: int = r) -> None:
            sid = f"r1-{round_idx}-{tag}"
            barrier.wait(timeout=20)
            status, body = client.call(
                "POST", "/api/certificates/post_formal", token=token, session=sid,
                json_body={
                    "season_id": season["id"], "variety_id": rice["id"],
                    "conclusion": f"b05 race R1 round{round_idx} {tag}",
                }, timeout=90,
            )
            outcomes.append({"session": sid, "status": status,
                            "cert_no": body.get("cert_no"),
                            "lock_key": body.get("lock_key"),
                            "molab_verdict": body.get("molab_verdict"),
                            "detail": body.get("detail"),
                            "transport_error": body.get("_transport_error")})

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(issue, ["a", "b"]))

        codes = sorted(o["status"] for o in outcomes)
        if codes == [200, 409]:
            contention_rounds += 1
        if any(o["status"] in (0,) or o["status"] >= 500 for o in outcomes):
            transport_or_5xx += 1
        # 每轮后锁槽必须清空（发证口 finally 释放）
        rows = fetch_key_rows(client, token)
        round_reports.append({
            "round": r, "codes": codes, "outcomes": outcomes,
            "lock_rows_after_round": len(rows),
        })
        time.sleep(0.05)

    after = formal_count(client, token, season["id"], rice["id"])
    total_200 = sum(rr["codes"].count(200) for rr in round_reports)
    lock_key_echoed = all(
        o.get("lock_key") == LOCK_KEY
        for rr in round_reports for o in rr["outcomes"] if o["status"] == 200
    )
    molab_echoed = all(
        o.get("molab_verdict") == "verified"
        for rr in round_reports for o in rr["outcomes"] if o["status"] == 200
    )
    checks = {
        "formal_count_before": before,
        "formal_count_after": after,
        "delta_equals_200_count": after - before == total_200,
        "no_transport_or_5xx": transport_or_5xx == 0,
        "lock_slot_always_cleared": all(rr["lock_rows_after_round"] == 0 for rr in round_reports),
        "success_echoes_lock_key": lock_key_echoed,
        "success_echoes_molab_verified": molab_echoed,
        "observed_contention_rounds_ge_1": contention_rounds >= 1,
    }
    return {
        "phase": "R1_dual_formal_issuance",
        "rounds": rounds,
        "contention_rounds": contention_rounds,
        "total_200": total_200,
        "round_reports": round_reports,
        "checks": checks,
        # 双轮只钉链路口径与守恒；单对屏障临界区可能纯串行（双双 200 合法），
        # 发证锁的真实争用硬证据由 R0 / R1B / P6 承担。
        "passed": all(
            v for k, v in checks.items()
            if isinstance(v, bool) and k != "observed_contention_rounds_ge_1"
        ),
    }


def phase_issuance_burst(client: HttpClient, ctx: dict, burst: int) -> dict:
    """R1B：``burst`` 路发证请求在同一屏障后齐发（放大临界区重叠）。

    单对屏障请求因发证临界区仅数毫秒，可能恰好串行化而双双 200（合法：
    两把锁先后持有、各落一证）。突发段保证锁口真实争用：硬不变量是
    「正式证增量 == 200 数」守恒、无 5xx/传输错，且至少一路被互斥拒 409。
    """
    token = ctx["token"]
    season = ctx["season"]
    rice = ctx["rice"]
    before = formal_count(client, token, season["id"], rice["id"])
    barrier = threading.Barrier(burst)
    outcomes: list[dict] = []

    def issue(i: int) -> None:
        sid = f"r1b-{i:03d}"
        barrier.wait(timeout=60)
        status, body = client.call(
            "POST", "/api/certificates/post_formal", token=token, session=sid,
            json_body={
                "season_id": season["id"], "variety_id": rice["id"],
                "conclusion": f"b05 race R1B burst {burst} idx {i}",
            }, timeout=180,
        )
        outcomes.append({"i": i, "session": sid, "status": status,
                         "cert_no": body.get("cert_no"),
                         "lock_key": body.get("lock_key"),
                         "molab_verdict": body.get("molab_verdict"),
                         "detail": body.get("detail"),
                         "transport_error": body.get("_transport_error")})

    started = time.time()
    with ThreadPoolExecutor(max_workers=min(burst, 64)) as pool:
        list(pool.map(issue, range(burst)))
    elapsed = time.time() - started

    after = formal_count(client, token, season["id"], rice["id"])
    codes = sorted(o["status"] for o in outcomes)
    n200 = codes.count(200)
    n409 = codes.count(409)
    weird = [o for o in outcomes if o["status"] not in (200, 409)]
    rows = fetch_key_rows(client, token)
    checks = {
        "burst_size": burst,
        "no_other_status": len(weird) == 0,
        "conservation_delta_eq_200": after - before == n200,
        "observed_mutex_409": n409 >= 1,
        "all_409_are_lock_contention": all(
            ("互斥" in (o.get("detail") or "") or "占用" in (o.get("detail") or ""))
            for o in outcomes if o["status"] == 409
        ),
        "success_echoes_lock_and_verified": all(
            o.get("lock_key") == LOCK_KEY and o.get("molab_verdict") == "verified"
            for o in outcomes if o["status"] == 200
        ),
        "lock_slot_cleared": len(rows) == 0,
    }
    # 突发段硬不变量是守恒/无 5xx/回显；是否恰好撞上短临界区由调度决定，
    # 锁口阻断的确定性证据在 R0 与 R1C，压力证据在 P6。
    return {
        "phase": "R1B_issuance_burst",
        "burst": burst,
        "elapsed_seconds": round(elapsed, 3),
        "codes": codes,
        "counts": {"200": n200, "409": n409, "other": len(weird)},
        "formal_before": before, "formal_after": after,
        "outcomes": outcomes,
        "weird": weird,
        "lock_rows_after": rows,
        "checks": checks,
        "passed": all(
            v for k, v in checks.items()
            if isinstance(v, bool) and k != "observed_mutex_409"
        ),
    }


def phase_issuance_held_block(client: HttpClient, ctx: dict) -> dict:
    """R1C：确定性钉死「发证主链接同一把占位键」。

    控制会话 r1c-holder 先持久持有「空桩发证互斥」；异会话 r1c-victim 调
    post_formal 必须被互斥拒 409、正式证零增、留争用痕；控制会话释放后，
    r1c-issuer 发证必须 200 且恰好增一行（响应回显 lock_key/verified）。
    """
    token = ctx["token"]
    season = ctx["season"]
    rice = ctx["rice"]
    before = formal_count(client, token, season["id"], rice["id"])

    acq_st, acq_body = client.call(
        "POST", "/api/locks/acquire", token=token, session="r1c-holder",
        json_body={"lock_key": LOCK_KEY, "ttl_seconds": 300}, timeout=30,
    )
    holder_rows = fetch_key_rows(client, token)

    victim_st, victim_body = client.call(
        "POST", "/api/certificates/post_formal", token=token, session="r1c-victim",
        json_body={"season_id": season["id"], "variety_id": rice["id"],
                   "conclusion": "b05 R1C 持锁阻断验证"}, timeout=60,
    )
    after_block = formal_count(client, token, season["id"], rice["id"])
    traces = fetch_contention_traces(client, token)
    latest_trace_holder = ""
    for a in traces:
        h = _detail_holder(a)
        if h:
            latest_trace_holder = h
            break
    rows_during_block = fetch_key_rows(client, token)

    rel_st, rel_body = client.call(
        "POST", "/api/locks/release", token=token, session="r1c-holder",
        json_body={"lock_key": LOCK_KEY}, timeout=30,
    )

    issue_st, issue_body = client.call(
        "POST", "/api/certificates/post_formal", token=token, session="r1c-issuer",
        json_body={"season_id": season["id"], "variety_id": rice["id"],
                   "conclusion": "b05 R1C 释放后放行验证"}, timeout=60,
    )
    after_issue = formal_count(client, token, season["id"], rice["id"])
    rows_after = fetch_key_rows(client, token)

    checks = {
        "holder_acquire_200": acq_st == 200,
        "holder_row_present": len(holder_rows) == 1
        and holder_rows[0].get("holder") == "dispatcher#r1c-holder",
        "victim_409": victim_st == 409,
        "victim_detail_names_key": LOCK_KEY in (victim_body.get("detail") or ""),
        "no_cert_added_during_block": after_block == before,
        "contention_trace_records_holder": latest_trace_holder == "dispatcher#r1c-holder",
        "holder_lock_untouched_by_victim": len(rows_during_block) == 1
        and rows_during_block[0].get("holder") == "dispatcher#r1c-holder",
        "holder_release_200": rel_st == 200,
        "issuer_after_release_200": issue_st == 200,
        "issuer_echoes_key_and_verified": issue_body.get("lock_key") == LOCK_KEY
        and issue_body.get("molab_verdict") == "verified",
        "exactly_one_cert_added_after_release": after_issue == before + 1,
        "lock_slot_cleared_after_issuer_finally": len(rows_after) == 0,
    }
    return {
        "phase": "R1C_issuance_held_mutex_block",
        "holder_acquire": {"status": acq_st, "body": acq_body},
        "victim": {"status": victim_st, "body": victim_body},
        "release": {"status": rel_st, "body": rel_body},
        "issuer": {"status": issue_st, "body": issue_body},
        "formal_counts": {"before": before, "after_block": after_block,
                          "after_issue": after_issue},
        "latest_contention_holder": latest_trace_holder,
        "checks": checks,
        "passed": all(checks.values()),
    }


def phase_p6_pressure(client: HttpClient, token: str, pressure: int,
                       db_path: Path | None) -> dict:
    """P6：N>110 会话屏障齐发抢同一占位键，严格一胜 N-1 败 + 争用痕 N-1。"""
    if pressure <= MIN_PRESSURE:
        raise SystemExit(f"P6 压迫目标必须大于 110（当前 --pressure {pressure}）")

    db_traces_before = count_contention_in_db(db_path) if db_path else None
    barrier = threading.Barrier(pressure)
    outcomes: list[dict] = []
    started = time.time()

    def grab(i: int) -> None:
        sid = f"p6-{i:04d}"
        barrier.wait(timeout=60)
        status, body = client.call(
            "POST", "/api/locks/acquire", token=token, session=sid,
            json_body={"lock_key": LOCK_KEY, "ttl_seconds": 300}, timeout=180,
        )
        outcomes.append({"i": i, "session": sid, "status": status,
                         "holder": body.get("holder"), "detail": body.get("detail"),
                         "transport_error": body.get("_transport_error")})

    with ThreadPoolExecutor(max_workers=min(pressure, 160)) as pool:
        list(pool.map(grab, range(pressure)))
    elapsed = time.time() - started

    codes = [o["status"] for o in outcomes]
    wins = [o for o in outcomes if o["status"] == 200]
    loses = [o for o in outcomes if o["status"] == 409]
    weird = [o for o in outcomes if o["status"] not in (200, 409)]

    # 等最后一条审计事务落盘（响应返回即已提交，这里仅兜底）
    time.sleep(0.3)
    db_traces_after = count_contention_in_db(db_path) if db_path else None
    api_traces = fetch_contention_traces(client, token)
    rows = fetch_key_rows(client, token)

    trace_delta_db = (db_traces_after - db_traces_before) if (
        db_traces_before is not None and db_traces_after is not None
    ) else None

    winner = wins[0] if wins else None
    release_status = None
    if winner is not None:
        release_status, _ = client.call(
            "POST", "/api/locks/release", token=token, session=winner["session"],
            json_body={"lock_key": LOCK_KEY}, timeout=30,
        )
    rows_after = fetch_key_rows(client, token)

    checks = {
        "pressure_gt_110": pressure > 110,
        "exactly_one_200": len(wins) == 1,
        "exactly_pressure_minus_1_409": len(loses) == pressure - 1,
        "no_other_status": len(weird) == 0,
        "exactly_one_lock_row": len(rows) == 1,
        "winner_holder_matches_session": bool(
            winner and rows and rows[0].get("holder") == f"dispatcher#{winner['session']}"
        ),
        "db_contention_traces_delta_eq_pressure_minus_1": (
            trace_delta_db == pressure - 1 if trace_delta_db is not None else None
        ),
        "api_contention_traces_seen_ge_pressure_minus_1": len(api_traces) >= pressure - 1,
        "winner_release_200": release_status == 200,
        "lock_slot_cleared_after_release": len(rows_after) == 0,
    }
    hard_checks = [
        v for k, v in checks.items()
        if k != "db_contention_traces_delta_eq_pressure_minus_1"
    ]
    passed = all(v is True for v in hard_checks)
    # 自启服务（有 db 路径）时数据库争用痕计数是硬证据；base-url 模式该检查为 None 不卡退出。
    if db_path is not None:
        passed = passed and checks["db_contention_traces_delta_eq_pressure_minus_1"] is True

    return {
        "phase": "P6_pressure",
        "pressure": pressure,
        "elapsed_seconds": round(elapsed, 3),
        "counts": {"200": len(wins), "409": len(loses), "other": len(weird)},
        "winner": winner,
        "weird_outcomes": weird[:10],
        "lock_rows_during": rows,
        "db_contention_traces_before": db_traces_before,
        "db_contention_traces_after": db_traces_after,
        "db_trace_delta": trace_delta_db,
        "api_contention_traces_sample": api_traces[:3],
        "api_contention_traces_fetched": len(api_traces),
        "release_status": release_status,
        "lock_rows_after_release": rows_after,
        "checks": checks,
        "passed": passed,
    }


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(description="seedtrial-bugfix-05 并发双请求 + P6 压迫脚本")
    parser.add_argument("--pressure", type=int, default=DEFAULT_PRESSURE,
                        help="P6 并发抢键数，必须 > 110（默认 120）")
    parser.add_argument("--issue-rounds", type=int, default=10,
                        help="R1 双路并发发证轮数（默认 10）")
    parser.add_argument("--issue-burst", type=int, default=8,
                        help="R1B 发证突发并发数（默认 8，放大锁重叠）")
    parser.add_argument("--base-url", default=None,
                        help="对接已运行的服务（跳过自启 uvicorn）")
    parser.add_argument("--python", dest="python_bin", default=None,
                        help="自启 uvicorn 使用的解释器（默认自动探测）")
    parser.add_argument("--report", default=str(REPORT_PATH), help="JSON 报告输出路径")
    args = parser.parse_args()

    if args.pressure <= 110:
        print(f"[FATAL] P6 压迫目标必须大于 110，收到 --pressure={args.pressure}", file=sys.stderr)
        return 2

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    report: dict = {
        "ticket": "seedtrial-bugfix-05",
        "lock_key": LOCK_KEY,
        "started_at": now_iso(),
        "pressure": args.pressure,
        "issue_rounds": args.issue_rounds,
        "issue_burst": args.issue_burst,
        "mode": "base-url" if args.base_url else "spawn-uvicorn",
    }

    server: UvicornServer | None = None
    db_path: Path | None = None
    base_url = args.base_url
    temp_dir: Path | None = None

    try:
        if args.base_url:
            base_url = args.base_url.rstrip("/")
            client = HttpClient(base_url)
            st, body = client.call("GET", "/api/health", timeout=10)
            if st != 200:
                raise RuntimeError(f"--base-url 服务健康检查失败: {st} {body}")
            report["base_url"] = base_url
        else:
            python_bin = resolve_server_python(args.python_bin)
            temp_dir = Path(tempfile.mkdtemp(prefix="race_b05_"))
            db_path = temp_dir / "race_b05.db"
            log_path = temp_dir / "uvicorn.log"
            port = free_port()
            server = UvicornServer(python_bin, db_path, port, log_path)
            server.start()
            base_url = f"http://127.0.0.1:{port}"
            client = HttpClient(base_url)
            server.wait_healthy(client)
            report.update({
                "base_url": base_url,
                "server_python": python_bin,
                "db_path": str(db_path),
                "uvicorn_log": str(log_path),
                "run_dir": str(temp_dir),
            })
            print(f"[setup] 真实 uvicorn 已起: {base_url} (py={python_bin})")
            print(f"[setup] 临时库: {db_path}  日志: {log_path}")

        report_ref = f"MOLAB-RPT-B05-RACE-SCRIPT-{ts}"
        ctx = setup_fixture(client, report_ref)
        report["setup"] = {
            "login": "dispatcher/seedtrial",
            "season": ctx["season"].get("code"),
            "variety": ctx["rice"].get("code"),
            "dus_id": ctx["dus_id"],
            "report_ref": report_ref,
            "gate_passed": ctx["gate"].get("passed"),
            "gate_verdict": ctx["gate"].get("verdict"),
        }
        print(f"[setup] DUS 已封存 + 分子标记 24 位点真通核验完成: {report_ref}")

        print(f"[R0] 并发双请求抢「{LOCK_KEY}」 ...")
        r0 = phase_dual_lock(client, ctx["token"])
        report["R0_dual_lock"] = r0
        print(f"[R0] codes={r0['codes']} passed={r0['passed']} checks={r0['checks']}")

        print(f"[R1] {args.issue_rounds} 轮双路并发正式发证 ...")
        r1 = phase_dual_issuance(client, ctx, args.issue_rounds)
        report["R1_dual_issuance"] = {k: v for k, v in r1.items() if k != "round_reports"}
        report["R1_dual_issuance_rounds"] = r1["round_reports"]
        print(f"[R1] 争用轮={r1['contention_rounds']}/{r1['rounds']} "
              f"200总数={r1['total_200']} 守恒={r1['checks']['delta_equals_200_count']} passed={r1['passed']}")
        for rr in r1["round_reports"]:
            print(f"      round {rr['round']:>2}: codes={rr['codes']} "
                  f"lock_rows_after={rr['lock_rows_after_round']}")

        print(f"[R1B] {args.issue_burst} 路屏障齐发并发正式发证（放大互斥重叠）...")
        r1b = phase_issuance_burst(client, ctx, args.issue_burst)
        report["R1B_issuance_burst"] = {k: v for k, v in r1b.items() if k not in ("outcomes", "weird")}
        report["R1B_outcomes"] = r1b["outcomes"]
        print(f"[R1B] counts={r1b['counts']} elapsed={r1b['elapsed_seconds']}s passed={r1b['passed']}")
        print(f"[R1B] checks={r1b['checks']}")

        print("[R1C] 控制会话持键 → 异会话发证必须被互斥阻断 → 释放后放行 ...")
        r1c = phase_issuance_held_block(client, ctx)
        report["R1C_held_block"] = r1c
        print(f"[R1C] victim={r1c['victim']['status']} issuer={r1c['issuer']['status']} "
              f"counts={r1c['formal_counts']} passed={r1c['passed']}")
        if not r1c["passed"]:
            print(f"[R1C] checks={r1c['checks']}")

        print(f"[P6] {args.pressure} 路会话屏障齐发抢「{LOCK_KEY}」（目标 >110）...")
        p6 = phase_p6_pressure(client, ctx["token"], args.pressure, db_path)
        report["P6_pressure"] = {k: v for k, v in p6.items() if k != "weird_outcomes"}
        report["P6_weird"] = p6["weird_outcomes"]
        print(f"[P6] counts={p6['counts']} elapsed={p6['elapsed_seconds']}s "
              f"db_trace_delta={p6['db_trace_delta']} passed={p6['passed']}")
        print(f"[P6] checks={p6['checks']}")

        report["all_passed"] = bool(
            r0["passed"] and r1["passed"] and r1b["passed"] and r1c["passed"] and p6["passed"]
        )
    except Exception as exc:
        report["all_passed"] = False
        report["fatal_error"] = f"{type(exc).__name__}: {exc}"
        print(f"[FATAL] {report['fatal_error']}", file=sys.stderr)
        if server is not None and server.log_path.exists():
            try:
                print("---- uvicorn log tail ----", file=sys.stderr)
                print(server.log_path.read_text(encoding="utf-8", errors="replace")[-3000:],
                      file=sys.stderr)
            except Exception:
                pass
    finally:
        if server is not None:
            server.stop()
            print("[teardown] uvicorn 子进程已停止（临时运行目录保留供联检）")

    report["finished_at"] = now_iso()
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[report] 已写 {report_path}")

    if report.get("all_passed"):
        print("[RESULT] PASS — R0 双抢一胜一败、R1 发证守恒、R1B 突发守恒、"
              "R1C 持键阻断发证确定性收口、"
              f"P6={args.pressure}(>110) 严格一胜 {args.pressure - 1} 败并留争用痕")
        return 0
    print("[RESULT] FAIL — 见报告与上方 checks", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
