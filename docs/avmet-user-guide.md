# avmet 航空气象垂直结构产品 · 使用手册

> 面向同事分发 | 三个文件即可独立运行

---

## 1. 产品概览

avmet 是一套航空气象垂直结构分析工具，由三个 Python 脚本组成，输出两种互补的图表：

| 工具 | 看什么 | 回答什么 | 输出示例 |
|------|--------|----------|----------|
| **avmet_xsection.py** | 固定地点，未来 N 小时垂直结构**演变** | 威胁出现在**哪个时间窗** | ![剖面图](../scripts/ZULZ_xsection_2026-06-15_72h.png) |
| **avmet_skewt.py** | 固定地点，某一时刻垂直**廓线快照** + 诊断 | 那一刻大气**是什么状态、有多危险** | ![探空图](../scripts/ZUUU_skewt_2026-06-12_00z.png) |

**推荐工作流**：先出剖面图圈出可疑时段 → 再对该时刻出探空图做精细诊断。

---

## 2. 你需要的文件

```
给同事的文件夹（放同一目录）：
├── avmet_core.py          # 共享核心（必需，不可省略）
├── avmet_xsection.py      # 时间-气压剖面图
├── avmet_skewt.py          # T-logP 探空图（航空增强版）
└── requirements.txt        # 依赖清单
```

**三个 `.py` 文件必须放在同一目录**，因为 `avmet_xsection.py` 和 `avmet_skewt.py` 都 `import avmet_core`。

---

## 3. 安装

```bash
# 方式一：一键安装全部依赖
pip install -r requirements.txt

# 方式二：按需安装
pip install numpy matplotlib scipy      # 剖面图最小依赖
pip install metpy                         # 探空图额外需要（会自动带入 pint/scipy/pandas）
```

Python 版本要求：**3.10+**

---

## 4. 快速上手

### 4.1 时间-气压剖面图

```bash
cd 放脚本的目录

# 泸州云龙机场，未来72小时
python avmet_xsection.py --location ZULZ --hours 72 --save

# 成都双流，指定日期起始
python avmet_xsection.py --location ZUUU --date 2026-06-15 --hours 48 --save

# 叠加积冰风险包络（高湿 + 0~-20C 过冷区）
python avmet_xsection.py --location ZULZ --hours 72 --icing --save

# 不弹窗，只保存图片
python avmet_xsection.py --location ZULZ --hours 72 --save --no-show
```

### 4.2 T-logP 探空图

```bash
# 成都双流，默认取3天前00Z
python avmet_skewt.py --location ZUUU --save

# 指定日期和时次
python avmet_skewt.py --location ZUUU --date 2026-06-12 --hour 12 --save

# 切换为 Skew-T 版式（等温线倾斜45度）
python avmet_skewt.py --location ZUUU --rotation 45 --save

# 使用 ECMWF 高质量廓线（无垂直速度，但温度/风更准）
python avmet_skewt.py --location ZUUU --model ecmwf_ifs --save
```

---

## 5. 地点输入方式

三种写法任选：

| 方式 | 示例 | 说明 |
|------|------|------|
| **ICAO 四字码** | `ZUUU` | 内置表，不联网，最推荐 |
| **城市名** | `成都` | Open-Meteo 地理编码，需联网 |
| **经纬度** | `30.58,103.95` | 直接使用，不联网 |

### 内置 ICAO 码表

| 码 | 机场 | 码 | 机场 |
|----|------|----|------|
| ZUUU | 成都双流 | ZUTF | 成都天府 |
| ZULZ | 泸州云龙 | ZUCK | 重庆江北 |
| ZBAA | 北京首都 | ZBAD | 北京大兴 |
| ZSPD | 上海浦东 | ZSSS | 上海虹桥 |
| ZGGG | 广州白云 | ZGSZ | 深圳宝安 |
| ZLXY | 西安咸阳 | ZWWW | 乌鲁木齐 |
| ZULS | 拉萨贡嘎 | ZUNZ | 林芝米林 |
| ZPJH | 景洪嘎洒 | ZUKD | 昆明长水 |
| ZUGY | 贵阳龙洞堡 | | |

