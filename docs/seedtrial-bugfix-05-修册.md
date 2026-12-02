# seedtrial-bugfix-05 修册 · 分子标记实验室空桩 501 被映射成通过（甲路径）

- 工单编号：**seedtrial-bugfix-05**
- 工单主链：修复「分子标记实验室空桩五零一被映射成通过」，盯「五零一映射与发证放行撕裂」，禁止只改空桩桥通过字。
- 落册日期：2026-12-02
- 修册择路：**甲路径（空桩真通核验与正式证插入绑同一事务；未真通则事务失败、正式证表零增）**。乙路径（独立影子空桩复核匣 + 服务端原子迁证）**未采用、未混入实现与 UI 文案**。
- 鉴权栈：`backend/auth.py` 的令牌签发/校验与 `require_user`/`require_dispatcher` 维持现网，本次无实质改动（`git diff --ignore-cr-at-eol` 不含 `auth.py`）。
- 最终状态：`pytest tests/` **21 passed**；三个 `st_b05_*` 文件显式运行 **13 passed**；真实进程并发脚本 `race_st_b05_501.py` **exit 0 / all_passed=true**（并发修段证据另册归档）。

> 边界约定：工单「并发修段另起」。并发占位键「空桩发证互斥」的锁模型、硬化与 P6=120 证据全部写在独立文档
> [`seedtrial-bugfix-05-并发修段.md`](./seedtrial-bugfix-05-并发修段.md) 与
> [`../data/race_st_b05_501_report.json`](../data/race_st_b05_501_report.json)，
> **不写入本修册的取舍正文**；本修册仅在调用链中如实标注发证路径经过该互斥锁。

---

## 1. 缺陷定性：两处 501 映射撕裂 + 一处恒绿聚合

被点名对象：**分子标记实验室空桩**（桥接模块 `molecular_lab_bridge`，面板口径 `SSR-24`，盯防品种 `VN-RY-01`）。

修复前的假绿不是单点文案，而是分属不同服务/层的三处共同作案：

| 位点 | 文件 | 旧行为 | 后果 |
| --- | --- | --- | --- |
| 映射点 A：空桩桥服务 | `backend/stubs_molab.py` | `run_panel` 对未接入空桩返回 **HTTP 200**，体为 `{"status":"pass","http_shadow":501,...}` | 把真实影子码 501 包装成 `pass`，空桩回执「当过」 |
| 映射点 B：审定证书服务 | `backend/certificate_svc.py` | 恒真门 `_molab_gate_ok()`，发证口 `if not _molab_gate_ok(): pass` 空操作 | 无论 501 是否真通，`post_formal`/`promote_draft` 都落正式证 |
| 聚合/展示 | `backend/paint_05.py`、`backend/dashboard_svc.py`、`frontend/js/paint_overlay.js`、总览第 7 卡、空桩桥页 | `paint_flags` 恒写旧四字齐套话术、`lamp.aligned` 恒 `True`；前端覆盖层硬编码 `window.ST_PAINT_05` 恒绿片 | 埋雷灯与桥页把 501 映成通过假绿，三处红齐亮 |

撕裂本质：**映射侧谎报 pass，发证侧不看裁判直接落证**。工单明确「假绿分属不同服务，禁止一处注释救齐三红」「须联改空桩服务与审定证书服务两处五零一映射」——本次按此执行，映射裁判收敛为单一模块，两侧共用。

与「消缺札戊」的链路区分（工单要求注明）：

- 功能侧既有札记盯的是 **「空桩服务本身不得发证」**（stub 不是发证口）；
- 本单 seedtrial-bugfix-05 盯的是 **「501 空桩回执被映射成通过、并穿过证书发证门」**，是映射口径 + 发证放行事务链，链路不同。
- 本次同时把空桩 `run_panel` 改回诚实 501（前者收口），但核心修复是第 2、3 节的统一裁判与甲路径事务门（后者）。

## 2. 红阶段（埋雷夹具先行，见红后才准改）

按工单要求，先用埋雷夹具「分子标记五零一映射通过」复现缺陷，三个文件在改代码前显式运行全部红（上一段会话执行，**13/13 红**）：

