# ZPJH 积冰 · 颠簸 · 高空风切变 诊断数据方案

**坐标**：21.9739N, 100.7601E（西双版纳嘎洒国际机场，场压高度 553 m）
**数据源分工**：主力 GFS（垂直分辨率）+ ICON 补对流几何（水平分辨率）+ ECMWF 作趋势对照

---

## 〇、本轮核实结果（相对上一版方案的修正）

本次未能执行真实的 API 请求 —— `bash_tool` 网络白名单不含 `api.open-meteo.com`，`web_fetch` 拒绝抓取会话中未出现过的新构造 URL。以下结论改为重新抓取三个 endpoint 文档页，用其中的 **"Native Model Variables" 原生字段表**和 **"Variable Per Model Availability" 变量×模式矩阵表**交叉核对得出，未经实测验证的项目已标注。

| 项目 | 上一轮判断 | 核实结果 | 可信度 |
|---|---|---|---|
| GFS 高空层数 | 误认为 19 层（实为 ICON 层集） | **44 层**：1000 到 200 hPa 间隔 25 hPa，共 33 层；200 hPa 以上转为 175/150/125/100/70/50/40/30/20/15/10 hPa | ✅ 文档勾选框逐一核对 |
| GFS 高空层变量覆盖 | 未核实 | `geopotential_height` / `relative_humidity` / `vertical_velocity` / `temperature` / `cloud_cover` 在 GFS025 均标"x" 可用 | ✅ 官方矩阵表 |
| ICON `convective_cloud_top/base` 是否仅 D2 | 推断为 D2 独有 | **无脚注限制，ICON Global 即可用**（仅 LPI/updraft 标注"仅 D2"，仅 snowfall_height/visibility 标注"非 Global"） | ✅ 脚注逐一核对 |
| ICON `vertical_velocity` | 待验证 | **文档自相矛盾**：Native Model Variables 表声称原生提供，但高空层参数勾选框和 Hourly Parameter Definition 表均未列出 —— 判定为 API 不可查询，**弃用** | ⚠️ 结构性证据，未实测 |
| GFS `boundary_layer_height` | 未核实 | 仅 GFS016（13km）提供，不在承载高空层的 GFS025 里；走 `models=ncep_gfs_seamless` 时应能透明拼接，但需实测确认 | ⚠️ 需实测 |

---

## 一、数据源分工与依据

| | GFS | ICON Global | ECMWF (0.25 open-data) |
|---|---|---|---|
| 角色 | **主诊断引擎**：Ri 数、Ellrod、积冰、切变全部基于此 | **对流几何补充**：云顶/云底高度，GFS 没有的字段 | **趋势对照**：多模式一致性检查 |
| 1000–200 hPa 层数 | **33**（25 hPa 间隔） | 14（不均匀） | 13（不均匀，与 ICON 相近） |
| 水平分辨率 | 0.25°（高空层）/ 0.11°（地面） | **0.1°（~11 km）** | 0.25°（~25 km，仅开放数据部分） |
| 预报时效 | **16 天** | 7.5 天 | 15 天 |
| 高空层云量来源 | **原生参数化输出** | RH 反算（Sundqvist） | RH 反算（Sundqvist） |
| CIN / Lifted Index | **有** | 无 | 无（有 CAPE、K-Index） |
| `categorical_freezing_rain` | **有**（强积冰硬信号） | 无 | 无（有 `precipitation_type`，含冻雨/冻毛毛雨编码） |
| 对流云顶/云底 | 无 | **有** | 无 |
| `vertical_velocity` (等压面) | **有**（GFS025） | ⚠️ 文档矛盾，判定不可用 | 未在参数表中列出，同样存疑 |

**结论**：垂直诊断（积冰层判定、Ri 数、Ellrod、切变）只用 GFS，不要在 ICON/ECMWF 和 GFS 之间混插值 —— 层结构不同，混用会在层间插值时引入虚假梯度。ICON 只负责提供 GFS 没有的对流云顶/云底两个字段。ECMWF 仅用于关键层（700/500/300 hPa）的独立趋势校验，不参与主诊断计算。

---

## 二、层选设计