需要加机场？编辑 `avmet_core.py` 中的 `ICAO` 字典，格式：`"ICAO": (纬度, 经度, "中文名", "行政区")`。

---

## 6. 剖面图读图指南

剖面图叠加了四层信息：

```
┌──────────────────────────────────────────────┐
│  绿色填色 = 相对湿度 (%)                        │
│    白色: <60% (干区)                            │
│    浅绿→深绿: 60→70→80→90→100%                  │
│    深绿区 = 有云/有水汽                          │
│                                                │
│  红色等值线 = 温度                               │
│    实线: >0C    虚线: <0C                        │
│    粗红线: 0C (freezing level, 积冰关键)          │
│                                                │
│  黑色等值线 = 垂直速度 (m/s)                     │
│    实线: 上升 (>0)    虚线: 下沉 (<0)             │
│    上升区通常与高湿区重合（上升→饱和→成云）        │
│                                                │
│  风羽 = 各层风向风速 (kt)                        │
│    半旗=5kt  全旗=10kt  三角旗=50kt              │
└──────────────────────────────────────────────┘
```

### 关注什么

1. **湿区演变**：深绿色团块何时出现、持续多久、覆盖哪些高度层
2. **0C 线位置**：结冰层高度随时间的变化
3. **上升运动**：垂直速度实线区 + 高湿区重叠 = 活跃降水/对流
4. **风切变**：相邻层风羽方向或长度急剧变化 = 颠簸风险

---

## 7. 探空图读图指南（航空增强版）

探空图分五个区域：

### 7.1 左侧：T-logP 主图

| 线条 | 颜色 | 含义 |
|------|------|------|
| 温度 T | 红色粗线 | 各高度实际气温 |
| 露点 Td | 绿色粗线 | 各高度水汽量（T-Td 小=湿/有云） |
| 湿球 Tw | 蓝色细线 | 降水相态判别、积冰落地形态 |
| 气块路径 SB | 黑色虚线 | 地面气块抬升轨迹 |
| CAPE 阴影 | 橙色半透明 | 对流有效位能（正浮力区） |
| CIN 阴影 | 蓝色半透明 | 对流抑制（负浮力区） |

右缘标注关键技能层：
- **0C / FZL**：结冰层底
- **-20C**：混合相态积冰带上界
- **LCL**：云底高度
- **LFC**：自由对流起点
- **EL**：对流云顶

灰色虚线 = **飞行高度层**（FL100/180/240/340）

### 7.2 中间窄条：推断温度平流

- **红色横条 = 暖平流（WAA）**：预期层状云增厚、持续性积冰
- **蓝色横条 = 冷平流（CAA）**：不稳定、阵性天气
- 由风随高度转向 + 热成风关系推算（单站可得）

### 7.3 右上：Hodograph 风矢端图

按 AGL 高度分段着色：
- 红色 = 0-3 km
- 绿色 = 3-6 km
- 橙色 = 6-9 km
- 青色 = 9-12 km

标注 Bunkers 风暴运动：RM（右移）/ LM（左移）/ MW（平均风）

### 7.4 右下：三栏诊断面板

| 热力/不稳定 | 高度/水汽/积冰 | 动力/切变 |
|-------------|----------------|-----------|
| SBCAPE / SBCIN | LCL 抬升凝结 | 0-1km 切变 |
| MUCAPE / MLCAPE | LFC 自由对流 | 0-3km 切变 |
| DCAPE (下击暴流) | EL 平衡层/云顶 | 0-6km 切变 |
| LI 抬升指数 | 0C 高度 | 0-1km SRH |
| SI 沙氏指数 | -20C 高度 | 0-3km SRH |
| K 指数 | WBZ 湿球零度 | |
| TT 全总指数 | PW 可降水 | |
| | Sfc-3km 递减率 | |
| | 700-500 递减率 | |

