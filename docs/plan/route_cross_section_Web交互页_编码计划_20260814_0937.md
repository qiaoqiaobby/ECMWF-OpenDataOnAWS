# 航路天气剖面图 Web 交互页 —— 研发计划

> **版本 v2.0**（2026-08-14 洞察 + 审查修订版）。
> v1.0 于 2026-08-14 09:37 初稿；v1.1 吸收对抗性洞察；本版再吸收对抗性审查。
> 状态：计划已定稿，编码待用户确认后执行。
> 对照成品：`data/output/route_cross_inflight_v3_ZUUU_ZWWW.png`（UEA2983，ZUUU→ZWWW）。
> 已有半成品：`web/route_cross_section.html` + `scripts/route_cross_section_V3.py --dump-json`（未提交）。

---

## 修订记录（v1.0 → v2.0）

### 洞察结论（改变设计的）

**I1 · 这是预计算剖面的交互查看器，不是飞行中决策系统。** 数据是静态 ADS-B + 一次 GFS 提取，没有刷新，没有机组指令闭环。v1.0 的「保持 / 爬 / 降」状态条是第三套摘要，会盖住方案块里真正要读的暴露里程。删除状态条；用户可见标题去掉「决策版」；页眉必须露出 POS，lag > 2 min 与新鲜态可区分。Web 只多缩放、悬停、点选方案对照。

**I2 · 威胁带不得用 25 km 矩形交差。** `draw_v2` 规定细网格只属于呈现层；导出若走原始列再画方格，缩放只是放大格子。呈现场走同一套 `_upsample` + `contourf` 分档，前端画多边形。`scipy` 缺失时与 PNG 同一降级。

**I3 · 浅底，跟 PNG 与色阶校验语境。** 推翻 v1.0 深色。「夜航席」无使用证据；`C_*` 在浅底上校验；真实用法是和 PNG 并排。现有 HTML 深色是半成品壳。

**I4 · 双击能看是交付约束，ECharts 必须本地化。** `web/vendor/echarts.min.js`（5.5.0，Apache-2.0）进库。CDN 不是主路径。

**I5 · DESIGN.md 是转录，不是新视觉项目。** token = 纸色底 + `C_*`，禁止借机重做气质。

**I6 · 验收钉在同一次 `run()` 的 PNG + 内嵌页，不钉历史机位数字。**

**I7 · 图面文案单一来源。** 抽出 `_footer_text()`；dump 写 `option_lines` 与 `footer`。禁止 HTML 重写口径。

### 审查结论（修 bug 与堵漏的）

**R1 · dump 签名缺 `levels`。** hPa 刻度与 `draw_v2` 一样要用 `levels` + 层平均 GH。现有 `_dump_json(...)` 拿不到 `levels`。调用处必须传入；只扩导出，不改 `_prepare`。

**R2 · 高度单位不得改成「一律 km」。** v1.1 为了轴好看要在 JSON 里改单位，会和 `options.alt` / `terrain` / 现有 dump 不一致。契约：距离 km，高度 m（位势高、地形、方案、实际、机位、多边形顶点的 y）。前端只在绑轴时 `/1000`。`axis.hpa[].z_m` 用米，不用 `z_km`。

**R3 · 多边形 y 从 `contourf` 出来是米。** 抽取函数不得在中途偷偷换单位。单测用「顶点 y 的量级是 10³–10⁴ 不是 0–16」守住。

**R4 · 双 grid 必须同步 `dataZoom`。** 两个 `xAxis` 都列入 `dataZoom.xAxisIndex`，否则上格缩了下格旗标错位。导航点是不规则距离，用 ECharts 5.5 的 `axisLabel.customValues`（或底格 graphic），不要把 x 轴改成 category。

**R5 · `--embed` 独立可跑，且路径锁在 `web/`。** 只传 `--embed` 也要生成 payload，不依赖先写 `--dump-json`。目标路径必须落在 `PROJECT_DIR/web/` 下，否则相对 `vendor/` 必断；越界直接报错退出。模板固定为 `PROJECT_DIR/web/route_cross_section.html`。

