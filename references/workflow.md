# 执行手册 · Na建模五步流程

> 适用：把一张产品草图（手绘 / 线稿 / 概念 sheet）变成**参数化 Rhino 外观模型**，并给出**可复核的轮廓误差报告**。
> 总原则：**先读图立据，再参数化，后建模出图；模型与草图/参考图三角校核；不编造任何尺寸。**

```
M0 读图立据 ──► M1 参数与特征树(model.json) ──► M2 建模(nm_model.py)
                                                   │  model_out.3dm + model.glb + model_report.json
                                                   ▼
                 M4 对比校核(compare.json + nm_compare.py) ◄── M3 出图(views.json + nm_view.py)
                     │ compare_report.json / overlay / side_by_side
                     ▼
                 M5 交付（01_读图与方案 / 02_模型 / 03_对比图）
```

工作目录约定：
- **工作目录必须是纯 ASCII 路径**（如 `C:/nm_work/<case>/`），Rhino 脚本、日志、中间产物都放这里；中文项目目录只放**最终副本**。
- 中间目录建议：`input/`（原图与裁剪）、`scripts/`（`model.json`、`views.json`、`compare.json`）、`work/`（脚本输出）、`compare/`（对比输出）。
- 环境变量：`nm_run.py` 通过 `NM_CFG` 把配置路径传给 Rhino 内的脚本，无需手工设置。

---

## M0 读图立据

产出：`01_读图与方案/读图档案.md`（证据表 + 假设清单）。详细方法见 `references/sketch-reading.md`。

1. **裁剪与放大**：从 sheet 里裁出目标产品列（只留该列，屏蔽相邻列干扰）；另裁旋钮、孔口、接缝等局部放大图。
2. **定比例锚点**：草图通常没有标注尺寸。`[作者决定]` 选一个可信的主尺寸做锚（通常是最大外径/宽），
   记录「轮廓像素宽 W_px = 锚定 mm」，得到 `mm_per_px = 锚定 mm / W_px`；页面其余尺寸全部由它换算。
3. **轮廓轮廓线**：用亮度阈值（如 `lum < 140`）分离墨线；**剔除中轴/辅助虚线**（细行程丢弃，见 gotchas）；
   得到轮廓 bbox（left/right/top/bottom）与逐行半宽 `r(z)`。
4. **量关键特征**：
   - 总高 H_px → H_mm，高宽比 H/W；
   - 接缝高度（内部行亮度最低 + 质心）；
   - 穹顶/圆角分界（轮廓首次/末次达到全宽的行）；
   - 旋钮：圆拟合（圆心/半径）→ 外径、中心高；
   - 孔口：椭圆外缘尺寸；
   - 参考渲染图（若有）同口径读一遍，**草图与参考图不一致时记录两者**，模型取折中或按参考图（注明 `[作者决定]`）。
5. **写读图档案**：证据表每行 =「特征 | 草图 px | 换算 mm | 参考图侧读 | 模型取值 | 结论/标签」；
   末尾列 `[待确认]` 问题清单。草图有、参考图无的装饰（如刻度弧）先标 `[作者决定: 按参考图未建]`。

**M0 自检**：每个 mm 数字都能追溯到 px 或另一个参数；任何「拍脑袋」都带 `[作者决定]`/`[待确认]` 标签。

---

## M1 参数与特征树（`model.json`）

从读图档案提炼 **有序参数表**（先主尺寸，再由表达式派生）：

- 主参数：`R`（或半宽）、`H`、`z_seam`、`r_b`（底圆角）、`Hd`（穹顶高）、`r_bore`（孔半径）、`knob_z`（旋钮中心高）…
- 派生量写成表达式（`nm_rhino_lib.Env` 支持 `sqrt/sin/cos/tan/asin/acos/atan/atan2/radians/degrees/pi/abs/min/max/pow/round` 与前序参数）：
  - `r_flat = R - r_b`，`z_cap_base = H - Hd`；
  - 旋钮所在圆角面的法线：`knob_cphi = (r_b - knob_z)/r_b`，`knob_sphi = sqrt(1 - knob_cphi**2)`，`knob_r = r_flat + r_b*knob_sphi`；
  - 穹顶肩部与椭圆的交点：`t_shoulder`、`x = R*cos(...)`、`z = z_cap_base + Hd*sin(...)`。