### 7.5 冻雨/暖鼻预警

当检测到**地面近冰点 + 上方存在暖层（T>0）**时，面板底部会出现红色告警文字——这是**最严重的航空积冰场景**。

---

## 8. 数据源说明

数据来自 [Open-Meteo](https://open-meteo.com) 免费 API，无需注册。

| 参数 | 默认模式 | 说明 |
|------|----------|------|
| `--model gfs_seamless` | **默认** | GFS 0.25度，气压层有垂直速度 |
| `--model ecmwf_ifs` | 可选 | ECMWF 更高质量，但无垂直速度 |

**关键**：
- 剖面图需要垂直速度 → **保持默认 gfs_seamless**
- 探空图不需要垂直速度 → 可用 `--model ecmwf_ifs` 获取更准确廓线
- 数据覆盖约 2022 年至今 + 未来 16 天预报

---

## 9. 全部命令行参数

### avmet_xsection.py

| 参数 | 默认 | 说明 |
|------|------|------|
| `--location` | ZULZ | 地点（ICAO/城市名/lat,lon） |
| `--date` | 今天 | 起始日期 YYYY-MM-DD |
| `--hours` | 72 | 时长（24-240） |
| `--model` | gfs_seamless | Open-Meteo 模式 |
| `--icing` | 关 | 叠加积冰风险包络 |
| `--save` | 关 | 保存 PNG |
| `--no-show` | 关 | 不弹窗显示 |

### avmet_skewt.py

| 参数 | 默认 | 说明 |
|------|------|------|
| `--location` | ZULZ | 地点 |
| `--date` | 3天前 | 日期 YYYY-MM-DD |
| `--hour` | 0 | UTC 时次 0-23 |
| `--rotation` | 0 | 等温线旋转：0=T-logP, 45=Skew-T |
| `--model` | gfs_seamless | Open-Meteo 模式 |
| `--save` | 关 | 保存 PNG |
| `--no-show` | 关 | 不弹窗显示 |

---

## 10. 常见问题

**Q: 图上中文显示为方块？**
A: 系统缺中文字体。Windows 通常自带微软雅黑无需处理；Linux 安装 `apt install fonts-noto-cjk`。

**Q: 剖面图没有垂直速度等值线？**
A: 检查是否用了 `--model ecmwf_ifs`，ECMWF 当前不提供气压层垂直速度。改回默认 `gfs_seamless` 即可。图例底部会提示"当前模式无此要素"。

**Q: 探空图某些指数显示 N/A？**
A: 正常——当数据层次不足或计算失败时，单项显示 N/A 不影响其他指数。高海拔站点（如拉萨）850 hPa 在地面以下，K/SI 等依赖 850 的指数可能无法计算。

**Q: 如何验证垂直速度方向正确？**
A: 物理校验：上升（实线）区应与高湿（绿色）区大体重合。若系统性错开，编辑 `avmet_xsection.py` 顶部 `VV_POSITIVE_UP = False`。

**Q: 想改颜色/填色分级？**
A: 编辑 `avmet_core.py` 中的 `THEME` 字典。相对湿度分级在 `rh_bounds` 和 `rh_colors`，当前为 60% 起填色。

---

## 11. 版本历史

| 版本 | 日期 | 变化 |
|------|------|------|
| V1 | 2026-06 | 基础版：T/Td/CAPE/CIN/K/TT/LI/SI + Hodograph + 两栏面板 |
| **V2 航空增强** | 2026-06 | 新增湿球Tw/DCAPE/LFC/EL/-20C高度/WBZ/递减率/温度平流窄条/FL参考线/Hodograph分段着色/冻雨预警/三栏面板；默认 rotation=0 |

详细的 V1→V2 差距分析与设计决策，见 `docs/探空图航空增强 · 本次修改说明.MD`。
