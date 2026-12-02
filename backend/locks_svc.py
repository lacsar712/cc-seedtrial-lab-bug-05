"""行级争用锁（审定发证互斥）。

seedtrial-bugfix-05 并发修段另起：占位键逐字落地为
:data:`MOLAB_CERT_LOCK_KEY = "空桩发证互斥"`，正式发证/升正口在该键上
做会话级原子互斥。落败会话只留 ``audit_logs`` 的「争用失败」痕，
不写正式证；五零一映射口径见 ``molab_gate``（与本段取舍正文分离）。

兼容约定：``/api/locks/acquire`` 不带 ``X-Session-Id`` 时持锁人仍为
登录用户名（旧 test_locks 的同用户重入语义不变）；带会话头时持锁人为
``<user>#<session>``，两路不同会话并发抢键即严格互斥。
"""
from __future__ import annotations

import random
import sqlite3
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from auth import AuthHeader, require_dispatcher, require_user
from db import connect, now_iso, write_audit

router = APIRouter(tags=["locks"])

#: 「空桩发证互斥」占位键（race_st_b05_501 脚本与 st_b05_race_501 共用）。
MOLAB_CERT_LOCK_KEY = "空桩发证互斥"
DEFAULT_TTL_SECONDS = 300
_BUSY_TIMEOUT_MS = 15000
#: P6=120 路齐发时 SQLite 写串行段可能瞬时锁竞争；整笔抢锁事务换新连接重试，
#: 保证落败会话拿到的是确定性 409 + 争用痕，而不是 500 database is locked。
_LOCK_RETRY_ATTEMPTS = 80
_LOCK_RETRY_BASE_DELAY = 0.015


class LockIn(BaseModel):
    lock_key: str
    ttl_seconds: int = 300


def holder_for_request(user: str, request: Request | None) -> str:
    """手工锁页/旧调用：无会话头则回到用户名（保持现网兼容）。"""
    sid = ""
    if request is not None:
        sid = (request.headers.get("x-session-id") or "").strip()
    return f"{user}#{sid}" if sid else user


def issuance_holder(user: str, request: Request | None) -> str:
    """发证口：每次请求都是独立争用会话（无头则服务端发一次性会话号）。"""
    sid = ""
    if request is not None:
        sid = (request.headers.get("x-session-id") or "").strip()
    if not sid:
        sid = uuid.uuid4().hex[:12]
    return f"{user}#{sid}"


def _lock_expired(row: sqlite3.Row, ttl_seconds: int) -> bool:
    try:
        acquired = datetime.fromisoformat(row["acquired_at"])
    except (TypeError, ValueError):
        return False
    effective_ttl = int(row["ttl_seconds"] or ttl_seconds or DEFAULT_TTL_SECONDS)
    return (datetime.now(timezone.utc) - acquired).total_seconds() > max(effective_ttl, 1)


def _is_lock_busy(exc: sqlite3.OperationalError) -> bool:
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def acquire_mutex(lock_key: str, holder: str, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> bool:
    """原子抢锁（带 SQLite 写竞争重试）。

    返回 True 表示当前会话持锁（同 holder 重入刷新）；False 表示键被
    其他未过期会话占用——此时已在独立事务写入「争用失败」审计痕并提交。
    用 ``BEGIN IMMEDIATE`` 把「查占用→插/改锁行」压成 SQLite 写串行段，
    消除旧实现 SELECT-then-upsert 在同键并发下的双成窗口。

    P6 压迫（>110 路齐发）下 ``BEGIN IMMEDIATE`` 可能瞬时返回
    ``database is locked``；该错误发生在任何写操作之前，故整笔事务换新
    连接退避重试，绝不把锁竞争冒泡成 500。
    """
    last_exc: sqlite3.OperationalError | None = None
    for attempt in range(_LOCK_RETRY_ATTEMPTS):
        try:
            return _acquire_once(lock_key, holder, ttl_seconds)
        except sqlite3.OperationalError as exc:
            if not _is_lock_busy(exc):
                raise
            last_exc = exc
            delay = min(_LOCK_RETRY_BASE_DELAY * (attempt + 1), 0.5)
            time.sleep(delay + random.uniform(0, _LOCK_RETRY_BASE_DELAY))
    assert last_exc is not None
    raise last_exc


def _acquire_once(lock_key: str, holder: str, ttl_seconds: int) -> bool:
    conn = connect()
    try:
        conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT holder, acquired_at, ttl_seconds FROM row_locks WHERE lock_key=?",
            (lock_key,),
        ).fetchone()

        if row is not None and row["holder"] != holder:
            if _lock_expired(row, ttl_seconds):
                conn.execute(
                    """UPDATE row_locks SET holder=?, acquired_at=?, ttl_seconds=?
                       WHERE lock_key=?""",
                    (holder, now_iso(), ttl_seconds, lock_key),
                )
                write_audit(
                    conn,
                    holder,
                    "获取锁",
                    lock_key,
                    {"mutex": True, "steal_expired": True, "prev_holder": row["holder"]},
                )
                conn.commit()
                return True
            write_audit(
                conn,
                holder,
                "争用失败",
                lock_key,
                {"holder": row["holder"], "ttl_seconds": row["ttl_seconds"]},
            )
            conn.commit()
            return False

        if row is not None and row["holder"] == holder:
            conn.execute(
                "UPDATE row_locks SET acquired_at=?, ttl_seconds=? WHERE lock_key=?",
                (now_iso(), ttl_seconds, lock_key),
            )
            write_audit(conn, holder, "获取锁", lock_key, {"mutex": True, "reentrant": True})
            conn.commit()
            return True

        conn.execute(
            """INSERT INTO row_locks(lock_key,holder,acquired_at,ttl_seconds)
               VALUES (?,?,?,?)""",
            (lock_key, holder, now_iso(), ttl_seconds),
        )
        write_audit(conn, holder, "获取锁", lock_key, {"mutex": True})
        conn.commit()
        return True
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.close()