**R6 · `.gitignore` 裸 `docs` 会吞计划与步骤 6 的文档。** 执行前 `git check-ignore -v` 核实。若属实，删掉裸 `docs`（生成报告已有 `ecmwf_aws_*.md` 等规则），不得靠 `git add -f` 长期绕。同时补上 `web/route_cross_inflight_v3_*.json` 与 `web/route_cross_inflight_v3_*.html`。

**R7 · sev 与颜色、透明度必须写成对照表。** `C_TURB[0]` 是深色重档（`contourf` 层序由低到高，深在前）。前端若按 sev=1 → `C_TURB[0]` 会把轻档画成重档。透明度抄 `draw_v2` 的 `rgba(...)`，禁止再用 HTML 里的 0.78 一刀切。

**R8 · 洞环用 even-odd path，不要普通 polygon。** ECharts `shape: polygon` 通常不打洞，团块会被填实，和 PNG 白洞不一致。`renderItem` 走 `type: 'path'` + `fillRule: 'evenodd'`（或等价 compound）。面积过小的碎环在导出端丢掉，阈值写进纯函数并单测。

**R9 · 只渲染 `option_lines` + `footer`，不要再渲染 `notes`。** `_option_lines` 已吸入前两条 note，两边都画会重复。

**R10 · selftest 不刷夹具文件。** 每次跑 `--selftest` 覆盖 `web/fixtures/selftest.json` 会把多边形浮点写进 git。夹具是检入的最小静态 JSON；selftest 只断言纯函数。`PROJECT_DIR` 定位路径，不用 cwd。

**R11 · `_footer_text` 逐字抽出。** 不得顺手改措辞。V2 `--selftest` 必须继续全过。

**R12 · `route.title` 含北京时间。** 与 `draw_v2` 的 `bjt_stamp()` 同一格式。现有 dump 的 title 没有 BJT，页面对不齐 PNG。

**R13 · 图层顺序写死。** 与 `draw_v2` 一致：切变 → 积冰 → 颠簸 → 等温 → 地形 → 备选蓝线 → 主推荐蓝线 → 绿线 → 机位。

**R14 · 抽轮廓必须关图。** `contourf` 用 Agg，抽完 `plt.close`，禁止泄漏 pyplot 状态。matplotlib 3.8+ 的 collections API 差异封在 `_contour_polygons()` 内，调用方不写版本分支。

**R15 · vendor 只进 `echarts.min.js` 5.5.0 单文件。** 不进 source map、不进完整 `echarts.js`。来源注明 npm `echarts@5.5.0` 的 `dist/echarts.min.js`。

---

## 一、结论

本期把 V3 飞行中剖面补成可双击打开的交互查看器：Python 算完，JSON 喂给引用本地 ECharts 的自包含页。浏览器不取数。交付是模板 + vendor + 静态夹具；实跑 JSON/内嵌页不进库。验收：夹具离线能开；同一次 `run()` 的 HTML 与 PNG 图层语义一致，威胁带是等值团块。

## 二、产品定位

页面用来查看已经算好的 V3 剖面，不是现场决策系统。它回答图上已有的问题：已飞在哪、剩余建议走哪层、威胁带和 TOD 在哪。相对 PNG 只多缩放、悬停、点选备选。

标题与 PNG 对齐：`航路天气剖面图  {起}→{终}  {呼号}  飞行中  {北京时间}`。「飞行中」指计算场景，不指实时。

## 三、非目标

浏览器直调气象 API。改用 Plotly / D3。plan / review。ICON 云顶云底。风羽（相对 PNG 的已知缺口，图例或脚注须写「未绘风羽」）。实时 ADS-B。服务端。登录与多航班。保持 / 爬 / 降状态条。把 `time_note` 做成主标题。在 HTML 里重写方案口径或页脚。

## 四、已核实事实（编码依据）

F1 · 半成品字段名已对上，但缺样例；模板仍是 `__INLINE_JSON__`。

F2 · `--dump-json` 为 V3 未提交改动。现有规则高度矩阵只适合 tooltip，不适合主呈现。

