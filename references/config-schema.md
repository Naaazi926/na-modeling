# 配置字段说明（config schema）

所有 JSON 均为 UTF-8（带不带 BOM 都可，Rhino 侧脚本用 `utf-8-sig`/`codecs` 读取；建议无 BOM）。路径用正斜杠 `/`。以 `_` 开头的键是注释，不参与计算。**`work_dir` / `out_dir` 必须是纯 ASCII 路径**。

---

## 1. `model.json` — 参数化特征树（`nm_model.py`）

### 顶层

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | — | ASCII 工作目录（必填）；写 `model_out.3dm`、`model.glb`、`model_report.json`、`nm_model_log.txt`、`nm_model_done.txt` |
| `out_3dm` | string | `model_out.3dm` | 输出 3dm 文件名（位于 `work_dir`） |
| `export_glb` | bool | `true` | 是否导出 GLB |
| `glb_name` | string | `model.glb` | GLB 文件名（位于 `work_dir`） |
| `tolerance` | float | `0.01` | 建模/合并/布尔容差（mm） |
| `params` | object | — | 有序「参数名 → 数字或表达式字符串」；表达式可用前序参数 + `sqrt sin cos tan asin acos atan atan2 radians degrees pi abs min max pow round` |
| `layers` | array | — | `[{"name": "01 Body Cream", "hex": "#EBE3D3"}, …]` 图层（= 渲染分区）；对象所在图层的颜色即对象显示色 |
| `materials` | object | — | `{"M-01": {"name": "M-01 Cream Matte", "hex": "#E9E2D2", "roughness": 0.56, "metallic": 0.0}, …}`；生成同名 RenderMaterial 并挂到对象；**`M-0x` 命名可直接被 Na渲染 的 `look.json` 按 key 对应** |
| `features` | array | — | 特征列表，按顺序执行（见下） |
| `checks` | array | — | 可选，装配/内部布局校核（见 1.17）：`bbox_inside` / `gap` / `no_overlap`；任一失败写入 `problems` 并使 `ok=false` |
| `expected` | object | — | 自检断言：`objects`（对象名清单）、`bbox_min`、`bbox_max`、`bbox_tol`（默认 0.5 mm）；不满足写入 `problems` 并使 `ok=false` |

### 特征类型

| `type` | 用途 | 一句话选型 |
| --- | --- | --- |
| `revolve` | 平面 `(r,z)` 轮廓绕轴旋转成闭合实体 | 杯/盖/盘/旋钮/圆角壳体等回转件；可带 `frame` 换轴 |
| `primitive` | 基本体：`box`(±圆角)/`cylinder`/`cone`/`frustum`/`sphere`/`ellipsoid`/`torus` | 方盒机身、圆柱、圆台、球/椭球、圆环；最快最稳 |
| `extrude` | 平面闭合轮廓拉伸成棱柱/板件 | 圆角矩形面板、跑道形、任意 2D 轮廓；可定向 |
| `loft` | 多截面放样并封盖 | 瓶体/流线外壳/变截面手柄 |
| `pipe` | 沿 3D 轨道的等径圆管 | 把手、提手、线缆、圆管件 |
| `boolean_cut` | 目标与若干刀具做差（兼容旧写法） | 开孔/开座/开槽；刀具可用任意 primitive |
| `boolean` | 通用布尔 `cut`/`union`/`intersect`（可 consume 工具体） | 凹槽、合并、交集裁形 |
| `fillet` | 对已有 brep 的边做 rolling-ball 圆角 | 非盒体/少量边；盒体优先 `round_radius` |
| `pattern` | 线性/圆周/镜像复制 | 按键栅格、环形孔位、对称件 |
| `knurl_ring` | 直纹滚花闭合四边形网格环 | 滚花旋钮 |
| `dial_mark` | 表盘定向薄盒标记 | 指示条/刻度线 |
| `hollow` | 抽壳/内腔：`shell`（开口壳体，删面抽壳）或 `cavity`（封闭内腔，多壳 brep） | 外壳内腔、方盒/圆柱机身、封闭空腔 |
| `screw_post` | 螺丝柱/安装柱（可带底法兰、盲孔/通孔），可 `union_to` 并入目标 | 内部安装柱、定位柱、螺柱 |
| `rib` | 加强筋/隔板（三角筋、梯形筋、矩形隔墙），可 `union_to` 并入目标 | 加强筋、电池仓隔板、加强墙 |
| `note` | 仅写日志 | 设计备注 |

> **布局辅助**：`primitive` 与 `extrude` 可用 `anchor`（见 1.16）按另一对象的 bbox 锚点摆放；`screw_post` / `rib` 同样支持 `anchor` 代替 `origin`。
> 模板：`templates/model.general.example.json`（22 对象，覆盖全部 v0.2 特征）、`templates/model.coverage.example.json`（21 对象，边界分支）、`templates/model.internal.example.json`（4 对象 + 8 项校核，内部结构演示）。

#### 1.1 `revolve` — 平面轮廓绕轴旋转成闭合实体

