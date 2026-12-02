"""seedtrial-bugfix-05 · 失败测甲（先红后绿）

盯主链路「分子标记实验室空桩 501 被当成分子标记通过」：
即使 DUS 已封存，只要分子标记空桩 501 未真通（未齐套），
``POST /api/certificates/post_formal`` 也不得放行 formal 发证。

修册择定 **甲路径**：把「空桩真通核验」与「正式证插入」绑在同一事务，
未真通则事务失败、certificates 正式证表零增（本文件逐字盯这一落库法）。

埋雷夹具「分子标记五零一映射通过」：
  - backend/stubs_molab.py 的 run_panel 假回执 {"status":"pass","http_shadow":501}
  - backend/certificate_svc.py 的恒真门 _molab_gate_ok() + `if not ...: pass`
  - backend/paint_05.py（slug=st_paint_05，标题「五零一当分子标记通过」）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _setup_sealed_rice(client, auth) -> tuple[dict, dict]:
    """复现主链路前置：SQ-2025A / VN-RY-01 瑞禾一号 提交 DUS 三柱并封存。"""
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
            "specificity": 0.9,
            "uniformity": 0.88,
            "stability": 0.82,
        },
    )
    assert up.status_code == 200, up.text
    seal = client.post(f"/api/dus/{up.json()['id']}/seal", headers=auth)
    assert seal.status_code == 200, seal.text
    return season, rice


def _formal_rows(client, auth, season_id: int, variety_id: int) -> list[dict]:
    r = client.get(f"/api/certificates?season_id={season_id}", headers=auth)
    assert r.status_code == 200, r.text
    return [
        c
        for c in r.json()["items"]
        if c["variety_id"] == variety_id and c["cert_kind"] == "formal"
    ]


def test_jia_501_stub_still_releases_formal_before_fix_is_red(client, auth):
    """红测试本身：当前埋雷代码下，501 假通过会让 formal 发证 200 落库。

    修复后本用例的断言目标反转——见 test_jia_formal_blocked_without_molab_true。
    这里保留对缺陷现场的直接钉死：空桩桥试跑回执不得是 200 的 pass。
    """
    r = client.post(
        "/api/stubs/molecular_lab/run_panel",
        headers=auth,
        json={"variety_code": "VN-RY-01"},
    )
    # 埋雷态：r.status_code == 200 且 body.status == 'pass'（缺陷复现）
    if r.status_code == 200 and r.json().get("status") == "pass":
        raise AssertionError("埋雷复现：分子标记空桩 501 被映射成 pass 假回执")
    # 修复态：诚实 501
    assert r.status_code == 501, r.text


def test_jia_formal_issuance_blocked_while_molab_501_not_verified(client, auth):
    """甲路径核心：DUS 已封但分子标记 501 未真通 → 正式发证整笔失败。"""
    season, rice = _setup_sealed_rice(client, auth)
    before = _formal_rows(client, auth, season["id"], rice["id"])
    assert before == []

    r = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={
            "season_id": season["id"],
            "variety_id": rice["id"],
            "conclusion": "分子标记实验室空桩501未齐套，不予正式审定发证",
        },
    )
    assert r.status_code == 409, (
        f"五零一仍放行 formal 发证（甲路径未收口）: {r.status_code} {r.text}"
    )
    detail = r.json().get("detail", "")
    assert "501" in detail or "分子标记" in detail, f"拒因未点名分子标记空桩501: {detail}"

    after = _formal_rows(client, auth, season["id"], rice["id"])
    assert after == [], f"甲路径事务失败后正式证表仍增行: {after}"


def test_jia_transaction_rollback_physical_table_zero_insert(client, auth):
    """看表落法：直接查 certificates 物理表，未真通时 formal 零增。"""
    import db as dbmod

    season, rice = _setup_sealed_rice(client, auth)
    r = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season["id"], "variety_id": rice["id"], "conclusion": "甲路径事务核验"},
    )
    assert r.status_code >= 400, r.text

    conn = dbmod.connect()
    try:
        n_formal = conn.execute(
            "SELECT COUNT(*) c FROM certificates "
            "WHERE season_id=? AND variety_id=? AND cert_kind='formal'",
            (season["id"], rice["id"]),
        ).fetchone()["c"]
        n_any = conn.execute(
            "SELECT COUNT(*) c FROM certificates WHERE season_id=? AND variety_id=?",
            (season["id"], rice["id"]),
        ).fetchone()["c"]
    finally:
        conn.close()
    assert n_formal == 0, f"正式证表出现 {n_formal} 行"
    assert n_any == 0, f"该品种证书表出现非预期 {n_any} 行（甲路径不写影子区）"


def test_jia_after_genuine_molab_verification_issuance_commits(client, auth):
    """甲路径闭环：经服务端 sanctioned 真通核验（齐套面板）后，同事务发证才落 formal。"""
    season, rice = _setup_sealed_rice(client, auth)
    markers = [{"locus": f"RM{i:02d}", "allele": f"{96 + i}bp"} for i in range(24)]
    verify = client.post(
        "/api/stubs/molecular_lab/verify",
        headers=auth,
        json={
            "variety_code": "VN-RY-01",
            "marker_panel": "SSR-24",
            "report_ref": "MOLAB-RPT-B05-JIA-0001",
            "markers": markers,
        },
    )
    assert verify.status_code == 200, verify.text
    assert verify.json().get("verdict") == "verified"

    r = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season["id"], "variety_id": rice["id"], "conclusion": "分子标记齐套，予以审定通过"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["formal_after"] == body["formal_before"] + 1
    assert len(_formal_rows(client, auth, season["id"], rice["id"])) == 1