F3 · 现 dump 无 `levels`、无多边形、无 footer、title 无 BJT。U/V 无，本期仍不导出。

F4 · `file://` 拦 `fetch`，但不拦相对路径本地脚本。

F5 · `C_*` 在浅底校验。`C_TURB[0]` 是重档。

F6 · `ticks` 已含 TOD 与终点 ETA。错行函数是 `v1.stagger_ticks`。

F7 · `.gitignore` 未排除 `web/` 生成物；裸 `docs` 可能忽略本计划。

F8 · matplotlib 是硬依赖；`scipy` 可选。`_option_lines` 已是纯函数；页脚仍内联在 `draw_v2`。

F9 · 降级包络方案的 `levels` 可以为 `[]`。点选高亮只依赖 `dist`/`alt`。

## 五、设计决策

**D1 · 数据流。** `V3.run` 算完后可 `--dump-json` 与/或 `--embed`。`--embed` 独立生成 payload，读固定模板，写 `web/` 下副本。前端不重算诊断。

**D2 · ECharts 5.5.0 本地文件。** 等值在 Python 抽完。

**D3 · 浅底，色锁 `C_*`。** 深色 CSS 整段替换。档位透明度抄 `draw_v2`。

**D4 · 呈现与 PNG 同源。** `_upsample` 字段分流与 `draw_v2` 相同（积冰/温度用 `GH`，颠簸/切变用 `GH_mid`）。`_contour_polygons` 封 API 差异。主图只画矢量。不导出全量 `grid.temp`。

**D5 · hPa 轴。** `axis.hpa = [{z_m, hpa}, ...]`，层集与 `draw_v2` 相同。

**D6 · 双 grid + 同步缩放。** 底格放旗标与 `customValues` 刻度。`stagger_ticks` 在导出端做完。

**D7 · 文案只出 `option_lines` 与 `footer`。** 页面不渲染 `notes`。

**D8 · 交互只对照。** 点选加粗对应蓝线；无状态条；绿线始终在。

**D9 · DESIGN.md 转录 `C_*` 与纸色底。**

**D10 · 单位。** JSON：x/dist 为 km，所有高度为 m。前端绑轴时再换 km。

## 六、数据契约

`schema` = 2。缺 `hazards` 时必须写「威胁带缺失」，不得画成无威胁。

```text
schema                 2
hazards.icing[]        {sev:1|2|3, rings:[ ring, hole, ... ]}
hazards.turb[]         {sev:1|2, rings:...}
hazards.vws[]          {sev:1|2|3, rings:...}
iso["0"] / iso["-20"]  [ [[x_km, z_m], ...], ... ]
axis.hpa               [{z_m, hpa}, ...]
option_lines           字符串数组
footer                 字符串（完整一段，前端可自行换行）
route.title            含 BJT，与 PNG 同格式
route.time_note        含 POS / lag / GS / ETA / retrieved
ticks[].code           已含 stagger 前导换行
terrain / options / actual / now / flags   保留; 高度字段仍为 m
```

`rings[0]` 外环，其后为洞。顶点 `[x_km, z_m]`。

sev 与颜色、透明度（抄 `draw_v2`）：

```text
icing 1/2/3  → C_ICING[0/1/2]  alpha 0.55 / 0.75 / 0.90
turb  1/2    → C_TURB[1] / C_TURB[0]   alpha 0.45 / 0.75
               （sev1=可能颠簸=浅, sev2=强颠簸=深=C_TURB[0]）
vws   1/2/3  → C_SHEAR[0/1/2]  alpha 0.30 / 0.55 / 0.75
```

生成物：

```text
模板   web/route_cross_section.html        进库
库     web/vendor/echarts.min.js           进库（仅此单文件, 5.5.0）
夹具   web/fixtures/selftest.json          进库（手写/一次生成, selftest 不覆盖）
导出   web/route_cross_inflight_v3_*.json  不进库
内嵌页 web/route_cross_inflight_v3_*.html  不进库
```

## 七、图面元素