```json
{ "type": "revolve", "name": "Dome_Cream", "layer": "01 Body Cream", "material": "M-01",
  "frame": { "origin": [0, "-knob_r", "knob_z"], "z": [0, "-knob_sphi", "-knob_cphi"] },
  "profile": { "start": [0.0, "z_bore_bottom"], "segments": [ … ] } }
```

- 轮廓在 **XZ 平面（y=0）** 定义，坐标 `[r, z]`，每个数字都可写表达式；先绕**世界 Z 轴**旋转，`frame` 存在时再把实体刚体变换到局部坐标系
  （`origin`：局部原点世界坐标；`z`：局部 +Z 的世界方向向量，不必归一化）。`frame` 省略 = 世界 Z 轴、原点 (0,0,0)。
- 轮廓必须**闭合**（首尾相接；起点与末段终点重合或容差内可 `MakeClosed`）。贴在 r=0 轴上的边旋转后自动收口。
- `segments[]`（依次连接，每段起点 = 上段终点）：

| `type` | 字段 | 说明 |
| --- | --- | --- |
| `line` | `to: [r,z]` | 直线 |
| `arc` | `to: [r,z]`, `bulge` | 圆弧。`bulge = tan(θ/4)`，θ 为包含角（正 = 沿 r→z 逆时针凸）；半圆 1.0，90° 圆角 `±0.41421356` |
| `interp` | `pts: [[r,z], …]`（可不含起点），`degree`(默认 3) | 通过点列表的三次 NURBS（`NurbsCurve.Create(False, degree, pts)`）；用于肩部/自由过渡 |
| `ellipse` | `center: [r0,z0]`, `radii: [a,b]`, `t0`, `t1`（度）, `n`(默认 24) | 从当前点沿椭圆 `r=r0+a·cos t, z=z0+b·sin t` 采样 `t0→t1` 共 n 段，再以三次 NURBS 穿过采样点（平滑无折面）。当前点须在椭圆上 |

> 典型用法：`start` 在轴线上 → … → 最后一段 `line` 回到 `start`；圆弧方向不对时翻 `bulge` 符号；椭圆方向随 `t0/t1` 增减。

#### 1.2 `boolean_cut` — 圆柱布尔差（在曲面上开孔/开座）

```json
{ "type": "boolean_cut", "target": "Body_Aluminum", "cutters": [
  { "shape": "cylinder", "origin": [0, "-(knob_r + 0.6*knob_sphi)", "knob_z - 0.6*knob_cphi"],
    "axis": [0, "knob_sphi", "knob_cphi"], "radius": "r_pocket", "height": "pocket_depth + 0.6" } ] }
```

- `target`：已有 brep 对象名（必须已由前面的 `revolve`/`dial_mark` 生成）；结果替换该对象几何，名称/图层/材质不变。
- 默认 `shape: "cylinder"`：`origin` 底面中心，沿 `axis` 方向延伸 `height`，半径 `radius`。**起点放在目标表面之外 0.5–1 mm、高度 = 外伸量 + 切入深度**，可避免共面布尔失败。
- `cutters[]` 也可以是任意 `primitive` 规格（`box` / `cone` / `sphere` / `ellipsoid` / `torus`，字段同 1.5）；更通用的多重布尔/并集/交集用 `boolean`（1.9）。布尔失败会抛错。

#### 1.3 `knurl_ring` — 直纹滚花圈（闭合四边形网格环）

```json
{ "type": "knurl_ring", "name": "Knob_Knurl", "layer": "03 Knob", "material": "M-02",
  "origin": [0, "-knob_r", "knob_z"], "axis": [0, "-knob_sphi", "-knob_cphi"],
  "t0": "knurl_t0", "t1": "knurl_t1", "r_out": "knurl_rout", "r_root": "knurl_rroot", "r_inner": "knurl_rin",
  "flutes": "flutes", "land_frac": 0.42, "ramp_frac": 0.17, "end_chamfer": 0.07 }
```

- `origin`/`axis`：环中心线与轴向（同旋钮法线）；`t0..t1` 为沿轴向的起止位置（相对 origin）。
- 每齿 4 个角度采样点：齿顶平台 `land_frac`（占齿距比例）、斜坡 `ramp_frac`、齿根；半径在 `r_out`（齿顶）与 `r_root`（齿根）间变化；内壁半径 `r_inner`。
- 闭合环：外壁 + 顶/底环面 + 内壁；`end_chamfer` 在两端外缘做 0.09 宽的倒角。网格 `IsClosed=true`，体积用有符号体积校验（应 >0 且合理）。
- 齿数 `flutes` 整数（表达式可）。要「竖纹」→ 轴 = 旋钮法线；要「端面径向纹」不适用（另建特征）。

#### 1.4 `dial_mark` — 刻度/指示条（定向薄盒）

```json
{ "type": "dial_mark", "name": "Knob_Indicator", "layer": "04 Details", "material": "M-04",
  "origin": [0, "-knob_r", "knob_z"], "axis": [0, "-knob_sphi", "-knob_cphi"],
  "r0": "ind_r0", "r1": "ind_r1", "angle_deg": 0.0, "width": "ind_w", "t0": "ind_t0", "t1": "ind_t1" }
```

