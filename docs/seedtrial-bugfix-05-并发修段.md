# seedtrial-bugfix-05 · 并发修段（另起）：占位键「空桩发证互斥」

> 本文件是工单「并发修段另起」的独立修段记录，**不属于**
> [`seedtrial-bugfix-05-修册.md`](./seedtrial-bugfix-05-修册.md) 的甲路径取舍正文。
> 甲路径（真通核验与正式证插入同事务）的选择与实现见修册；本件只记并发收口：
> 占位键逐字为 **`空桩发证互斥`**，两路抢锁不得无锁双成；落败会话仅留**空桩争用痕**；
> 五零一禁当通过。

- 日期：2026-12-02
- 代码：`backend/locks_svc.py`（锁原语 + `/api/locks/*` 端点）、`backend/certificate_svc.py`（发证路径接线）、`backend/db.py`（`row_locks` 表 + `busy_timeout`）、`frontend/js/api.js`（稳定 `X-Session-Id`）、`frontend/js/views/locks_view.js` / `audit_view.js`（痕的联检展示）。
- 合同测试：`tests/st_b05_race_501.py`（3 条，pytest）。
- 真实进程证据脚本：`race_st_b05_501.py`（stdlib + 真实 uvicorn，**禁止跳过**；P6 目标 >110，默认 120）。
- 最终报告：[`../data/race_st_b05_501_report.json`](../data/race_st_b05_501_report.json)（`all_passed: true`，运行窗口 2026-12-02 03:21–03:22 +08）。

---

## 1. 要收口的问题

争用失败测丙 `tests/st_b05_race_501.py::test_race_two_sessions_lock_key_single_winner` 先红：
两个会话同时对命名键「空桩发证互斥」发起争抢时，旧实现没有原子互斥，存在两路同时进入发证临界区、
无锁双成、`row_locks` 算不出唯一赢家的未收口状态。工单要求断言：

1. 两路抢同一占位键，结果必须是一胜（200）一败（409），排序后恰为 `[200, 409]`；
2. `row_locks` 中该键**恰有一行**，holder 与 200 响应一致且属于赢家会话；
3. 落败在 `audit_logs` 留 `争用失败` 痕，`detail_json.holder` 记录**当时持锁人**；
4. 赢家释放后键槽清空，可再次获取。

## 2. 键名与持锁人约定

- 常量逐字固定：`locks_svc.MOLAB_CERT_LOCK_KEY = "空桩发证互斥"`；pytest 中
  `test_race_lock_key_constant_is_the_named_placeholder` 钉死该字面量，防止改名绕开。
- 表结构（`backend/db.py`）：

  ```sql
  CREATE TABLE IF NOT EXISTS row_locks(
    lock_key TEXT PRIMARY KEY,   -- 即「空桩发证互斥」
    holder   TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    ttl_seconds INTEGER NOT NULL
  );
  ```

  主键即锁键，插入冲突由 SQLite 约束 + `BEGIN IMMEDIATE` 共同保证原子。
- holder 形态：`<角色>#<会话标识>`，例如 `dispatcher#p6-0026`、`dispatcher#r0-b`。
  - 手工锁端点 `POST /api/locks/acquire` 用 `holder_for_request()`：读请求头 `X-Session-Id`
    → `dispatcher#<sid>`；无头时回退裸用户名（兼容既有 `tests/test_locks.py` 的同用户重入语义）。
  - 发证路径 `certificate_svc.issuance_holder(user, request)` **永远带会话后缀**：
    有 `X-Session-Id` 用它，没有则生成 `uuid4().hex[:12]`，保证两次发证请求不会因同用户而互认重入。
  - 前端 `api.js` 在 `localStorage` 维护稳定 `seedtrial_session_id`（`web-<时间base16>-<随机>`），
    所有请求自动带 `X-Session-Id`；race 脚本每个线程显式传独立 session。

## 3. 原子锁语义（`acquire_mutex` / `release_mutex`）

单次尝试 `_acquire_once()`：

