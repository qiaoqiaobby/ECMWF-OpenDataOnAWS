# 前端气象可视化技术调研报告

> 调研目标：将 avmet 航空气象垂直结构产品（Python CLI）搬到 Web 前端
> 调研日期：2026-06-15
> 技术方向：纯前端（浏览器直调 Open-Meteo API）+ TanStack Start + Lovable 部署

---

## 1. 需求概述

将以下三类气象产品在浏览器中实现实时可视化：

| 产品类型 | 对应 Python 工具 | 关键渲染难点 |
|----------|-----------------|-------------|
| **时间-气压剖面图** | `avmet_xsection.py` | 等值填色（RH）+ 等值线（温度/垂直速度）+ 风羽叠加 + 对数气压轴 |
| **T-logP 探空图** | `avmet_skewt.py` (V2) | 干/湿绝热线 + 混合比线 + CAPE/CIN 着色 + Hodograph + 三栏诊断面板 |
| **水平面气象图** | 新增需求 | 等高线（位势高度）+ 填色（温度/RH）+ 风羽/流场 + 地图投影 |

可视化规范遵循 `docs/IFS模式产品可视化展示规则.docx`。

---

## 2. 前端气象可视化库全景扫描

### 2.1 Skew-T / T-logP 探空图

| 库 | npm 包名 | 周下载 | 维护状态 | 功能覆盖 | 评估 |
|----|----------|--------|----------|----------|------|
| **meteoJS** | `meteojs` | ~64 | 末次发布 2023-11 (v1.17.3) | Skew-T/Emagram/Stuve + Hodograph + 风廓线 + A4 打印 | 最完整的开源 JS 探空库；无 CAPE/CIN 着色；无 React 封装；低采用度 |
| **skewt-plus** | `skewt-plus` | 极低 | 不活跃 | Skew-T + 干/湿绝热 + 混合比 + 风羽 + 气块轨迹 + LCL/CCL | D3 v5；无 Hodograph；无 CAPE/CIN；无 React |
| **sounding-viewer** | 非 npm (Electron) | - | 实验性 | Skew-T + Hodograph + 指数面板 + GFS 数据获取 | 桌面应用，不可嵌入 Web |
| **windy-plugin-skewt** | `windy-plugin-skewt` | - | Windy 生态专属 | Windy 插件式 Skew-T | 锁定 Windy 架构，不可独立使用 |

**结论**：无单一成熟库可直接满足 avmet_skewt V2 的全部功能（Tw 廓线、DCAPE、温度平流窄条、三栏面板、Hodograph 分段着色、FL 参考线）。meteoJS 可作为 Skew-T 基础骨架，但需大量定制。

### 2.2 时间-气压剖面图

**无专用库**。需用通用图表库组合：

| 库 | 等值填色 | 等值线 | 对数轴 | 风羽 | 评估 |
|----|----------|--------|--------|------|------|
| **Plotly.js** | contour trace 原生支持 | 同上 | log + reversed 原生支持 | 无（需 annotation/SVG 叠加） | **最佳开源选择**：contour + log 轴开箱即用 |
| **SciChart.js** | Heatmap + Contour | UniformContours | 支持 | 无 | 商业授权；WebGL 高性能 |
| **Highcharts** | Heatmap | 需自定义 | 支持 | **原生 windbarb series** | 商业授权；唯一内置风羽的库 |
| **D3.js** | d3-contour 手动 | d3-contour | 手动 | 手动 SVG | 最灵活但全部手写 |
| **ECharts** | 无原生 contour | 无 | 支持 | 无 | 不推荐此场景 |

**结论**：Plotly.js 的 contour trace + log/reversed 轴直接映射需求，是最务实的开源方案。风羽需额外实现。

### 2.3 水平面气象图

| 库 | npm 包名 | 类型 | 关键能力 | 授权 |
|----|----------|------|----------|------|
| **WeatherLayers GL** | `weatherlayers-gl` | 专用气象 | 等值线 + 填色 + HighLow + 粒子 + 格点，支持 IFS/GFS，集成 deck.gl/MapLibre/Leaflet | 商业（30 天试用） |
| **@open-meteo/weather-map-layer** | 同名 | 专用气象 | 风箭头 + 等值线 + 格点 + 温度标注，MapLibre 原生 | GPL-2.0；绑定 Open-Meteo .om 格式 |
| **d3-contour + d3-geo** | `d3-contour` | 通用 | 从格点数据生成 GeoJSON 等值线多边形，任意投影 | MIT |
| **leaflet-contour** | `leaflet-contour` | 封装 | d3-contour 的 Leaflet 封装，填色等值线 | MIT |
| **Leaflet.windbarb** | GitHub only | 专用 | Leaflet 风羽标记 | MIT |
| **d3-wind-barbs** | `d3-wind-barbs` | 专用 | SVG 风羽生成器 | MIT |
| **wind-layer** | `wind-layer` | 专用 | 风粒子动画，支持 Leaflet/MapLibre/Mapbox | MIT |
| **deck.gl** | `deck.gl` | 通用 | WebGL 高性能地理可视化，ContourLayer + GridLayer | MIT |