场压 553 m，**1000 hPa（~110 m）和 975 hPa（~320 m）在地下**，予以剔除。按诊断目标分三段，共 33 层无重叠、无遗漏：

```python
LOW_LEVELS    = [950, 925, 900, 875, 850, 825, 800, 775, 750, 725, 700]   # 低空切变/地形机械湍流，11层
ICING_LEVELS  = [675, 650, 625, 600, 575, 550, 525, 500, 475, 450, 425,
                 400, 375, 350]                                          # 积冰带 0~-20℃，14层
UPPER_LEVELS  = [325, 300, 275, 250, 225, 200, 175, 150]                 # 急流/CAT，8层
VV_LEVELS     = [700, 600, 500, 400, 300]                                # 对流垂直速度代理，仅取关键层
```

嘎洒 0℃ 层夏季约 4.8–5.2 km（~550 hPa），冬季约 4.2–4.5 km（~600 hPa），`ICING_LEVELS` 已覆盖两季节变动范围。

---

## 三、GFS 请求构造

### 3.1 逐层通用变量（低空+积冰+高空三段共用）

```python
import requests

BASE = "https://api.open-meteo.com/v1/gfs"
COMMON = {
    "latitude": 21.9739,
    "longitude": 100.7601,
    "elevation": 553,          # 显式指定场高，避免 90m DEM 网格插值误差
    "timezone": "Asia/Shanghai",
    "forecast_days": 3,
    "models": "ncep_gfs_seamless",
}

def level_params(levels: list[int], variables: list[str]) -> str:
    return ",".join(f"{v}_{p}hPa" for v in variables for p in levels)

profile_vars = ["temperature", "relative_humidity", "wind_speed",
                 "wind_direction", "geopotential_height", "cloud_cover"]

all_levels = LOW_LEVELS + ICING_LEVELS + UPPER_LEVELS  # 33 层
hourly_profile = level_params(all_levels, profile_vars)      # 33*6=198 个参数名
hourly_vv      = level_params(VV_LEVELS, ["vertical_velocity"])  # 5 个参数名

# 单次 URL 参数过多可能超长，建议拆两次请求
resp_a = requests.get(BASE, params={**COMMON, "hourly": hourly_profile})
resp_b = requests.get(BASE, params={**COMMON, "hourly": hourly_vv})
```

### 3.2 地面/单层衍生量（一次请求）

```python
surface_vars = [
    "temperature_2m", "dew_point_2m", "relative_humidity_2m",
    "wind_gusts_10m", "cape", "convective_inhibition", "lifted_index",
    "freezing_level_height", "boundary_layer_height",
    "categorical_freezing_rain", "visibility",
]
resp_c = requests.get(BASE, params={**COMMON, "hourly": ",".join(surface_vars)})
```

`boundary_layer_height` 走 `ncep_gfs_seamless` 是否真能拼接到 GFS016 数据，属于⚠️待验证项（见第七节验证清单第 4 条）。若返回全 null，改为单独一次请求 `&models=gfs016`。

---

## 四、诊断模块

### 4.1 积冰

三因子乘积判据，逐层扫描 `ICING_LEVELS`：

```python
def icing_severity(T, RH, cloud_cover):
    """T: °C, RH: %, cloud_cover: %(0-100)。返回 0(无) / 1(轻) / 2(中) / 3(强)"""
    if not (-20 <= T <= 0):
        return 0
    f_T  = max(0, 1 - abs(T + 12) / 12)      # 峰值在 -12℃
    f_RH = max(0, (RH - 70) / 30)             # 70% 起爬坡
    f_CC = cloud_cover / 100
    score = f_T * f_RH * f_CC
    if score <= 0.1: return 0
    if score <= 0.3: return 1
    if score <= 0.6: return 2
    return 3
```

**硬覆盖规则**：`categorical_freezing_rain == 1` 时直接判 3 级（强积冰），优先级高于上述连续指数 —— 这是过冷大水滴的物理确认信号，不是代理指标。

天花板：本方法是温湿代理，不含云中液态水含量，−15℃ 以下对冰晶云会持续虚警。嘎洒纬度低、0℃ 层高，积冰对地面运行影响本就有限，此模块主要服务航路巡航段评估，不建议用于精细化到进近的积冰预警。

### 4.2 颠簸