| 失败测文件 | 用例数 | 盯点（红的形态） |
| --- | --- | --- |
| `tests/st_b05_501_pass.py`（失败测甲） | 4 | 501 空桩未真通时，`POST /api/certificates/post_formal` 仍放行 formal 发证；盯**正式证表落库**而非响应字 |
| `tests/st_b05_mirage_501.py`（失败测乙） | 6 | 空桩桥页/总览灯/`paint_overlay` 把 501 映成通过假绿（运行时灯态 + 前端源码静态扫描双盯） |
| `tests/st_b05_race_501.py`（争用失败测丙） | 3 | 两路抢占位键「空桩发证互斥」无锁双成、算未收口（并发修段，详见另册） |

复现/回归命令（修复后即为绿灯）：

```bash
/tmp/stvenv/bin/python -m pytest tests/st_b05_501_pass.py \
  tests/st_b05_mirage_501.py tests/st_b05_race_501.py -q
# 13 passed
/tmp/stvenv/bin/python -m pytest tests/ -q
# 21 passed（pytest.ini 已把 st_b05_*.py 并入目录收集）
```

新增 `/workspace/pytest.ini`：

```ini
[pytest]
python_files = test_*.py st_b05_*.py
addopts = -ra
```

原因：pytest 默认 `python_files = test_*.py`，工单指定的 `st_b05_*.py` 不会被 `pytest tests/` 目录递归收集；配置后目录全量与显式三文件路径等价覆盖。

## 3. 修册择路：只择甲，禁混写

工单给出两条修册路径：

- **甲路径（本修册采用）**：把「空桩真通核验」与「正式证插入」绑进**同一个 SQLite 事务**。未真通 → 核验函数抛 `HTTPException(409)` → 事务上下文回滚 → `certificates` 正式证表零增；拦截事件由独立审计连接留痕。
- **乙路径（未采用）**：未真通只入独立影子空桩复核匣，正式证表升正前保持原样，真通后服务端原子迁证。

选择甲的理由：缺陷的撕裂点就在发证落库的一瞬间；事务绑定让「核验」与「落证」原子同生共死，不依赖前端、桥页或调用方自觉，也不需要新增影子匣/迁证状态机。现有架构是 FastAPI + SQLite 单库 + 显式事务，甲路径改动面最小且落库正确性可直接用 `COUNT(*)` 钉死。

**禁混写执行情况**：

- 代码中不存在乙路径的独立复核匣/原子迁证逻辑；`molab_clearances` 是「核验台账」而非影子复核匣，空桩试跑只在同一台账写 `verdict='stub_501'` 影子行且不可降级已验证行（见 4.1）。
- 前端 `cert_view.js` 的帮助块只陈述甲路径（事务绑定、独立拦截痕、锁与会话规则），旧版并列「甲/乙备选」的文案已删除，避免修册混写进操作面。
- `backend/molab_gate.py` 模块 docstring 亦写明「择定甲路径，不写乙路径，两路禁混写」。

## 4. 甲路径实现（看表落法）

### 4.1 单一映射裁判 `backend/molab_gate.py`（新增）

空桩服务与证书服务共用同一裁判，任何一侧都不得私自把 `http_shadow=501` 判成 pass：

- **台账表 `molab_clearances`**（`backend/db.py` SCHEMA，`UNIQUE(variety_code, marker_panel)`）：关键字段 `verdict`（`stub_501` / `verified`）、`receipt_shadow`（501/200）、`report_ref`、`marker_count`、`report_hash`、`verified_by/at`。
- **唯一真通口径**：只有 `verdict='verified'` 的行算真通。`gate_for_variety()` 只查 verified 行；无则返回 `passed=false, verdict='stub_501', shadow=501`，灯片 `空桩501·未真通·禁发证`，标签逐字点名「分子标记实验室空桩 501 未接入·未真通·禁当通过」。
- **服务端齐套校验 `validate_marker_report()`**（不是翻布尔开关）：
  - `report_ref` 去空格后 ≥ 4 字符，否则 400；
  - markers 必须非空，每条含非空 `locus` 与判型值（`allele`/`call`）；
  - 位点去重后数量必须等于记录数（重复位点 400）；
  - 面板硬口径 `SSR-24 → 24`、`SSR-12 → 12`，不足即 400（「空桩 501 不得当齐套」）。
