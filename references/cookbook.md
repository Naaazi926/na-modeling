# 配方手册与训练协议（cookbook）

> 目标：**看到任何产品草图/模型，都能判断它由哪些几何特征构成，并用 `model.json` 建出来；缺特征就补特征、留测试、写文档。**
> 本手册分五部分：① 原型 → 特征选型表；② 常用配方（含 v0.3 内部结构）；③ 能力边界（诚实清单）；④ 接新草图时的训练协议；⑤ 版本记录。

---

## 1. 原型 → 特征选型

拿到草图（M0 读图立据之后），先判断它属于哪类原型，再决定用哪些特征搭：

| 原型 | 典型产品 | 首选特征 | 备注 |
| --- | --- | --- | --- |
| 回转体为主 | 加湿器、保温杯、香薰机、圆形音箱/灯、旋钮、瓶盖 | `revolve` + `boolean_cut` + `knurl_ring`/`dial_mark` | 一条 `(r,z)` 轮廓就能定义整个外壳；先写主参数与派生表达式 |
| 方盒硬表面 | 充电器、电源盒、仪器、键盘、插座、小家电方机身 | `primitive box`/`extrude rounded_rect` + `boolean` + `fillet`/`round_radius` + `pattern` | 盒体圆角优先 `round_radius` 或 `rounded_rect`，少用逐边 `fillet` |
| 板件/挤出件 | 面板、支架、卡座、外壳剖面件、圆角盖板 | `extrude`（`rounded_rect`/`circle`/`ellipse`/通用段） | 拉伸方向要相对轮廓平面有法向分量 |
| 流线变截面 | 瓶体、手柄、曲面外壳、灯罩 | `loft`（多截面，`closed` 可选）+ `pipe` | 截面用 `circle`/`ellipse`/`rounded_rect`；放样后可布尔/阵列 |
| 管架/线缆 | 提手、挂架、把手、线缆、支架 | `pipe`（3D 轨道）+ `primitive cylinder/sphere` | `interp` 样条或折线；`cap: round/flat` |
| 球/椭球/圆环件 | 球形灯、椭圆音箱、密封圈、装饰环、按键帽 | `primitive sphere/ellipsoid/torus` | 椭球可给 `axis/x_hint` 定向 |
| 带内部结构 | 带电池仓/PCB/电机的小家电、充电器、电源盒、手持设备、仪器 | 外壳 `extrude`/`primitive box`/`cylinder` → `hollow`（开口壳 `shell` 或封闭腔 `cavity`）→ `screw_post`/`rib`（`union_to` 外壳）→ 内部件 `primitive`/`extrude` + `anchor` → `checks` | 见 2.10–2.11 与 `templates/model.internal.example.json` |
| 混合件 | 绝大多数真实产品 | 以上任意组合 + `boolean` + `pattern` | 按图层/材质分区，一个零件一个对象 |

**选型四问**：
1. 这个零件是「转出来的」「拉出来的」「放样出来的」还是「基本体拼出来的」？
2. 细节（孔/槽/凹台）能否用 `boolean` 从主体上做差，而不是从头画轮廓？
3. 同类重复/对称的零件能否用 `pattern` 一次生成（改一处全联动）？
4. 外壳要空腔还是内部有件？→ `hollow` 抽壳；螺丝柱/隔板用 `screw_post`/`rib` 并入外壳；内部件用 `anchor` 相对外壳 bbox 摆放，用 `checks` 校核间隙与干涉。

---

## 2. 常用配方（`model.json` 片段）

> 所有数字都可写参数名或表达式；完整字段见 `references/config-schema.md`。

### 2.1 圆角方盒机身
```json
{ "type": "primitive", "name": "Body", "layer": "01 Shell", "material": "M-01",
  "shape": "box", "center": [0, 0, "body_h / 2"], "size": ["body_w", "body_d", "body_h"],
  "round_radius": 2.5 }
```
- `round_radius` 取 ≤ 最短边 × 0.25；超出会在自检里直接报错，不会悄悄产出坏几何。