- 在垂直于 `axis` 的「表盘」上：`angle_deg = 0` 指向世界 +Z 在表盘面上的投影（12 点位），**顺时针为正**；`r0→r1` 沿该方向；`width` 为横向宽度；`t0→t1` 沿 `axis`（相对 `origin`）的起止。
- 生成闭合 6 面 brep。`t0` 取 `t_front - 0.02` 让标记略微嵌入盘面避免浮空。

#### 1.5 `primitive` — 基本体（box / cylinder / cone / sphere / ellipsoid / torus）

```json
{ "type": "primitive", "name": "Base_Box", "layer": "01 Shell", "material": "M-01",
  "shape": "box", "center": [0, 0, "base_h / 2"], "size": [160, 80, 10], "round_radius": 2.5 }
{ "type": "primitive", "name": "Lid", "layer": "01 Shell", "material": "M-01",
  "shape": "ellipsoid", "center": [0, 0, 40], "radii": [20, 16, 14] }
```

需要 `name/layer/material`。所有数值字段都可以写表达式。方向用可选 `axis`（局部 +Z，默认世界 Z）+ `x_hint`（局部 +X 提示，默认 [1,0,0]）。

| `shape` | 字段 | 说明 |
| --- | --- | --- |
| `box` | `center`(默认 [0,0,0])、`size: [dx,dy,dz]`（全尺寸）、`round_radius`(默认 0)、可选 `axis/x_hint` | 以 `center` 为中心的定向盒；`round_radius>0` 时对所有边做 rolling-ball 圆角（要求结果闭合且 bbox 不异常，否则报错 `fillet produced a non-solid result` / `changed bbox unexpectedly`；建议圆角半径 ≤ 最短边 × 0.25 且 < 最短边的一半，超限请改用 `extrude` + `rounded_rect`） |
| `cylinder` | `origin`(底面中心，默认 0)、`axis`(默认 [0,0,1])、`radius`、`height` | 沿 `axis` 从 `origin` 拉伸 `height` |
| `cone` / `frustum` | `origin`、`axis`、`r_bottom`、`r_top`(默认 0=尖锥)、`height` | 圆台/圆锥/等价圆柱 |
| `sphere` | `center`、`radius` | 球 |
| `ellipsoid` | `center`、`radii: [rx,ry,rz]`、可选 `axis/x_hint` | 椭球；r 为局部三轴半轴 |
| `torus` | `center`、`axis`、`major_radius`（或 `radius`）、`minor_radius` | 圆环；major 为环中心线半径，minor 为管半径 |

#### 1.6 `extrude` — 平面闭合轮廓拉伸

```json
{ "type": "extrude", "name": "Body_Shell", "layer": "01 Shell", "material": "M-01",
  "plane": { "origin": [0, 0, "base_h"], "u": [1, 0, 0], "v": [0, 1, 0] },
  "profile": { "shape": "rounded_rect", "width": 76, "height": 56, "radius": 8, "center": [-36, 0] },
  "vector": [0, 0, 44] }
```

- `plane`：`origin`（默认 [0,0,0]）、`u`、`v`（默认 [1,0,0]/[0,1,0]，表达式可）；正交化后法向 = u×v。省略 = 世界 XY 平面。
- `profile`（闭合二维轮廓，坐标为平面内的 `[u,v]`）：
  - `{"shape":"rounded_rect", "width":w, "height":h, "radius":r, "center":[cu,cv]}` → 四角圆角矩形（r 自动夹到 min(w,h)/2−ε）
  - `{"shape":"circle", "radius":r, "center":[cu,cv]}`
  - `{"shape":"ellipse", "radii":[ru,rv], "center":[cu,cv]}`
  - 或通用 `{"start":[u,v], "segments":[line/arc+bulge/interp/ellipse …]}`（与 revolve 轮廓同一语法）
- `vector` 必须相对平面有法向分量（如 XY 平面沿 Z 拉伸；沿 X 拉伸则把轮廓放在 YZ 平面）。若向量落在轮廓平面内，Rhino 会生成零厚度的平面片，被自检报 `not closed/solid`。
- 拉伸：`vector:[dx,dy,dz]` 直接给向量；或给 `height`（沿平面法向，或再给 `dir` 指定方向）。结果为两端封盖的闭合实体。

#### 1.7 `loft` — 多截面放样

```json
{ "type": "loft", "name": "Loft_Vase", "layer": "05 Soft", "material": "M-05",
  "sections": [
    { "plane": { "origin": [40, -22, 10], "u": [1,0,0], "v": [0,1,0] }, "profile": { "shape": "circle", "radius": 8 } },
    { "plane": { "origin": [40, -22, 30] }, "profile": { "shape": "circle", "radius": 10 } },
    { "plane": { "origin": [40, -22, 52] }, "profile": { "shape": "circle", "radius": 6 } } ],
  "closed": false, "loft_type": "normal" }
```