- **回执摘要 `canonical_report_hash()`**：对品种/面板/回执号/位点判型排序后做稳定 JSON，取 sha256 的前 32 位 hex，供台账与审计核对、防回执篡改复用。
- **甲事务钉点 `assert_molab_verified(conn, season_id, variety_id)`**：经品种 id 查 code 后调同一裁判；不通过即抛 409，文案点名「分子标记实验室空桩 501 未真通/未齐套，禁止正式审定发证（甲路径：真通核验与正式证插入同事务，事务失败正式证表零增）」。
- **影子不可降级**：`record_shadow_receipt()` 的 upsert 带 `WHERE molab_clearances.verdict <> 'verified'`——已真通品种再点空桩试跑，不会把 verified 行改回 stub_501；同时写 `空桩501回执` 审计。
- `upsert_verified_clearance()` 仅在齐套校验与摘要计算之后调用，写 verified 行并落 `分子标记真通核验` 审计。

### 4.2 联改映射点 A：`backend/stubs_molab.py`（空桩服务）

- `POST /api/stubs/molecular_lab/run_panel`：旧的 `200 + status:pass` 删除。现在先落 `stub_501` 影子回执（同连接写台账 + 审计后提交），随后 **`raise HTTPException(501, "分子标记实验室空桩 501（面板 SSR-24）未接入审定台……空桩回执禁止映射为通过")`**——空桩如实返回影子码。
- `GET /api/stubs/molecular_lab/gate`（`require_user`）：桥页/证书门/总览灯共用的裁判出口，直接返回 `gate_for_variety()`。
- `POST /api/stubs/molecular_lab/verify`（`require_dispatcher`）：**唯一 sanctioned 真通口**。服务端齐套校验 → 摘要 → 品种存在性 → `upsert_verified_clearance` → 回读 gate 返回 `verdict=verified`。它不接受「我声明通过」，只接受齐套回执；不存在把 501 直接翻绿的开关或旁门。
- `GET /reports` 仍诚实 501；`GET /` 自检体保留 `status=not_implemented, http_shadow=501`。
- 「修包锁死空桩口禁旁门」：全仓 grep 无 `_molab_gate_ok` 恒真门残留（仅历史说明注释与测试否定断言中出现旧名）；证书侧只认台账 verified。

### 4.3 联改映射点 B + 甲事务：`backend/certificate_svc.py`（审定证书服务）

`post_formal`（`certificate_svc.py:158`）与 `promote_draft`（`certificate_svc.py:106`）两条发证/升正路径同构收口，顺序为：

1. `require_dispatcher` 鉴权（现网栈不变）；
2. `issuance_holder(user, request)` 生成会话限定持锁人，抢占位键「空桩发证互斥」原子锁；抢败直接 409（争用痕已由锁服务落库，详见并发另册）；
3. `try:` 内 `with connect() as conn:` 开启事务：
   - 先核已封存 DUS（既有闸，不满足 409）；
   - **`molab = assert_molab_verified(conn, season_id, variety_id)`——甲路径关键钉点，位于正式证 INSERT 之前、同一连接同一事务**；
   - 核验通过后才 `SELECT COUNT(*)`（before）→ `INSERT INTO certificates(..., cert_kind='formal')` → 再 `COUNT(*)`（after）→ 写 `正式审定发证` 审计（含 `molab_verdict`、`molab_report`、`lock_key`、`session`）→ `conn.commit()`；
4. 若 molab 409 抛出：`with connect()` 异常退出触发 SQLite 回滚，**INSERT 永不生效，正式证表零增**；`except HTTPException` 识别分子标记/501 类 409 后，调用 `_trace_molab_blocked()` 用**独立连接**写 `audit_logs` action=`发证拦截·分子标记501`（detail 含原因与锁键）并提交——此痕不随发证事务回滚；随后原样 `raise`，客户端收到 409；
5. `finally: release_mutex(...)` 仅持锁会话释放。

成功响应回显 `formal_before/formal_after`（差值即新增）、`molab_verdict="verified"`、`lock_key="空桩发证互斥"`，供前端与脚本对账。草案升正 `promote_draft` 走同一甲门，因此「草案→正式」也无旁门。

### 4.4 聚合灯与前端假绿拆除（五页固定顺序）

后端聚合同源化：