- 选特征类型（字段详见 `references/config-schema.md`，选型/配方见 `references/cookbook.md`）：
  - 回转件（壳体、盖、盘、旋钮）→ `revolve`（段：`line` / `arc`+`bulge` / `interp` / `ellipse`；可选 `frame` 换局部轴）；
  - 方盒机身、圆柱、圆台、球/椭球、圆环 → `primitive`（盒带 `round_radius` 可整体圆角）；
  - 圆角矩形面板、跑道形、任意 2D 轮廓板件 → `extrude`（`rounded_rect` / `circle` / `ellipse` 或通用段）；
  - 瓶体/流线变截面外壳 → `loft`（多截面放样+封盖）；
  - 把手、提手、线缆、圆管 → `pipe`（3D 轨道+半径）；
  - 开孔/开座/开槽 → `boolean_cut`（圆柱或任意 primitive 刀具）或 `boolean`（`cut`/`union`/`intersect`，可 `consume`）；
  - 盒体/异形件圆角 → `primitive.box.round_radius` / `extrude rounded_rect` 优先；少量边或非盒体用 `fillet`；
  - 重复件/对称件 → `pattern`（`linear` / `circular` / `mirror`）；
  - 滚花圈 → `knurl_ring`（闭合四边形网格环，齿数/齿深/内径可调）；
  - 刻线/指示条 → `dial_mark`（定向薄盒）；
  - 外壳抽空/内腔 → `hollow`（`mode:"shell"` 开口壳 + `open:"top"/"bottom"/面索引`；`mode:"cavity"` 封闭内腔）；
  - 内部安装柱 → `screw_post`（底法兰、盲孔/通孔、可 `union_to` 外壳）；加强筋/隔板 → `rib`（三角/梯形/矩形隔墙，可 `union_to` 外壳）；
  - 内部件（PCB/电池/电机等）摆放 → `primitive`/`extrude`/`screw_post`/`rib` 用 `anchor: {on, at, offset}` 相对外壳 bbox 定位；
  - 内部布局校核 → 顶层 `checks`（`bbox_inside` / `gap` / `no_overlap`，失败写入 `problems` 并使 `ok=false`）。
- 给每个对象定 `layer`（渲染分区，带 hex）与 `material`（`M-01…` 命名，供 **Na渲染** 接手），
  并写 `expected.objects / bbox_min / bbox_max / bbox_tol` 作为自检断言。

**M1 自检**：`python -c "import json;json.load(open('model.json',encoding='utf-8-sig'))"` 通过；对象名与 `expected.objects` 一致。

---

## M2 建模（无头 Rhino）

```powershell
python scripts/nm_run.py --rhino "D:/Rhino 9/System/Rhino.exe" `
  --script scripts/nm_model.py --config scripts/model.json --timeout 240
```

- 启动一个干净 Rhino 实例（`/nosplash /notemplate /runscript`），脚本把模型写进 `work_dir`：
  `model_out.3dm`、`model.glb`、`model_report.json`、`nm_model_log.txt`、`nm_model_done.txt`（`OK` 或 `ERR`）。
- 看 `model_report.json`：`ok=true`、`problems=[]`、每个对象 `closed=true`、`volume_mm3>0`、bbox 在容差内。
  `closed=false` 多为轮廓首尾没接上或椭圆/样条端点不闭合；`bbox` 不符先查参数表达式的正负号/角度单位。
- 失败先看 `work_dir/nm_model_log.txt` 末尾的 traceback。
- 模板自带回归配置：`templates/model.example.json`（回转体 5 对象）、`templates/model.general.example.json`（22 对象，覆盖全部 v0.2 特征）、`templates/model.coverage.example.json`（21 对象，覆盖锥尖、竖面/定向拉伸、闭合放样、非满圈阵列、平头/两点圆管、盒刀、网格镜像，以及 v0.3 的封闭内腔盒/圆柱、开口底壳、独立螺丝柱盲孔/通孔/横向、梯形筋、锚定挤出等边界分支）、`templates/model.internal.example.json`（4 对象 + 8 项校核：开口壳 + 2 螺丝柱并壳 + 三角筋/矩形隔墙并壳 + PCB/电池/电机锚定布局 + bbox/间隙/干涉校核）。改脚本后四个模板都要跑通 `ok=true`、`problems=[]`，再跑旧案例 `model.json` 做回归（对象体积应完全一致）；改了 `checks` 相关代码时补一次故意违规的负向测试（应 `ok=false`、退出码 1）。

---

## M3 出图（`views.json` + `nm_view.py`）

```powershell
python scripts/nm_run.py --rhino "D:/Rhino 9/System/Rhino.exe" `
  --script scripts/nm_view.py --config scripts/views.json `
  --open work/model_out.3dm --timeout 300
