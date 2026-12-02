"""seedtrial-bugfix-05 · 争用失败测（先红后绿，并发修段另起）

占位键「空桩发证互斥」：两路会话并发抢同一把发证互斥锁。
缺陷态下锁按用户名持有且 acquire 为 upsert 非原子，同调度员双会话
（或发证口根本不接锁）会「无锁双成」——两个请求都成功、正式证双增，
算未收口。修复后：

  - 抢锁原子化（BEGIN IMMEDIATE + 整事务重试），落败会话得到 409，且
    audit_logs 只留「争用失败」痕（target 精确为「空桩发证互斥」，
    detail 记录持锁会话）；
  - 正式发证主链路在同一互斥段内执行，五零一未真通禁当通过；
  - 发证链接锁的确定性端到端口径：控制会话持键时异会话发证必 409 且
    正式证零增；释放后发证 200 且恰增一行（真实多进程 P6=120 压迫由
    仓库根目录 race_st_b05_501.py 承担，禁止跳过）。

注意：本文件只钉并发收口；甲/乙修册取舍正文不写在这里。
"""
from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

LOCK_KEY = "空桩发证互斥"


def _auth_headers(auth: dict, session_id: str) -> dict:
    return dict(auth, **{"X-Session-Id": session_id})


def test_race_two_sessions_lock_key_single_winner(client, auth):
    """两路并发抢「空桩发证互斥」：必须一个 200、一个 409，败方留争用痕。"""
    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, int, dict]] = []

    def acquire(session_id: str):
        headers = _auth_headers(auth, session_id)
        barrier.wait(timeout=15)
        r = client.post(
            "/api/locks/acquire",
            headers=headers,
            json={"lock_key": LOCK_KEY, "ttl_seconds": 300},
        )
        try:
            body = r.json()
        except Exception:
            body = {}
        outcomes.append((session_id, r.status_code, body))
        return session_id, r.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(acquire, ["race-a", "race-b"]))

    codes = sorted(code for _, code in results)
    assert codes == [200, 409], f"两路抢「{LOCK_KEY}」无锁双成/未收口: {outcomes}"

    winner_sid = next(sid for sid, code in results if code == 200)
    loser_sid = next(sid for sid, code in results if code == 409)

    logs = client.get("/api/audit/logs?limit=300", headers=auth).json()["items"]
    contention = [
        a for a in logs if a["action"] == "争用失败" and a["target"] == LOCK_KEY
    ]
    assert contention, "落败会话仅应留下空桩争用痕（audit 争用失败）"
    detail = json.loads(contention[0]["detail_json"] or "{}")
    assert detail.get("holder"), f"争用痕未记录持锁会话: {detail}"

    locks = client.get("/api/locks", headers=auth).json()["items"]
    key_rows = [l for l in locks if l["lock_key"] == LOCK_KEY]
    assert len(key_rows) == 1
    assert key_rows[0]["holder"].endswith(winner_sid) or key_rows[0]["holder"] == "dispatcher"

    # 胜者按自己的会话身份释放，锁槽清空
    rel = client.post(
        "/api/locks/release",
        headers=_auth_headers(auth, winner_sid),
        json={"lock_key": LOCK_KEY},
    )
    assert rel.status_code == 200, rel.text
    locks_after = client.get("/api/locks", headers=auth).json()["items"]
    assert not [l for l in locks_after if l["lock_key"] == LOCK_KEY]
    _ = loser_sid


def _setup_sealed_and_verified(client, auth):
    seasons = client.get("/api/trials/seasons", headers=auth).json()["items"]
    season = next(s for s in seasons if s["code"] == "SQ-2025A")
    varieties = client.get("/api/trials/varieties", headers=auth).json()["items"]
    rice = next(v for v in varieties if v["code"] == "VN-RY-01")
    up = client.post(
        "/api/dus/reviews",
        headers=auth,
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "specificity": 0.91,
            "uniformity": 0.87,
            "stability": 0.83,
        },
    )
    assert up.status_code == 200, up.text
    seal = client.post(f"/api/dus/{up.json()['id']}/seal", headers=auth)
    assert seal.status_code == 200, seal.text

    markers = [{"locus": f"RM{i:02d}", "allele": f"{100 + i}bp"} for i in range(24)]
    verify = client.post(
        "/api/stubs/molecular_lab/verify",
        headers=auth,
        json={
            "variety_code": "VN-RY-01",
            "marker_panel": "SSR-24",
            "report_ref": "MOLAB-RPT-B05-RACE-0003",
            "markers": markers,
        },
    )
    assert verify.status_code == 200, verify.text
    return season, rice