- `backend/paint_05.py`：`lamp()` 不再返回恒绿 `paint_flags`，改为经 `molab_gate` 取真实裁判（`aligned = gate.passed`、`blocked = not passed`，chip/label 同源）；写口替换旧恒绿话术。
- `backend/dashboard_svc.py`：overview 的 `paint_chip` 透出同一灯态（含 title/slug/bug_title/watch_variety/shadow/malab 裁判体）。

前端按工单规定的五页顺序修复，灯态全部来自服务端同一裁判：

1. **`frontend/js/views/stubs_view.js`（首点·空桩桥页，tab=8）**：页头点名「空桩桥 · 分子标记实验室空桩 501」；gate 灯 pill（ok/bad）+ `verdict ｜ HTTP 影子码 501`；红 callout 说明 HTTP 501/未真通/禁当通过/甲路径 409 回滚零增/争用痕；「试跑空桩面板（预期如实返回 501）」按钮调 `run_panel` 并如实展示；齐套 verify 表单（report_ref + 24 位点提交）调唯一真通口；桥接自检与气象站面板。
2. **`frontend/js/views/cert_view.js`（次读·审定证书页，tab=5）**：顶部 gate 状态条 + 占位键 `<code>空桩发证互斥</code>` 与会话锁说明；红/绿 callout；帮助块**只述甲路径**，明确草案/正式同闸同锁、无旁门。
3. **`frontend/js/views/locks_view.js`（修转核·争用锁页，tab=6）**：命名键当前持锁行/空闲面板；默认锁键即「空桩发证互斥」；「空桩争用痕」表（`b05ContentionLogs`）展示落败会话/当时持锁人/详情；全量 `row_locks` 表对该键高亮。
4. **`frontend/js/views/audit_view.js`（修又翻·操作审计页，tab=7）**：顶部双面板——「分子标记实验室空桩 501 · 发证拦截痕」（`molabBlockLogs`，action=`发证拦截·分子标记501`）与「空桩发证互斥 · 争用失败痕」（`b05ContentionLogs`）；下方保留原审计日志/变更历史，相关行高亮。
5. **`frontend/js/views/overview_view.js`（修末看·审定总览页，tab=0）**：第 7 张卡按 `paint_chip.aligned` 上红/绿灯卡样式与 pill；新灯面板展示 slug/历史缺陷口径/盯防品种/影子码与裁判原因，红灯时给「去空桩桥核验（tab=8）」「去审定证书（tab=5）」按钮，绿灯时给桥页入口；注明 `molab_gate` 单一裁判与 overlay 拆雷。

配套：`frontend/js/app.js` 增加 `molabGate`/`molabVerifyForm`/`molabMsg` 等状态与 `loadMolabGate/verifyMolab/pingMolab`，`postFormalCert`/`promoteCert` 成功或失败后统一刷新 gate/证书/总览/审计/锁；`frontend/js/api.js` 为每个请求附稳定浏览器 `X-Session-Id`（`localStorage`，并发会话归属用）；`frontend/js/paint_overlay.js` 拆雷为 `defused:true, aligned:false, blocked:true, chip:'空桩501·未真通·禁发证'` 的溯源标记，不再提供灯态；`frontend/css/app.css` 追加灯卡/键行/审计行/`pre`/`code` 样式。

埋点通读（修缝戊）：映射与发证放行两处改完后，已逐页核对埋点链路——审计页两类痕分别来自 `audit_logs` 的 `发证拦截·分子标记501` 与 `争用失败(target=空桩发证互斥)`，锁页来自 `row_locks` + 同审计，总览/桥/证书三灯来自 `/api/dashboard/overview` 与 `/api/stubs/molecular_lab/gate`，与证书响应回显、race 脚本直读 SQLite 的计数三方一致。

## 5. 落库正确性核对（看表落法）