```

三类视图的标准配法：

| 用途 | 配置 | 备注 |
| --- | --- | --- |
| 正/侧/顶「类正交」 | `projection: perspective` + 长焦 `lens 300–340` + 远机位（≥ 8×物高）+ `fit {"height_px":…}`（顶视 `width_px`） | 不用 `parallel`：Rhino 透视取景由探针拟合最稳；正视图要供 `nm_compare` 直接使用 |
| 透视主图 | `display_mode: Rendered` + `lens 85` + 近机位 + `fit {"height_px":…, "probe_mode": "Shaded"}` | 探针用 Shaded（背景均匀），再切 Rendered 终拍 |
| 特写（旋钮/孔口） | `display_mode: Rendered`，不写 `fit` | 手工构图，让主体占画面 35–45% |

- `fit` 的探针**必须与成图同分辨率**（Rhino 取景随 Height 变化）；每张图最多 3 轮探针，`|k−1|<0.008` 收敛。
- 检查 `views_report.json`：所有 `views[].ok = true`；建议人工看一遍每张 PNG（取景是否过小/偏位、有无露底/穿模）。

---

## M4 对比校核（`compare.json` + `nm_compare.py`）

```powershell
python scripts/nm_compare.py --config scripts/compare.json
```

- 纯 Python + numpy（不需要 PIL）：读原草图 + 模型正视图（+ 参考图截块），输出到 `out_dir`：
  - `overlay_front.png`：草图放大 `zoom` 倍，叠加模型轮廓（半透明蓝填充 + 深蓝描边）+ 草图旋钮拟合圆（紫红）；
  - `side_by_side.png`：草图 | 模型正视 | 参考渲染（等高对齐，白底）；
  - `compare_report.json`：轮廓 bbox、mm/px、接缝/旋钮拟合、逐点半宽误差、IoU、高宽比。
- 判读要点：
  - `checks.iou_silhouette` ≥ 0.97（好 ≥ 0.985）；
  - `checks.width_profile.rmse_pct_of_R` ≤ 2%（好 ≤ 1%）；
  - `checks.aspect_rel_diff_pct` ≤ 1%；
  - `knob_sketch_vs_model.delta_diameter_mm` ≤ 1 mm；
  - `overlay_front.png` 中蓝边应贴住墨线中线；若系统性整体偏移/缩放 → 先查锚点与中心虚线（见 gotchas）；若局部偏差 → 回 M1 调对应参数（`r_b`、`Hd`、`z_seam`、`knob_z`…）。
- 每轮改动写入 `误差日志.md`：问题 → 修正 → 量化前后值。**不要**只留最终值。

---

## M5 交付（中文项目目录）

```
<项目>/Na建模/case-XX-<名称>/
├── 01_读图与方案/  读图档案.md   建模方案.md   误差日志.md
├── 02_模型/        <名称>.3dm  <名称>.glb  model_report.json  views_report.json
│   └── 预览/       正视图_Shaded.png 侧视图_Shaded.png 顶视图_Shaded.png
│                   主视角_渲染.png 正面34_渲染.png 顶部34_渲染.png 旋钮特写_渲染.png …
├── 03_对比图/      对比板.png（一页式总览） 轮廓叠加_正视.png 三图并排_草图-模型-参考.png
│                   旋钮_草图放大校核.png compare_report.json
└── 99_脚本与配置/  model.json views.json compare.json board.json + 脚本副本
```

- 交付前逐项核对：`model_report.ok`、`views_report.ok`、所有对象 `closed`、对比指标在阈值内、文档中所有假设都有标签。
- 生成对比板（可选但推荐）：按 `templates/board.example.json` 写 `board.json`（源图裁剪框可用小脚本/看图确定），
  `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/make_board.ps1 -ConfigPath scripts/board.json -OutPath <项目>/03_对比图/对比板.png`，并**目检**文字是否溢出/缺字、图片是否错位。
- **可选的质感对照**：用 **Na渲染**（`rhino-blender-render` 技能）导入 `<名称>.glb`，按 `M-0x` 重建 PBR 材质出终图，和参考渲染并排对比。

### 交付检查清单

- [ ] 锚定尺寸与 `mm_per_px` 在读图档案中有明确出处；`[作者决定]`/`[待确认]` 标签齐全
- [ ] `model_report.json`：`ok=true`、`problems=[]`、对象闭合、bbox 通过
- [ ] `views_report.json`：全部 `ok=true`；7 张（或更多）预览图人工过目
- [ ] `compare_report.json`：IoU / RMSE / 高宽比 / 旋钮口径达标，且与文档数字一致
- [ ] `误差日志.md` 记录每轮问题—修正—数值变化；剩余偏差有解释
- [ ] 模型对象带 `M-01…` 材质名与分区图层，可直接交 Na渲染
- [ ] 中文项目目录里只有最终副本；临时文件留在 ASCII 工作目录