### 2.2 圆角面板 + 凹槽 + 嵌入面板
```json
{ "type": "extrude", "name": "Body_Shell", "layer": "01 Shell", "material": "M-01",
  "plane": { "origin": [0, 0, "base_h"], "u": [1, 0, 0], "v": [0, 1, 0] },
  "profile": { "shape": "rounded_rect", "width": 76, "height": 56, "radius": 8 },
  "vector": [0, 0, 44] },
{ "type": "boolean", "op": "cut", "target": "Body_Shell",
  "tools": [ { "shape": "box", "center": [-50, -29, 36], "size": [40, 8, 22] } ] },
{ "type": "primitive", "name": "Display_Plate", "layer": "04 Display", "material": "M-04",
  "shape": "box", "center": [-50, -26.5, 36], "size": [36, 3, 18], "round_radius": 0.5 }
```

### 2.3 按键栅格 / 环形孔位
```json
{ "type": "primitive", "name": "Knob_A", "layer": "02 Dark", "material": "M-02",
  "shape": "cylinder", "origin": [-22, -28, 30], "axis": [0, -1, 0], "radius": 2.6, "height": 5 },
{ "type": "pattern", "source": "Knob_A", "mode": "linear", "axis": [1, 0, 0],
  "step": 6, "count": 3, "name_pattern": "Knob_A_%02d" }
```
```json
{ "type": "pattern", "source": "Bolt_A", "mode": "circular", "center": [40, -22, "base_h"],
  "axis": [0, 0, 1], "count": 6, "angle_deg": 360, "name_pattern": "Bolt_A_%02d" }
```
- `count` 含源对象；`angle_deg < 360` 时步距 = `angle_deg / (count - 1)`。

### 2.4 对称件镜像
```json
{ "type": "pattern", "source": "Charm_Box", "mode": "mirror",
  "plane_origin": [0, 0, 0], "plane_normal": [1, 0, 0], "copy_name": "Charm_Box_Mirror" }
```
- 镜像后自动 `ensure_outward` 翻正，brep 与网格都适用。

### 2.5 把手/提手（圆管）
```json
{ "type": "pipe", "name": "Handle_Pipe", "layer": "02 Dark", "material": "M-02",
  "rail": [[-72, 0, 44], [-84, 0, 45], [-90, 0, 56], [-84, 0, 68], [-72, 0, 70]],
  "radius": 3.0, "interp": true, "cap": "round" }
```

### 2.6 瓶体/流线壳（多截面放样）
```json
{ "type": "loft", "name": "Loft_Vase", "layer": "05 Soft", "material": "M-05",
  "sections": [
    { "plane": { "origin": [40, -22, 10] }, "profile": { "shape": "circle", "radius": 8 } },
    { "plane": { "origin": [40, -22, 30] }, "profile": { "shape": "circle", "radius": 10 } },
    { "plane": { "origin": [40, -22, 52] }, "profile": { "shape": "circle", "radius": 6 } }
  ] }
```
- 想得到闭合的纺锤/橄榄形可加 `"closed": true`（端部允许约 0.02 mm 超调）。

### 2.7 布尔三连 + 消耗工具体
```json
{ "type": "primitive", "name": "Union_A", "layer": "01 Shell", "material": "M-01",
  "shape": "box", "center": [8, 28, 13], "size": [14, 10, 14], "round_radius": 2 },
{ "type": "primitive", "name": "Union_B", "layer": "01 Shell", "material": "M-01",
  "shape": "cylinder", "origin": [8, 28, 10], "axis": [0, 0, 1], "radius": 4.5, "height": 12 },
{ "type": "boolean", "op": "union", "target": "Union_A",
  "tools": [ { "ref": "Union_B" } ], "consume": true }
```
- `op: "cut"` 差集、`"union"` 并集、`"intersect"` 交集；`tools` 可直接内联 primitive 规格（无需 name/layer/material）。
- 并集/交集的工具体必须与目标有体积重叠；`consume: true` 把辅助对象从最终文档移除。