- 每节 `plane`（可省略 u/v 用默认）+ `profile`（同 1.6 全部轮廓形态）；至少 2 节。
- `closed: true` → 放样方向首尾闭合（如 2 个圆可成纺锤/球状）；默认 false。
- `loft_type`: `normal`（默认）/`loose`/`tight`/`straight`。结果取最大的一块并自动封盖平面端（`CapPlanarHoles`），要求闭合固体。
- `closed: true` 时端部为闭合光顺过渡，可能略微超出首末截面（实测 0–24 mm 截面在端部超调 ≈0.02 mm）；需要精确端面高度时用 `closed: false`。

#### 1.8 `pipe` — 圆管（把手/线缆/提手）

```json
{ "type": "pipe", "name": "Handle_Pipe", "layer": "02 Dark", "material": "M-02",
  "rail": [[-72,0,44], [-84,0,45], [-90,0,56], [-84,0,68], [-72,0,70]],
  "radius": 3.0, "interp": true, "cap": "round" }
```

- `rail`：≥2 个 3D 点；`interp: true`（默认，≥3 点用三次插值样条）或 `false`（折线）。
- `radius` 常数；`cap`: `round`（默认）/`flat`/`none`。`round`/`flat` 生成闭合实体，`none` 两端开口（无法通过闭合验收）。
- Rhino 9 可用签名：`Brep.CreatePipe(rail, radius, False, PipeCapMode, True, tol, 1°)`。

#### 1.9 `boolean` — 通用布尔（cut / union / intersect）

```json
{ "type": "boolean", "op": "union", "target": "Union_A",
  "tools": [ { "ref": "Union_B" } ], "consume": true }
{ "type": "boolean", "op": "cut", "target": "Body_Shell",
  "tools": [ { "shape": "box", "center": [-50,-29,36], "size": [40,8,22] } ] }
```

- `op`: `cut`（差）/`union`（并）/`intersect`（交）。`target` 必须是已有 brep 对象；结果替换 target 几何，保留名称/图层/材质。
- `tools[]`：`{"ref":"ObjectName"}`（取已有对象副本参与运算）或一条 `primitive` 规格（`shape` + 对应字段，见 1.5；无需 layer/material/name）。
- `consume: true`：运算成功后把 `ref` 引用的辅助对象从最终文档移除（例如临时工具体）；默认 false。
- 失败时报 `boolean <op> failed for <target>`；保证工具体与目标**有体积重叠**且无共面贴合。`union`/`intersect` 若工具体与目标完全不相交，Rhino 可能返回多块，库只保留体积最大的一块——并集件务必保证重叠。
- 所有工具都直接由 `primitive`/`revolve` 等生成的**闭合 brep**；`cut` 多刀具可一次给多个。

#### 1.10 `fillet` — 圆角（对已有 brep 的边）

```json
{ "type": "fillet", "target": "Charm_Box", "radius": 2.0, "edges": "all" }
```

- `edges`: `"all"`（默认，全部边）或边索引数组 `[0,2,5]`；`radius` 常数。
- 用 Rhino rolling-ball fillet；库会校验结果闭合、体积>0、bbox 与原件差 ≤1 mm，否则抛明确错误（`fillet failed` / `non-solid result` / `changed bbox unexpectedly`）。
- **盒体圆角优先用 `primitive.box.round_radius` 或 `extrude` + `rounded_rect`**（更稳）；`fillet` 适合非盒体（如异形/布尔后）或需要的少量边。

#### 1.11 `pattern` — 阵列 / 镜像

```json
{ "type": "pattern", "source": "Knob_A", "mode": "linear", "axis": [1,0,0], "step": 6.0, "count": 3, "name_pattern": "Knob_A_%02d" }
{ "type": "pattern", "source": "Bolt_A", "mode": "circular", "center": [40,-22,"base_h"], "axis": [0,0,1], "count": 6, "angle_deg": 360.0, "name_pattern": "Bolt_A_%02d" }
{ "type": "pattern", "source": "Charm_Box", "mode": "mirror", "plane_origin": [0,0,0], "plane_normal": [1,0,0], "copy_name": "Charm_Box_Mirror" }
```

- `source`：已有对象（brep 或 mesh 皆可）；副本继承 source 的图层/材质/颜色，几何复制后做变换；镜像副本自动翻转回外法向。
- `mode: "linear"`：`axis`(默认 [1,0,0])、`step`、`count`（**总数，含 source**）→ 生成第 2..count 份，名字用 `name_pattern`（`%` 格式化，默认 `<source>_%02d`）。
- `mode: "circular"`：`center`(默认 [0,0,0])、`axis`(默认 [0,0,1])、`count`（总数，含 source）、`angle_deg`(默认 360)。满 360° 时步距 = 360/count；不足 360° 时步距 = angle_deg/(count−1)（首尾落在起止角）。
- `mode: "mirror"`：`plane_origin`、`plane_normal` → 生成 1 个镜像副本，命名 `copy_name`（默认 `<source>_mirror`）。
- pattern 本身不产生同名对象；`name` 仅作日志标签。名字冲突会报错。

#### 1.12 `note` / `comment`