1. 新连接执行 `PRAGMA busy_timeout=15000`；
2. `BEGIN IMMEDIATE` 立即取得写锁（不等读锁升级，避免死锁窗口）；
3. 按行状态决策：
   - **无行**：`INSERT row_locks`（holder/时间/TTL），写审计 `获取锁`，提交 → 返回 `True`；
   - **同 holder 重入**：刷新 `acquired_at/ttl`，提交 → `True`（幂等重入）；
   - **异 holder 且未过期**：向 `audit_logs` 写 `争用失败`，`detail={"holder": <行内持锁人>, "ttl_seconds": ...}`，
     提交后返回 `False`（**落败会话只留争用痕，不抛 5xx**）；
   - **异 holder 但已过 TTL**：判定过期 steal，更新为自己并写 `获取锁`（TTL 接管）。
4. 任何 `sqlite3.Error` 回滚并上抛，由外层重试包装处理；连接在 `finally` 关闭。

端点在 `acquire_mutex` 返回 `False` 后，用容忍读 `_read_busy_holder(key)` 尽力回读当时 holder
（10 次线性退避，锁错误吞掉返回 `None`），然后返回确定性 **409**：

```
资源已被占用：空桩发证互斥 holder=dispatcher#r0-b；落败会话仅留争用痕
```

`release_mutex`（`_release_once`）：读行 → 无行返回 False（端点语义 `{released:false}`）；
holder 不匹配 → 写 `释放锁被拒` 审计并抛 403；匹配 → `DELETE` + 写 `释放锁` 审计后提交。
发证路径在 `try/finally` 中调用，业务异常（含甲路径 409）也保证释放。

## 4. 高并发硬化（P6 压迫真实压出来的两轮修复）

初版在 P6=120 下暴露两类 SQLite 争用外溢，均已修复并经最终复跑验证：

1. **写锁等待风暴**：首轮 P6 出现 29 次 `sqlite3.OperationalError: database is locked`
   （`BEGIN IMMEDIATE` 处，旧 `busy_timeout=8000` 未吸收 herd）。
   修复：
   - `db.connect()` 全局在 foreign_keys 后执行 `PRAGMA busy_timeout=15000`，锁连接同样设置；
   - `acquire_mutex`/`release_mutex` 外层包**整事务重试**：仅对消息含 `locked`/`busy` 的
     `OperationalError` 重试，最多 80 次，退避线性 15ms 起步、500ms 封顶并加 jitter；
     每次重试使用全新连接，失败事务已回滚。
2. **落败后的 holder 读再撞锁**：第三轮有 1 个落败会话在锁端点回读 `SELECT holder FROM row_locks`
   时撞 `database is locked`（`locks_svc.py` 端点读路径）而返回 500；
   此时该会话的 `争用失败` 痕其实已随 `acquire_mutex` 事务提交（直读库 trace delta 仍精确 = 119）。
   修复：新增 `_read_busy_holder()` 容忍读（10 次退避、锁错误吞掉），
   读不到 holder 也照常返回 409 文案——**读路径的锁错误不得把确定性落败变成 500**。

最终一次 P6 运行（报告归档）服务端 uvicorn 日志中 `Traceback|ERROR|database is locked` 计数为 **0**
（锁冲突全部在服务内重试/按语义落痕吸收）。

## 5. 与甲路径的正交关系

- **甲路径**（修册正文）解决正确性：501 未真通时，molab 核验与正式证插入同事务失败回滚，正式证表零增。
- **并发修段**（本件）解决收口：同一命名键的发证临界区会话级互斥，保证高并发下只有一个持锁会话进入
  发证事务；抢败者在进事务前即 409，只留争用痕。
- 接线顺序（`certificate_svc.post_formal` / `promote_draft`）：
  `require_dispatcher` → `issuance_holder` → `acquire_mutex(空桩发证互斥)`（败则 409）
  → `try:` 发证事务（DUS 闸 + `assert_molab_verified` 甲门 + 证书插入）
  → `finally: release_mutex`。
