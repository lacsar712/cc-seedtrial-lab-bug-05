/* seedtrial-bugfix-05 修复次点：审定证书页。
 * 旧页帮助文案把甲/乙两条修册路径并列，且发证口背后的 501 门是恒真映射。
 * 现页面只陈述已择定的甲路径：molab_gate 真通核验与正式证插入同一事务，
 * 未真通即 409 回滚、正式证表零增；并发先抢「空桩发证互斥」会话锁。
 * 灯态与空桩桥页/总览页共用 molabGate 同一裁判，不允许页内另解释 501。
 */
export const certView = `
<section class="view" v-if="tab===5">
  <header class="view-head">
    <h2>审定证书</h2>
    <p class="muted">正式证须同时满足：已封存 DUS ＋ 分子标记实验室空桩 501 已真通齐套（甲路径同事务）</p>
  </header>

  <div class="panel">
    <div class="toolbar" style="justify-content:space-between; margin-bottom:.4rem">
      <div>
        <strong>分子标记实验室空桩 501 映射门：</strong>
        <span class="pill" :class="molabGate && molabGate.passed ? 'ok' : 'bad'">
          {{ molabGate ? molabGate.chip : '映射加载中…' }}
        </span>
        <span class="pill" :class="molabGate && molabGate.verdict === 'verified' ? 'ok' : 'warn'">
          verdict={{ molabGate ? molabGate.verdict : '—' }}
        </span>
      </div>
      <button class="btn sm" @click="loadMolabGate">刷新映射</button>
    </div>
    <p class="hint" v-if="molabGate">
      裁判口径：{{ molabGate.label }}<br />
      锁键：<code>{{ MOLAB_LOCK_KEY }}</code>（会话级原子互斥，落败会话仅留「争用失败」审计痕）。
    </p>
    <div class="callout bad" v-if="molabGate && !molabGate.passed">
      分子标记实验室空桩仍是 501 未真通：此刻点「正式发证 / 升正草案」，服务端事务会在插入正式证前抛出 409 并回滚，
      <b>正式证表零增</b>，审计另留「发证拦截·分子标记501」痕。请到「空桩桥」页提交 SSR-24 齐套回执完成真通。
    </div>
    <div class="callout" v-if="molabGate && molabGate.passed">
      分子标记已真通·齐套（{{ molabGate.reason }}），甲路径事务内核验通过后才允许正式证落库。
    </div>
  </div>

  <details class="help-block">
    <summary>落库路径说明（修册择定甲路径，禁与乙路径混写）</summary>
    <p><b>甲路径（本台现行）：</b>「分子标记 501 真通核验」与「正式证 INSERT」绑定在同一个 SQLite 事务内；
    未真通时核验抛 409，事务回滚，certificates 正式证表零增加。事务外另写独立拦截审计痕，不随回滚丢失。</p>
    <p>并发修段另起：发证/升正进入事务前先在 <code>row_locks</code> 上原子抢占占位键
    <code>空桩发证互斥</code>（持锁人 <code>&lt;用户&gt;#&lt;会话&gt;</code>），抢败直接 409 并留争用痕；
    抢胜者在 finally 释放，仅持锁人可释放。</p>
    <p>草案（draft）仍是 DUS 影子机制；但「升正草案」与「直接正式发证」走同一 molab 门与同一互斥键，锁死空桩口、无旁门。</p>
  </details>

  <div class="panel" v-if="canDispatch">
    <div class="toolbar">
      <select v-model.number="certForm.season_id"><option v-for="s in seasons" :key="s.id" :value="s.id">{{ s.code }}</option></select>
      <select v-model.number="certForm.variety_id"><option v-for="v in varieties" :key="v.id" :value="v.id">{{ v.name }}</option></select>
      <input v-model="certForm.conclusion" placeholder="审定结论" style="min-width:180px" />
      <button class="btn" @click="draftCert">写草案</button>
      <button class="btn accent" @click="postFormalCert">正式发证</button>
      <button class="btn" @click="promoteCert">升正草案</button>
    </div>
    <p class="hint">未封存 DUS 或分子标记 501 未真通时，正式发证不得落正式行（服务端强制，页面提示仅为前置说明）；草案可先落影子，升正同样须过两道门。</p>
  </div>

  <table class="data-table stripe">
    <thead><tr><th>证号</th><th>季</th><th>品种</th><th>性质</th><th>结论</th><th>开立人</th></tr></thead>
    <tbody>
      <tr v-for="c in certificates" :key="c.id" :class="c.cert_kind">
        <td>{{ c.cert_no || '—' }}</td><td>{{ c.season_code }}</td><td>{{ c.variety_name }}</td>
        <td>
          <span class="pill" :class="c.cert_kind==='formal'?'ok':(c.cert_kind==='voided'?'warn':'warn')">
            {{ c.kind_label || (c.cert_kind==='formal'?'正式证':(c.cert_kind==='draft'?'影子草案':'已作废')) }}
          </span>
        </td>
        <td>{{ c.conclusion }}</td><td class="muted">{{ c.created_by }}</td>
      </tr>
    </tbody>
  </table>
</section>`;