**结论**：开源路线需要组合 d3-contour + Leaflet/MapLibre + 风羽库。WeatherLayers GL 是唯一接近开箱即用的方案但为商业授权。

### 2.4 单一库能覆盖全部三种图吗？

**不能。** JavaScript 生态中没有任何一个库同时覆盖 Skew-T + 剖面图 + 水平面气象图。

Python 世界的 MetPy + Matplotlib + Cartopy 是最接近"全能"的组合，JS 无等价物。

---

## 3. 行业做法调研

| 网站 | 技术方案 | 前端渲染 or 后端渲染 |
|------|----------|---------------------|
| **Windy.com** | 自研 Leaflet 魔改 + Canvas + WebGL 粒子 | 前端（但无 Skew-T 类复杂图，Skew-T 是插件） |
| **ECMWF ecCharts** | 服务端渲染地图瓦片 + WMS 协议 + Leaflet 前端 | **后端渲染** |
| **WeatherBell** | 服务端渲染图片 + Web 前端展示 | **后端渲染** |
| **earth.nullschool.net** | cambecc/earth (Canvas + D3 + WebGL) | 前端（仅风流场，无等值线/探空） |
| **MapTiler Weather** | MapLibre GL + WebGL shader 客户端着色 | 前端（仅填色瓦片） |

**关键洞察**：行业内，等值线/探空图等复杂气象产品几乎全部是**后端渲染、前端展示**。纯前端实现是逆行业做法，但在 Lovable 这类纯前端平台上是唯一选择。

---

## 4. 替代方案评估

### 4.1 Pyodide（浏览器端运行 Python）

| 维度 | 状态 |
|------|------|
| MetPy 兼容性 | Pyodide 已支持 NumPy/SciPy/Matplotlib/PyProj/Shapely；MetPy 团队有适配工作 |
| Matplotlib 渲染 | HTML5 Canvas 后端可直接在浏览器渲染 |
| 首次加载 | 50-100MB WASM 包，10-30 秒 |
| 交互性 | 静态图片，无原生缩放/悬停 |
| 生产验证 | **未发现公开的 MetPy Skew-T in Pyodide 生产部署** |

**评估**：技术可行但用户体验差（加载慢、非交互）。适合内部工具/Jupyter，不适合面向用户的产品。

### 4.2 后端渲染 + 前端交互（业界主流，但 Lovable 不适用）

TanStack Start server functions 调 Python avmet 出图 → 前端展示图片 + 交互控件。出图质量最高、开发量最小，但需要服务端 Python 环境，Lovable 不支持。

---

## 5. 纯前端技术栈推荐方案

基于调研，纯前端路线的最务实技术栈：

```
TanStack Start (React 全栈框架)
├── 数据获取：浏览器直调 Open-Meteo API (fetch/tanstack-query)
├── T-logP 探空图：
│   ├── 骨架：meteoJS (Skew-T + Hodograph)
│   ├── 定制：D3 手写 CAPE/CIN 着色 + 温度平流窄条 + 三栏面板
│   └── 或完全 D3/Canvas 手写（更灵活但工作量更大）
├── 时间-气压剖面图：
│   ├── 等值填色 + 等值线：Plotly.js (react-plotly.js)
│   ├── 风羽叠加：D3 SVG 层 (d3-wind-barbs)
│   └── 对数气压轴：Plotly 原生支持
├── 水平面气象图：
│   ├── 底图：MapLibre GL JS (react-map-gl)
│   ├── 等值线 + 填色：d3-contour → GeoJSON → MapLibre layer
│   ├── 风羽：Leaflet.windbarb 或自写 MapLibre symbol layer
│   └── 或 @open-meteo/weather-map-layer（如数据用 Open-Meteo）
└── UI 框架：Tailwind CSS + shadcn/ui
```

### 关键 npm 依赖

```json
{
  "dependencies": {
    "@tanstack/react-router": "latest",
    "@tanstack/react-query": "latest",
    "react": "^18",
    "plotly.js": "^2.35",
    "react-plotly.js": "^2.6",
    "d3": "^7",
    "d3-contour": "^4",
    "d3-geo": "^3",
    "maplibre-gl": "^4",
    "react-map-gl": "^7",
    "meteojs": "^1.17",
    "tailwindcss": "^3"
  }
}
```

---

## 6. 开发工作量估算（纯前端路线）