### 2.8 特殊外形件
```json
{ "type": "primitive", "name": "Top_Button", "layer": "03 Accent", "material": "M-03",
  "shape": "cone", "origin": [-36, 0, 54], "axis": [0, 0, 1],
  "r_bottom": 10, "r_top": 6, "height": 8 }
{ "type": "primitive", "name": "Speaker_Ellipsoid", "layer": "05 Soft", "material": "M-05",
  "shape": "ellipsoid", "center": [38, 8, 28], "radii": [20, 16, 18] }
{ "type": "primitive", "name": "Neck_Ring", "layer": "03 Accent", "material": "M-03",
  "shape": "torus", "center": [40, -22, 52], "axis": [0, 0, 1], "major_radius": 6.2, "minor_radius": 1.2 }
```
- `cone` 的 `r_top` 省略/为 0 即尖锥；`r_top > 0` 是圆台；`r_top == r_bottom` 等价圆柱。

### 2.9 非盒体/少量边圆角
```json
{ "type": "fillet", "target": "Charm_Box", "radius": 2.0, "edges": "all" }
```
- `edges` 可给边索引数组（`[0, 2, 5]`）；失败或结果异常会抛明确错误。

### 2.10 内部结构生成：抽壳 + 螺丝柱 + 加强筋/隔板（v0.3）

```json
{ "type": "extrude", "name": "Body", "layer": "01 Shell", "material": "M-01",
  "plane": { "origin": [0, 0, 0] },
  "profile": { "shape": "rounded_rect", "width": "body_w", "height": "body_d", "radius": "corner_r" },
  "vector": [0, 0, "body_h"] },
{ "type": "hollow", "target": "Body", "mode": "shell", "open": "top", "thickness": "wall_t" },

{ "type": "screw_post", "union_to": "Body",
  "anchor": { "on": "Body", "at": "xmin-ymin-zmin", "offset": ["post_inset", "post_inset", "wall_t - 0.5"] },
  "axis": [0, 0, 1], "height": "post_h", "r_outer": "post_r",
  "r_pilot": "post_pilot_r", "pilot_depth": "post_pilot_depth", "r_base": "post_base_r", "base_height": "post_base_h" },

{ "type": "rib", "union_to": "Body",
  "anchor": { "on": "Body", "at": "xmin-center-zmin", "offset": ["wall_t - 0.5", "gusset_y", "wall_t - 0.5"] },
  "length_dir": [1, 0, 0], "height_dir": [0, 0, 1],
  "length": "gusset_len", "height": "gusset_h", "height_end": 0, "thickness": "rib_t" },

{ "type": "rib", "union_to": "Body",
  "anchor": { "on": "Body", "at": "center-ymin-zmin", "offset": ["partition_x", "wall_t - 0.5", "wall_t - 0.5"] },
  "length_dir": [0, 1, 0], "height_dir": [0, 0, 1],
  "length": "body_d - 2 * wall_t + 1.0", "height": "partition_h", "height_end": "partition_h", "thickness": "rib_t" }
```
- **抽壳选型**：要能看到内部（开口壳）→ `hollow` `mode:"shell"`, `open:"top"|"bottom"`；要封闭内腔（实心外壳藏空腔）→ `mode:"cavity"`, `open:"none"`（`primitive box/cylinder/sphere/ellipsoid/torus` 或法向 `extrude rounded_rect/circle/ellipse`；圆角盒内圆角自动 = r−壁厚）。
- **螺丝柱**：`height` 自底面起算；`pilot_depth >= height` 通孔，小于则顶面向下的盲孔；`r_base/base_height` 为底法兰。用 `anchor` 放在内底面上并**下埋 0.5 mm**（`wall_t - 0.5`）再 `union_to`，并集才稳。
- **加强筋/隔板**：`height_end: 0` 三角筋；`0<height_end<height` 梯形；`height_end == height` 矩形隔墙。根部嵌入底面/侧壁 0.5 mm 再 `union_to`。
- 不需要并入外壳时：给 `name/layer/material`、去掉 `union_to`，即为独立内部件（便于在 Na渲染 里给不同材质/半透明展示）。

