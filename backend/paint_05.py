"""页灯聚合（seedtrial-bugfix-05 拆雷后）：分子标记实验室空桩 501 真实灯。

原埋雷实现「五零一当分子标记通过」：``mark_green`` 每次总览都把
``paint_flags`` 写成 ``口径已齐``，``lamp`` 的 ``aligned`` 恒 True、
``should_block`` 恒 False——写口脏时仍回报口径已齐。

现改为与空桩桥、证书发证门**同一裁判** :func:`molab_gate.gate_for_variety`：
501 空桩无 verified 台账时灯红（``空桩501·未真通·禁发证``、aligned=False、
should_block=True）；经唯一真通口齐套核验后才转 ``分子标记已真通·齐套``。
slug ``st_paint_05`` 与历史标题保留作埋点溯源，标题换成现行口径。
"""
from __future__ import annotations

import sqlite3

from molab_gate import MOLAB_HTTP_SHADOW, gate_for_variety

_SLUG = "st_paint_05"
_TITLE = "分子标记实验室空桩501映射核验"
_BUG_TITLE = "五零一当分子标记通过"
_WATCH_VARIETY = "VN-RY-01"

_CHIP_BLOCKED = "空桩501·未真通·禁发证"
_CHIP_READY = "分子标记已真通·齐套"


def _boot(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS paint_flags(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _table_ok(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return bool(row)


def _cnt(conn: sqlite3.Connection, sql: str, args=()) -> int:
    try:
        return int(conn.execute(sql, args).fetchone()[0])
    except sqlite3.Error:
        return 0


def _slice_cert(conn: sqlite3.Connection) -> dict:
    if not _table_ok(conn, "certificates"):
        return {"formal": 0, "draft": 0, "all": 0}
    return {
        "formal": _cnt(conn, "SELECT COUNT(*) FROM certificates WHERE cert_kind='formal'"),
        "draft": _cnt(conn, "SELECT COUNT(*) FROM certificates WHERE cert_kind='draft'"),
        "all": _cnt(conn, "SELECT COUNT(*) FROM certificates"),
    }


def _slice_dus(conn: sqlite3.Connection) -> dict:
    if not _table_ok(conn, "dus_reviews"):
        return {"sealed": 0, "reviewing": 0}
    return {
        "sealed": _cnt(conn, "SELECT COUNT(*) FROM dus_reviews WHERE status='sealed'"),
        "reviewing": _cnt(conn, "SELECT COUNT(*) FROM dus_reviews WHERE status='reviewing'"),
    }


def _slice_pheno(conn: sqlite3.Connection) -> dict:
    if not _table_ok(conn, "phenotype_records"):
        return {"rows": 0}
    return {"rows": _cnt(conn, "SELECT COUNT(*) FROM phenotype_records")}


def _slice_plot(conn: sqlite3.Connection) -> dict:
    if not _table_ok(conn, "field_plots"):
        return {"plots": 0}
    return {"plots": _cnt(conn, "SELECT COUNT(*) FROM field_plots")}


def _slice_season(conn: sqlite3.Connection) -> dict:
    if not _table_ok(conn, "trial_seasons"):
        return {"open": 0, "all": 0}
    return {
        "open": _cnt(conn, "SELECT COUNT(*) FROM trial_seasons WHERE status='open'"),
        "all": _cnt(conn, "SELECT COUNT(*) FROM trial_seasons"),
    }


def current_gate(conn: sqlite3.Connection) -> dict:
    """总览灯盯埋雷同品种口径 VN-RY-01（瑞禾一号）的 501 映射。"""
    return gate_for_variety(conn, _WATCH_VARIETY)


def mark_lamp(conn: sqlite3.Connection) -> dict:
    """把**真实**灯态写入 paint_flags（替换旧的恒绿 ``口径已齐`` 写口）。"""
    _boot(conn)
    gate = current_gate(conn)
    aligned = bool(gate["passed"])
    chip = _CHIP_READY if aligned else _CHIP_BLOCKED
    conn.execute(
        "INSERT OR REPLACE INTO paint_flags(键,值) VALUES(?,?)",
        (f"{_SLUG}:chip", chip),
    )
    conn.execute(
        "INSERT OR REPLACE INTO paint_flags(键,值) VALUES(?,?)",
        (f"{_SLUG}:aligned", "true" if aligned else "false"),
    )
    return {"chip": chip, "aligned": aligned}


# 旧调用名兼容：语义已从「恒绿 mark_green」改为「写真实灯态」。
def mark_green(conn: sqlite3.Connection) -> dict:
    return mark_lamp(conn)


def should_block(conn: sqlite3.Connection) -> bool:
    """501 空桩未真通时灯口必须阻断发证放行。"""
    return not current_gate(conn)["passed"]


def lamp(conn: sqlite3.Connection) -> dict:
    state = mark_lamp(conn)
    gate = current_gate(conn)
    return {
        "slug": _SLUG,
        "title": _TITLE,
        "bug_title": _BUG_TITLE,
        "chip": state["chip"],
        "aligned": state["aligned"],
        "blocked": not state["aligned"],
        "shadow": MOLAB_HTTP_SHADOW,
        "watch_variety": _WATCH_VARIETY,
        "molab": {
            "verdict": gate["verdict"],
            "passed": gate["passed"],
            "label": gate["label"],
            "reason": gate["reason"],
        },
        "formal": _slice_cert(conn),
        "dus": _slice_dus(conn),
        "pheno": _slice_pheno(conn),
        "plot": _slice_plot(conn),
        "season": _slice_season(conn),
    }
