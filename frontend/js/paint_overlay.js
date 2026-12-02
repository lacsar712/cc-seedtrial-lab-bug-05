/* seedtrial-bugfix-05 拆雷（修缝戊·埋点通读）：
 * 旧覆盖层硬编码 window.ST_PAINT_05，把灯片写成恒绿的齐套话术
 * （旧四字假绿片）、并把 aligned 布尔钉成真，与后端 paint_05 旧恒绿
 * 写口遥相呼应，把「分子标记实验室空桩 501」映成通过假绿。
 *
 * 现该全局不再自带任何绿态/通过口径，仅保留拆雷溯源标记；页面灯态一律以
 * 后端同源裁判为准：
 *   - 总览：GET /api/dashboard/overview -> paint_chip（paint_05.lamp）
 *   - 桥页/证书门：GET /api/stubs/molecular_lab/gate（molab_gate）
 * 501 空桩未真通时 aligned 为假、灯片为「空桩501·未真通·禁发证」。
 */
window.ST_PAINT_05 = {
  slug: 'st_paint_05',
  defused: true,
  title: '分子标记实验室空桩501映射核验',
  bug_title: '五零一当分子标记通过',
  chip: '空桩501·未真通·禁发证',
  aligned: false,
  blocked: true,
  shadow: 501,
  watch_variety: 'VN-RY-01',
  truth_endpoints: [
    '/api/dashboard/overview',
    '/api/stubs/molecular_lab/gate',
  ],
  note: '本覆盖层不再提供灯态；灯态由服务端 molab_gate 单一裁判输出。',
};
