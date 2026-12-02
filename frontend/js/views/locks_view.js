/* seedtrial-bugfix-05 修复转核点：争用锁页。
 * 并发修段另起：占位键逐字为「空桩发证互斥」。本页把命名互斥键的
 * 当前持锁行与 audit_logs 中的「争用失败」痕直接联检展示；落败会话
 * 只留争用痕，不写正式证。真实 P6=120 压迫证据见 race_st_b05_501.py
 * 写出的 data/race_st_b05_501_report.json。
 */
export const locksView = `
<section class="view" v-if="tab===6">
  <header class="view-head">
    <h2>争用锁</h2>
    <p class="muted">种子审定发证互斥 · 占位键「空桩发证互斥」· 会话级原子锁（BEGIN IMMEDIATE）</p>
  </header>

  <div class="panel">
    <h3>命名互斥键 · 空桩发证互斥</h3>
    <div v-if="namedLockRows.length" class="callout warn">
      当前被 {{ namedLockRows.length }} 个锁行占用（应为 1）：
      <span v-for="l in namedLockRows" :key="l.lock_key">
        holder=<code>{{ l.holder }}</code> ｜ 获取 {{ l.acquired_at }} ｜ TTL {{ l.ttl_seconds }}s
      </span>
    </div>
    <div v-else class="callout">
      「空桩发证互斥」当前空闲：无持锁会话。正式发证/升正会在事务前原子抢键，finally 释放。
    </div>
    <div class="toolbar" v-if="canDispatch">
      <input v-model="lockKey" placeholder="锁键（默认即占位键 空桩发证互斥）" style="min-width:260px" />
      <button class="btn accent" @click="acquireLock">获取锁</button>
      <button class="btn" @click="releaseLock">释放锁（仅持锁会话）</button>
    </div>
    <p class="hint">前端每次请求带稳定 <code>X-Session-Id</code>，持锁人记为 <code>&lt;调度员&gt;#&lt;会话&gt;</code>；
      不带会话头的旧调用回退为用户名同用户重入语义（test_locks 兼容）。抢败返回 409 并落「争用失败」审计。</p>
  </div>

  <div class="panel">
    <h3>空桩争用痕（audit_logs · 争用失败 · target=空桩发证互斥）</h3>
    <table class="data-table">
      <thead><tr><th>时刻</th><th>落败会话</th><th>争抢键</th><th>当时持锁人</th><th>详情</th></tr></thead>
      <tbody>
        <tr v-for="a in b05ContentionLogs" :key="a.id">
          <td class="muted">{{ a.created_at }}</td>
          <td>{{ a.actor }}</td>
          <td><code>{{ a.target }}</code></td>
          <td><span class="pill warn">{{ contentionHolder(a) }}</span></td>
          <td><details><summary>查看</summary><pre style="white-space:pre-wrap;margin:.3rem 0">{{ auditDetail(a) }}</pre></details></td>
        </tr>
        <tr v-if="!b05ContentionLogs.length"><td colspan="5" class="muted">暂无争用痕（两路并发抢键失败时才会出现；race_st_b05_501.py R0/P6 会制造并核对）。</td></tr>
      </tbody>
    </table>
  </div>

  <div class="panel">
    <h3>全部行级锁 row_locks</h3>
    <table class="data-table">
      <thead><tr><th>键</th><th>持有人</th><th>获取时刻</th><th>TTL(秒)</th></tr></thead>
      <tbody>
        <tr v-for="l in locks" :key="l.lock_key" :class="{ 'b05-key': l.lock_key==='空桩发证互斥' }">
          <td><code>{{ l.lock_key }}</code></td><td>{{ l.holder }}</td><td>{{ l.acquired_at }}</td><td class="num">{{ l.ttl_seconds }}</td></tr>
        <tr v-if="!locks.length"><td colspan="4" class="muted">当前无任何锁行。</td></tr>
      </tbody>
    </table>
  </div>
</section>`;
