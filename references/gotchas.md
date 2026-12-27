# 踩坑与经验（gotchas）

按「现象 → 原因 → 处理」记录 Na建模 流水线里真实踩过的坑，供复用脚本时直接规避。

## A. 无头 Rhino 与 IronPython

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 脚本在 Rhino 里不执行 / 打不开文件 | 宏路径含中文或空格 | 工作目录、脚本、配置、3dm 全部放纯 ASCII 路径；`nm_run.py` 自动用 8.3 短路径包 `_-Open` / `_-RunPythonScript`；成品再复制到中文项目目录 |
| COM / SendKeys 偶发失败 | Rhino 窗口焦点与消息循环不确定 | 用 `nm_run.py` 的 `/nosplash /notemplate /runscript="…"` 新起进程；配置通过环境变量 `NM_CFG` 传入；轮询 `<stem>_done.txt`（`OK`/`ERR`）判断完成，结束后 `taskkill /T /F` 清场 |
| 语法错误 / 关键字参数报错 | Rhino 内是 IronPython 2.7 | Rhino 侧脚本（`nm_rhino_lib.py`、`nm_model.py`、`nm_view.py`）不用 f-string、不用仅 Py3 语法；用 `%` 格式化；`nm_run.py` 与 `nm_compare.py` 在外部用 Python 3 |
| `Vector3d` 没有 `.normalized()` | RhinoCommon 的 Vector3d 无此方法 | 用库里自写的 `_unit(v)`（除长度） |
| `Mesh.Vertices.Add((x,y,z))` 报错 | 重载需要 `Point3d` | 传 `rg.Point3d` |
| `vp.WorldAxesIconVisible` 不存在 | API 名不同/已移除 | 不设；用 `ConstructionGridVisible/AxesVisible=False` 即可 |
| 日志里打印的相机值滞后一拍 | `rs.ViewCameraTarget/rs.ViewCameraLens` 延迟生效 | 无害；在真正 `CaptureToBitmap` 前已 `Redraw + RhinoApp.Wait` |
| 倒圆角圆弧方向反了 / 鼓包方向错 | `bulge = tan(θ/4)`，正负决定凸向 | 底部圆角从 `(r_flat, 0)` 到 `(R, r_b)` 用 **负** bulge `-0.41421356`；盘缘圆角同理；不确定时翻符号看 `model_report` 的 bbox/体积 |
| 旋转体不闭合 / 不是 solid | 轮廓首尾没接上，或端点不在 r=0 轴线上 | 轮廓写成显式闭环（最后一段回到 `start`）；`normalize_brep` 会兜底 `CapPlanarHoles` + 反向翻转，但不要依赖它 |
| 布尔开孔失败或留薄皮 | 圆柱起点正好贴在曲面上（共面） | 起点放在表面外 0.6 mm，`height = 0.6 + 切入深度`，沿该处表面法线 |
| 椭圆/样条旋转后出现一圈折面 | 采样点太少或直接用折线 | `ellipse` 段内部把采样点再拟合为三次 NURBS；采样 `n=24–32` |
| 自由肩部过渡生硬 | 控制点太少 | `interp` 给 6–8 个沿曲线分布的 `[r,z]`，终点落在椭圆/相邻段端点上 |

## B. 视图取景（`nm_view.py`）

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 同一模型换输出尺寸/镜头后取景比例大变，甚至裁切 | Rhino `ViewCapture` 的透视取景**不随 Height 等比缩放**，且随 W/H、镜头变化 | 用 `fit` 探针循环：探针分辨率 = 成图分辨率，实测轮廓占比后沿视点射线移动相机（`k = 目标/实测`，3 轮内收敛到 `|k−1|<0.008`） |
| 探针量出的轮廓不准 / 全黑 | 探针用了 Rendered（背景渐变 + 阴影） | `probe_mode` 用 `Shaded`（背景=角落纯色），成图再切 `Rendered` |
| 「类正交」视图边缘有透视感 / 比例飘 | 用了普通镜头或近机位 | 用 `projection: perspective` + `lens 300–340` + 远机位（≥8× 物高，如 1500 mm），比 `parallel` + ZoomBoundingBox 更可控；正视图直接给 `nm_compare` 使用 |
| 成图高/宽比例与真实几何差 ~1% | 非方形捕获下 x / y 像素尺度轻微不一致（实测 900×1400：6.857 vs 6.921 px/mm） | 比对脚本 `nm_compare` 对模型图做**分轴标定**（x 用宽、y 用高），不要把单一 px/mm 当两轴通用 |
| 特写图主体太小 | 给特写也加了 `fit` | 特写不写 `fit`，手工调 `camera/target/lens` 让主体占画面 35–45% |
| Rendered 图有噪点/糊 | 采样未完成 | `settle` ≥ 1.2 s；必要时 `RhinoApp.Wait()`（`_capture` 已内置） |