`{"type": "note", "text": "…"}`：仅写日志，不产生几何。

#### 1.13 `hollow` — 抽壳 / 内腔

```json
{ "type": "hollow", "target": "Body", "mode": "shell", "open": "top", "thickness": "wall_t" }
{ "type": "hollow", "target": "Cavity_Box", "mode": "cavity", "open": "none", "thickness": 2.5 }
```

- `target`：已有 brep 对象；结果原地替换（保留名字/图层/材质），要求结果 `IsSolid` 且体积 > 0。
- `thickness`：壁厚（mm / 表达式），必须 > 0 且小于内腔尺寸的一半。
- `open`：`"top"`（默认）/`"bottom"`/`[面索引]` → 删掉该面后抽壳（开口壳体）；`"none"` → 封闭内腔。
- `mode`：默认 `open=="none"` 时 `cavity`，否则 `shell`。
  - `shell`：`Brep.CreateShell(brep, facesToRemove, t, tol)`。至少删 1 个面（空数组会返回 None）；`top/bottom` 只找**平面且法向近 ±Z** 的面中 z 最大/最小者（圆角矩形挤出体、方盒已实测可行；圆柱顶/底也是平面，同理适用）。适合外轮廓开出内腔的壳体（开口杯/盒）。
  - `cavity`：解析内缩生成内腔 + 内外双壳合成一个 brep（`sealed_cavity_brep`，外法向 + 内翻壳）。**不是布尔差**：Rhino 的 `CreateBooleanDifference` 对完全嵌套的刀具返回空（见 gotchas）。当前支持：
    - `primitive`：`box`（含 `round_radius`，内圆角 = r−t，自动轴向）、`cylinder`、`sphere`、`ellipsoid`、`torus`（内管半径 = minor−t）；
    - `extrude`：法向拉伸的 `rounded_rect` / `circle` / `ellipse`。
    - 其余（任意 2D 轮廓、loft、revolve、锥台、已布尔/圆角修改过的目标）请用 `shell` 开口方式，或直接在轮廓里画出内壁（revolve 内外双轮廓）。
- 目标需保持创建时的「原始规格」（未经布尔/圆角/圆管等改写），否则 `cavity` 报错提示无法取内腔元数据。`shell` 不依赖原始规格。
- 封闭内腔体的 `IsSolid=true`、`volume = 外壳 − 内腔`、`faces = 外壳面数 + 内腔面数`；体积/bbox 断言照常。

#### 1.14 `screw_post` — 螺丝柱 / 安装柱

```json
{ "type": "screw_post", "name": "Post_A", "layer": "01 Shell", "material": "M-01",
  "anchor": { "on": "Body", "at": "xmin-ymin-zmin", "offset": ["wall_t - 0.5", "inset", "wall_t - 0.5"] },
  "axis": [0, 0, 1], "height": 11, "r_outer": 3.2,
  "r_pilot": 1.3, "pilot_depth": 9, "r_base": 4.8, "base_height": 1.8 }
{ "type": "screw_post", "union_to": "Body", "anchor": { "on": "Body", "at": "xmin-ymin-zmin", "offset": [8, 8, "wall_t - 0.5"] },
  "height": 11, "r_outer": 3.2, "r_pilot": 1.3, "pilot_depth": 9, "r_base": 4.8, "base_height": 1.8 }
```

- 由一条 `(r,z)` 闭合轮廓旋转成单个闭合 brep（无布尔，带法兰/盲孔/通孔都稳）。
- 位置：`origin`（底面中心）+ `axis`（生长方向，默认 [0,0,1]），**或** `anchor`（见 1.16；与 `origin` 二选一）。
- `height`、`r_outer` 必填且 > 0。
- `r_pilot` + `pilot_depth`：自**自由端（顶面）向下**的导向孔/螺丝底孔；`pilot_depth >= height` 为通孔，`r_pilot <= 0` 或 `pilot_depth <= 0` 为实心柱；要求 `r_pilot < r_outer`。底孔是直孔（无螺纹）。
- `r_base` + `base_height`：底部加宽法兰（`r_base > r_outer`，`base_height ≤ height`），否则忽略。
- `union_to`：可选目标对象名，构建后与目标做布尔并集（不会自动下移，需在 `origin` / `anchor.offset` 里把柱底嵌入目标 ≥0.3 mm，例如从内底面往下埋 0.5 mm，否则报 `union_to … failed`）；若同时给了 `name/layer/material`，柱体还会**另外保留**为独立对象；只写 `union_to` 不写 `name` 则只并入目标、不单独留件（推荐）。
- 独立对象必须给 `name/layer/material`；既无 `name` 又无 `union_to` 会报错。

#### 1.15 `rib` — 加强筋 / 隔板

```json
{ "type": "rib", "union_to": "Body", "anchor": { "on": "Body", "at": "xmin-center-zmin", "offset": ["wall_t - 0.5", 14, "wall_t - 0.5"] },
  "length_dir": [1, 0, 0], "height_dir": [0, 0, 1], "length": 14, "height": 14, "height_end": 0, "thickness": 1.6 }
{ "type": "rib", "name": "Divider", "layer": "01 Shell", "material": "M-01",
  "origin": [14, -28.5, 1.5], "length_dir": [0, 1, 0], "height_dir": [0, 0, 1],
  "length": 57, "height": 16, "height_end": 16, "thickness": 1.6 }
```

