"""审定证书：正式须已封存 DUS，且分子标记空桩 501 已真通（bugfix-05 甲路径）。

落库口径（修册择定甲，禁与乙路径混写）：
``post_formal`` 把「molab_gate 真通核验」与「正式证插入」绑在同一事务，
未真通即抛 409 回滚，certificates 正式证表零增；并发段另起——先抢
占位键「空桩发证互斥」的会话级原子锁，落败会话仅留争用痕。
草案/升正（DUS 影子机制）保持原表语义，但升正为正式区同样过同一 molab 门，
锁死空桩口、不留绕过 501 映射的旁门。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from auth import AuthHeader, require_dispatcher, require_user
from db import connect, now_iso, sealed_dus_for_variety, write_audit
from i18n_labels import decorate_cert_item
from locks_svc import MOLAB_CERT_LOCK_KEY, acquire_mutex, issuance_holder, release_mutex
from molab_gate import assert_molab_verified

router = APIRouter(tags=["certificate"])


class FormalCertIn(BaseModel):
    season_id: int
    variety_id: int
    conclusion: str = Field(min_length=2, max_length=200)


class DraftCertIn(BaseModel):
    season_id: int
    variety_id: int
    conclusion: str = Field(min_length=2, max_length=200)


class PromoteIn(BaseModel):
    season_id: int
    variety_id: int


def _next_cert_no(conn, season_id: int) -> str:
    n = conn.execute(
        "SELECT COUNT(*) c FROM certificates WHERE season_id=? AND cert_kind='formal'",
        (season_id,),
    ).fetchone()["c"]
    return f"CERT-{season_id}-{n + 1:04d}"


def _trace_molab_blocked(user: str, season_id: int, variety_id: int, reason: str) -> None:
    """甲路径事务回滚后，用独立连接补一条拦截痕（审计页可查，不随发证事务回滚）。"""
    try:
        with connect() as conn:
            write_audit(
                conn,
                user,
                "发证拦截·分子标记501",
                f"molab:var:{variety_id}",
                {"season_id": season_id, "variety_id": variety_id, "reason": reason,
                 "lock_key": MOLAB_CERT_LOCK_KEY},
            )
            conn.commit()
    except Exception:
        # 留痕失败不得掩盖主拦截结论
        pass


@router.get("/api/certificates")
def list_certs(authorization: AuthHeader, season_id: int | None = None):
    require_user(authorization)
    with connect() as conn:
        if season_id:
            rows = conn.execute(
                """SELECT c.*, v.code AS variety_code, v.name AS variety_name, ts.code AS season_code
                   FROM certificates c
                   JOIN varieties v ON v.id=c.variety_id
                   JOIN trial_seasons ts ON ts.id=c.season_id
                   WHERE c.season_id=? ORDER BY c.id DESC""",
                (season_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT c.*, v.code AS variety_code, v.name AS variety_name, ts.code AS season_code
                   FROM certificates c
                   JOIN varieties v ON v.id=c.variety_id
                   JOIN trial_seasons ts ON ts.id=c.season_id
                   ORDER BY c.id DESC LIMIT 200"""
            ).fetchall()
    return {"items": [decorate_cert_item(dict(r)) for r in rows]}