- 因此「无锁双成」与「501 当通过」是两道独立的门：即使锁被绕过，甲事务仍保证 501 零发证；
  即使 molab 已真通，锁仍保证同键并发争抢有唯一赢家与完整争用痕。工单要求的
  「落败会话仅留空桩争用痕，五零一禁当通过」在 R1C 的 victim 409 文案中逐字体现。

## 6. 证据一：pytest 合同（`tests/st_b05_race_501.py`，3 条）

- `test_race_two_sessions_lock_key_single_winner`：TestClient + `Barrier(2)` + 线程池，
  两会话 `race-a/race-b` 同时 acquire；断言码排序 `[200,409]`、恰一行锁且 holder 后缀为赢家 sid、
  `争用失败` 审计 target 为常量键且 `detail.holder` 非空、赢家 release 200 后槽空。
- `test_race_formal_issuance_held_mutex_blocks_then_commits`（替换早期不稳定的双发证计时用例）：
  控制会话 `b05-holder` 先持键（holder=`dispatcher#b05-holder`）；
  `b05-victim` 调 `post_formal` 必须 409 且 detail 含键名，正式证计数不变，锁行仍是 holder，
  最新争用痕 `detail.holder == dispatcher#b05-holder`；holder release 200；
  `b05-issuer` 再调 `post_formal` → 200，回显 `lock_key=="空桩发证互斥"`、
  `molab_verdict=="verified"`，`formal_after == formal_before+1`，最终键槽为空。
- `test_race_lock_key_constant_is_the_named_placeholder`：常量逐字断言。

运行：`/tmp/stvenv/bin/python -m pytest tests/st_b05_race_501.py -q`（或 `pytest tests/`，经 `pytest.ini` 收集）。

## 7. 证据二：真实进程脚本 `race_st_b05_501.py`（禁止跳过）

脚本纯 stdlib：自行选空闲端口、用 `/tmp/stvenv/bin/python -m uvicorn app:app --app-dir /workspace/backend`
起**真实子进程**，独立临时库 `SEEDTRIAL_DB=<tmp>/race_b05.db`、`SEEDTRIAL_STATIC=/workspace/frontend`，
日志落 `<tmp>/uvicorn.log`；urllib 客户端对传输/HTTP 错误永不抛出；`threading.Barrier` 齐发 +
`ThreadPoolExecutor`；并发痕数以**只读直连 SQLite** 的 `audit_logs` 计数为权威，API 痕为旁证。
夹具：dispatcher/seedtrial 登录 → 季节 `SQ-2025A`/品种 `VN-RY-01` → DUS 三值（0.91/0.87/0.83）评审 + 封存
→ `POST /api/stubs/molecular_lab/verify` 提交 24 位点（`RM00..RM23`，等位 `100+i bp`）、
回执号 `MOLAB-RPT-B05-RACE-SCRIPT-<时间戳>`，断言 gate `verified`。

运行：

```bash
cd /workspace
/tmp/stvenv/bin/python race_st_b05_501.py                       # 默认 --pressure 120
/tmp/stvenv/bin/python race_st_b05_501.py --pressure 120 \
  --issue-rounds 10 --issue-burst 8 --report data/race_st_b05_501_report.json
# 退出码：0 全过硬门；1 有硬门失败；2 P6 压力 ≤110（不满足工单目标）
```

最终一次运行（报告 `all_passed=true`，退出码 0）分相结果：