- 板状结构件：在由 `length_dir`（u，从起点向内的方向，默认 [1,0,0]）与 `height_dir`（v，默认 [0,0,1]，自动对 u 正交化）张成的平面内画截面，再沿法向 `u×v` 居中拉伸 `thickness`（两侧各一半）。
- 截面：`(0,0) → (length,0) → (length,height_end) → (0,height)`。
  - `height_end = 0`（默认）→ 三角加强筋；
  - `0 < height_end < height` → 梯形加强筋；
  - `height_end == height` → **矩形隔板/隔墙**（straight partition）。
- 位置：`origin`（筋根起点，通常贴壁/贴底并略微嵌入 0.5 mm）**或** `anchor`。
- `union_to` 语义同 `screw_post`：不会自动下移，需在 `origin` 或 `anchor.offset` 里把筋根**嵌入目标 ≥0.3 mm（推荐 0.5 mm）**，保证并集时有体积重叠；否则报 `union_to … failed`（make sure the base overlaps the target by >= 0.3 mm）。

#### 1.16 `anchor` — 相对另一对象 bbox 的定位（`primitive` / `extrude` / `screw_post` / `rib`）

```json
{ "type": "primitive", "name": "PCB", "layer": "05 PCB", "material": "M-05",
  "shape": "box", "size": ["pcb_w", "pcb_d", "pcb_t"],
  "anchor": { "on": "Body", "at": "xmin-ymin-zmin",
              "offset": ["wall_t + 3 + pcb_w / 2", "wall_t + 14 + pcb_d / 2", "wall_t + 6 + pcb_t / 2"] } }
```

- `anchor = {"on": "<对象名>", "at": "<锚点>", "offset": [dx,dy,dz]}`：取 `on` 对象当前几何的**世界轴对齐 bbox**，按 `at` 选中一个角/边中点/面心/体心，再加世界轴偏移 `offset`（表达式可），得到世界坐标点。
- `at` 写法：
  - 单词：`center`（默认）、`top`（= 水平中心 + 顶面 z）、`bottom`（= 水平中心 + 底面 z）、`xmin/xmax/ymin/ymax/zmin/zmax`（只变该轴，其余取中心）。
  - 组合（3 段，x→y→z，用 `-` 连接）：每段为 `<轴><min|max|center|c|mid>` 或裸 `center/c`，如 `xmin-ymin-zmin`（最小角）、`xmax-ymin-zmin`、`center-ymin-center`（面心）、`xmax-center-zmax`。
- 作用字段（该字段与 `anchor` 二选一，同时给出会报错）：
  - `primitive`：`center`（box/sphere/ellipsoid/torus）或 `origin`（cylinder/cone/frustum）被设为锚点；
  - `extrude`：`plane.origin` 被设为锚点（可只写 `plane: {"u":…, "v":…}` 或完全省略 plane）；
  - `screw_post` / `rib`：代替 `origin`。
- 用途：内部件摆放（如「内底面往上 6 mm 放 PCB」「内左壁向内 14 mm 起一条加强筋」），只依赖外壳 bbox 和壁厚参数，改外壳尺寸时内部件随锚点联动。**注意** bbox 是包围盒：`at` 取的是外轮廓 bbox，内壁位置 = 外 bbox + 壁厚偏移（如 `zmin` + `wall_t`）。

#### 1.17 `checks` — 布局 / 间隙 / 干涉校核（顶层可选数组）

```json
"checks": [
  { "name": "pcb_inside_body", "type": "bbox_inside", "inner": "PCB", "outer": "Body", "min_clearance": 1.5 },
  { "name": "battery_pcb_gap_x", "type": "gap", "a": "Battery", "b": "PCB", "axis": "x", "min": 4.0 },
  { "name": "battery_no_overlap_shell", "type": "no_overlap", "a": "Battery", "b": "Body", "tol_mm3": 0.01 }
]
```

所有特征建完后、写盘前执行；结果写入 `model_report.json → checks[]`（每项 `{name, type, ok, value, expected, …}`），任一失败追加 `problems: "check failed: …"` → `ok=false`、`nm_run.py` 退出码 1。

| `type` | 字段 | 判定 |
| --- | --- | --- |
| `bbox_inside` | `inner`, `outer`, `min_clearance`(默认 0) | `inner` 的 bbox 六面都落在 `outer` bbox 内，且每面到 `outer` 对应面的距离 ≥ `min_clearance`（**bbox 级**，不是曲面精确间隙；输出 `clearance_mm` 六个值，`value` 为最小值） |
| `gap` | `a`, `b`, `axis`(x/y/z，默认 z), `min`(默认 0) | 两对象 bbox 在 `axis` 轴上的间隔 ≥ `min`：`max(b.min−a.max, a.min−b.max)`；为负表示在该轴区间重叠（不等于实体干涉）。适合相邻并排件（电池 vs PCB）的间隙断言，不适合"被包在外壳里"的件（其 bbox 必然与外壳 bbox 重叠——用 `bbox_inside`） |
| `no_overlap` | `a`, `b`, `tol_mm3`(默认 0.01) | 对两个 brep 做布尔交集，交集总体积 ≤ `tol_mm3` 才算通过（真正检验实体是否穿插/干涉）。mesh 对象不支持（报 `error` 且失败）。共面贴合/相切可能不稳定：留 0.2 mm 以上间隙最可靠 |

