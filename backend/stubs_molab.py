"""分子标记实验室空桩（501）。

seedtrial-bugfix-05 联改的第一处 501 映射：
``run_panel`` 旧实现对未接入空桩返回 ``200 + {"status":"pass","http_shadow":501}``，
把空桩回执映成通过。现按空桩真实状态回 **HTTP 501**，并在台账留
``stub_501`` 影子回执痕；501 映射的唯一裁判在 :mod:`molab_gate`，
审定证书服务与本桥共用同一口径，禁止两处各自解释 501。

真通（齐套）只能经 ``POST /verify`` 提交经服务端齐套校验的面板回执，
不存在把 501 直接翻成 pass 的旁门。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from auth import AuthHeader, require_dispatcher, require_user
from db import connect
from molab_gate import (
    DEFAULT_PANEL,
    MOLAB_HTTP_SHADOW,
    canonical_report_hash,
    gate_for_variety,
    record_shadow_receipt,
    upsert_verified_clearance,
    validate_marker_report,
)

router = APIRouter(prefix="/api/stubs/molecular_lab", tags=["stubs"])


class MarkerIn(BaseModel):
    variety_code: str
    marker_panel: str = DEFAULT_PANEL


class MarkerVerifyIn(BaseModel):
    variety_code: str
    marker_panel: str = DEFAULT_PANEL
    report_ref: str
    markers: list[dict[str, Any]]


@router.get("/")
def stub_info():
    return {
        "module": "molecular_lab_bridge",
        "status": "not_implemented",
        "http_shadow": MOLAB_HTTP_SHADOW,
        "hint": "分子标记实验室尚未接入审定台：空桩 501 回执不得当通过",
    }


@router.post("/run_panel")
def run_panel(body: MarkerIn, authorization: AuthHeader):
    """空桩试跑：诚实返回 501，并落一条 stub_501 影子回执痕。"""
    user = require_dispatcher(authorization)
    with connect() as conn:
        record_shadow_receipt(conn, body.variety_code, body.marker_panel, user)
        conn.commit()
    raise HTTPException(
        MOLAB_HTTP_SHADOW,
        f"分子标记实验室空桩 {MOLAB_HTTP_SHADOW}（面板 {body.marker_panel}）"
        "未接入审定台，面板核验未实现；空桩回执禁止映射为通过",
    )


@router.get("/gate")
def molab_gate(
    authorization: AuthHeader,
    variety_code: str = "VN-RY-01",
    marker_panel: str | None = None,
):
    """桥页/证书门/总览灯共用的 501 映射裁判。"""
    require_user(authorization)
    with connect() as conn:
        return gate_for_variety(conn, variety_code, marker_panel)


@router.post("/verify")
def verify_panel(body: MarkerVerifyIn, authorization: AuthHeader):
    """唯一 sanctioned 真通口：齐套面板 + 回执校验通过后落 verified 台账。

    这不是把空桩布尔翻绿的旁门——位点齐套数、去重、回执号与摘要都在
    服务端校验；证书甲路径在同一事务内只读这份台账作核验。
    """
    user = require_dispatcher(authorization)
    marker_count = validate_marker_report(body.marker_panel, body.report_ref, body.markers)
    report_hash = canonical_report_hash(
        body.variety_code, body.marker_panel, body.report_ref, body.markers
    )
    with connect() as conn:
        variety = conn.execute(
            "SELECT id FROM varieties WHERE code=?", (body.variety_code,)
        ).fetchone()
        if variety is None:
            raise HTTPException(404, f"品种代码 {body.variety_code} 不存在")
        upsert_verified_clearance(
            conn,
            variety_code=body.variety_code,
            marker_panel=body.marker_panel,
            report_ref=body.report_ref,
            marker_count=marker_count,
            report_hash=report_hash,
            actor=user,
        )
        conn.commit()
        gate = gate_for_variety(conn, body.variety_code, body.marker_panel)
    return {
        "verdict": "verified",
        "marker_count": marker_count,
        "report_hash": report_hash,
        "gate": gate,
    }


@router.get("/reports")
def list_reports(authorization: AuthHeader):
    require_dispatcher(authorization)
    raise HTTPException(MOLAB_HTTP_SHADOW, "分子标记报告目录未接入（空桩 501）")
