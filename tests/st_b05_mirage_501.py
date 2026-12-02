"""seedtrial-bugfix-05 · 失败测乙（先红后绿）

盯「空桩桥页把五零一映成通过假绿」。假绿分属不同服务/埋点，
禁止单点注释救齐三红：必须联改
  1. 空桩服务 backend/stubs_molab.py 的 501 映射（假 pass 回执）；
  2. 审定证书服务 backend/certificate_svc.py 的 501 映射（恒真门）；
  3. 总览灯聚合 backend/paint_05.py 与前端埋点 frontend/js/paint_overlay.js
     （恒绿「口径已齐」、aligned=true）；
  4. 空桩桥页 frontend/js/views/stubs_view.js 与 app.js 的试跑口径。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_yi_run_panel_honestly_returns_501(client, auth):
    """空桩桥试跑：分子标记实验室空桩就是 501 未接入，不得回 200 pass。"""
    r = client.post(
        "/api/stubs/molecular_lab/run_panel",
        headers=auth,
        json={"variety_code": "VN-RY-01", "marker_panel": "SSR-24"},
    )
    assert r.status_code == 501, f"501 空桩被映成 {r.status_code}: {r.text}"
    detail = r.json().get("detail", "")
    assert "501" in detail or "分子标记" in detail, detail


def test_yi_gate_endpoint_is_the_single_truth_for_501_mapping(client, auth):
    """桥页/证书门共用的映射裁判：无真通核验时 verdict=stub_501、passed=false。"""
    r = client.get(
        "/api/stubs/molecular_lab/gate",
        headers=auth,
        params={"variety_code": "VN-RY-01", "marker_panel": "SSR-24"},
    )
    assert r.status_code == 200, r.text
    gate = r.json()
    assert gate["shadow"] == 501
    assert gate["passed"] is False
    assert gate["verdict"] == "stub_501"
    assert "501" in gate.get("label", "") or "分子标记" in gate.get("label", "")


def test_yi_overview_paint_lamp_is_truthful_red(client, auth):
    """审定总览页灯：埋雷灯不得再回报「口径已齐 / aligned=true」假绿。"""
    r = client.get("/api/dashboard/overview", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    lamp = body["paint_chip"]
    assert lamp["slug"] == "st_paint_05"
    assert lamp["aligned"] is False, f"总览灯仍假绿: {lamp}"
    assert lamp["chip"] != "口径已齐", f"灯片仍写口径已齐: {lamp['chip']}"
    assert lamp.get("blocked") is True or "501" in lamp["chip"]
    assert "分子标记" in body.get("paint_title", "") or "分子标记" in lamp.get("title", "")


def test_yi_verified_clearance_flips_lamp_green_only_after_real_check(client, auth):
    """真通核验（齐套面板）后灯才允许转齐套；空桩 501 本身永远不绿。"""
    r0 = client.get("/api/dashboard/overview", headers=auth)
    assert r0.json()["paint_chip"]["aligned"] is False

    markers = [{"locus": f"RM{i:02d}", "allele": f"{100 + i}bp"} for i in range(24)]
    v = client.post(
        "/api/stubs/molecular_lab/verify",
        headers=auth,
        json={
            "variety_code": "VN-RY-01",
            "marker_panel": "SSR-24",
            "report_ref": "MOLAB-RPT-B05-MIRAGE-0002",
            "markers": markers,
        },
    )
    assert v.status_code == 200, v.text

    g = client.get(
        "/api/stubs/molecular_lab/gate",
        headers=auth,
        params={"variety_code": "VN-RY-01"},
    ).json()
    assert g["passed"] is True and g["verdict"] == "verified"

    r1 = client.get("/api/dashboard/overview", headers=auth)
    lamp1 = r1.json()["paint_chip"]
    assert lamp1["aligned"] is True
    assert "齐套" in lamp1["chip"] or "已真通" in lamp1["chip"]


def test_yi_bridge_page_and_overlay_assets_have_no_fake_green():
    """静态盯页：前端不得保留 501→pass/口径已齐 的假绿映射。"""
    stubs_js = (ROOT / "frontend/js/views/stubs_view.js").read_text(encoding="utf-8")
    overlay_js = (ROOT / "frontend/js/paint_overlay.js").read_text(encoding="utf-8")
    app_js = (ROOT / "frontend/js/app.js").read_text(encoding="utf-8")

    assert "口径已齐" not in overlay_js, "paint_overlay 埋点仍恒绿「口径已齐」"
    assert "aligned: true" not in overlay_js.replace(" ", ""), "paint_overlay 仍 aligned:true"
    # 空桩桥页必须点名分子标记实验室空桩 501，并给出阻断/未真通口径
    assert "分子标记实验室" in stubs_js
    assert "501" in stubs_js
    assert ("未真通" in stubs_js or "禁当通过" in stubs_js or "blocked" in stubs_js)
    assert "molabGate" in app_js and "run_panel" in app_js


def test_yi_two_backend_501_mappings_are_jointly_remapped():
    """联改两处映射：空桩服务不得造 pass 回执；证书服务不得留恒真门/空操作。

    禁止只注释一处就声称三红齐救——这里同时钉两个服务的映射现状。
    """
    molab_src = (ROOT / "backend/stubs_molab.py").read_text(encoding="utf-8")
    cert_src = (ROOT / "backend/certificate_svc.py").read_text(encoding="utf-8")

    assert '"status": "pass"' not in molab_src
    assert "'status': 'pass'" not in molab_src
    # 禁止旧埋雷回执形状：把 501 影子与 pass 同体返回（常量式合法字段
    # `"http_shadow": MOLAB_HTTP_SHADOW` 与 501 异常不在此列）。
    assert '"http_shadow": 501' not in molab_src
    assert "'http_shadow': 501" not in molab_src
    assert 'HTTPException(200' not in molab_src and "status_code=200" not in molab_src.replace(" ", "")

    assert "_molab_gate_ok" not in cert_src, "证书服务仍保留恒真 _molab_gate_ok"
    assert "if not _molab_gate_ok(): pass" not in cert_src
    # 证书发证口必须接入统一映射裁判（事务内核验）
    assert "molab_gate" in cert_src or "assert_molab_verified" in cert_src