分三条独立通道，不合并成单一指数：

**① 理查森数 Ri（航路 CAT，主指标）**

```python
import numpy as np

def richardson_number(T, u, v, z, g=9.81):
    """T:°C数组(高度升序), u/v: m/s, z: 位势高度 m。返回相邻层间 Ri 数组"""
    theta = (np.array(T) + 273.15) * (1000 / P_LEVELS) ** 0.286  # P_LEVELS 对应同序压力值
    dz = np.diff(z)
    dtheta = np.diff(theta)
    N2 = (g / theta[:-1]) * dtheta / dz
    du, dv = np.diff(u), np.diff(v)
    shear2 = (du / dz) ** 2 + (dv / dz) ** 2
    return N2 / np.where(shear2 == 0, np.nan, shear2)

# Ri < 0.25  → K-H 不稳定，颠簸高概率
# 0.25–1.0   → 可能颠簸
# > 1.0      → 稳定
```

**② Ellrod 湍流指数 TI1/TI2（需水平梯度，单点算不出，靠周边网格差分）**

```python
def ellrod_ti(u_grid, v_grid, dx, dy, dz):
    """u_grid/v_grid: 3x3 或 5x5 水平网格在该层的 u/v 分量"""
    du_dx = np.gradient(u_grid, dx, axis=1)
    dv_dy = np.gradient(v_grid, dy, axis=0)
    du_dy = np.gradient(u_grid, dy, axis=0)
    dv_dx = np.gradient(v_grid, dx, axis=1)
    dsh = du_dy + dv_dx          # 剪切变形
    dst = du_dx - dv_dy          # 伸长变形
    deformation = np.sqrt(dsh**2 + dst**2)
    convergence = -(du_dx + dv_dy)
    vws = None  # 由垂直风切变模块传入，见 4.3
    ti1 = vws * deformation
    ti2 = vws * (deformation + convergence)
    return ti1, ti2
```

水平网格用 `latitude`/`longitude` 传逗号分隔的多坐标一次拿回（GFS025 ≈25km 网格，建议取 ZPJH 周边 ±0.25° 的 3×3 点阵）。

**③ 对流颠簸**

```python
def convective_turb_flag(cape, cin, lifted_index, vv_500):
    return (cape > 1000) and (cin > -50) and (lifted_index < -2) and (vv_500 < -0.5)
    # vv_500: 500hPa 垂直速度 Pa/s，负值代表上升运动
```

**④ 低空/地形颠簸**（嘎洒对流颠簸和地形机械湍流是主要矛盾，权重应高于航路 CAT）

```python
def low_level_turb_flag(gust_10m, blh, wind_dir_850, valley_axis_deg=205):
    """valley_axis_deg: 澜沧江河谷走向，需实地核实后校正"""
    angle_diff = abs((wind_dir_850 - valley_axis_deg + 180) % 360 - 180)
    cross_valley = angle_diff > 45  # 风向偏离河谷轴线超过45度，判定有效地形抬升分量
    return (gust_10m > 30) or (cross_valley and gust_10m > 20)
```

### 4.3 高空风切变

```python
def vertical_wind_shear(u1, v1, z1, u2, v2, z2):
    """矢量差，不能用风速标量差 —— 会漏掉纯转向切变"""
    du, dv, dz = u2 - u1, v2 - v1, z2 - z1
    return np.hypot(du, dv) / abs(dz)   # 单位 s^-1

# 阈值（业务惯用换算，需用本场 PIREP/QAR 回标校正）：
# 0.005 s^-1 ≈ 3 kt/1000ft  轻度
# 0.010 s^-1 ≈ 6 kt/1000ft  中度起点
# 0.015 s^-1 ≈ 9 kt/1000ft  重度
```

冬季副热带急流轴常压在 200 hPa 附近，`UPPER_LEVELS` 的 225/200/175 三层可以把急流上下切变面切出来。

---

## 五、ICON 补充调用（对流几何）