## C. 草图量测（`nm_compare.py` / `measure`）

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 轮廓底缘/顶缘多出 5–8 px，叠加整体下移、高度偏大 | **中轴虚线**伸出产品外，被当成轮廓 | `rows_extent(drop_axis_x=…)` 丢弃「长度 ≤3 px 且中点距中轴 ≤4 px」的行程；`x_range` 中点即中轴 |
| 轮廓宽偶尔多 1–2 px | 墨线局部毛刺 / 相邻列压边 | 取「全宽行中位数」作左右边（`robust_extents`）；`x_range` 屏蔽邻列 |
| 模型轮廓内部有空洞 | 深色/高光像素恰好与背景同色 | 模型掩膜按逐行 `[xl,xr]` 填充为实心（正视/侧视为逐行凸） |
| 旋钮半径越拟合越大、圆心偏上 | 二值膨胀覆盖率饱和为 1.0，半径落在墨线外缘 | 改用亮度最小化 + 双线性亚像素采样（120 角点）；按上下左右半圆复核圆心 |
| 接缝检测跳行 | 只看「比邻域暗 45%」 | 平滑后取最暗行 + 阈值内 ±4 行按暗度加权质心 |
| 内参考渲染图自动量测不稳 | 背景是渐变/阴影，非纯色 | 参考图只做人工/直尺侧读（标「≈」）；不参与自动阈值量测 |
| 草图与参考图对不上（接缝/旋钮高度差 2–3 mm） | 两源本身不一致（手绘 vs AI 渲染） | 两值都记录，模型取折中并在参数表标 `[作者决定]` |
| `pip install pillow` 不可用 | Blender 自带 Python 无 PIL | `nm_compare.py` 自带纯 numpy PNG 解码/编码（zlib + 5 种行滤波）；`nm_view.py` 在 Rhino 内用 `System.Drawing.Bitmap` 量 bbox |

## D. 脚本与工具链杂项

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| PowerShell 跑 `.ps1` 被策略拦截 | 默认执行策略 | `powershell.exe -NoProfile -ExecutionPolicy Bypass -File xxx.ps1` |
| PS 脚本中文乱码/解析错 | PS 5.1 把无 BOM 的 UTF-8 当 ANSI | 含中文的 `.ps1` 存为 **UTF-8 with BOM**（`encoding='utf-8-sig'`） |
| `Add-Type -AssemblyName System.Drawing.Drawing2D` 报找不到程序集 | 没有这个程序集（在 System.Drawing 内） | 只 `Add-Type -AssemblyName System.Drawing` |
| `Graphics.DrawImage` 重载选到 `Point[]` 报错 | 传了 `ImageAttributes` 后重载解析歧义 | 用 `DrawImage(img, RectangleF, RectangleF, GraphicsUnit)` 四参版本 |
| 控制台中文输出乱码 | 代码页 | 先 `[Console]::OutputEncoding=[Text.Encoding]::UTF8`；Python 用 `-X utf8`；读文件 `Get-Content -Encoding UTF8` |
| `Get-Content log` 中文乱码 | PS 5.1 默认按 ANSI 读 | 显式 `-Encoding UTF8` |
| 清理临时图把手头成品删了 | 通配符 `t*.png` 同时匹配 `top_ortho.png` / `top34_persp.png` | 清理用精确名单或更具体前缀（如 `t[0-9]_*.png`）；成品先复制再清理 |
| 模型/配置 JSON 在 Rhino 里读中文失败 | 编码 | `load_json` 用 `utf-8-sig` 兼容带 BOM；文件保存为无 BOM UTF-8 |

## E. 命名与交接（给 Na渲染）

- 对象名用「部件_细分」（`Dome_Cream`、`Body_Aluminum`、`Knob_Dial`、`Knob_Knurl`、`Knob_Indicator`），图层名 = 渲染分区（带 hex 色），材质名用 **`M-01…`**：Na渲染 的 `zones.json` 按材质名/颜色匹配分区，`look.json` 的 `materials` 以 `M-0x` 为 key。
- 旋钮拆成 3 个对象（盘 / 滚花 / 指示条）方便 Na渲染 给不同材质（车削铝 vs 拉丝铝 vs 白色标记）。
- 汇出 GLB 用 `L.export_glb`（Rhino 9 `FileGltf.Write` 或回退），文件大小与耗时写进 `model_report.json.glb`。
- 参考渲染图是「设计目标」不是正交真值：只用于三角校核与材质/细节参照，不直接量取硬尺寸。
