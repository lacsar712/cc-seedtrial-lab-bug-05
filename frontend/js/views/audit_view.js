/* seedtrial-bugfix-05 修复又翻点：操作审计页。
 * 在原有审计/变更历史之上，增加 bugfix-05 两条埋点流的联检面板：
 *  - 「发证拦截·分子标记501」：甲路径事务回滚后用独立连接补的拦截痕；
 *  - 「争用失败」且 target=空桩发证互斥：并发修段落败会话仅留的争用痕。
 * 修缝戊要求映射与发证放行核对后通读埋点，本页即埋点通读入口。
 */
export const auditView = `
<section class="view" v-if="tab===7">
  <header class="view-head">
    <h2>操作审计</h2>
    <p class="muted">动作留痕与字段变更 · seedtrial-bugfix-05 五零一映射/发证撕裂埋点联检</p>
  </header>

  <div class="panel">
    <h3>分子标记实验室空桩 501 · 发证拦截痕</h3>
    <p class="hint" style="margin-top:-.3rem">甲路径下 501 未真通时，正式证事务回滚零增；拦截动作由独立审计连接落痕，不随事务回滚。</p>
    <table class="data-table">
      <thead><tr><th>时刻</th><th>操作者</th><th>目标</th><th>拦截原因 / 锁键</th></tr></thead>
      <tbody>
        <tr v-for="a in molabBlockLogs" :key="'blk-'+a.id">
          <td class="muted">{{ a.created_at }}</td>
          <td>{{ a.actor }}</td>
          <td><code>{{ a.target }}</code></td>
          <td><details><summary>查看详情</summary><pre style="white-space:pre-wrap;margin:.3rem 0">{{ auditDetail(a) }}</pre></details></td>
        </tr>
        <tr v-if="!molabBlockLogs.length"><td colspan="4" class="muted">暂无 501 发证拦截痕（空桩未真通却尝试正式发证时产生）。</td></tr>
      </tbody>
    </table>
  </div>

  <div class="panel">
    <h3>空桩发证互斥 · 争用失败痕</h3>
    <table class="data-table">
      <thead><tr><th>时刻</th><th>落败会话</th><th>目标键</th><th>持锁会话</th><th>详情</th></tr></thead>
      <tbody>
        <tr v-for="a in b05ContentionLogs" :key="'race-'+a.id">
          <td class="muted">{{ a.created_at }}</td>
          <td>{{ a.actor }}</td>
          <td><code>{{ a.target }}</code></td>
          <td><span class="pill warn">{{ contentionHolder(a) }}</span></td>
          <td><details><summary>查看</summary><pre style="white-space:pre-wrap;margin:.3rem 0">{{ auditDetail(a) }}</pre></details></td>
        </tr>
        <tr v-if="!b05ContentionLogs.length"><td colspan="5" class="muted">暂无「空桩发证互斥」争用痕。</td></tr>
      </tbody>
    </table>
  </div>

  <div class="grid-2">
    <div class="panel">
      <h3>审计日志（最近 {{ audits.length }} 条）</h3>
      <table class="data-table">
        <thead><tr><th>动作</th><th>目标</th><th>操作者</th><th>时刻</th></tr></thead>
        <tbody>
          <tr v-for="a in audits" :key="a.id" :class="{ 'b05-audit-row': a.action==='争用失败' || a.action==='发证拦截·分子标记501' }">
            <td>
              <span class="pill" :class="a.action==='争用失败' ? 'warn' : (a.action.includes('分子标记') ? 'bad' : '')">{{ a.action }}</span>
            </td>
            <td>{{ a.target }}</td><td>{{ a.actor }}</td><td class="muted">{{ a.created_at }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel">
      <h3>变更历史</h3>
      <table class="data-table">
        <thead><tr><th>表</th><th>字段</th><th>旧→新</th><th>操作者</th></tr></thead>
        <tbody>
          <tr v-for="h in history" :key="h.id">
            <td>{{ h.table_name }}</td><td>{{ h.field }}</td>
            <td class="muted">{{ h.old_value }} → {{ h.new_value }}</td><td>{{ h.actor }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</section>`;