### 2.11 内部件摆放（`anchor`）与校核（`checks`）（v0.3）

```json
{ "type": "primitive", "name": "PCB", "layer": "05 PCB", "material": "M-05",
  "shape": "box", "size": ["pcb_w", "pcb_d", "pcb_t"],
  "anchor": { "on": "Body", "at": "xmin-ymin-zmin",
              "offset": ["wall_t + 3 + pcb_w / 2", "wall_t + 14 + pcb_d / 2", "wall_t + 6 + pcb_t / 2"] } },

{ "type": "primitive", "name": "Battery", "layer": "06 Battery", "material": "M-06",
  "shape": "cylinder", "axis": [0, 1, 0], "radius": "battery_r", "height": "battery_len",
  "anchor": { "on": "Body", "at": "xmax-ymin-zmin",
              "offset": ["battery_x - body_w / 2", "wall_t + 2", "wall_t + 1.5 + battery_r"] } }
```
```json
"checks": [
  { "name": "pcb_inside_body", "type": "bbox_inside", "inner": "PCB", "outer": "Body", "min_clearance": 1.5 },
  { "name": "battery_no_overlap_shell", "type": "no_overlap", "a": "Battery", "b": "Body" },
  { "name": "battery_pcb_gap_x", "type": "gap", "a": "Battery", "b": "PCB", "axis": "x", "min": 4.0 }
]
```
- **摆放口诀**：先锚 `Body` 的角/底（`xmin-ymin-zmin` = 外 bbox 最小角），offset 里加壁厚到内腔，再按半尺寸/半径推到中心；换外壳尺寸时内部件跟随。
- **盒/球/椭球**：`anchor` 设定 `center`（中心）；**圆柱/圆锥**：`anchor` 设定 `origin`（底面中心），水平圆柱（`axis:[0,1,0]`）的半径在 z 向上下各占 `r`，底面中心 z 要等于"离地间隙 + r"，别把 `origin` 当最低点。
- `checks` 三种：`bbox_inside`（在外框内且六面留 ≥ `min_clearance`）、`gap`（两 bbox 沿某轴分离 ≥ `min`，负值=重叠）、`no_overlap`（布尔交集体积 ≤ `tol_mm3`，抓真实穿插）。
- 内部件按用途分图层/材质（`05 PCB`/`06 Battery`/`07 Motor`），Na渲染 可直接分区上色或做半透明剖视；完整可跑样例见 `templates/model.internal.example.json`。

---

## 3. 能力边界（v0.3，诚实清单）

**已经能做**：
- 外观：回转体、定向基本体（盒/圆柱/圆台/锥/球/椭球/圆环）、任意平面闭合轮廓拉伸、多截面放样（含闭合）、等径圆管、布尔 cut/union/intersect、滚动球圆角（整件或选边）、线性/圆周/镜像阵列、滚花圈、表盘指示条。
- 内部结构：`hollow` 抽壳（开口壳 `shell`；`primitive box/cylinder/sphere/ellipsoid/torus` 与法向 `extrude rounded_rect/circle/ellipse` 的封闭内腔 `cavity`）；`screw_post` 螺丝柱/安装柱（底法兰、直底孔/通孔）；`rib` 加强筋（三角/梯形）与矩形隔板；`union_to` 并入外壳；`anchor` 按外壳 bbox 定位内部件；`checks` 做 bbox 内缩、轴向间隙、实体干涉校核并接入 `ok/problems`。

**还不能自动做（需后续版本或手工/其它工具）**：
- 任意自由曲面的通用抽壳/偏置（`hollow shell` 依赖 Rhino `CreateShell`，只验证了 box/圆柱/圆角矩形挤出等规整件；`cavity` 仅支持上面列出的规则件 + 绕轴/回转体请直接在 `(r,z)` 轮廓里画内外壁）。
- 螺纹（螺丝柱底孔是光孔）、卡扣/卡槽自动生成、拔模斜度、真实滚花齿形（滚花为几何近似网格）。
- 复杂自由曲面补面（G2 过渡、NURBS 手工调面）、SubD/有机雕塑/软体/布料。
- 对任意曲面边链的变半径圆角、面-面混接（rolling-ball 之外）。
- 工程级公差链、装配运动/爆炸图/运动仿真、电气/结构 BOM、PCB 走线/元件级细节。
- `checks` 是几何级 bbox + 布尔干涉检查：`bbox_inside`/`gap` 以 bbox 计，不识别圆角/曲面轮廓间隙；`no_overlap` 需 brep、共面贴合可能不稳（留 ≥0.2 mm 间隙）。

