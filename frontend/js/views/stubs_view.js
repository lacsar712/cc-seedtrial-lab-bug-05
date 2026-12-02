/* seedtrial-bugfix-05 修复首点：空桩桥页。
 * 旧页只有一个「试跑面板」按钮且把 run_panel 的任何回执都当成功，
 * 是「五零一被映成通过假绿」的前端映射点之一。现改为：
 *  - 灯态/文案一律取后端唯一裁判 /api/stubs/molecular_lab/gate（molabGate）；
 *  - 试跑如实面对 HTTP 501（分子标记实验室空桩），不再制造通过假象；
 *  - 真通只能经 SSR-24 齐套回执核验（verifyMolab），无翻布尔旁门。
 */
export const stubsView = `
<section class="view" v-if="tab===8">
  <header class="view-head">
    <h2>空桩桥 · 分子标记实验室空桩 501</h2>
    <p class="muted">分子标记实验室空桩的 501 映射唯一裁判在服务端 molab_gate；本页、审定证书页、审定总览灯共用同一口径，禁止把 501 映成通过假绿。</p>
  </header>

  <div class="panel" :data-blocked="molabGate && !molabGate.passed ? 'true' : 'false'">
    <div class="toolbar" style="justify-content:space-between">
      <div>
        <h3 style="margin:0 0 .4rem">分子标记实验室空桩 · 瑞禾一号 VN-RY-01 · 面板 SSR-24</h3>
        <span class="pill" :class="molabGate && molabGate.passed ? 'ok' : 'bad'">
          {{ molabGate ? molabGate.chip : '501 映射加载中…' }}
        </span>
        <span class="pill" :class="molabGate && molabGate.verdict === 'verified' ? 'ok' : 'warn'">
          verdict={{ molabGate ? molabGate.verdict : '—' }} ｜ HTTP 影子码 {{ molabGate ? molabGate.shadow : 501 }}
        </span>
      </div>
      <button class="btn sm" @click="loadMolabGate">刷新 501 映射</button>
    </div>

    <p class="muted" v-if="molabGate" style="margin:.4rem 0">{{ molabGate.label }}</p>
    <p class="hint" v-if="molabGate && molabGate.reason" style="margin:.2rem 0 .6rem">裁判依据：{{ molabGate.reason }}</p>

    <div class="callout bad" v-if="molabGate && !molabGate.passed">
      分子标记实验室空桩当前如实返回 <b>HTTP 501（Not Implemented）</b>：面板核验未接入审定台。
      空桩回执<b>未真通、未齐套，禁当通过</b>。此时在「审定证书」页点正式发证，服务端甲路径
      会把 501 真通核验与正式证插入绑在同一事务，未真通即 409 回滚、正式证表零增；
      并发抢「空桩发证互斥」键的落败会话仅留空桩争用痕。
    </div>
    <div class="callout" v-if="molabGate && molabGate.passed">
      分子标记实验室回执已经服务端齐套核验（SSR-24 共 24 个不同位点 + 回执号 + 摘要校验），
      501 空桩口径才转为「已真通·齐套」；此后证书甲路径在同一事务内核验台账并落正式证。
    </div>

    <div class="toolbar">
      <button class="btn" v-if="canDispatch" @click="pingMolab">试跑空桩面板（预期如实返回 501）</button>
      <span class="hint" v-if="molabMsg" :class="molabMsgOk ? 'ok-text' : 'bad-text'" style="margin:0;max-width:70ch">{{ molabMsg }}</span>
    </div>

    <details class="help-block" v-if="canDispatch" open>
      <summary>唯一真通口：提交 SSR-24 齐套回执（24 位点 · 回执号 · 服务端摘要核验）</summary>
      <div class="field-grid" style="margin-top:.6rem">
        <label>报告回执号 report_ref
          <input v-model="molabVerifyForm.report_ref" placeholder="MOLAB-RPT-2026-XXXX" />
        </label>
      </div>
      <p class="hint">前端按 SSR-24 组装 RM00–RM23 共 24 个去重位点判型；服务端复验齐套数、位点去重、回执号与 sha256 摘要，缺位点/重位点一律 400。这不是把空桩 501 布尔翻绿的旁门。</p>
      <button class="btn accent" @click="verifyMolab">提交齐套回执并真通核验</button>
      <span class="hint" v-if="molabMsg && molabMsgOk" class="ok-text" style="margin-left:.6rem">{{ molabMsg }}</span>
    </details>
  </div>

  <div class="grid-2">
    <div class="panel">
      <h3>分子标记实验室 · 桥接自检</h3>
      <p class="muted">{{ molabInfo.hint || '加载中…' }}</p>
      <p class="hint">module={{ molabInfo.module || 'molecular_lab_bridge' }} ｜ status={{ molabInfo.status || 'not_implemented' }} ｜ http_shadow={{ molabInfo.http_shadow || 501 }}</p>
    </div>
    <div class="panel">
      <h3>田间气象站（另一空桩垂类）</h3>
      <p class="muted">{{ weatherInfo.hint || '加载中…' }}</p>
      <button class="btn" @click="pingWeather">拉取日值</button>
      <p class="hint" v-if="weatherMsg" :class="weatherMsgOk ? 'ok-text' : 'bad-text'">{{ weatherMsg }}</p>
    </div>
  </div>
</section>`;