- 负向测试（故意把电池下移 3 mm）已实测：`battery_inside_body` 与 `battery_no_overlap_shell` 同时失败，模型 `ok=false`、退出码 1。
- `no_overlap` 的布尔交集对「封闭内腔多壳 brep」（`hollow mode=cavity`）未验证，最好对开口壳/普通实体使用。

### 输出 `model_report.json`

`{ ok, script, time, config, params{…求值后全部参数}, objects:[{name, kind(brep|mesh), layer, material, material_name, closed, faces, volume_mm3, bbox_min, bbox_max}], bbox_min, bbox_max, checks:[{name,type,ok,value,expected,…}](仅当配置了 checks), problems[], out_3dm, out_3dm_bytes, glb{ok,path,bytes,seconds} }`

`problems` 非空即 `ok=false`。`nm_run.py` 退出码 0/1；`nm_model_done.txt` = `OK` 或 `ERR`。

---

## 2. `views.json` — 视图采集（`nm_view.py`，需先打开模型 3dm）

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `work_dir` | string | — | 与 `model.json` 相同的 ASCII 工作目录（必填） |
| `views[]` | array | — | 每个视图一项，见下 |

### `views[]`

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `name` | string | — | 输出文件名 `<work_dir>/<name>.png`（必填） |
| `display_mode` | string | `Shaded` | `Shaded` / `Rendered` / `Ghosted` / `Wireframe` / `Arctic` …（Rhino 显示模式英文名） |
| `projection` | string | `perspective` | `perspective`（推荐；类正交靠长焦+远机位）或 `parallel` |
| `camera` | [x,y,z] | — | 相机位置（mm） |
| `target` | [x,y,z] | — | 相机目标点（mm） |
| `lens` | float | — | 焦距（mm，透视时生效；85 近景 / 300–340 类正交） |
| `width`, `height` | int | 1200 / 1200 | 输出像素尺寸（最终成图） |
| `settle` | float | 0.8 | 重绘后等待秒数（Rendered 建议 1.2） |
| `fit` | object | — | 自动取景（仅透视）：`height_px` 目标轮廓高（px）、`width_px` 目标轮廓宽（px）取更紧者；`probe_mode`（默认 `Shaded`）；`tol`（默认 24） |
| `out` | string | — | 可选：出图后复制到该路径（支持中文路径） |

- `fit` 流程：切 `probe_mode` → 用**成图同分辨率**探针截图 → 量轮廓 bbox → `k = 目标占比/实测占比` → 相机沿视线方向移动到 `target + (cam−target)·k`，最多 3 轮，`|k−1|<0.008` 停 → 切 `display_mode` 正式截图。日志里每轮一行 `fit probe i: frac_h=… frac_w=… k=…`。
- 探针依赖「背景 = 角落像素」假设，请用 `Shaded` 探针；Rendered 模式常带渐变/地面阴影，不宜做探针。
- 输出 `views_report.json`：`{ok, views:[{name, work_png, ok, bytes, camera_fit?, copied_to?, error?}], …}`。

---

## 3. `compare.json` — 草图 vs 模型轮廓比对（`nm_compare.py`）

```json
{ "out_dir": "C:/nm_work/demo/compare", "zoom": 2,
  "sketch": { "path": "…/sketch.png", "crop": [712,195,976,662], "x_range": [718,972], "thr": 140, "known_width_mm": 84.0 },
  "model":  { "front": "…/work/front_ortho.png", "bg_tol": 24, "height_mm": 164.0, "width_mm": 84.0, "params_json": "…/scripts/model.json" },
  "extras": [ { "name": "reference_render", "path": "…/reference_render.png", "crop": [702,178,986,682], "sil_height_px": 432 } ] }
```

### 顶层

| 字段 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `out_dir` | string | — | 输出目录（ASCII，必填） |
| `zoom` | int | 2 | `overlay_front.png` 放大倍数（草图裁剪块放大的倍数） |
| `draw_knob_fit` | bool | `true` | 叠加图上是否画草图旋钮拟合圆（紫红） |
| `sketch` / `model` / `extras` | object / array | — | 见下 |

### `sketch`