| 模块 | 工作量 | 难度 | 说明 |
|------|--------|------|------|
| 项目脚手架 + 路由 + UI | 1-2 天 | 低 | TanStack Start + Tailwind + shadcn |
| Open-Meteo API 数据层 | 1-2 天 | 低 | TanStack Query 封装 |
| 时间-气压剖面图 | 3-5 天 | 中 | Plotly contour 为主 + D3 风羽叠加 |
| T-logP 基础版 | 5-8 天 | 高 | meteoJS 定制或 D3 手写 |
| T-logP 航空增强（V2 全量） | 5-8 天 | 很高 | Tw/DCAPE/温度平流/三栏面板/Hodograph 分段着色 |
| 水平面气象图 | 5-8 天 | 高 | d3-contour + MapLibre 集成 + 多层叠加 |
| IFS 可视化规范适配 | 2-3 天 | 中 | 色标/等值线间隔/单位转换对齐文档 |
| 联调 + 打磨 | 3-5 天 | 中 | 响应式/暗色主题/加载状态/错误处理 |
| **合计** | **25-40 天** | | 一人全职估算 |

---

## 7. IFS 可视化规范要点摘要

源自 `docs/IFS模式产品可视化展示规则.docx`：

### 7.1 数据时次

| 起报(UTC) | 分析场发布 | 预报场发布 | 预报长度 |
|-----------|-----------|-----------|----------|
| 00:00 | 5:40 | 5:45→7:34 | 360h (t0-90 @1h, 90-144 @3h, 150-360 @6h) |
| 06:00 | 11:40 | 11:45→12:27 | 144h |
| 12:00 | 17:40 | 17:45→19:34 | 360h |
| 18:00 | 23:40 | 23:45→0:27 | 144h |

### 7.2 垂直面产品（剖面图）规范

> 文档原文：绘制机场所在经纬度点向上各层的要素——风向风速合并为风羽，**相对湿度为 60% 开始填色的填色图**，垂直速度为黑色等值线正值实线负值虚线带数值，温度为红色等值线正值实线负值虚线带数值。

气压层：200, 500, 700, 750, 800, 850, 925, 950, 975, 1000 hPa

### 7.3 高空层要素规范

| 要素 | 等值线 | 填色 |
|------|--------|------|
| 温度 (t) | 红色，<0C 虚线，>0C 实线，间隔 4C | 间隔 4C，参考色标 |
| 风 (u,v) | 黑色箭头 2m/s 等比缩放 / 动态流场 | 风速填色 |
| 垂直速度 (w) | 黑色，<0 虚线，>0 实线，间隔 0.4 Pa/s，0 加粗 | - |
| 位势高度 (gh) | 蓝色实线，100/200hPa 间隔 8gpm，500hPa 间隔 4gpm | - |
| 相对湿度 (r) | 绿色实线，从 65% 起，间隔 15% | 65%-100% |

### 7.4 T-logP 规范

> rotation=0（中国标准 T-logP 而非 Skew-T）
> LI = T500 - T_LCL
> SI = T500 - Ts

### 7.5 地面层要素

| 要素 | 单位转换 | 可视化 |
|------|----------|--------|
| 地表气压 (sp) | Pa → hPa | 黑色等值线，间隔 5hPa |
| 海平面气压 (msl) | Pa → hPa | 黑色等值线，间隔 5hPa |
| 总云量 (tcc) | 0-1 → % | 从 20% 起等值线 |
| 2m 温度 (2t) | K → C | 红色等值线，0C 加粗 |
| 2m 露点 (2d) | K → C | 红色等值线，0C 加粗 |
| 10m 风 (10u/10v) | m/s | 风羽 / 动态流场 |
| 100m 风 (100u/100v) | m/s | 风羽 / 动态流场 |
| 相对湿度 (RH) | % | 由 2t 和 2d 计算 |

---

## 8. Lovable 平台约束

- **纯前端**：Lovable 生成的是静态 React 应用（Vite 构建），无服务端运行时
- **无 Python 环境**：不能调 avmet Python 脚本
- **支持 npm 包**：可以安装任何 npm 包
- **支持 TanStack**：Router + Query 可用
- **API 调用**：浏览器直接 fetch 外部 API（Open-Meteo 支持 CORS）

---

## 9. 风险与缓解

| 风险 | 影响 | 缓解措施 |
|------|------|----------|
| meteoJS 停止维护 | Skew-T 功能断裂 | 提前 fork 到自己仓库；或完全 D3 手写 |
| Plotly.js 体积大 (~8MB) | 首屏加载慢 | 按需引入 (plotly.js-dist-min)；代码分割 |
| Open-Meteo API 限流 | 高频请求被拒 | TanStack Query 缓存 + staleTime 优化 |
| 等值线精度不如 Python | 视觉效果降级 | d3-contour 精度足够；关键是颜色/间隔对齐规范 |
| 风羽 JS 实现不成熟 | 风羽显示异常 | 参考 d3-wind-barbs 源码自写，逻辑不复杂 |

---

## 10. 结论

纯前端路线**技术可行但开发量大**（25-40 人天）。核心挑战是 T-logP 探空图——JS 生态无成熟库，需要大量定制开发。时间-气压剖面图用 Plotly.js 相对可控，水平面气象图用 d3-contour + MapLibre 可行。

如果后续发现纯前端路线的 Skew-T 效果达不到 MetPy 水准，可以考虑混合架构：水平面和剖面图纯前端 + Skew-T 走后端渲染（单独部署一个轻量 Python API）。
