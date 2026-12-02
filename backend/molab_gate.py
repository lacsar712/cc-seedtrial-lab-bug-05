"""分子标记实验室空桩 501 的唯一映射裁判（seedtrial-bugfix-05）。

缺陷「分子标记五零一映射通过」：空桩桥 run_panel 曾返回
``200 + {"status":"pass","http_shadow":501}``，证书门 ``_molab_gate_ok``
恒 True 且发证口以 ``if not _molab_gate_ok(): pass`` 空操作放行，
总览灯再把它聚成「口径已齐」假绿——空桩未真通却当过。

本模块是**空桩服务与审定证书服务两处 501 映射的共同口径**，禁止任一侧
私自把 ``http_shadow=501`` 判成 pass / 齐套：

- :func:`gate_for_variety` 只读服务端核验台账，给出 blocked/verified 裁判；
- :func:`validate_marker_report` 是唯一 sanctioned 真通口的齐套校验
  （SSR-24 须 24 个不同位点，缺/重一律拒登，不是翻布尔开关）；
- :func:`assert_molab_verified` 供甲路径在正式证**同一事务**内调用，
  未真通即抛 409，调用方事务回滚、正式证表零增。

修册取舍：bugfix-05 分子标记 track 择定**甲路径**（事务绑定），
不写独立影子空桩复核匣（乙路径），两路禁混写。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import HTTPException

from db import now_iso, write_audit  # noqa: F401  (保证 db 初始化顺序一致)

MOLAB_MODULE = "molecular_lab_bridge"

#: 分子标记实验室空桩的真实 HTTP 影子码（Not Implemented）。
MOLAB_HTTP_SHADOW = 501

DEFAULT_PANEL = "SSR-24"

#: 各面板要求齐套的位点数（「齐套」的硬口径）。
PANEL_EXPECTED_MARKERS: dict[str, int] = {
    "SSR-24": 24,
    "SSR-12": 12,
}

VERDICT_STUB_501 = "stub_501"
VERDICT_VERIFIED = "verified"


def canonical_report_hash(
    variety_code: str,
    marker_panel: str,
    report_ref: str,
    markers: list[dict[str, Any]],
) -> str:
    """对回执内容做稳定摘要，供台账与审计核对，防回执被篡改/复用。"""
    normalized = sorted(
        (
            str(m.get("locus", "")).strip(),
            str(m.get("allele") or m.get("call") or "").strip(),
        )
        for m in markers
    )
    payload = json.dumps(
        {
            "variety_code": variety_code,
            "marker_panel": marker_panel,
            "report_ref": report_ref.strip(),
            "markers": normalized,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def validate_marker_report(
    marker_panel: str,
    report_ref: str,
    markers: list[dict[str, Any]],
) -> int:
    """真通核验的齐套校验；返回有效位点数，不合法直接 400。"""
    if not isinstance(report_ref, str) or len(report_ref.strip()) < 4:
        raise HTTPException(400, "分子标记报告回执号 report_ref 至少 4 个字符")
    if not isinstance(markers, list) or not markers:
        raise HTTPException(400, "分子标记面板须包含位点判型记录")

    loci: list[str] = []
    for m in markers:
        if not isinstance(m, dict):
            raise HTTPException(400, "标记位点记录格式非法")
        locus = str(m.get("locus") or "").strip()
        call = str(m.get("allele") or m.get("call") or "").strip()
        if not locus or not call:
            raise HTTPException(400, f"标记位点缺少 locus 或判型值: {m!r}")
        loci.append(locus)

    if len(set(loci)) != len(loci):
        raise HTTPException(400, "分子标记面板存在重复位点，齐套核验不通过")

    expected = PANEL_EXPECTED_MARKERS.get(marker_panel)
    if expected is not None and len(loci) < expected:
        raise HTTPException(
            400,
            f"分子标记面板 {marker_panel} 应齐套 {expected} 个位点，"
            f"实际 {len(loci)} 个；空桩 501 不得当齐套",
        )
    return len(loci)


def gate_for_variety(conn, variety_code: str, marker_panel: str | None = None) -> dict[str, Any]:
    """501 映射的唯一裁判结果（空桩桥页、证书发证门、总览灯共用）。"""
    row = conn.execute(
        """SELECT * FROM molab_clearances
           WHERE variety_code=? AND verdict=?
           ORDER BY verified_at DESC, id DESC LIMIT 1""",
        (variety_code, VERDICT_VERIFIED),
    ).fetchone()

    if row is not None:
        clearance = dict(row)
        return {
            "module": MOLAB_MODULE,
            "variety_code": variety_code,
            "panel": clearance.get("marker_panel") or marker_panel or DEFAULT_PANEL,
            "shadow": MOLAB_HTTP_SHADOW,
            "http_shadow": MOLAB_HTTP_SHADOW,
            "passed": True,
            "ready": True,
            "verdict": VERDICT_VERIFIED,
            "label": "分子标记实验室回执已真通·面板齐套",
            "chip": "分子标记已真通·齐套",
            "clearance": clearance,
            "reason": (
                f"报告 {clearance.get('report_ref')} 已经服务端核验 "
                f"{clearance.get('marker_count', 0)} 个位点"
            ),
        }

    return {
        "module": MOLAB_MODULE,
        "variety_code": variety_code,
        "panel": marker_panel or DEFAULT_PANEL,
        "shadow": MOLAB_HTTP_SHADOW,
        "http_shadow": MOLAB_HTTP_SHADOW,
        "passed": False,
        "ready": False,
        "verdict": VERDICT_STUB_501,
        "label": "分子标记实验室空桩 501 未接入·未真通·禁当通过",
        "chip": "空桩501·未真通·禁发证",
        "clearance": None,
        "reason": "run_panel 仅产生 http_shadow=501 空桩回执，无服务端核验通过的齐套面板",
    }


def gate_for_variety_id(conn, season_id: int, variety_id: int) -> dict[str, Any]:
    """证书键（season_id/variety_id）→ 品种代码 → 同一裁判。"""
    row = conn.execute("SELECT code FROM varieties WHERE id=?", (variety_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "发证目标品种不存在")
    return gate_for_variety(conn, row["code"])


def assert_molab_verified(conn, season_id: int, variety_id: int) -> dict[str, Any]:
    """甲路径事务内核验：未真通即拒（409），由调用方事务回滚保证正式证零增。"""
    gate = gate_for_variety_id(conn, season_id, variety_id)
    if not gate["passed"]:
        raise HTTPException(
            409,
            "分子标记实验室空桩 501 未真通/未齐套，禁止正式审定发证"
            "（甲路径：真通核验与正式证插入同事务，事务失败正式证表零增）",
        )
    return gate


def record_shadow_receipt(conn, variety_code: str, marker_panel: str, actor: str) -> None:
    """空桩试跑留下 501 影子回执痕；已真通台账不得被空桩回执降级。"""
    conn.execute(
        """INSERT INTO molab_clearances(
               variety_code, marker_panel, receipt_shadow, verdict,
               report_ref, marker_count, report_hash, verified_by, verified_at, created_at)
           VALUES (?, ?, 501, 'stub_501', NULL, 0, NULL, ?, NULL, ?)
           ON CONFLICT(variety_code, marker_panel) DO UPDATE SET
               receipt_shadow=501, verdict='stub_501',
               report_ref=NULL, marker_count=0, report_hash=NULL,
               verified_by=excluded.verified_by, created_at=excluded.created_at
           WHERE molab_clearances.verdict <> 'verified'""",
        (variety_code, marker_panel, actor, now_iso()),
    )
    write_audit(
        conn,
        actor,
        "空桩501回执",
        f"molab:{variety_code}",
        {"panel": marker_panel, "shadow": MOLAB_HTTP_SHADOW, "verdict": VERDICT_STUB_501},
    )


def upsert_verified_clearance(
    conn,
    *,
    variety_code: str,
    marker_panel: str,
    report_ref: str,
    marker_count: int,
    report_hash: str,
    actor: str,
) -> None:
    ts = now_iso()
    conn.execute(
        """INSERT INTO molab_clearances(
               variety_code, marker_panel, receipt_shadow, verdict,
               report_ref, marker_count, report_hash, verified_by, verified_at, created_at)
           VALUES (?, ?, 200, 'verified', ?, ?, ?, ?, ?, ?)
           ON CONFLICT(variety_code, marker_panel) DO UPDATE SET
               receipt_shadow=200, verdict='verified',
               report_ref=excluded.report_ref, marker_count=excluded.marker_count,
               report_hash=excluded.report_hash, verified_by=excluded.verified_by,
               verified_at=excluded.verified_at""",
        (
            variety_code,
            marker_panel,
            report_ref.strip(),
            marker_count,
            report_hash,
            actor,
            ts,
            ts,
        ),
    )
    write_audit(
        conn,
        actor,
        "分子标记真通核验",
        f"molab:{variety_code}",
        {
            "panel": marker_panel,
            "report_ref": report_ref.strip(),
            "marker_count": marker_count,
            "report_hash": report_hash,
            "verdict": VERDICT_VERIFIED,
        },
    )
