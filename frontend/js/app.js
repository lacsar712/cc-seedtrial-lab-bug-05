import { api, setToken, clearToken, getToken } from "./api.js";
import { overviewView } from "./views/overview_view.js";
import { seasonView } from "./views/season_view.js";
import { plotView } from "./views/plot_view.js";
import { phenoView } from "./views/pheno_view.js";
import { dusView } from "./views/dus_view.js";
import { certView } from "./views/cert_view.js";
import { locksView } from "./views/locks_view.js";
import { auditView } from "./views/audit_view.js";
import { stubsView } from "./views/stubs_view.js";
import { compareView } from "./views/compare_view.js";
import { fieldbookView } from "./views/fieldbook_view.js";

const { createApp, ref, computed, onMounted, watch } = Vue;

const TABS = [
  "总览", "试验季", "小区", "性状", "DUS", "证书", "争用锁", "审计", "空桩桥", "对照差", "田间本册"
];

// seedtrial-bugfix-05 并发修段占位键（逐字，与后端 locks_svc.MOLAB_CERT_LOCK_KEY 一致）
const MOLAB_LOCK_KEY = "空桩发证互斥";
const MOLAB_WATCH_VARIETY = "VN-RY-01";
const MOLAB_PANEL = "SSR-24";

createApp({
  setup() {
    const authed = ref(!!getToken());
    const user = ref(null);
    const tab = ref(0);
    const flash = ref("");
    const flashErrFlag = ref(false);
    const overview = ref({});
    const seasons = ref([]);
    const varieties = ref([]);
    const plots = ref([]);
    const traits = ref([]);
    const phenotypes = ref([]);
    const dusList = ref([]);
    const certificates = ref([]);
    const locks = ref([]);
    const audits = ref([]);
    const history = ref([]);
    const seasonBoard = ref(null);
    const selectedSeason = ref(null);
    const molabInfo = ref({});
    const weatherInfo = ref({});
    // bugfix-05：分子标记实验室空桩 501 的同源裁判（桥页/证书页/总览共用）
    const molabGate = ref(null);
    const molabVerifyForm = ref({
      variety_code: MOLAB_WATCH_VARIETY,
      marker_panel: MOLAB_PANEL,
      report_ref: `MOLAB-RPT-WEB-${new Date().getFullYear()}-${Math.random().toString(16).slice(2, 8).toUpperCase()}`,
    });
    const molabMsg = ref("");
    const molabMsgOk = ref(false);
    const weatherMsg = ref("");
    const weatherMsgOk = ref(false);
    const lockKey = ref(MOLAB_LOCK_KEY);
    const compareVarietyId = ref(null);
    const compareResult = ref(null);
    const matrixRows = ref([]);
    const coverageRows = ref([]);
    const fieldbook = ref(null);
    const readyQueue = ref([]);
    const loginForm = ref({ username: "dispatcher", password: "seedtrial" });
    const seasonForm = ref({ code: "", crop: "水稻", region: "", year: 2026 });
    const phenoForm = ref({ plot_id: null, trait_code: "T-PH", value_num: 100 });
    const dusForm = ref({ season_id: null, variety_id: null, specificity: 0.8, uniformity: 0.85, stability: 0.78 });
    const certForm = ref({ season_id: null, variety_id: null, conclusion: "予以审定通过" });

    const canDispatch = computed(() => user.value && (user.value.role === "dispatcher" || user.value.role === "admin"));

    // bugfix-05 联检派生：占位键锁行、空桩争用痕、501 发证拦截痕
    const namedLockRows = computed(() => locks.value.filter((l) => l.lock_key === MOLAB_LOCK_KEY));
    const contentionLogs = computed(() => audits.value.filter((a) => a.action === "争用失败"));
    const b05ContentionLogs = computed(() =>
      contentionLogs.value.filter((a) => a.target === MOLAB_LOCK_KEY)
    );
    const molabBlockLogs = computed(() =>
      audits.value.filter((a) => a.action === "发证拦截·分子标记501")
    );
    function auditDetail(a) {
      if (!a || !a.detail_json) return "";
      try {
        return JSON.stringify(JSON.parse(a.detail_json), null, 2);
      } catch {
        return String(a.detail_json);
      }
    }
    function contentionHolder(a) {
      try {
        return (JSON.parse(a.detail_json || "{}").holder) || "—";
      } catch {
        return "—";
      }
    }

    function flashOk(m) { flash.value = m; flashErrFlag.value = false; setTimeout(() => flash.value = "", 3200); }
    function flashErr(e) { flash.value = e.message || String(e); flashErrFlag.value = true; setTimeout(() => flash.value = "", 4500); }
    function formatMap(m) {
      if (!m) return "—";
      return Object.entries(m).map(([k, v]) => `${k}:${v}`).join(" / ") || "—";
    }

    async function doLogin() {
      try {
        const r = await api.login(loginForm.value.username, loginForm.value.password);
        setToken(r.token);
        user.value = r;
        authed.value = true;
        await refreshAll();
        flashOk("已登录");
      } catch (e) { flashErr(e); }
    }
    function logout() { clearToken(); authed.value = false; user.value = null; }

    async function refreshAll() {
      overview.value = await api.get("/api/dashboard/overview");
      seasons.value = (await api.get("/api/trials/seasons")).items;
      if (!selectedSeason.value && seasons.value.length) selectedSeason.value = seasons.value[0].id;
      varieties.value = (await api.get("/api/trials/varieties")).items;
      traits.value = (await api.get("/api/traits")).items;
      await loadPlots();
      await loadPheno();
      dusList.value = (await api.get("/api/dus")).items;
      certificates.value = (await api.get("/api/certificates")).items;
      locks.value = (await api.get("/api/locks")).items;
      audits.value = (await api.get("/api/audit/logs")).items;
      history.value = (await api.get("/api/audit/history")).items;
      molabInfo.value = await api.get("/api/stubs/molecular_lab/");
      weatherInfo.value = await api.get("/api/stubs/weather_station/");
      await loadMolabGate();
      if (selectedSeason.value) await loadSeasonBoard();
      if (!dusForm.value.season_id && selectedSeason.value) dusForm.value.season_id = selectedSeason.value;
      if (!certForm.value.season_id && selectedSeason.value) certForm.value.season_id = selectedSeason.value;
      if (!dusForm.value.variety_id && varieties.value.length) dusForm.value.variety_id = varieties.value[0].id;
      if (!certForm.value.variety_id && varieties.value.length) certForm.value.variety_id = varieties.value[0].id;
      if (!phenoForm.value.plot_id && plots.value.length) phenoForm.value.plot_id = plots.value[0].id;
      if (!compareVarietyId.value && varieties.value.length) {
        const cand = varieties.value.find((v) => !String(v.code).includes("CK")) || varieties.value[0];
        compareVarietyId.value = cand.id;
      }
    }

    async function loadPlots() {
      const q = selectedSeason.value ? `?season_id=${selectedSeason.value}` : "";
      plots.value = (await api.get("/api/plots" + q)).items;
    }
    async function loadPheno() {
      const q = selectedSeason.value ? `?season_id=${selectedSeason.value}` : "";
      phenotypes.value = (await api.get("/api/phenotypes" + q)).items;
    }
    async function loadSeasonBoard() {
      if (!selectedSeason.value) return;
      seasonBoard.value = await api.get(`/api/dashboard/season/${selectedSeason.value}`);
    }
    async function createSeason() {
      try {
        await api.post("/api/trials/seasons", seasonForm.value);
        flashOk("试验季已创建");
        await refreshAll();
      } catch (e) { flashErr(e); }
    }
    async function closeSeason(id) {
      try {
        await api.post(`/api/trials/seasons/${id}/close`, {});
        flashOk("已关季");
        await refreshAll();
      } catch (e) { flashErr(e); }
    }
    async function savePheno() {
      try {
        await api.post("/api/phenotypes", phenoForm.value);
        flashOk("性状已记载");
        await loadPheno();
      } catch (e) { flashErr(e); }
    }
    async function saveDus() {
      try {
        await api.post("/api/dus/reviews", dusForm.value);
        flashOk("DUS 已保存");
        dusList.value = (await api.get("/api/dus")).items;
      } catch (e) { flashErr(e); }
    }
    async function sealDus(id) {
      try {
        await api.post(`/api/dus/${id}/seal`, {});
        flashOk("DUS 已封存");
        dusList.value = (await api.get("/api/dus")).items;
      } catch (e) { flashErr(e); }
    }
    async function draftCert() {
      try {
        await api.post("/api/certificates/draft", certForm.value);
        flashOk("草案已落");
        certificates.value = (await api.get("/api/certificates")).items;
      } catch (e) { flashErr(e); }
    }
    async function postFormalCert() {
      try {
        const r = await api.post("/api/certificates/post_formal", certForm.value);
        flashOk(`正式证已发 ${r.cert_no || ""}（molab=${r.molab_verdict || "verified"}，锁=${r.lock_key || MOLAB_LOCK_KEY}）`);
        certificates.value = (await api.get("/api/certificates")).items;
        overview.value = await api.get("/api/dashboard/overview");
        locks.value = (await api.get("/api/locks")).items;
        audits.value = (await api.get("/api/audit/logs")).items;
        await loadMolabGate();
      } catch (e) {
        // 409 可能是 DUS 未封存、分子标记 501 未真通（甲路径事务回滚零增）
        // 或「空桩发证互斥」被其他会话持有；detail 已点名，直接上屏。
        flashErr(e);
        certificates.value = (await api.get("/api/certificates")).items;
        audits.value = (await api.get("/api/audit/logs")).items;
        locks.value = (await api.get("/api/locks")).items;
        await loadMolabGate();
      }
    }
    async function promoteCert() {
      try {
        await api.post("/api/certificates/promote", {
          season_id: certForm.value.season_id,
          variety_id: certForm.value.variety_id,
        });
        flashOk("草案已升正（同样过分子标记 501 真通门与互斥键）");
        certificates.value = (await api.get("/api/certificates")).items;
        overview.value = await api.get("/api/dashboard/overview");
        audits.value = (await api.get("/api/audit/logs")).items;
      } catch (e) { flashErr(e); }
    }
    async function acquireLock() {
      try {
        const r = await api.post("/api/locks/acquire", { lock_key: lockKey.value, ttl_seconds: 300 });
        flashOk(`已持锁：${r.lock_key} holder=${r.holder}`);
        locks.value = (await api.get("/api/locks")).items;
        audits.value = (await api.get("/api/audit/logs")).items;
      } catch (e) {
        flashErr(e);
        locks.value = (await api.get("/api/locks")).items;
        audits.value = (await api.get("/api/audit/logs")).items;
      }
    }
    async function releaseLock() {
      try {
        const r = await api.post("/api/locks/release", { lock_key: lockKey.value });
        flashOk(r.released === false ? "锁槽本就为空" : "已释放");
        locks.value = (await api.get("/api/locks")).items;
        audits.value = (await api.get("/api/audit/logs")).items;
      } catch (e) { flashErr(e); }
    }
    async function loadMolabGate() {
      try {
        molabGate.value = await api.get(
          `/api/stubs/molecular_lab/gate?variety_code=${MOLAB_WATCH_VARIETY}&marker_panel=${MOLAB_PANEL}`
        );
      } catch (e) {
        molabGate.value = null;
      }
    }
    async function pingMolab() {
      // 空桩试跑的诚实口径：后端对未接入空桩一律回 HTTP 501 + 中文原因，
      // api 包装器把 detail 抛成 Error；这里原样呈现，绝不把 501 当成功。
      molabMsgOk.value = false;
      molabMsg.value = "正在试跑分子标记实验室空桩面板…";
      try {
        const r = await api.post("/api/stubs/molecular_lab/run_panel", {
          variety_code: MOLAB_WATCH_VARIETY,
          marker_panel: MOLAB_PANEL,
        });
        // 理论上不会走到（空桩固定 501）；若后端返回 2xx 也以 gate 裁判为准。
        molabMsg.value = `空桩试跑返回非 501 响应：${JSON.stringify(r)}；请以 gate 映射为准。`;
      } catch (e) {
        molabMsg.value = `分子标记实验室空桩如实返回 501：${e.message}`;
      } finally {
        await loadMolabGate();
        audits.value = (await api.get("/api/audit/logs")).items;
      }
    }
    async function verifyMolab() {
      molabMsgOk.value = false;
      const reportRef = (molabVerifyForm.value.report_ref || "").trim();
      if (reportRef.length < 4) {
        molabMsg.value = "报告回执号 report_ref 至少 4 个字符。";
        return;
      }
      // SSR-24：RM00..RM23 共 24 个去重位点；判型值随编号稳定可复算摘要。
      const markers = Array.from({ length: 24 }, (_, i) => ({
        locus: `RM${String(i).padStart(2, "0")}`,
        allele: `${96 + i}bp`,
      }));
      molabMsg.value = "正在提交 SSR-24 齐套回执并由服务端核验…";
      try {
        const r = await api.post("/api/stubs/molecular_lab/verify", {
          variety_code: MOLAB_WATCH_VARIETY,
          marker_panel: MOLAB_PANEL,
          report_ref: reportRef,
          markers,
        });
        molabMsgOk.value = true;
        molabMsg.value = `真通核验通过：verdict=${r.verdict}，齐套位点 ${r.marker_count} 个，摘要 ${r.report_hash}。501 空桩口径已转为「已真通·齐套」。`;
        flashOk("分子标记 501 已齐套真通");
        await loadMolabGate();
        overview.value = await api.get("/api/dashboard/overview");
        audits.value = (await api.get("/api/audit/logs")).items;
      } catch (e) {
        molabMsgOk.value = false;
        molabMsg.value = `齐套核验未通过（501 仍不得当通过）：${e.message}`;
        await loadMolabGate();
      }
    }
    async function pingWeather() {
      weatherMsgOk.value = false;
      weatherMsg.value = "正在拉取田间气象站日值…";
      try {
        const r = await api.get("/api/stubs/weather_station/daily");
        weatherMsgOk.value = true;
        weatherMsg.value = `气象站日值已返回：${JSON.stringify(r).slice(0, 160)}`;
      } catch (e) {
        weatherMsg.value = `田间气象站空桩未接入（如实报错）：${e.message}`;
      }
    }
    function formatMeans(m) {
      if (!m) return "—";
      return Object.entries(m).map(([k, v]) => `${k}=${v ?? "—"}`).join(" · ");
    }
    async function loadCompare() {
      try {
        if (!selectedSeason.value || !compareVarietyId.value) return;
        compareResult.value = await api.get(
          `/api/compare/season/${selectedSeason.value}/variety/${compareVarietyId.value}`
        );
        flashOk("对照差已算");
      } catch (e) { flashErr(e); }
    }
    async function loadMatrix() {
      try {
        if (!selectedSeason.value) return;
        const m = await api.get(`/api/compare/matrix/${selectedSeason.value}`);
        matrixRows.value = m.rows || [];
        const cov = await api.get(`/api/reports/season/${selectedSeason.value}/coverage`);
        coverageRows.value = cov.rows || [];
        flashOk("矩阵与覆盖已刷新");
      } catch (e) { flashErr(e); }
    }
    async function loadFieldbook() {
      try {
        if (!selectedSeason.value) return;
        fieldbook.value = await api.get(`/api/fieldbook/season/${selectedSeason.value}`);
        flashOk("田间本册已刷新");
      } catch (e) { flashErr(e); }
    }
    async function loadReadyQueue() {
      try {
        const q = selectedSeason.value ? `?season_id=${selectedSeason.value}` : "";
        readyQueue.value = (await api.get("/api/fieldbook/ready_queue" + q)).items || [];
        flashOk("可发证队列已刷新");
      } catch (e) { flashErr(e); }
    }

    watch(selectedSeason, async () => {
      if (!authed.value) return;
      await loadPlots();
      await loadPheno();
      await loadSeasonBoard();
      if (tab.value === 10) await loadFieldbook();
    });

    onMounted(async () => {
      if (!authed.value) return;
      try {
        user.value = await api.get("/api/auth/me");
        await refreshAll();
      } catch {
        logout();
      }
    });

    return {
      TABS, MOLAB_LOCK_KEY, authed, user, tab, flash, flashErrFlag, canDispatch,
      overview, seasons, varieties, plots, traits, phenotypes, dusList, certificates,
      locks, audits, history, seasonBoard, selectedSeason, molabInfo, weatherInfo,
      molabGate, molabVerifyForm, molabMsg, molabMsgOk, weatherMsg, weatherMsgOk,
      namedLockRows, contentionLogs, b05ContentionLogs, molabBlockLogs,
      auditDetail, contentionHolder,
      lockKey, compareVarietyId, compareResult, matrixRows, coverageRows, fieldbook, readyQueue,
      loginForm, seasonForm, phenoForm, dusForm, certForm,
      doLogin, logout, refreshAll, loadPlots, loadPheno, loadSeasonBoard, formatMap, formatMeans,
      createSeason, closeSeason, savePheno, saveDus, sealDus, draftCert, postFormalCert, promoteCert,
      acquireLock, releaseLock, loadMolabGate, pingMolab, verifyMolab, pingWeather,
      loadCompare, loadMatrix, loadFieldbook, loadReadyQueue,
    };
  },
  template: `
  <div v-if="!authed" class="login-wrap">
    <div class="login-card">
      <h1>种业田间试验审定台</h1>
      <p class="muted">其它垂类 · 种业审定田间试验</p>
      <div class="field"><label>账号</label><input v-model="loginForm.username" /></div>
      <div class="field"><label>密码</label><input type="password" v-model="loginForm.password" /></div>
      <button class="btn accent" style="width:100%;margin-top:.8rem" @click="doLogin">登录</button>
      <p class="hint">dispatcher / seedtrial</p>
    </div>
    <div v-if="flash" class="flash" :class="{err: flashErrFlag}">{{ flash }}</div>
  </div>
  <div v-else>
    <header class="topbar">
      <div class="brand">种业审定台<small>cc-seedtrial-lab</small></div>
      <nav class="nav">
        <button v-for="(name,i) in TABS" :key="i" :class="{active: tab===i}" @click="tab=i">{{ name }}</button>
      </nav>
      <div class="userbox">
        <span>{{ user && user.display_name }}</span>
        <button class="btn sm" @click="refreshAll">刷新</button>
        <button class="btn sm" @click="logout">退出</button>
      </div>
    </header>
    <main class="main">
      ${overviewView}
      ${seasonView}
      ${plotView}
      ${phenoView}
      ${dusView}
      ${certView}
      ${locksView}
      ${auditView}
      ${stubsView}
      ${compareView}
      ${fieldbookView}
    </main>
    <div v-if="flash" class="flash" :class="{err: flashErrFlag}">{{ flash }}</div>
  </div>
  `,
}).mount("#app");