> 遇到边界外的草图，如实说明哪部分能用现有特征近似（拆成基本体组合）、哪部分必须手工，并把缺口记入训练清单。

---

## 4. 接新草图时的训练协议

每当用户发来新的草图/模型，按以下循环执行：

1. **M0 读图立据**：裁剪 → 定锚点 `[作者决定] mm` → 量轮廓与关键特征 → 写读图档案（两源不一致都记录）。
2. **原型分类**：对照第 1 节判断原型与所需特征，列一张「对象 → 特征 → 参数」草案；标出哪些现有特征不够用。
3. **试建与验证**：在纯 ASCII 工作目录写 `model.json` 跑 `nm_model.py`，验收 `ok=true / problems=[]`；再走 M3 出图、M4 轮廓对比、M5 交付（`Na建模/case-XX-<名称>/`）。
4. **补特征（若缺）**：在 `nm_rhino_lib.py` 加 builder（先用最小 probe 在 Rhino 里验证 RhinoCommon 调用）→ `nm_model.py` 加 dispatch → 更新 `templates/model.general.example.json` 或 `model.coverage.example.json`（或新增专用模板，如 v0.3 的 `model.internal.example.json`）覆盖新特征 → 把 API 坑写进 `gotchas.md`、字段写进 `config-schema.md`、配方写进本文件。
5. **回归**：四个模板（`model.example` / `model.general.example` / `model.coverage.example` / `model.internal.example`）全部 `ok=true`；旧案例 `model.json` 重跑，对象名/体积/bbox/面数与原结果逐项一致；`py_compile` 全过；新改的校核项要做一次故意违规的负向测试，确认会 `ok=false`、退出码 1。
6. **记录与边界**：README 版本记录写清新增特征、验证数据与仍不支持的形态；对用户如实说明能力边界。
7. **交付**：提交推送技能仓库，并同步已安装副本 `~/.config/opencode/skills/na-modeling`；中文回复列出新特征、案例指标与下一步可训练方向。

---

## 5. 版本记录

| 版本 | 内容 | 验证 |
| --- | --- | --- |
| v0.1 | 回转体流水线：`revolve` / `boolean_cut`（圆柱）/ `knurl_ring` / `dial_mark` / `note`；读图→建模→出图→对比→对比板；安装为 OpenCode 技能 | Case-01 胶囊加湿器：5 对象，IoU 0.9907，宽度 RMSE 0.371 mm；模板 5 对象 |
| v0.2 | 通用几何内核：`primitive`（7 形态）/ `extrude` / `loft` / `pipe` / `boolean`（cut/union/intersect + consume）/ `fillet` / `pattern`（linear/circular/mirror）；`boolean_cut` 支持任意 primitive 刀具；新增 general（22 对象）与 coverage 回归模板 | 三模板全过；Case-01 回归 5 对象体积/bbox/面数逐项一致；`py_compile` 全过 |
| v0.3 | 内部结构：`hollow`（shell 开口壳 / cavity 封闭内腔）、`screw_post`、`rib`（筋/隔板）、`anchor` 相对定位（primitive/extrude/screw_post/rib）、`checks`（bbox_inside / gap / no_overlap）；新增 `model.internal.example.json`；coverage 扩到 21 对象覆盖内腔/盲孔/通孔/法兰/梯形筋/锚定挤出等分支 | 四模板全过；internal 4 对象 8/8 校核通过；负向测试（电池下移 3 mm）校验出 2 项失败（干涉 511.05 mm³）且退出码 1；Case-01 回归与 v0.1 逐项一致；`py_compile` 全过 |