def release_mutex(lock_key: str, holder: str) -> None:
    """仅持锁会话可释放；非持有人留「释放锁被拒」痕，不删他人锁。

    高并发收尾时删除事务也可能撞写锁，做有限重试；最终失败只记录、不掩盖。
    """
    last_exc: sqlite3.OperationalError | None = None
    for attempt in range(_LOCK_RETRY_ATTEMPTS):
        try:
            _release_once(lock_key, holder)
            return
        except sqlite3.OperationalError as exc:
            if not _is_lock_busy(exc):
                raise
            last_exc = exc
            time.sleep(min(_LOCK_RETRY_BASE_DELAY * (attempt + 1), 0.5)
                       + random.uniform(0, _LOCK_RETRY_BASE_DELAY))
    if last_exc is not None:
        raise last_exc


def _release_once(lock_key: str, holder: str) -> None:
    conn = connect()
    try:
        conn.execute(f"PRAGMA busy_timeout={_BUSY_TIMEOUT_MS}")
        row = conn.execute(
            "SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)
        ).fetchone()
        if row is None:
            return
        if row["holder"] != holder:
            write_audit(
                conn, holder, "释放锁被拒", lock_key, {"holder": row["holder"]}
            )
            conn.commit()
            return
        conn.execute("DELETE FROM row_locks WHERE lock_key=?", (lock_key,))
        write_audit(conn, holder, "释放锁", lock_key, {"mutex": True})
        conn.commit()
    finally:
        conn.close()


@router.get("/api/locks")
def list_locks(authorization: AuthHeader):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute(
            "SELECT lock_key,holder,acquired_at,ttl_seconds FROM row_locks ORDER BY acquired_at DESC"
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


def _read_busy_holder(lock_key: str) -> str | None:
    """抢败后回读当前持锁会话；高并发下该只读也可能瞬时撞锁，尽力而为。

    抢锁结论与「争用失败」痕在 ``acquire_mutex`` 内已提交，回读失败不得把
    确定性 409 变成 500。
    """
    for attempt in range(10):
        try:
            with connect() as conn:
                row = conn.execute(
                    "SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)
                ).fetchone()
                return row["holder"] if row else None
        except sqlite3.OperationalError as exc:
            if not _is_lock_busy(exc):
                return None
            time.sleep(_LOCK_RETRY_BASE_DELAY * (attempt + 1))
    return None


@router.post("/api/locks/acquire")
def acquire(body: LockIn, authorization: AuthHeader, request: Request):
    user = require_dispatcher(authorization)
    holder = holder_for_request(user, request)
    if not acquire_mutex(body.lock_key, holder, body.ttl_seconds):
        busy_holder = _read_busy_holder(body.lock_key)
        raise HTTPException(
            409,
            f"资源已被占用：{body.lock_key} holder={busy_holder}；落败会话仅留争用痕",
        )
    return {"lock_key": body.lock_key, "holder": holder}


@router.post("/api/locks/release")
def release(body: LockIn, authorization: AuthHeader, request: Request):
    user = require_dispatcher(authorization)
    holder = holder_for_request(user, request)
    with connect() as conn:
        row = conn.execute(
            "SELECT holder FROM row_locks WHERE lock_key=?", (body.lock_key,)
        ).fetchone()
        if not row:
            return {"released": False}
        if row["holder"] != holder:
            raise HTTPException(403, "非锁持有人不可释放")
        conn.execute("DELETE FROM row_locks WHERE lock_key=?", (body.lock_key,))
        write_audit(conn, user, "释放锁", body.lock_key, {})
        conn.commit()
    return {"released": True}
