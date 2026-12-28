# 配方手册与训练协议（cookbook）

> 目标：**看到任何产品草图/模型，都能判断它由哪些几何特征构成，并用 `model.json` 建出来；缺特征就补特征、留测试、写文档。**
> 本手册分四部分：① 原型 → 特征选型表；② 常用配方；③ 能力边界（诚实清单）；④ 接新草图时的训练协议。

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
| 混合件 | 绝大多数真实产品 | 以上任意组合 + `boolean` + `pattern` | 按图层/材质分区，一个零件一个对象 |

**选型三问**：
1. 这个零件是「转出来的」「拉出来的」「放样出来的」还是「基本体拼出来的」？
2. 细节（孔/槽/凹台）能否用 `boolean` 从主体上做差，而不是从头画轮廓？
3. 同类重复/对称的零件能否用 `pattern` 一次生成（改一处全联动）？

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

---

## 3. 能力边界（v0.2，诚实清单）

**已经能做**：回转体、定向基本体（盒/圆柱/圆台/锥/球/椭球/圆环）、任意平面闭合轮廓拉伸、多截面放样（含闭合）、等径圆管、圆柱/基本体开孔、布尔 cut/union/intersect、滚动球圆角（整件或选边）、线性/圆周/镜像阵列、滚花圈、表盘指示条。

**还不能自动做（需后续版本或手工/其它工具）**：
- 非轴对称薄壳/抽壳（`Shell`/offset 内腔）：当前只有回转体轮廓可自然画出内壁；方盒/自由曲面内腔尚无通用 `hollow` 特征。
- 拔模斜度、螺纹、真实齿形（滚花为几何近似网格；螺纹未建）。
- 复杂自由曲面补面（G2 过渡、NURBS 手工调面）、SubD/有机雕塑/软体/布料。
- 对任意曲面边链的变半径圆角、面-面混接（rolling-ball 之外）。
- 内部结构（内部件摆放、螺丝柱/筋/隔板等结构性特征的约束与校核）——见下一版更新。
- 工程级公差、装配运动/干涉仿真、内部电路/结构 BOM。

> 遇到边界外的草图，如实说明哪部分能用现有特征近似（拆成基本体组合）、哪部分必须手工，并把缺口记入训练清单。

---

## 4. 接新草图时的训练协议

每当用户发来新的草图/模型，按以下循环执行：

1. **M0 读图立据**：裁剪 → 定锚点 `[作者决定] mm` → 量轮廓与关键特征 → 写读图档案（两源不一致都记录）。
2. **原型分类**：对照第 1 节判断原型与所需特征，列一张「对象 → 特征 → 参数」草案；标出哪些现有特征不够用。
3. **试建与验证**：在纯 ASCII 工作目录写 `model.json` 跑 `nm_model.py`，验收 `ok=true / problems=[]`；再走 M3 出图、M4 轮廓对比、M5 交付（`Na建模/case-XX-<名称>/`）。
4. **补特征（若缺）**：在 `nm_rhino_lib.py` 加 builder（先用最小 probe 在 Rhino 里验证 RhinoCommon 调用）→ `nm_model.py` 加 dispatch → 更新 `templates/model.general.example.json` 或 `model.coverage.example.json`（或新增专用模板）覆盖新特征 → 把 API 坑写进 `gotchas.md`、字段写进 `config-schema.md`、配方写进本文件。
5. **回归**：三个模板（`model.example` / `model.general.example` / `model.coverage.example`）全部 `ok=true`；旧案例 `model.json` 重跑，对象名/体积/bbox 与原结果逐项一致；`py_compile` 全过。
6. **记录与边界**：README 版本记录写清新增特征、验证数据与仍不支持的形态；对用户如实说明能力边界。
7. **交付**：提交推送技能仓库，并同步已安装副本 `~/.config/opencode/skills/na-modeling`；中文回复列出新特征、案例指标与下一步可训练方向。

---

## 5. 版本记录

| 版本 | 内容 | 验证 |
| --- | --- | --- |
| v0.1 | 回转体流水线：`revolve` / `boolean_cut`（圆柱）/ `knurl_ring` / `dial_mark` / `note`；读图→建模→出图→对比→对比板；安装为 OpenCode 技能 | Case-01 胶囊加湿器：5 对象，IoU 0.9907，宽度 RMSE 0.371 mm；模板 5 对象 |
| v0.2 | 通用几何内核：`primitive`（7 形态）/ `extrude` / `loft` / `pipe` / `boolean`（cut/union/intersect + consume）/ `fillet` / `pattern`（linear/circular/mirror）；`boolean_cut` 支持任意 primitive 刀具；新增 general（22 对象）与 coverage（13 对象）回归模板 | 三模板全过；Case-01 回归 5 对象体积/bbox/面数逐项一致；`py_compile` 全过 |
