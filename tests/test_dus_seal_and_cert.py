def _verify_molab_true_pass(client, auth, report_ref="MOLAB-RPT-LEGACY-DUS-CERT-0001"):
    """seedtrial-bugfix-05：正式发证前须经唯一真通口完成 SSR-24 齐套核验。

    分子标记实验室空桩 501 本身永远不算通过；这里提交 24 个去重位点 +
    回执号 + 摘要，落 verified 台账后证书甲路径同事务核验才放行。
    """
    markers = [{"locus": f"RM{i:02d}", "allele": f"{100 + i}bp"} for i in range(24)]
    v = client.post(
        "/api/stubs/molecular_lab/verify",
        headers=auth,
        json={
            "variety_code": "VN-RY-01",
            "marker_panel": "SSR-24",
            "report_ref": report_ref,
            "markers": markers,
        },
    )
    assert v.status_code == 200, v.text
    assert v.json()["verdict"] == "verified"


def test_seal_dus_then_formal(client, auth):
    seasons = client.get("/api/trials/seasons", headers=auth).json()["items"]
    season = [s for s in seasons if s["code"] == "SQ-2025A"][0]
    vars_ = client.get("/api/trials/varieties", headers=auth).json()["items"]
    rice = [v for v in vars_ if v["code"] == "VN-RY-01"][0]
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
    assert up.status_code == 200
    dus_id = up.json()["id"]
    seal = client.post(f"/api/dus/{dus_id}/seal", headers=auth)
    assert seal.status_code == 200
    _verify_molab_true_pass(client, auth)
    formal = client.post(
        "/api/certificates/post_formal",
        headers=auth,
        json={"season_id": season["id"], "variety_id": rice["id"], "conclusion": "审定通过"},
    )
    assert formal.status_code == 200
    assert formal.json()["formal_after"] == formal.json()["formal_before"] + 1
