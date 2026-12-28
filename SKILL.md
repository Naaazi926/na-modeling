---
name: Na建模
description: "草图 → 参数化 Rhino 模型（外观 + 内部结构）→ 轮廓校核流水线：读草图并建立 px→比例→mm 证据链（不编造尺寸）→ 写参数化特征树 JSON（旋转体/基本体/拉伸/放样/圆管/布尔/圆角/阵列/滚花圈/指示条；抽壳 hollow / 螺丝柱 screw_post / 加强筋与隔板 rib / 锚点定位 anchor / 间隙与干涉校核 checks）→ 无头 Rhino 自动建模导出 3dm+GLB → 探针自动取景出多角度预览/渲染图 → 与草图及参考渲染做轮廓叠加、IoU 与尺寸对比，输出读图档案、建模方案、误差日志与对比板。当用户提到看草图建模、产品草图转 3D、读图建模、参数化建模、内部结构/抽壳/螺丝柱/加强筋/电池仓布局、Rhino 自动建模、轮廓比对/叠加校核、/na-modeling，或想复用手绘草图→Rhino 建模流水线时使用。"
---

# 草图 → Rhino 参数化建模流水线

把「一张产品草图（+ 可选参考渲染图）」变成**参数化、可重跑、可校核**的 Rhino 外观模型并交付对比报告。全流程由 3 份 JSON 配置驱动：

```
草图 ──M0 读图立据──► 读图档案.md（证据链 + 假设标签）
                         │
model.json  ── nm_model.py  ──► model_out.3dm + model.glb + model_report.json
views.json  ── nm_view.py   ──► 多角度 PNG（Shaded 类正交 + Rendered 透视）+ views_report.json
compare.json ─ nm_compare.py ──► overlay_front.png + side_by_side.png + compare_report.json
                         │
                         ▼
        01_读图与方案 / 02_模型 / 03_对比图 / 99_脚本与配置 + 对比板.png
```

核心原则：**先读图立据、再参数化；不编造尺寸（锚点/换算/标签）；源图只读；模型与草图双向校核；先预览后交付。**

## 何时使用

- 用户给出手绘草图 / 线稿 / 概念 sheet，要求「建模」「转 3D」「Rhino 模型」「按图建一个」。
- 需要把草图变成**参数可调**的模型（改一个尺寸整机联动），或要「和草图比对像不像」的量化报告。
- 已有 `model.json`，只需要重跑建模、重出视图或重做轮廓校核。
- 想复用手绘草图→Rhino 的流水线（脚本在 `scripts/`，配置样例在 `templates/`）。

适用范围（v0.3）：硬表面产品**外观**（回转体、方盒、板件、放样壳、管件及其组合）与**常规内部结构**（外壳抽壳/内腔、螺丝柱/安装柱、加强筋/隔板、PCB/电池/电机等内部件相对外壳定位、间隙与干涉校核）可自动参数化建模；有机雕塑、软体布料、自由曲面补面、螺纹/卡扣细节、工程级公差与运动仿真等需手工/其它工具。能力边界（已能做 / 还不能做）见 `references/cookbook.md` 第 3 节与 README 版本记录。

## 技能约定

- **单位 mm，Z 向上，正面朝 −Y**，地面 z=0；模型对象按「部件_细分」命名，图层 = 渲染分区（带 hex），材质名用 `M-01…`，可直接交给 **Na渲染**（`rhino-blender-render`）按 `M-0x` 重建 PBR 材质。
- **工作目录必须纯 ASCII**（如 `C:/nm_work/<case>/`）：`input/` 放原图，`scripts/` 放 `model.json / views.json / compare.json` 与脚本副本，`work/` 放模型与截图，`compare/` 放对比输出。成品用中文目录交付（`Na建模/case-XX-<名称>/`）。
- **假设一律显式标注**：`[作者决定: …]`（主动选择 + 理由）、`[待确认]`（需用户/实物确认）、`[待核实: …]`（缺依据）；缺依据绝不编造数字或文献。绝不承诺「降低 AI 检测率」之类无关能力。
- 环境：Windows + Rhino 9；外部 Python 3（Blender 自带 `python.exe` 即可，需 numpy；**不需要 PIL**）；PowerShell 5+（做对比板用 `System.Drawing`）。默认路径：Rhino `D:/Rhino 9/System/Rhino.exe`，Python `D:\Blender\5.3\python\bin\python.exe`（可用 `--rhino` / `RHINO_EXE` 覆盖）。