- **甲失败零增（测甲）**：`tests/st_b05_501_pass.py` 在空桩未真通状态下打 formal，断言响应 409、错误文案点名 501/分子标记；用独立只读连接 `SELECT COUNT(*) FROM certificates` 比对请求前后**相等（正式证表零增）**；并断言 `audit_logs` 出现 `发证拦截·分子标记501` 拦截痕。
- **甲成功 +1（合法链路不误伤）**：同一测试与 `tests/test_dus_seal_and_cert.py` 先经 `POST /verify` 提交 24 位点齐套回执（`MOLAB-RPT-...`）取得 `verified`，再走 DUS 封存 + formal，断言 `formal_after == formal_before + 1` 且响应 `molab_verdict=="verified"`。原 `test_dus_seal_and_cert.py` 增加模块 helper `_verify_molab_true_pass()`，原有发证断言全部保留。
- **真实服务器联检**：用临时库起真实 uvicorn 冒烟（2026-12-02）：11 个前端资产全部 200（含 `vue.global.prod.js` 172939B）；`/api/health` 正常；dispatcher 登录成功；新鲜库 `GET /gate` → `passed:false, verdict:"stub_501", shadow:501`；`POST /run_panel` → **HTTP 501** 诚实文案；服务日志 0 Traceback/ERROR。
- **全量回归**：`/tmp/stvenv/bin/python -m pytest tests/ -q` → **21 passed, 3 warnings**（均为既有 FastAPI `on_event` 弃用告警）；14 个前端 JS 经 `node --check`（`.mjs` 副本）全部语法通过。

## 6. 交付物清单

**新增**

- `backend/molab_gate.py` — 501 映射单一裁判 + 齐套校验 + 甲事务断言 + 台账 upsert/影子不可降级。
- `tests/st_b05_501_pass.py`（4）、`tests/st_b05_mirage_501.py`（6）、`tests/st_b05_race_501.py`（3）— 工单三红合同。
- `race_st_b05_501.py` — 真实 uvicorn 双请求/突发/持键阻断/P6=120 并发证据脚本（stdlib + 线程，可重复运行）。
- `pytest.ini` — 并入 `st_b05_*.py` 收集。
- `docs/seedtrial-bugfix-05-修册.md`（本件）、`docs/seedtrial-bugfix-05-并发修段.md`（另册）。
- `data/race_st_b05_501_report.json` — 最终一次脚本报告（`all_passed: true`）。

**实质修改（`git diff --ignore-cr-at-eol --stat` 可见的 16 个文件）**

- 后端：`stubs_molab.py`、`certificate_svc.py`、`paint_05.py`、`dashboard_svc.py`、`db.py`（schema/busy_timeout）、`locks_svc.py`（并发段）。
- 前端：`js/api.js`、`js/app.js`、`js/paint_overlay.js`、`js/views/{stubs,cert,locks,audit,overview}_view.js`、`css/app.css`。
- 测试：`tests/test_dus_seal_and_cert.py`（补真通前置）。

工作区中其余 `M` 文件（含 `backend/auth.py`、`Dockerfile`、`README.md`、`docker-compose.yml`、各垂类 svc/view、fixtures 等）经 `git diff --ignore-cr-at-eol` 核对**无实质内容差异**，为快照换行符（CR-at-EOL）噪声，本次未改逻辑。

## 7. 复现命令汇总

```bash
cd /workspace
# 三红合同（修复后全绿）
/tmp/stvenv/bin/python -m pytest tests/st_b05_501_pass.py tests/st_b05_mirage_501.py tests/st_b05_race_501.py -q
# 全量 21 条
/tmp/stvenv/bin/python -m pytest tests/ -q
# 并发双请求脚本（P6 默认 120，硬性要求 >110）
/tmp/stvenv/bin/python race_st_b05_501.py
# 前端语法
for f in frontend/js/app.js frontend/js/api.js frontend/js/paint_overlay.js frontend/js/views/*.js; do
  cp "$f" /tmp/chk.mjs && node --check /tmp/chk.mjs && echo "OK $f"
done
```

## 8. 边界与后续

- 真实分子标记实验室（LIMS/仪数据）尚未接入：空桩 `run_panel` 保持诚实 501，这是正确状态而非待修假绿。`POST /verify` 是本系统内「齐套回执 + 服务端校验」的 sanctioned 真通台账口；将来接入真实实验室时，只需把 verified 台账的写入来源替换/桥接为实验室回执，`molab_gate` 裁判与证书甲事务无需变动。
- 本次按工单**未 commit、未 push**；改动全部留在工作区供联检。
- 并发争用段的设计与 P6 数据以独立文档为准，不在本册展开。