| 相 | 设计 | 硬门结果 |
| --- | --- | --- |
| **R0 双抢锁** | Barrier(2)，会话 `r0-a/r0-b` 同时 acquire 常量键 | `codes=[200,409]`；赢家 `r0-b`（holder `dispatcher#r0-b`）；恰 1 行锁；争用痕 `detail.holder` 匹配；赢家 release 200；槽清空。**9 项检查全 true** |
| **R1 十轮双发证** | 10 轮、每轮 Barrier(2) 双 `post_formal`（会话 `r1-<r>-a/b`） | 20 个请求全 200；守恒 `formal_after-before == 200`；无 0/5xx；每轮锁槽清空；200 回显键名 + `verified`。本轮争用轮观测 0/10（短临界区被调度串行化时双成是**正确**行为，故「至少一轮 409」仅作观测、不计入 passed） |
| **R1B 八路突发发证** | Barrier(8) 齐发 `post_formal` | 本轮 counts `{200:8, 409:0, other:0}`，elapsed 9.17s；守恒、无 5xx、409 文案若出现必为互斥占用、成功回显齐全、槽清空——硬门全 true；`observed_mutex_409` 为信息项 |
| **R1C 持键阻断（确定性）** | 控制会话 `r1c-holder` 先持键；`r1c-victim` 发证；释放后 `r1c-issuer` 发证 | holder acquire 200；victim **409**（detail 含键名与「落败会话仅留空桩争用痕，分子标记五零一禁当通过」）；formal `28 → 28`（零增）；最新争用痕 holder=`dispatcher#r1c-holder`；release 200；issuer 200（`CERT-1-0029`，`28 → 29`，echo `lock_key`/`molab_verdict=verified`）；终槽空 |
| **P6 压迫（目标 >110）** | `--pressure 120` 个会话 `p6-0000..p6-0119`，Barrier(120) 齐发 acquire（TTL 300，客户端超时 180s，池上限 160） | counts **`{200: 1, 409: 119, other: 0}`**（唯一赢家 `p6-0026`，holder `dispatcher#p6-0026`）；elapsed 43.832s；`row_locks` 恰 1 行且与赢家一致；直读库争用痕 **before=2 after=121，delta=119 == pressure-1**；API 痕 ≥119；赢家 release 200；槽清空。**10 项检查全 true**，`pressure_gt_110=true` |

本次运行目录 `/tmp/race_b05_iu5l2dt5/`（库、`uvicorn.log` 保留供联检）；其 uvicorn 日志
`grep -cE "Traceback|ERROR|500 Internal|database is locked"` = **0**。
报告 JSON 中 `R0_dual_lock / R1_dual_issuance / R1B_issuance_burst / R1C_held_block / P6_pressure`
与顶层 `all_passed` 均为 `true`。

## 8. 前端联检入口

- 争用锁页（导航第 6 项，`tab=6`）：命名键面板实时显示 `row_locks` 中「空桩发证互斥」的 holder/获取时刻/TTL，
  空闲时绿色提示；「空桩争用痕」表直接渲染 `audit_logs` 中 `action='争用失败' AND target='空桩发证互斥'`
  的时间/落败会话/持锁人 pill/详情 JSON；下方全量锁表对该键金色高亮。
- 操作审计页（`tab=7`）：第二面板为同一争用痕流；第一面板为甲路径「发证拦截·分子标记501」痕。
- 前端每次请求带稳定 `X-Session-Id`，使页面手动抢锁的 holder 与后端会话约定一致；
  无该头的旧调用/测试回退裸用户名语义，不破坏 `test_locks` 既有用例（全量 21 passed 含 `test_locks`）。

## 9. 复现与判定口径

```bash
cd /workspace
/tmp/stvenv/bin/python -m pytest tests/st_b05_race_501.py -q   # 3 passed
/tmp/stvenv/bin/python race_st_b05_501.py                        # P6=120，期望 exit 0
```

判定原则（避免把调度运气当缺陷）：

- **硬门**：状态码集合守恒（赢家恰 1、败者恰 N-1 且全 409、无 0/5xx/传输错误）、锁行唯一且 holder 一致、
  直读库争用痕增量恰为 N-1、释放后槽空、R1C 阻断期正式证零增与释放后 +1。
- **观测项**：小并发双发证（R1 单对、R1B 8 路）中是否恰好出现 409——短临界区 + 服务端重试会让请求
  自然串行化，全部 200 是正确行为；真实互斥强度由 R0 屏障双抢、R1C 持键阻断与 P6=120 严格一胜百十九败兜底。
