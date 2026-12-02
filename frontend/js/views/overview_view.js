/* seedtrial-bugfix-05 修复末点：审定总览页。
 * 旧第 7 张卡直接渲染埋雷灯的恒绿齐套话术 chip（paint_overlay 同埋，
 * 旧假绿片为四字「口径…齐」）。
 * 现灯态来自后端 paint_05.lamp → molab_gate 同一裁判：
 * 501 空桩未真通即红（aligned=false/blocked=true，chip=空桩501·未真通·禁发证），
 * 仅经 SSR-24 齐套真通后才转绿。
 */
export const overviewView = `
<section class="view" v-if="tab===0">
  <header class="view-head"><h2>审定总览</h2><p class="muted">试验季 · 小区 · DUS · 证书同源计数 · 分子标记实验室空桩 501 映射灯</p></header>
  <div class="cards">
    <div class="card"><div class="k">试验季</div><div class="v">{{ overview.seasons }}</div></div>
    <div class="card"><div class="k">小区</div><div class="v">{{ overview.plots }}</div></div>
    <div class="card"><div class="k">性状行</div><div class="v">{{ overview.phenotype_rows }}</div></div>
    <div class="card"><div class="k">DUS已封</div><div class="v">{{ overview.dus_sealed }}</div></div>
    <div class="card"><div class="k">正式证</div><div class="v">{{ overview.certs_formal }}</div></div>
    <div class="card"><div class="k">草案证</div><div class="v">{{ overview.certs_draft }}</div></div>
    <div class="card" :class="overview.paint_chip && overview.paint_chip.aligned ? 'lamp-card-ok' : 'lamp-card-bad'">
      <div class="k">{{ overview.paint_title || "分子标记501映射灯" }}</div>
      <div class="v" style="font-size:1.05rem;line-height:1.5">
        <span class="pill" :class="overview.paint_chip && overview.paint_chip.aligned ? 'ok' : 'bad'">
          {{ (overview.paint_chip && overview.paint_chip.chip) || "映射加载中…" }}
        </span>
      </div>
    </div>
  </div>

  <div class="panel" v-if="overview.paint_chip">
    <h3>{{ overview.paint_chip.title || overview.paint_title }}
      <span class="pill" :class="overview.paint_chip.aligned ? 'ok' : 'bad'" style="margin-left:.5rem">
        {{ overview.paint_chip.aligned ? 'aligned=true 口径齐套' : 'aligned=false 501 未真通' }}
      </span>
    </h3>
    <p class="muted">
      埋雷编号 {{ overview.paint_chip.slug }} ｜ 历史缺陷口径：{{ overview.paint_chip.bug_title }} ｜
      盯防品种 {{ overview.paint_chip.watch_variety }} ｜ 空桩 HTTP 影子码 {{ overview.paint_chip.shadow }}
    </p>
    <div class="callout bad" v-if="overview.paint_chip.blocked">
      <b>红灯阻断中：</b>{{ overview.paint_chip.molab.label }}。{{ overview.paint_chip.molab.reason }}
      此状态下正式发证会被甲路径事务拒绝（409 回滚、正式证表零增）。
      <button class="btn sm" style="margin-left:.5rem" @click="tab=8">去空桩桥核验</button>
      <button class="btn sm" @click="tab=5">去审定证书</button>
    </div>
    <div class="callout" v-else>
      <b>绿灯：</b>{{ overview.paint_chip.molab.label }}。{{ overview.paint_chip.molab.reason }}。
      分子标记 501 映射与发证放行口径已对齐。
      <button class="btn sm" style="margin-left:.5rem" @click="tab=8">查看空桩桥</button>
    </div>
    <p class="hint">灯态与空桩桥 <code>/api/stubs/molecular_lab/gate</code>、证书发证门、race_st_b05_501 并发脚本共用 molab_gate 单一裁判，前端 paint_overlay 旧恒绿埋点已拆雷。</p>
  </div>

  <div class="panel">
    <h3>当前试验季看板</h3>
    <div class="toolbar">
      <select v-model.number="selectedSeason"><option v-for="s in seasons" :key="s.id" :value="s.id">{{ s.code }} · {{ s.crop }}</option></select>
      <button class="btn" @click="loadSeasonBoard">刷新</button>
    </div>
    <p class="muted" v-if="seasonBoard">入试 {{ seasonBoard.entries }} · 小区 {{ seasonBoard.plots }} · DUS {{ formatMap(seasonBoard.dus_by_status) }} · 证书 {{ formatMap(seasonBoard.certs_by_kind) }}</p>
  </div>
</section>`;