| 字段 | 说明 |
| --- | --- |
| `path` | 原草图 PNG（整张 sheet） |
| `crop` | `[x0,y0,x1,y1]` 原图像素裁剪（该产品列的窗口，用于叠加/并排/旋钮拟合） |
| `x_range` | 可选 `[xa,xb]`：轮廓测量只统计该 x 区间内的墨线（屏蔽相邻列）；其中点还作为「中轴虚线」剔除带中心 |
| `thr` | 墨线亮度阈值（默认 140，`lum = mean(R,G,B) < thr`） |
| `known_width_mm` | 锚定宽度（默认 84.0）；`mm_per_px = known_width_mm / 轮廓宽_px` |

### `model`

| 字段 | 说明 |
| --- | --- |
| `front` | 模型正视截图（来自 `views.json` 的正视图，`Shaded`，纯色背景） |
| `bg_tol` | 背景判定阈值（|RGB−背景| 三通道绝对差之和 > bg_tol，默认 24；背景取左上角像素） |
| `width_mm` / `height_mm` | 模型真实宽/高（用于**分轴**标定 px→mm：`s_mx = W_px/width_mm`，`s_my = H_px/height_mm`） |
| `params_json` | 可选：`model.json` 路径，读入并求值 `params`，用于报告中列出模型参数、与草图对比接缝/旋钮 |

### `extras[]`（可选附加对照面板，如参考渲染图）

| 字段 | 说明 |
| --- | --- |
| `path` | 图片路径 |
| `crop` | `[x0,y0,x1,y1]` 可选裁剪 |
| `sil_height_px` | 该图内主体轮廓高度 px → 并排时缩放到与模型等高 |
| `height_px` | 或直接指定输出高度 px |

### 输出（`out_dir`）

- `overlay_front.png`：草图裁剪 × zoom，叠加模型轮廓（蓝半透明填充 + 深蓝描边）+ 草图旋钮拟合圆（紫红）
- `side_by_side.png`：等高并排 草图 | 模型正视 | extras…
- `compare_report.json`：
  - `sketch`: `silhouette_px{left,right,top,bottom,width,height,cx}`, `mm_per_px`, `height_mm`, `aspect_H_over_W`, `seam{rows_orig_y,y,z_mm_from_bottom,row_min_lum,baseline_lum}`, `knob_circle_fit{center_px,radius_px,diameter_px,perimeter_mean_lum,diameter_mm,center_z_mm,center_dx_from_axis_mm}`
  - `model`: `silhouette_px{…}`, `px_per_mm_x`, `px_per_mm_y`, `aspect_measured`, `params{…}`, `knob{center_z_mm,outer_diameter_mm,face_diameter_mm,pocket_diameter_mm,seam_z_mm,dome_height_mm,bore_diameter_mm}`
  - `checks`: `width_profile{rmse_mm, mean_abs_mm, max_abs_mm, max_abs_at_z_mm, rmse_pct_of_R, …}`, `aspect_H_over_W_sketch`, `aspect_H_over_W_model_params`, `aspect_rel_diff_pct`, `knob_sketch_vs_model{…}`, `seam_delta_mm`, `iou_silhouette`, `model_outside_sketch_px`, `sketch_outside_model_px`
  - `map`: 叠加映射参数（`ppc_x/ppc_y`, `sketch_px_per_mm`, `model_px_per_mm_x/y`, `axis_x_sketch`, `bottom_y_sketch`）
- 依赖：Python 3 + numpy（**不需要 PIL**；PNG 编解码内置）。

---

## 4. `board.json` — 一页式对比板（`make_board.ps1`，可选）

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/make_board.ps1 -ConfigPath scripts/board.json -OutPath "D:/deliver/对比板.png"
```

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `width`, `height` | 2400 / 1330 | 画布像素；四卡 + 五指标卡的版式按 2400×1330 调好 |
| `bg`, `font` | `#EDF0F4` / `Microsoft YaHei` | 背景色、字体（缺字体时回退，可能影响中文显示） |
| `title`, `subtitle` | — | 页眉左标题 / 右副标题（字符串） |
| `margin`, `gap` | 76 / 18 | 卡片区外边距与卡片间距（四卡与指标卡自动等分宽度） |
| `card_y`, `card_h`, `img_h` | 98 / 1004 / 928 | 卡片区起点/高度、图片统一显示高度（按 `src` 宽高比缩放居中） |
| `cards[]` | — | `{ "path": "…png", "src": [x, y, w, h], "caption": "…", "caption2": "…" }`；`src` 为源图像素裁剪框；推荐 草图 / 模型正视图 / 参考渲染 / 轮廓叠加 四张 |
| `metric_y`, `metric_h` | 1122 / 148 | 指标卡区；`metrics[]` 每张 `{ "value": "IoU 0.991", "label": "…", "note": "…", "color": "#0B63CE" }` |
| `footer` | — | 脚注（建议写明 `[作者决定]` 锚点与未建模项、文档位置） |

- 路径全部用绝对路径（正斜杠或双反斜杠）；`OutPath` 可含中文（脚本先存 ASCII 临时文件再移动）。
- 版式：每张卡片 = 白色圆角面板 + 自动适配图片 + 两行居中说明；指标卡 = 左侧色条 + value/label/note。
- 没有参考渲染图时删掉对应卡片（脚本按 `cards` 数量自动等分宽度），保持 3 张即可。
