# Na建模

> 技能 ID：`na-modeling`

草图 → 参数化 Rhino 外观模型 → 轮廓校核流水线，打包成一个可复用的 [OpenCode](https://opencode.ai) 技能（skill），与 [Na渲染](https://github.com/Naaazi926/rhino-blender-render) 配对使用。

**一句话**：读手绘草图并建立「像素 → 比例 → mm」证据链（不编造尺寸）→ 写参数化特征树 `model.json`（外观 + 内部结构：抽壳/螺丝柱/加强筋/隔板/内部件锚定/间隙干涉校核）→ 无头 Rhino 自动建模并导出 `.3dm` + `.glb` → `views.json` 探针自动取景出三视图 / 透视图 / 特写 → `compare.json` 把模型正视图叠回草图做轮廓叠加、IoU、半宽 RMSE、旋钮/接缝尺寸对比 → 交付读图档案、建模方案、误差日志、对比板。

全程 **配置驱动**、**先立据后建模**、**假设显式标注**（`[作者决定]` / `[待确认]` / `[待核实]`）。

> 本仓库只包含通用脚本、配置模板与文档，**不包含任何具体产品的草图、CAD 模型或渲染图**。`01_读图与方案`、`02_模型`、`03_对比图` 的输出在各自项目目录中生成。

## 它是怎么工作的

```
sketch.png (+ 可选 reference_render.png)
   │  nm_compare.py 的草图量测（纯 numpy PNG 解码；阈值分墨线、剔除中轴虚线、
   │  锚定轮廓宽 ≡ mm、量接缝、亮度最小化圆拟合旋钮…）
   ▼
读图档案.md（证据表 + 假设标签）
   │
model.json  ── nm_model.py ──► model_out.3dm + model.glb + model_report.json
views.json  ── nm_view.py  ──► 正/侧/顶 Shaded + 透视 Rendered + 特写 PNG + views_report.json
compare.json ─ nm_compare.py ─► overlay_front.png + side_by_side.png + compare_report.json
board.json  ── make_board.ps1 ► 一页式 对比板.png（四联图 + 指标卡 + 脚注）
   ▼
<项目>/Na建模/case-XX-<名称>/  （01_读图与方案 / 02_模型 / 03_对比图 / 99_脚本与配置）
```

三份核心配置各有分工：**`model.json` 管「长什么样、由哪些参数驱动」**，**`views.json` 管「从哪些角度出哪些图」**，**`compare.json` 管「拿哪张草图/参考图、按什么比例和模型比对」**。

## 目录结构

```
na-modeling/
├── SKILL.md                      # 技能入口「Na建模」（OpenCode 读取的 frontmatter + 工作流）
├── README.md
├── LICENSE
├── .gitignore
├── references/
│   ├── workflow.md               # 五步执行手册 + 每步自检 + 交付结构 + 检查清单
│   ├── sketch-reading.md         # 读图与量测手册（锚点、轮廓、虚线剔除、接缝、圆拟合）
│   ├── config-schema.md          # model.json / views.json / compare.json / board.json 字段
│   ├── cookbook.md               # 原型→特征选型、常用配方、能力边界、训练协议、版本记录
│   └── gotchas.md                # Rhino/IronPython、通用内核 API、ViewCapture、PNG 无 PIL、PowerShell 编码等踩坑
├── templates/
│   ├── model.example.json        # 可跑通的最小回转体特征树（5 对象）
│   ├── model.general.example.json # 通用内核全特征样例（22 对象）
│   ├── model.coverage.example.json # 边界分支覆盖样例（21 对象，含内腔/螺丝柱/筋）
│   ├── model.internal.example.json # 内部结构样例（4 对象 + 8 项校核：抽壳/螺丝柱/筋/隔墙/PCB/电池/电机）
│   ├── views.example.json        # 类正交 + 透视 + 特写
│   ├── compare.example.json      # 草图/模型/参考图比对配置
│   └── board.example.json        # 对比板配置（可选）
└── scripts/
    ├── nm_rhino_lib.py           # Rhino 侧公共库（表达式/轮廓/基本体/拉伸/放样/圆管/布尔/圆角/阵列/滚花/指示条/抽壳/螺丝柱/筋/锚点/导出）
    ├── nm_model.py               # 阶段 M2：解释 model.json 特征树（含内部结构与 checks）→ 建模 + 自检 + 导出
    ├── nm_view.py                # 阶段 M3：解释 views.json → 探针自动取景出图
    ├── nm_run.py                 # 外部驱动：无头启动 Rhino 并等待 done 标记
    ├── nm_compare.py             # 阶段 M4：草图量测 + 模型轮廓叠加/IoU/尺寸对比（纯 numpy）
    └── make_board.ps1            # 阶段 M5（可选）：board.json → 一页式对比板 PNG
```

## 作为 OpenCode 技能安装

OpenCode 会从全局 `~/.config/opencode/skills/<skill-id>/SKILL.md` 或项目 `.opencode/skills/<skill-id>/SKILL.md` 发现技能。把本仓库克隆到全局技能目录即可随用随调：

```powershell
# Windows 下 ~/.config 即 %USERPROFILE%\.config
git clone https://github.com/Naaazi926/na-modeling.git "$env:USERPROFILE\.config\opencode\skills\na-modeling"
```

或克隆到任意位置后把整个目录复制/链接到 `skills/na-modeling`。之后在 OpenCode 里提到「看草图建模」「产品草图转 3D」「读图建模/轮廓比对」等，技能就会被加载；也可以直接把 `SKILL.md` 当作手册手动照着做。

不通过 OpenCode 也能用：按 `SKILL.md` / `references/workflow.md` 的命令顺序手动执行脚本。

## 环境要求

- Windows + **Rhino 9**（脚本用到 `FileGltf.Write`、`RenderMaterial`、`ViewCapture`、`ViewCaptureSettings`）
- Python 3（系统 Python 或 Blender 自带 `python.exe`），带 **numpy**；**不需要 PIL / Pillow**（PNG 编解码内置在 `nm_compare.py`）
- PowerShell 5+（`make_board.ps1` 依赖 `System.Drawing`，仅可选对比板需要）
- Rhino 内的脚本在 IronPython 2.7 运行：不用 f-string / 仅 Py3 语法（仓库脚本已处理）
- **所有工作目录、脚本目录、配置路径使用纯 ASCII**（如 `C:/nm_work/case-01/`）；Rhino 侧对中文路径不稳定，成品再复制到中文项目目录

## 快速开始

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$py = 'D:\Blender\5.3\python\bin\python.exe'     # 任何带 numpy 的 Python 3 均可
$S  = 'C:\Users\13770\.config\opencode\skills\na-modeling\scripts'
$W  = 'C:\nm_work\demo'                          # 纯 ASCII 工作目录

# 0) 准备目录与配置模板（model.json / views.json / compare.json 按实际路径和尺寸改）
New-Item -ItemType Directory -Force -Path "$W\scripts", "$W\input", "$W\work", "$W\compare" | Out-Null
Copy-Item "$S\..\templates\model.example.json" "$W\scripts\model.json"

# 1) 建模  → $W\work\model_out.3dm + model.glb + model_report.json
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_model.py" --config "$W\scripts\model.json" --timeout 240

# 2) 出图  → $W\work\*.png + views_report.json
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_view.py" --config "$W\scripts\views.json" --open "$W\work\model_out.3dm" --timeout 300

# 3) 对比  → $W\compare\overlay_front.png + side_by_side.png + compare_report.json（约 1 s）
& $py "$S\nm_compare.py" --config "$W\scripts\compare.json"

# 4) 可选：对比板（配置文件路径均为绝对路径 / 正斜杠或双反斜杠）
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$S\make_board.ps1" `
  -ConfigPath "$W\scripts\board.json" -OutPath "D:\deliver\对比板.png"
```

> 模板 `templates/model.example.json` 可直接跑通（5 对象闭合、`bbox [-36,-40.117,0]..[36,36,119.2]`、`problems=[]`）；`templates/model.general.example.json`（22 对象）、`templates/model.coverage.example.json`（21 对象）与 `templates/model.internal.example.json`（4 对象 + 8 项校核）是回归模板，改好 `work_dir` 即可跑。
> `nm_run.py` 会在无头 Rhino 进程里执行脚本；退出码 0 表示 `done=OK`，否则读 `work/nm_<stem>_log.txt` 末尾 traceback。

## 三份配置速览

| 配置 | 驱动脚本 | 关键字段 | 输出 |
| --- | --- | --- | --- |
| `model.json` | `nm_model.py`（Rhino 内） | `params`（主参数 + 表达式）、`layers`、`materials`（`M-01…`）、`features`（`revolve` / `primitive` / `extrude` / `loft` / `pipe` / `boolean_cut` / `boolean` / `fillet` / `pattern` / `knurl_ring` / `dial_mark` / `hollow` / `screw_post` / `rib` / `note`；`anchor` 定位）、`checks`（可选）、`expected` | `model_out.3dm`、`model.glb`、`model_report.json` |
| `views.json` | `nm_view.py`（Rhino 内） | `views[]`：`display_mode`、`projection`、`camera/target/lens`、`width/height`、`fit`（探针自动取景） | `<name>.png` × N、`views_report.json` |
| `compare.json` | `nm_compare.py`（外部 Python） | `sketch{path,crop,x_range,thr,known_width_mm}`、`model{front,height_mm,width_mm,params_json}`、`extras[]` | `overlay_front.png`、`side_by_side.png`、`compare_report.json` |
| `board.json` | `make_board.ps1`（可选） | `title`、`subtitle`、`cards[]`、`metrics[]`、`footer` | `对比板.png` |

完整字段与默认值见 `references/config-schema.md`，各模板在 `templates/`。

## 建模能力（`model.json → features`）

- **`revolve`**：平面 `(r, z)` 轮廓绕轴旋转成闭合 B-rep。轮廓段支持 `line`、`arc`（`bulge`）、`interp`（三次 NURBS）、`ellipse`（采样后拟合 NURBS，无折面）；可带 `frame` 把对象放到任意位置/轴向（如随底部圆角法线上仰的旋钮）。
- **`primitive`**：基本体 `box`（支持 `round_radius` 整体圆角 + 任意轴向）、`cylinder`、`cone`/`frustum`、`sphere`、`ellipsoid`（NURBS 球三轴缩放）、`torus`。
- **`extrude`**：任意平面上的闭合轮廓拉伸成棱柱/板件；轮廓支持 `rounded_rect` / `circle` / `ellipse` 快捷形态或与 `revolve` 相同的通用段语法；`vector` 或 `height`(+`dir`) 定方向。
- **`loft`**：多截面放样（`circle`/`ellipse`/`rounded_rect`/通用段），自动封盖成闭合实体；支持 `closed`（首尾闭合）与 `loft_type`。
- **`pipe`**：等径圆管沿 3D 轨道（三次插值样条或折线），`cap: round/flat` 为闭合实体，适合把手、提手、线缆。
- **`boolean_cut`**：目标与刀具的差集；刀具可为圆柱或任意 `primitive`（box/cone/sphere/ellipsoid/torus）。
- **`boolean`**：通用布尔 `cut` / `union` / `intersect`；`tools` 可引用已有对象或内联 primitive 规格，`consume: true` 移除辅助工具体。
- **`fillet`**：对已有 brep 的边（`"all"` 或索引数组）做 rolling-ball 圆角；库校验闭合、体积与 bbox（半径建议 ≤ 最短边×0.25，盒体优先 `round_radius`）。
- **`pattern`**：`linear`（轴向等距）/ `circular`（整圈或部分角度）/ `mirror`（镜像）；源对象可为 brep 或 mesh，副本继承图层/材质，镜像自动翻正外法向。
- **`knurl_ring`**：直纹滚花闭合四边形网格环（齿数、齿顶/齿根/内半径、平台/斜坡占比、端部倒角）。
- **`dial_mark`**：表盘上的定向薄盒标记（径向起止、宽度、沿法线起止、角度）。
- **`hollow`**（v0.3）：抽壳/内腔。`mode:"shell"` + `open:"top"/"bottom"/[面索引]` 用 Rhino `CreateShell` 删该面抽壳成开口壳（开口杯/盒，直接看得见内部）；`mode:"cavity"` + `open:"none"` 由解析内缩内腔 + 内外双壳合成**封闭空腔**实体（支持 `primitive box`（含圆角）/ `cylinder` / `sphere` / `ellipsoid` / `torus` 与法向 `extrude rounded_rect/circle/ellipse`）。
- **`screw_post`**（v0.3）：螺丝柱/安装柱。单条 `(r,z)` 闭合轮廓一次旋转（无布尔）：`height`、`r_outer`，可选底法兰 `r_base/base_height`、自顶面向下的盲孔/通孔 `r_pilot/pilot_depth`；`origin` 或 `anchor` 定位；`union_to` 并入外壳（不写 `name` 则只并入、不单独留件）。
- **`rib`**（v0.3）：加强筋/隔板。`length_dir`/`height_dir`/`length`/`height`/`height_end`/`thickness`：`height_end=0` 三角筋、`0<he<height` 梯形筋、`he==height` 矩形隔墙；单截面拉伸成形（无内部布尔），`union_to` 并入外壳。
- **`anchor`**（v0.3，`primitive` / `extrude` / `screw_post` / `rib`）：`{on, at, offset}` 按另一对象的世界轴 bbox 选角/边/面/体心（单词 `center/top/bottom/xmin…zmax` 或三段组合 `xmin-ymin-zmin`、`xmax-center-zmax`、`center-ymin-center`）再加世界轴偏移，用于把 PCB/电池/电机等内部件相对外壳定位；改外壳尺寸时随锚点联动。
- **`checks`**（v0.3，顶层可选数组）：`bbox_inside`（内件 bbox 在外框内且六面留 ≥ `min_clearance`）、`gap`（两 bbox 沿轴分离 ≥ `min`）、`no_overlap`（两 brep 布尔交集体积 ≤ `tol_mm3`，抓真实实体干涉）；结果写入 `model_report.json → checks[]`，任一失败追加 `problems` 并使 `ok=false`、退出码 1。
- **`note`**：只写日志不产几何。

选型与配方见 `references/cookbook.md`（2.10 内部结构生成、2.11 内部件摆放与校核），全部字段见 `references/config-schema.md`（1.13–1.17）。参数支持表达式（引用前序参数 + `sqrt/sin/cos/tan/asin/acos/atan/atan2/radians/degrees/pi/abs/min/max/pow/round`），改主参数自动联动。图层 = 渲染分区（带 hex 显示色），材质名 `M-01…` 可直接交给 **Na渲染** 的 `look.json` 按 key 重建 PBR 材质；内部件单独分层分材质（如 `05 PCB` / `06 Battery` / `07 Motor`）还可在 Na渲染 里做半透明剖视。

## 校核口径与验收

`compare_report.json → checks` 给出：整体轮廓 **IoU**（±1 px 求交）、逐行**半宽误差**（RMSE / 均值 / 最大绝对偏差及所在高度）、**高宽比**相对偏差、**旋钮外径差**、**接缝高度差**。模型正视图按**分轴标定**（x 用宽、y 用高），避免 Rhino 非方形 ViewCapture 的 ~1% 各向异性缩放混进误差。

参考阈值：IoU ≥ 0.97（好 ≥ 0.985）、半宽 RMSE ≤ 2%·R（好 ≤ 1%）、高宽比偏差 ≤ 1%、旋钮外径差 ≤ 1 mm。顶/底墨线粗（2–3 px ≈ 1 mm）造成的端部残差在误差日志里解释而不是硬追。

## 读图诚信规则

- 草图没有标注时，**唯一硬锚点**是作者选定的主尺寸并显式标 `[作者决定: …]`；其余全部由 `mm_per_px` 换算，每个数字可追溯。
- 草图与参考渲染图不一致时（常见：接缝/旋钮高差 2–3 mm、装饰刻度只在草图有），**两源数值都记录**，模型取折中或按参考图并标注 `[作者决定]`；不确定的写 `[待确认]`，不编造。
- 参考渲染图是「设计目标」不是正交真值，只做侧读与趋势对照。

## 与 Na渲染 的衔接

1. `02_模型/<名称>.glb` 直接导入 Na渲染 的 Blender 场景（`blender_build.py`）。
2. 图层/材质名 `M-01…M-04` 对应 Na渲染 `look.json → materials` 的 key，按读图观感配奶油哑光 / 拉丝铝 / 车削铝 / 白色标记。
3. Na建模只管几何、参数与校核；材质、灯光、桌面场景与 Cycles 终图归 Na渲染。

## 验证案例

- **Case-01 胶囊加湿器**（草图 sheet 第 3 列）：5 个对象（4 B-rep + 1 闭合滚花网格），整体 bbox `[-42.0,-47.102,0.0]..[42.0,42.0,163.95]` mm；7 张视图全部出图成功；轮廓 **IoU 0.9907**、半宽 RMSE **0.371 mm（0.88%·R，R=42）**、高宽比偏差 **+0.59%**、旋钮外径 **18.0 vs 17.6 mm**、接缝高 **74.5 vs 73.3 mm**。交付物在用户本地 `Na建模/case-01-胶囊加湿器/`，不在本仓库。
- **通用内核样例**（`templates/model.general.example.json`）：22 个对象全部闭合，bbox `[-92.998,-40.0,0.0]..[80.0,40.0,73.766]` mm，GLB 4.27 MB；覆盖 box 圆角、圆柱、圆台、球、椭球、圆环、圆角矩形拉伸+凹槽、三截面放样、插值圆管、布尔 cut/union/intersect + consume、fillet、linear/circular/mirror 阵列。
- **边界分支覆盖**（`templates/model.coverage.example.json`）：21 个对象全部闭合，bbox `[-10,-43,-5]..[179,36.8,24.02]` mm；覆盖尖锥、竖面圆拉伸、定向拉伸（height+dir）、闭合放样、非满圈圆周阵列、平头/两点圆管、盒刀 `boolean_cut`、滚花网格镜像翻正，以及 v0.3 的封闭内腔（圆角盒 66 面 → 132 面、体积 11078.84−5520.90=5557.94；圆柱 6 面、体积 2396.25）、开口底壳、独立螺丝柱（盲孔/通孔/横向）、梯形筋、锚定挤出。
- **内部结构样例**（`templates/model.internal.example.json`）：圆角矩形壳 90×60×42 开口抽壳（`wall_t=2`）+ 2 根锚定螺丝柱（底法兰 + 盲孔）并壳 + 三角加强筋并壳 + 矩形隔墙并壳 + PCB/电池/电机按 `anchor` 摆放，4 个对象全部闭合（Body 24 面、体积 35297.26 mm³），8/8 项 `checks` 通过（PCB/电池/电机均在外壳内且最小间隙 2.0–5.0 mm、三件互不干涉、电池–PCB 间隙 10.5 mm、电机–PCB 间隙 1.5 mm）。**负向测试**：把电池下移 3 mm，`battery_inside_body`（0.5 < 1.5）与 `battery_no_overlap_shell`（干涉 511.05 mm³ > 0.01）同时失败，`ok=false`、退出码 1。
- **回归**：v0.3 脚本重跑四个模板（demo 5 / general 22 / coverage 21 / internal 4 对象）全部 `ok=true`、`problems=[]`；重跑 Case-01 `model.json`，5 个对象的名称/体积/bbox/面数与 v0.1 交付结果逐项一致；`nm_rhino_lib.py` 等 5 个 Python 脚本 `py_compile` 通过。

## 版本记录

- **v0.1**（`69fd917`）：回转体流水线（`revolve`/`boolean_cut`/`knurl_ring`/`dial_mark`）、读图→建模→出图→对比→对比板；Case-01 交付并通过 OpenCode 技能安装。
- **v0.2**（`c4e5e64`）：通用几何内核（`primitive`/`extrude`/`loft`/`pipe`/`boolean`/`fillet`/`pattern`，`boolean_cut` 支持任意 primitive 刀具）；新增 `cookbook.md`、general/coverage 两个回归模板；三模板全过 + Case-01 回归一致。
- **v0.3**：内部结构生成与摆放——`hollow`（shell 开口壳 / cavity 封闭内腔）、`screw_post`（法兰/盲孔/通孔/并壳）、`rib`（三角/梯形筋与矩形隔板/并壳）、`anchor` 相对 bbox 定位（primitive/extrude/screw_post/rib）、`checks`（bbox_inside / gap / no_overlap，接入 `ok/problems`）；新增 `model.internal.example.json` 并扩展 coverage 模板；四模板 + Case-01 回归全部通过，负向测试符合预期。

## 许可

MIT（见 `LICENSE`）。