必须有：三类威胁团块（按 R13 叠序）、0°C 实线、-20°C 虚线、地形、备选虚线、主推荐实线、已飞绿线、机位、右 hPa、底部署旗、斜排导航点、TOD、终点 ETA、`option_lines`、`footer`、档位图例、「未绘风羽」一句。

禁止：矩形热力作主呈现；深色壳；渲染 `notes`；状态条。

## 八、视觉 brief（写入 DESIGN.md）

航路剖面交互查看器，面向对照 PNG 做讲解或复核的人，克制、浅底、高密度读图语言，参照本仓库 V3 Matplotlib 剖面图，刻度盘 V/M/D = 2 / 1 / 8。

取其分层与 `C_*`，不取深色工作台，不取打印页边距装饰。禁止荧光强调与渐变玻璃拟态。字号 ≥ 12px。正文对纸色底 ≥ 4.5:1。威胁浅档是面积编码，不承担正文对比（与 PNG 同）。`animation: false`。空、错、缺 hazards、POS lag 可辨。

## 九、编码步骤（确认后按此执行）

步骤 0 · `git check-ignore -v` 查本计划与 `docs/*.md`。按 R6 改 `.gitignore`。写 `DESIGN.md` 九节（转录，不新设计）。

步骤 1 · V2 逐字抽出 `_footer_text()`，`draw_v2` 改调用。跑 `python scripts/route_cross_section_V2.py --selftest`。

步骤 2 · 在 V3 实现 `_contour_polygons`（含关图、碎环过滤、单位不转换）。`_dump_json` 接收 `levels`，写 schema 2。`--embed` 独立、校验 `web/` 前缀。路径用 `PROJECT_DIR`。

步骤 3 · 下载并检入 `web/vendor/echarts.min.js` 5.5.0。检入最小 `web/fixtures/selftest.json`。V3 `--selftest` 只跑纯函数断言（多边形 y 量级、sev 映射、地下无等温点、embed 越界失败），不覆盖夹具。

步骤 4 · 改 HTML：本地脚本、浅底 token、画 `hazards`/`iso`（even-odd）、双 grid + 同步 dataZoom、右轴、底格刻度、只渲染 `option_lines`/`footer`、缺 hazards / 无数据 / 解析失败分开展示、lag 可辨。删矩形主路径和深色壳。

步骤 5 · 方案行点击高亮对应蓝线。无状态条。

步骤 6 · 一次 V3 运行同时出 PNG 与 `web/` 下内嵌页，按第七节对图层。更新 `docs/route_cross_section_V3_脚本与数据说明.md` 与 `ROADMAP.md`。

V3 只动导出与 CLI。advisor 与 v1 诊断不动。V2 只允许抽 `_footer_text` 这一处行为保持重构。

## 十、验收标准

离线：`python scripts/route_cross_section_V2.py --selftest` 全过。`python scripts/route_cross_section_V3.py --selftest` 原有 TOD / 下降段断言全过，并新增 R3/R8/R5 相关断言。两次 selftest 都不改 `web/fixtures/selftest.json`。

打开：断网双击 `web/` 下内嵌页（脚本指向 `vendor/echarts.min.js`）能画出夹具。缺 `hazards` 见到「威胁带缺失」。`--embed` 指到 `web/` 外必须非零退出。

对照：同一次 `run()` 的 HTML 与 PNG 按第七节有图层；威胁带是团块且轻/重档颜色不反；TOD/ETA 在底轴。不验收 2026-08-05 的历史公里数。

交互：默认主推荐最醒目；点备选后该线更醒目；再点主推荐恢复。绿线始终在。无状态条。无重复 notes。

规范：无新色相；无小于 12px；页脚与 PNG 同文；title 含 BJT。

## 十一、风险

碎环过滤过狠会吃掉真细带；过松会卡顿。阈值跟 selftest 里的合成细带一起调，调完写死在函数里。

embed 页不得拷出 `web/`。文档写明。

vendor 约 1 MB。这是 I4 的代价，不另作「可选项」。

抽轮廓与 PNG 的三次样条过冲同一来源，团块边缘允许与顾问积分网格有呈现层偏差——PNG 已如此，不是 Web 新问题。