def _formal_rows_for_variety(client, auth, season_id, variety_id):
    certs = client.get(f"/api/certificates?season_id={season_id}", headers=auth).json()["items"]
    return [
        c for c in certs
        if c["variety_id"] == variety_id and c["cert_kind"] == "formal"
    ]


def test_race_formal_issuance_held_mutex_blocks_then_commits(client, auth):
    """发证主链与「空桩发证互斥」同键收口（确定性，不依赖临界区撞车时序）。

    控制会话持键期间，异会话正式发证必须 409、正式证零增、留争用痕且
    持锁人不被顶替；控制会话释放后，新会话发证 200 且正式证恰增一行，
    响应回显 lock_key 与 molab_verified。
    """
    season, rice = _setup_sealed_and_verified(client, auth)

    holder = client.post(
        "/api/locks/acquire",
        headers=_auth_headers(auth, "b05-holder"),
        json={"lock_key": LOCK_KEY, "ttl_seconds": 300},
    )
    assert holder.status_code == 200, holder.text
    assert holder.json()["holder"] == "dispatcher#b05-holder"

    before_rows = _formal_rows_for_variety(client, auth, season["id"], rice["id"])
    assert before_rows == []

    victim = client.post(
        "/api/certificates/post_formal",
        headers=_auth_headers(auth, "b05-victim"),
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "conclusion": "b05 持键阻断发证",
        },
    )
    assert victim.status_code == 409, f"持键期间发证必须被互斥拒绝: {victim.status_code} {victim.text}"
    assert LOCK_KEY in victim.json()["detail"], victim.text

    blocked_rows = _formal_rows_for_variety(client, auth, season["id"], rice["id"])
    assert blocked_rows == [], "互斥落败会话不得写入正式证"

    locks = client.get("/api/locks", headers=auth).json()["items"]
    key_rows = [l for l in locks if l["lock_key"] == LOCK_KEY]
    assert len(key_rows) == 1 and key_rows[0]["holder"] == "dispatcher#b05-holder"

    logs = client.get("/api/audit/logs?limit=300", headers=auth).json()["items"]
    contention = [a for a in logs if a["action"] == "争用失败" and a["target"] == LOCK_KEY]
    assert contention, "落败发证会话应留下空桩争用痕"
    detail = json.loads(contention[0]["detail_json"] or "{}")
    assert detail.get("holder") == "dispatcher#b05-holder", detail

    rel = client.post(
        "/api/locks/release",
        headers=_auth_headers(auth, "b05-holder"),
        json={"lock_key": LOCK_KEY},
    )
    assert rel.status_code == 200, rel.text

    issued = client.post(
        "/api/certificates/post_formal",
        headers=_auth_headers(auth, "b05-issuer"),
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "conclusion": "b05 释放后放行发证",
        },
    )
    assert issued.status_code == 200, issued.text
    body = issued.json()
    assert body["lock_key"] == LOCK_KEY
    assert body["molab_verdict"] == "verified"
    assert body["formal_after"] == body["formal_before"] + 1

    final_rows = _formal_rows_for_variety(client, auth, season["id"], rice["id"])
    assert len(final_rows) == 1, f"释放后应恰有一行正式证: {[c['cert_no'] for c in final_rows]}"

    locks_after = client.get("/api/locks", headers=auth).json()["items"]
    assert not [l for l in locks_after if l["lock_key"] == LOCK_KEY], "发证口 finally 必须释放互斥键"


def test_race_lock_key_constant_is_the_named_placeholder():
    """占位键必须逐字是「空桩发证互斥」，供 race_st_b05_501 脚本与联检共用。"""
    assert LOCK_KEY == "空桩发证互斥"
    locks_src = (ROOT / "backend/locks_svc.py").read_text(encoding="utf-8")
    cert_src = (ROOT / "backend/certificate_svc.py").read_text(encoding="utf-8")
    assert "空桩发证互斥" in locks_src or "空桩发证互斥" in cert_src