## 快速开始

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$py = 'D:\Blender\5.3\python\bin\python.exe'
$W  = 'C:\nm_work\demo'                              # ASCII 工作目录
$S  = '<skill>\scripts'                              # 本技能 scripts 目录

# 1) 建模  → $W\work\model_out.3dm + model.glb + model_report.json
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_model.py" --config "$W\scripts\model.json" --timeout 240

# 2) 出图  → $W\work\*.png + views_report.json
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_view.py" --config "$W\scripts\views.json" --open "$W\work\model_out.3dm" --timeout 300

# 3) 对比  → $W\compare\overlay_front.png + side_by_side.png + compare_report.json（~1 s）
& $py "$S\nm_compare.py" --config "$W\scripts\compare.json"
```

> 模板：`templates/model.example.json`（可直接跑通的最小回转体特征树）、`templates/model.general.example.json`（22 对象，覆盖全部 v0.2 特征）、`templates/model.coverage.example.json`（21 对象，覆盖边界分支与 v0.3 内腔/螺丝柱/筋等）、`templates/model.internal.example.json`（4 对象 + 8 项校核：开口壳 + 螺丝柱/筋/隔板并壳 + PCB/电池/电机锚定布局）、`templates/views.example.json`、`templates/compare.example.json`、`templates/board.example.json`。

## 工作流

### M0 读图立据 → `读图档案.md`

1. 裁出目标产品列（屏蔽其它列/标注），必要时放大旋钮、孔口、接缝。
2. 定**唯一锚点**：`轮廓像素宽 ≡ [作者决定] 最大外径 mm`（如 221 px ≡ 84 mm → 0.38009 mm/px）；其余全部换算。
3. 轮廓测量：阈值分墨线，**剔除中轴虚线**（长度 ≤3 px 且贴中轴的行程），全宽行中位数定左右边（`nm_compare` 的 `sketch` 段已实现）。
4. 量关键特征：总高/高宽比、接缝高度（内部最暗行质心）、穹顶/圆角分界、旋钮（亮度最小化圆拟合 → 外径/中心高）、孔口外缘；若有参考渲染图，同口径侧读并记录**两源差异**。
5. 产出证据表（特征 | 草图 px | 换算 mm | 参考图 ≈ | 模型取值 | 结论）+ `[待确认]` 清单。方法细节见 `references/sketch-reading.md`。

### M1 参数与特征树 → `model.json`

- 先主参数（`R, H, z_seam, r_b, Hd, r_bore, knob_z …`），再派生表达式（`r_flat = R - r_b`、`z_cap_base = H - Hd`、旋钮法线 `knob_cphi/knob_sphi/knob_r`、肩部交点…）。
- 特征选型（原型分类与配方见 `references/cookbook.md`，字段见 `references/config-schema.md`）：
  - 回转壳体/盖/盘/旋钮 → `revolve`（`line` / `arc`+`bulge` / `interp` / `ellipse`，可带 `frame` 换局部轴）；
  - 方盒机身/圆柱/圆台/锥/球/椭球/圆环 → `primitive`（盒 `round_radius` 整体圆角）；
  - 圆角矩形面板/板件/任意 2D 轮廓 → `extrude`（`rounded_rect`/`circle`/`ellipse`/通用段）；
  - 瓶体/流线变截面 → `loft`（多截面放样+封盖，`closed` 可选）；
  - 把手/线缆/圆管 → `pipe`；
  - 开孔/开座/开槽 → `boolean_cut`（圆柱或任意 primitive 刀具）或 `boolean`（`cut`/`union`/`intersect`，可 `consume`）；
  - 圆角 → 盒体优先 `round_radius`/`rounded_rect`，少量边或非盒体用 `fillet`；
  - 重复/对称件 → `pattern`（`linear`/`circular`/`mirror`）；
  - 滚花圈 → `knurl_ring`；刻度/指示条 → `dial_mark`；
  - 外壳抽壳/内腔 → `hollow`：`mode:"shell"` + `open:"top"/"bottom"/[面索引]`（开口壳，看得见内部）；`mode:"cavity"` + `open:"none"`（封闭内腔：primitive box/cylinder/sphere/ellipsoid/torus 或法向 extrude rounded_rect/circle/ellipse）；
  - 内部安装柱 → `screw_post`（`height`/`r_outer` + 可选底法兰 `r_base/base_height`、顶面向下盲孔/通孔 `r_pilot/pilot_depth`；`union_to` 并入外壳或给 `name/layer/material` 独立留件）；
  - 加强筋/隔板 → `rib`（`length_dir`/`height_dir`/`length`/`height`/`height_end`/`thickness`：`height_end=0` 三角筋，`0<he<height` 梯形筋，`he==height` 矩形隔墙；可 `union_to`）；
  - 内部件定位 → `primitive` / `extrude` / `screw_post` / `rib` 用 `anchor: {on, at, offset}`（`on` 对象 bbox 的角/边/面/体心 + 世界轴 offset，如 `at:"xmin-ymin-zmin"`、`offset:["wall_t + 3 + w/2", …]`）；
  - 内部布局校核 → 顶层 `checks`：`bbox_inside`（内件 bbox 在外壳内且六面留 `min_clearance`）、`gap`（两 bbox 沿轴间隔）、`no_overlap`（布尔交集 ≤ `tol_mm3`，抓实体干涉）；失败写入 `problems` 并使 `ok=false`。
- 分层（渲染分区 + hex）、材质（`M-0x` + 建议 roughness/metallic）、对象命名、`expected` 断言（对象清单 + bbox + 容差）。
- 完整字段见 `references/config-schema.md`（1.13 `hollow` / 1.14 `screw_post` / 1.15 `rib` / 1.16 `anchor` / 1.17 `checks`）；最小可跑样例 `templates/model.example.json`，外观全特征 `templates/model.general.example.json`，内部结构 `templates/model.internal.example.json`，边界分支 `templates/model.coverage.example.json`。

### M2 建模 → `.3dm` + `.glb` + `model_report.json`

```powershell
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_model.py" --config "$W\scripts\model.json" --timeout 240
```

验收：`model_report.json` 中 `ok=true`、`problems=[]`、所有对象 `closed=true`、`volume_mm3>0`、整体 bbox 落在 `expected` 容差内、GLB 导出成功。失败看 `work/nm_model_log.txt` 末尾 traceback。

### M3 出图 → `views.json` + `nm_view.py`

```powershell
& $py "$S\nm_run.py" --rhino 'D:/Rhino 9/System/Rhino.exe' --script "$S\nm_view.py" --config "$W\scripts\views.json" --open "$W\work\model_out.3dm" --timeout 300
```

标准 7 视图（可增减）：
- **类正交三视图**（供比对/核对比例）：`front_ortho / side_ortho / top_ortho`，`Shaded`，`projection: perspective` + 长焦 `lens 300–340` + 远机位（≈1500 mm）+ `fit: {"height_px": …}`（顶视 `width_px`）。
- **透视图**（交付展示）：`hero_persp / front34_persp / top34_persp`，`Rendered`，`lens 85` + `fit {"height_px": …, "probe_mode": "Shaded"}`。
- **特写**：`knob_closeup`（或孔口特写），`Rendered`，不写 `fit`，手工构图让主体占 35–45%。

`fit` 探针会以**成图同分辨率**出 Shaded 探针、量轮廓占比、沿视线移动相机（≤3 轮，`|k−1|<0.008` 停）。为什么不能靠固定距离/平行投影，见 `references/gotchas.md` B 节。

### M4 对比校核 → `compare.json` + `nm_compare.py`

```powershell
& $py "$S\nm_compare.py" --config "$W\scripts\compare.json"
```

看 `compare_report.json → checks` 与两张图：

| 指标 | 目标 | 超限时先查 |
| --- | --- | --- |
| `iou_silhouette` | ≥ 0.97（好 ≥ 0.985） | 整体偏移/缩放 → 锚点、中心虚线；局部 → 尺寸参数 |
| `width_profile.rmse_pct_of_R` | ≤ 2%（好 ≤ 1%） | 偏差最大 z 处对应特征（穹顶 `Hd`、圆角 `r_b`、直筒 `R`） |
| `width_profile.max_abs_mm` / `max_abs_at_z_mm` | 顶/底墨线粗可放宽到 ~3 mm | 顶缘/底缘属墨线收笔则记录解释，不硬追 |
| `aspect_rel_diff_pct` | ≤ 1% | `H` 取整是否合理（草图/参考图折中） |
| `knob_sketch_vs_model.delta_diameter_mm` | ≤ 1 mm | `knurl_rout`、`r_dial` |
| 接缝/旋钮中心高 | 与草图差 ≤ ~2 mm 且注明两源 | `z_seam`、`knob_z`（两源不一致就取折中并标 `[作者决定]`） |

每轮调整（参数、工具、量测）都记入 `误差日志.md`：问题 → 修正 → 前后数值。**不要**只留最终数字。

### M5 交付

```
<项目>/Na建模/case-XX-<名称>/
├── 01_读图与方案/  读图档案.md  建模方案.md  误差日志.md
├── 02_模型/        <名称>.3dm  <名称>.glb  model_report.json  views_report.json
│   └── 预览/       正视图_Shaded.png 侧视图_Shaded.png 顶视图_Shaded.png
│                   主视角_渲染.png 正面34_渲染.png 顶部34_渲染.png 旋钮特写_渲染.png
├── 03_对比图/      对比板.png（一页式总览：草图 | 模型 | 参考 | 叠加 + 指标卡）
│                   轮廓叠加_正视.png  三图并排_草图-模型-参考.png  旋钮_草图放大校核.png  compare_report.json
└── 99_脚本与配置/  model.json views.json compare.json + 5 个脚本副本
```

- **对比板.png**：用 `scripts/make_board.ps1 -ConfigPath board.json -OutPath 对比板.png` 合成（四联图 + 指标卡 + 脚注），配置模板见 `templates/board.example.json`；也可按本案例的 `board.json` 改。文字用「Microsoft YaHei」，PowerShell 含中文的 `.ps1` 需 UTF-8 BOM（仓库脚本已处理）；`OutPath` 可含中文。参考 `references/workflow.md` M5 与 `gotchas.md` D 节。
- 交付前过一遍 `references/workflow.md` 的检查清单。
- **可选质感对照**：用 **Na渲染** 技能导入 `<名称>.glb`（`M-01…M-04` 已在），在 `look.json` 里按分区搭材质/暖光桌面场景出终图，与参考渲染并排。

## 参考文档

| 文件 | 内容 |
| --- | --- |
| `references/workflow.md` | 五步执行手册、每步自检、交付结构与检查清单 |
| `references/sketch-reading.md` | 读图与量测手册：锚点、轮廓提取、虚线剔除、接缝/圆角/旋钮量法、三源对照与标签用法 |
| `references/config-schema.md` | `model.json`（全部特征与轮廓段类型）、`views.json`、`compare.json`、`board.json`、报告字段 |
| `references/cookbook.md` | 原型→特征选型表、常用配方、能力边界、接新草图的训练协议、版本记录 |
| `references/gotchas.md` | Rhino/IronPython 坑、通用内核与圆角/放样/圆管 API 坑、内部结构坑（CreateShell 需删面、嵌套布尔返回空、锚点/校核）、ViewCapture 取景、PNG 无 PIL、PowerShell/编码、命名交接（Na渲染） |

## 能力边界与训练协议

- 自动建模覆盖（v0.3）：**外观**——回转体、基本体、拉伸、放样、圆管、布尔、圆角、阵列、滚花、指示条；**内部结构**——`hollow` 抽壳/内腔、`screw_post` 螺丝柱、`rib` 加强筋/隔板、`anchor` 相对外壳定位、`checks` 间隙/干涉校核；不支持的可查 `references/cookbook.md` 第 3 节，交付时如实说明。
- 接新草图固定循环：M0 读图 → 原型分类（cookbook 第 1 节）→ 试建 → 若缺特征：补 builder + dispatch + 测试模板/边界配置 + gotchas/schema 文档 → 四模板（example / general / coverage / internal）与 Case-01 回归 → 版本记录 → 推送仓库并同步已安装副本。
- 每次交付都要说清：哪些是草图量测、哪些是 `[作者决定]` 折中/假设、哪些未建或超出当前边界。

## 脚本清单（`scripts/`）

| 文件 | 运行位置 | 作用 |
| --- | --- | --- |
| `nm_run.py` | 外部 Python | 无头启动 Rhino 执行 `nm_model.py` / `nm_view.py`，等待 `*_done.txt`，返回日志与退出码 |
| `nm_rhino_lib.py` | Rhino 内 | 公共库：表达式求值、轮廓/旋转体、基本体、拉伸、放样、圆管、布尔、圆角、阵列变换、滚花网格、指示条盒、抽壳/内腔、螺丝柱、加强筋、bbox 锚点、图层/材质、3dm 写盘、GLB 导出、日志/完成标记 |
| `nm_model.py` | Rhino 内 | 解释 `model.json` 特征树（含 `hollow`/`screw_post`/`rib`/`anchor` 与顶层 `checks`）→ 建对象 → 自检 → `model_out.3dm + model.glb + model_report.json` |
| `nm_view.py` | Rhino 内 | 解释 `views.json`：显示模式/投影/相机/探针自动取景 → PNG + `views_report.json` |
| `nm_compare.py` | 外部 Python (+numpy) | 纯 numpy PNG 编解码；草图轮廓/接缝/旋钮圆拟合；模型轮廓分轴标定；叠加图、并排图、IoU/半宽误差、`compare_report.json` |
| `make_board.ps1` | 外部 PowerShell (+System.Drawing) | `board.json` → 一页式 `对比板.png`（四联卡片 + 指标卡 + 脚注）；`-ConfigPath … -OutPath …` |

## 一条龙要点（速记）

1. 先跑 `nm_compare.py` 的草图量测或手写小脚本拿到：轮廓 bbox、`mm_per_px`、接缝、旋钮圆、关键行半宽。
2. 写 `model.json`（按 `templates/model.example.json` 改）：主参数 → 表达式 → 特征树 → `expected`。
3. 建模 → 看 `model_report.json` 的 `ok/problems/bbox`；不通过别急着出图。
4. 出图 → 看 `views_report.json` 与 7 张图；正视图必须干净（纯色背景、主体居中、无裁切）。
5. 对比 → 看 `checks` 与 `overlay_front.png`；按「整体 vs 局部」定位到具体参数，改完重跑 3→4→5，并在误差日志记一笔。
6. 交付：复制到中文项目目录；写三份文档；合成对比板；可选走 Na渲染。