@router.post("/api/certificates/draft")
def draft_cert(body: DraftCertIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        cur = conn.execute(
            """INSERT INTO certificates(season_id,variety_id,dus_id,cert_no,cert_kind,conclusion,created_at,created_by)
               VALUES (?,?,?,?,?,?,?,?)""",
            (body.season_id, body.variety_id, None, None, "draft", body.conclusion, now_iso(), user),
        )
        write_audit(conn, user, "审定草案", f"var:{body.variety_id}", {})
        conn.commit()
    return {"id": cur.lastrowid, "cert_kind": "draft"}


@router.post("/api/certificates/promote")
def promote_draft(body: PromoteIn, authorization: AuthHeader, request: Request):
    """草案升正：升正为正式区同样须 DUS 封存 + 分子标记 501 真通（甲路径同事务）。

    并发段先抢「空桩发证互斥」；未真通时整笔回滚，草案保持 draft、正式区零增。
    """
    user = require_dispatcher(authorization)
    holder = issuance_holder(user, request)
    if not acquire_mutex(MOLAB_CERT_LOCK_KEY, holder):
        raise HTTPException(
            409,
            f"「{MOLAB_CERT_LOCK_KEY}」被其他会话持有，落败会话仅留争用痕",
        )
    try:
        try:
            with connect() as conn:
                sealed = sealed_dus_for_variety(conn, body.season_id, body.variety_id)
                if not sealed:
                    raise HTTPException(409, "无已封存 DUS，不可升正审定证")
                molab = assert_molab_verified(conn, body.season_id, body.variety_id)
                drafts = conn.execute(
                    """SELECT * FROM certificates WHERE season_id=? AND variety_id=? AND cert_kind='draft'""",
                    (body.season_id, body.variety_id),
                ).fetchall()
                if not drafts:
                    raise HTTPException(404, "无可升正草案")
                promoted = 0
                cert_no = _next_cert_no(conn, body.season_id)
                for d in drafts:
                    conn.execute(
                        """UPDATE certificates SET cert_kind='formal', dus_id=?, cert_no=?, created_by=?
                           WHERE id=?""",
                        (sealed["id"], f"{cert_no}-P{d['id']}", user, d["id"]),
                    )
                    promoted += 1
                write_audit(
                    conn,
                    user,
                    "草案升正",
                    f"season:{body.season_id}",
                    {"count": promoted, "molab_verdict": molab["verdict"],
                     "lock_key": MOLAB_CERT_LOCK_KEY, "session": holder},
                )
                conn.commit()
        except HTTPException as exc:
            if exc.status_code == 409 and ("分子标记" in str(exc.detail) or "501" in str(exc.detail)):
                _trace_molab_blocked(user, body.season_id, body.variety_id, str(exc.detail))
            raise
        return {"promoted": promoted}
    finally:
        release_mutex(MOLAB_CERT_LOCK_KEY, holder)


@router.post("/api/certificates/post_formal")
def post_formal(body: FormalCertIn, authorization: AuthHeader, request: Request):
    """正式发证（seedtrial-bugfix-05 · 甲路径）。

    两道前置都在正式证插入的同一事务内核验：已封存 DUS、分子标记空桩 501
    已真通齐套。任一不满足即抛错回滚，**正式证表零增**。

    并发修段另起：进入事务前先抢占位键「空桩发证互斥」的会话级原子锁；
    抢败直接 409（争用痕已由锁服务落 audit_logs），抢胜则在 finally 释放。
    """
    user = require_dispatcher(authorization)
    holder = issuance_holder(user, request)
    if not acquire_mutex(MOLAB_CERT_LOCK_KEY, holder):
        raise HTTPException(
            409,
            f"「{MOLAB_CERT_LOCK_KEY}」被其他会话持有：落败会话仅留空桩争用痕，"
            "分子标记五零一禁当通过",
        )
    try:
        try:
            with connect() as conn:
                sealed = sealed_dus_for_variety(conn, body.season_id, body.variety_id)
                if not sealed:
                    raise HTTPException(409, "未封存 DUS，禁止正式审定证回写")
                # 甲路径关键钉点：molab 真通核验与正式证插入同事务；
                # 501 空桩未真通时 assert 抛 409，下面的 INSERT 永不执行且回滚。
                molab = assert_molab_verified(conn, body.season_id, body.variety_id)
                before = conn.execute(
                    """SELECT COUNT(*) c FROM certificates
                       WHERE season_id=? AND variety_id=? AND cert_kind='formal'""",
                    (body.season_id, body.variety_id),
                ).fetchone()["c"]
                cert_no = _next_cert_no(conn, body.season_id)
                cur = conn.execute(
                    """INSERT INTO certificates(season_id,variety_id,dus_id,cert_no,cert_kind,conclusion,created_at,created_by)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        body.season_id,
                        body.variety_id,
                        sealed["id"],
                        cert_no,
                        "formal",
                        body.conclusion,
                        now_iso(),
                        user,
                    ),
                )
                after = conn.execute(
                    """SELECT COUNT(*) c FROM certificates
                       WHERE season_id=? AND variety_id=? AND cert_kind='formal'""",
                    (body.season_id, body.variety_id),
                ).fetchone()["c"]
                write_audit(
                    conn,
                    user,
                    "正式审定发证",
                    cert_no,
                    {
                        "before": before,
                        "after": after,
                        "dus_id": sealed["id"],
                        "molab_verdict": molab["verdict"],
                        "molab_report": (molab.get("clearance") or {}).get("report_ref"),
                        "lock_key": MOLAB_CERT_LOCK_KEY,
                        "session": holder,
                    },
                )
                conn.commit()
        except HTTPException as exc:
            if exc.status_code == 409 and (
                "分子标记" in str(exc.detail) or "501" in str(exc.detail)
            ):
                _trace_molab_blocked(user, body.season_id, body.variety_id, str(exc.detail))
            raise
        return {
            "id": cur.lastrowid,
            "cert_no": cert_no,
            "formal_before": before,
            "formal_after": after,
            "dus_id": sealed["id"],
            "molab_verdict": molab["verdict"],
            "lock_key": MOLAB_CERT_LOCK_KEY,
        }
    finally:
        release_mutex(MOLAB_CERT_LOCK_KEY, holder)