```python
ICON_BASE = "https://api.open-meteo.com/v1/dwd-icon"
icon_params = {
    "latitude": 21.9739, "longitude": 100.7601, "elevation": 553,
    "timezone": "Asia/Shanghai", "forecast_days": 3,
    "models": "icon_global",
    "hourly": "convective_cloud_base,convective_cloud_top,cape,"
              "freezing_level_height,cloud_cover,cloud_cover_low,"
              "cloud_cover_mid,cloud_cover_high,wind_gusts_10m",
}
```

用途：`convective_cloud_top` 直接给出绕飞所需的越顶高度，比从 CAPE 反推可靠。11 km 分辨率能把对流单体的水平范围勾勒得比 GFS025 更实。**不要**尝试把 ICON 的层结构拿去做 Ri 数或切变——层太稀疏（1000–200 hPa 只有 14 层），插值出来的梯度不可信。

---

## 六、ECMWF 趋势对照调用

```python
ECMWF_BASE = "https://api.open-meteo.com/v1/ecmwf"
ecmwf_params = {
    "latitude": 21.9739, "longitude": 100.7601, "elevation": 553,
    "timezone": "Asia/Shanghai", "forecast_days": 3,
    "models": "ecmwf_ifs025",   # HRES 9km 无高空层，等压面数据只来自 0.25 开放数据
    "hourly": "temperature_700hPa,temperature_500hPa,temperature_300hPa,"
              "wind_speed_700hPa,wind_speed_500hPa,wind_speed_300hPa,"
              "wind_direction_700hPa,wind_direction_500hPa,wind_direction_300hPa,"
              "relative_humidity_700hPa,relative_humidity_500hPa,relative_humidity_300hPa,"
              "cape,k_index,convective_inhibition",
}
```

只取 700/500/300 hPa 三个关键层做跨模式一致性检查：GFS 判定的积冰层或 CAT 层，若 ECMWF 700/500 hPa 温湿场趋势明显背离，应下调置信度，不直接采信。ECMWF 025 开放数据 3 小时步长（144h 后 6 小时），时间分辨率比 GFS 粗，不适合做主诊断的时间序列。

---

## 七、验证清单（部署前必须实测）

网络环境允许时，按顺序跑通以下四条，任何一条与预期不符都要回头改方案，不要假设文档正确：

```bash
BASE="https://api.open-meteo.com/v1/gfs?latitude=21.9739&longitude=100.7601&forecast_days=1"

# 1. GFS 25hPa 中间层是否真实返回非空数值
curl -s "$BASE&hourly=temperature_675hPa,temperature_575hPa,temperature_425hPa"

# 2. vertical_velocity 与高空层云量是否可用
curl -s "$BASE&hourly=vertical_velocity_500hPa,cloud_cover_500hPa"

# 3. ICON vertical_velocity（文档自相矛盾那条，本方案已判定弃用，此条用于最终确认）
curl -s "https://api.open-meteo.com/v1/dwd-icon?latitude=21.9739&longitude=100.7601&forecast_days=1&hourly=vertical_velocity_500hPa"

# 4. GFS seamless 是否真能拼接出 boundary_layer_height（GFS016 独有字段）
curl -s "$BASE&hourly=boundary_layer_height&models=ncep_gfs_seamless"

# 5. ICON 对流云顶/云底（本方案判定 Global 可用，需确认）
curl -s "https://api.open-meteo.com/v1/dwd-icon?latitude=21.9739&longitude=100.7601&forecast_days=1&hourly=convective_cloud_top,convective_cloud_base&models=icon_global"
```

---

## 八、已知限制

- **积冰诊断的物理天花板**：温湿代理，不含过冷液态水含量，无法达到 CIP/FIP 水平。嘎洒纬度低、0℃层高，积冰本身也不是运行主要矛盾。
- **切变/Ri 数阈值未本地化**：文中给的 kt/1000ft 换算是通用惯例，需要用 ZPJH 的 PIREP 或 QAR 数据回标，至少积累一个季度样本再调整分级。
- **Ellrod 需要水平梯度**，本方案用 GFS025（~25km）的 3×3 网格差分，分辨率对中小尺度地形扰动仍然偏粗。
- **河谷走向 `valley_axis_deg=205` 是占位值**，需要实地或地形图核实后修正，否则地形颠簸判据会系统性偏差。
- **ICON `vertical_velocity` 弃用是结构性推断**，不是实测结论，见第七节验证清单第 3 条。

---
