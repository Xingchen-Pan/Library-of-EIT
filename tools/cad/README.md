# CAD 图纸提取工具

本目录保存从 `cad/` 下的 DWG 图纸生成 `assets/models/eit-library/cad-v1/floor-data.json` 的一次性工具。它们不属于应用运行时依赖，也不在 CI 中执行。

## 环境

- Node.js 20 及以上。
- `@mlightcad/libredwg-web@0.9.8`（基于 LibreDWG 的 WASM 解析器，GPL-3.0，仅作为本地预处理工具使用，不随应用分发）。
- 数据源为 AutoCAD 2007 格式（AC1021）的三层室内平面布置图，单位为毫米（`INSUNITS = 4`）。

```sh
npm install --no-save @mlightcad/libredwg-web@0.9.8
```

## 步骤

从仓库根目录执行：

```sh
node tools/cad/extract_dwg.mjs "cad/I-10-02-二层平面布置、索引图(1).dwg" cad/probe-2F.json
node tools/cad/extract_dwg.mjs "cad/I-10-03-三层平面布置、索引图(1).dwg" cad/probe-3F.json
node tools/cad/extract_dwg.mjs "cad/I-10-05-五层平面布置、索引图(1).dwg" cad/probe-5F.json
node tools/cad/extract_doors.mjs "cad/I-10-02-二层平面布置、索引图(1).dwg" cad/doors-2F.json
node tools/cad/extract_doors.mjs "cad/I-10-03-三层平面布置、索引图(1).dwg" cad/doors-3F.json
node tools/cad/extract_doors.mjs "cad/I-10-05-五层平面布置、索引图(1).dwg" cad/doors-5F.json
node tools/cad/build_floor_data.mjs
```

`extract_dwg.mjs` 展开图块引用（含嵌套块与镜像变换），把模型空间中的线、多段线、圆弧、文字和填充边界转换到世界坐标；`extract_doors.mjs` 提取门扇图块（`$DorLib2D$`、`门套门单扇/对开/子母` 等）的世界位置、朝向和宽度；`build_floor_data.mjs` 按墙层、书架矩形和房间文字归类，按门洞断开墙段，并提取中庭圆、桌椅矩形和楼梯中心，生成楼层几何、书架 ID、入口/竖向交通点、门扇、细节要素和三个标定点。

`cad/probe-*.json` 与 `cad/doors-*.json` 是中间产物，已在 `.gitignore` 中忽略；权威派生结果是提交入库的 `floor-data.json`。

生成后的 Blender 构建、glTF 优化和清单校验见[资产目录说明](../../assets/models/eit-library/cad-v1/README.md)。

## 平面图渲染（PNG）

`render_plan.py` 直接把图纸渲染成高分辨率平面图，供查看与打印。它读取 `cad/probe-*.json`（原始世界坐标几何与文字）和 `floor-data.json`（楼板轮廓、书架排、中庭），按图层着色绘制墙体、隔墙、门窗、楼梯电梯、家具、洁具和房间名，并叠加书架（按 `type` 着色、支持任意角度与弧形/环形书架，页眉附“书架类型×数量”图例）与中庭洞口，附图名、指北针和比例尺。渲染用的是图纸原始几何（门口按建筑师所绘断开），不依赖三维模型的墙段裁剪。

需要 Pillow（`python -m pip install pillow`）和系统中文字体（Windows 微软雅黑）。从仓库根目录执行：

```sh
python tools/cad/render_plan.py                 # 三层，输出 cad/plans/floor-<id>-plan.png
python tools/cad/render_plan.py --floor 3F --width 4200
python tools/cad/render_plan.py --grid          # 叠加 A–H / 1–8 参照网格，输出 floor-<id>-grid.png
```

输出为约 4200 px 宽的 PNG。`cad/plans/` 是渲染产物，可按需重新生成。网格列 A–H 自西向东、行 1–8 自北向南，覆盖 `source.plan_bbox_mm`，每格约 9 m；`grid_spec`/`cell_center` 与照片定位工具共用同一套网格定义。

## 三维模型预览渲染

`render_model.py` 用 Blender Cycles 渲染已构建 `.blend` 的快速预览，便于与照片对照检查风格：

```sh
blender -b --python tools/cad/render_model.py -- \
  --blend assets/models/eit-library/cad-v1/floor-5f.blend \
  --out cad/plans/model-5f-atrium.png --view atrium --samples 16
```

预设视角：`overview`（整体俯视）、`atrium`（中庭）、`tabletop`（阅览区俯视）、`north`、`top`（正交顶视）；2F 另有 `hall_top`（中庭正交俯视，27.5 m 视野）、`hall_boat`、`hall_desk_top`、`hall_aisle` 等机位。也可用 `--eye=x,y,z --target=x,y,z` 指定任意相机（自定义机位为世界坐标，2F 楼面在 y=5.4，z 需自行加上标高）。产物在 `cad/plans/`，用于和现场照片比较材质、比例与风格。

## 2F 中庭数据与二维图（refine_2f_atrium.py / render_2f_atrium_plan.py）

`refine_2f_atrium.py` 只替换 `floor-data.json` 的 2F 记录：把 CAD 的设计稿楼面改成实馆中庭——R=14.35 m 圆板、三道等距石环 3.10/6.475/9.85、`details.atrium_hall`（R=10.5 m 中庭、20 拱券、外圈木环墙 R13.79–14.20 与 12 处补板、两级圆台、帆船、展书）、28 条弧形书架（`arc-low` 20 + `arc-wall` 8）、8 条 `details.arc_desks`、3 个书架标定点；墙体、门扇、入口、连接点、房间与桌椅清空。常量（第一/二圈背板 4.43/7.80、第三圈 10.85、外圈 13.79、列宽 0.95/1.05 m、圆台与船尺寸）集中在脚本顶部，改完重跑即可。

```sh
python tools/cad/refine_2f_atrium.py          # 写回 floor-data.json
python tools/cad/refine_2f_atrium.py --check  # 只打印书架/书桌数量与半径
python tools/cad/render_2f_atrium_plan.py     # cad/plans/floor-2f-atrium.png（带图例/指北针/比例尺）
python tools/cad/check_2f.py                  # 环带居中与贴合自检 -> cad/plans/floor-2f-layout-check.json
```

`render_2f_atrium_plan.py` 从 `floor-data.json` 直接绘制中庭二维图：拱券圆墙与 20 根柱、三道石环、外圈木环墙/补板、书架（按类型着色并标编号）、弧形书桌与座椅、圆台、帆船与展书。`check_2f.py` 检查：两个环带内“书架+桌+椅”组合体是否居中（0.0 mm）、书架背板与书桌内边（10 mm）、第三圈与拱券壁龛内皮（0 mm）、外圈书架与木墙（0 mm）、补板与书架端缝（<0.02°）、外圈开口总角度。

## 2F 手改对照（inspect_blend.py / measure_2f_ring.py / annotate_2f_top.py）

- `inspect_blend.py`：把 .blend 的全部对象（父子、位置、旋转、尺寸、世界包围盒、顶点数、材质、extras）导出为 JSON，用于逐对象对比手改前后的文件。
- `measure_2f_ring.py`：统计外圈环墙/补板/弧形书架的半径与方位角范围，核对缺口与标注位置。
- `annotate_2f_top.py`：在 `render_model.py --view hand_top` 的正射俯视图上叠加半径环（4.70/6.75/…/13.8/14.2）、方位与 C93–C100 标签，便于用户圈选改动。

## 5F 精简与补全、书架重提（refine_5f.mjs）

在 `build_floor_data.mjs` 之后运行，仅对 `floor-data.json` 的 5F 做后处理（可重复：先重跑 build_floor_data 再跑本工具）：

```sh
node tools/cad/build_floor_data.mjs
node tools/cad/refine_5f.mjs
```

- 删 `facade` 外包柱墩与贴外轮廓的结构柱/短墙墩；
- 占用网格洪泛填充识别闭合房间，写入房间轮廓 `details.roofs`（2.8 m 体块），并隐藏内部隔墙/家具/门；两侧玻璃研讨室按墙体包络手动补入；
- 补 ≤300 mm 的悬空墙端断口（不封门洞）；
- 删墙已删而残留的门扇、靠外轮廓的孤立小墙碎片；置 `show_doors=false` 不渲染开启门扇；
- 置 `show_dome=false`、`show_plants=false`；
- **重建书架清单**：按旋转无关的最小外接矩形识别全部 1000×450 书架底矩形（含 45°/135° 斜向排），沿排向以 1000 mm 间距串成 3 跨书架排；按手写分布图判型（斜向 5 排组=1号、斜向 3/4 排组=2号、东西两侧=3号、南侧=1号）；识别贴墙“带叉矩形”为单面书架；再按手写图与照片新增 8 个微弧形古典书架（`arc.kind=arc`）、2 个环形书柜（`arc.kind=ring`）、北侧经典阅览室的 2 组斜墙古典书柜与 11 段长墙古典书柜。每条书架带 `type`/`type_name`/`tiers`/`double_sided`/`arc`。手写图对齐与坐标换算见 `annotated_plan.py`，配准见 `align_annotation.py`。

## 手写分布图的配准与读取（一次性）

用户把书架类型标注在 `cad/plans/floor-5f-plan.png` 的打印件上（蓝色笔迹）。两个辅助脚本只在需要重新读取手写图时使用：

```sh
python tools/cad/align_annotation.py <标注截图>     # FFT 互相关求 scale/offset
python tools/cad/annotated_plan.py clusters         # 蓝墨聚类并按平面 mm 输出最近书架
python tools/cad/annotated_plan.py regions 2.2      # 按平面坐标裁剪标注图（带红色书架框）
```

`align_annotation.py` 输出的 `SCALE`/`DX`/`DY` 常量写在 `annotated_plan.py` 顶部；换一张标注图时按输出更新。`annotated_plan.py` 的坐标换算为 `plan_px = (plan_mm - view_origin) * render_scale * SCALE + offset`，与 `render_plan.py` 的 4200 px 渲染一致。

## 室内照片定位

`map_photos.py` 把 `photos/<楼层>/` 下的照片对应到平面位置。定位依据是 `photos/manifest.csv` 里的位置线索（网格编号 / 书架号 / 房间名 / 显式坐标）加照片 EXIF（GPS、罗盘朝向、时间）；若会话模型可读图，我也会直接查看画面内容辅助判断。该工具不读像素，只做可复现的坐标解析、最近要素匹配与标注图输出。

```sh
python tools/cad/map_photos.py                  # 读 photos/ + photos/manifest.csv
```

产出 `cad/plans/floor-<id>-photos.png`（站位标记 + 视锥，绿=已定位、红=未定位）、`photos/resolved.csv` 与 `resolved.json`（每张照片的坐标、最近书架/房间/电梯楼梯及距离、EXIF 摘要）。定位优先级：显式坐标 > 书架号 > 网格 > 房间名 > EXIF GPS。HEIC 需先转 JPG/PNG。照片目录与填写说明见 [photos/README.md](../../photos/README.md)。

## 按拍摄路线推断照片位置

只知道拍摄路线、没有逐张标注时，用 `route_map.py`：它不读画面像素，只按「内圈逆时针 → 外圈逆时针」的声明路线、时间顺序和 GPS 聚类，把照片沿平面路径均分，并给出最近竖向交通/书架与置信度。

```sh
python tools/cad/route_map.py --floor 5F --inner-count 22
python tools/cad/route_map.py --floor 5F --inner-count 22 \
    --anchors "1=60700,45300;7=42666,21000;23=67550,49500"
```

产出 `cad/plans/floor-<id>-route.png`（内圈绿线、外圈棕线、照片编号点）、`photos/route-<id>-provisional.csv` 与 `route-<id>-review.md`（按内/外圈分组的核对表）。结果明确标注为推断；给出少量锚点照片编号后，`--anchors` 会把锚点钉住、其余按段插值。

Windows 自带 OCR 可用 `ocr_photos.ps1`（Windows PowerShell 5.1，`Windows.Media.Ocr`）尝试识别照片中的房间名/架号：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/cad/ocr_photos.ps1 -Folder "photos/5F"
```

注意：远景/夜景照片的 OCR 命中率很低（书架孔洞、灯带会被误识别）；但对**近距、正对、受光均匀的标识**有效（用「东电梯厅 / 5F-C07 / A—B」合成标牌验证，可正确识别）。因此重拍时把房间名牌、书架端头牌、电梯编号拍清楚，OCR 就能自动提取这些定位锚点。

## 5F 室内贴合后处理与自检（第六轮）

`refine_5f_interior.py` 在 `refine_5f.mjs` 之后运行，只改 5F：补 `Classic_North_Wall`（经典阅览室北侧外墙内表面，含两段斜墙）与 `Atrium_Ring_Wall_00…07`（中庭回廊 r 13.8–14.2 m 的 8 段弧形实墙）；把 28 个中间环无关房间改为逐间封闭体块并按 003 术语命名（CAD 无文字时 `ROOM-UNKNOWN-xx`），统一写进 `details.room_blocks` / `details.room_block_collection`；按房间墙与体块把墙挂 3 号重贴（书口朝开放侧、背板与墙 8 mm）、经典长墙与斜墙书架贴新内墙、微弧形书架贴弧形实墙并朝中庭、环形书柜书脊朝外；补建 4 个三联 3 号并重排 `5F-Cxx` 序号。5F 重建流程变为：

```sh
node tools/cad/build_floor_data.mjs
node tools/cad/refine_5f.mjs
python tools/cad/refine_5f_interior.py
blender -b --python assets/models/eit-library/cad-v1/build_floor.py -- \
  --data assets/models/eit-library/cad-v1/floor-data.json --floor 5F \
  --blend assets/models/eit-library/cad-v1/floor-5f.blend \
  --glb assets/models/eit-library/cad-v1/floor-5f.source.glb
```

`check_5f.py` 是数据端自检：输出靠墙书架普查（书架、类型、房间、贴的墙、朝向向量、缝隙 mm）、微弧形书架贴合度、补建 3 号碰撞与房间体块清单；结果写入 `cad/plans/floor-5f-shelf-survey.json` 与 `cad/plans/floor-5f-selfcheck.md`。

```sh
python tools/cad/check_5f.py
```

`check_5f_model.py` 是成品 `.blend` 的几何自检：书架网格与高度、背板到记录面的投影（8 mm 缝）、环形书柜书脊顶点半径、微弧形书架书页深度带、房间体块底面/顶面/集合；结果写入 `cad/plans/floor-5f-model-check.json`。

```sh
blender -b --python tools/cad/check_5f_model.py -- \
  --blend assets/models/eit-library/cad-v1/floor-5f.blend \
  --data assets/models/eit-library/cad-v1/floor-data.json \
  --out cad/plans/floor-5f-model-check.json
```

`render_model.py` 第六轮新增视角：`classic_top`（经典阅览室正交顶视）、`classic_wide`（经典阅览室透视角）、`ring`（环形书柜特写）。

## 5F 网格对照图（第七轮）

`render_grid_base.py` 把 `floor-5f.blend` 渲染成三张无标注的正射俯视底图（+Y 朝北，与 CAD 平面同向）：

- `main`：整层 69 × 69 m，60 px/m，4140 × 4140；
- `atrium`：中庭书架区 32 × 32 m，110 px/m，3520 × 3520；
- `classic`：经典阅览室 41 × 12 m，90 px/m，3690 × 1080。

渲染用 EEVEE + 纯 Emission 平涂材质（无阴影、泛光、景深），并把栏杆染成蓝色、室内墙内表面染成橙色，便于识别“实墙界线/栏杆界线”。为使书脊朝向在俯视图中可辨，渲染时按书架顶盖高度做剖切：隐藏各书架的顶盖/檐口与环形书柜台面，让书顶和空书架板露出（墙体和房间体块保持完整高度）；同时隐藏楼下中庭鼓形墙与标牌。

```sh
blender -b --python tools/cad/render_grid_base.py -- \
  --blend assets/models/eit-library/cad-v1/floor-5f.blend \
  --data assets/models/eit-library/cad-v1/floor-data.json \
  --out-dir cad/plans
```

`annotate_grid_plan.py` 在底图上叠加网格、列标/行标、指北针、0–10 m 比例尺、5F 标高、半透明房间名与最小字号书架编号，并做像素级自检：

```sh
python tools/cad/annotate_grid_plan.py
```

输出 `cad/plans/floor-5f-grid.png`（主图）、`floor-5f-grid-atrium.png`（中庭局部）、`floor-5f-grid-classic.png`（经典阅览室局部）与自检报告 `floor-5f-grid-check.json`。主图 3 m 网格（楼层 68.2 m，2 m 网格为 34 格 > 12 格，按规则改用 3 m），23 × 23 格，列标顺延 A–W、行标 1–23；局部图 1 m 网格，分别 32 × 32（A–AF / 1–32）与 41 × 12（A–AO / 1–12）。网格线为 35% 深灰细线，列标/行标在画布白边内；房间名字号小于网格标注、书架编号最小并带白描边。底图为中间产物，脚本可随时重生成（仓库只保留带标注成品）。

## 5F revised 增量建模与按列拆分（第八轮）

`augment_revised_5f.py` 以 `floor-5f-revised.blend` 为输入，新增 8 个 RoomPlaster 体块、4 面 WoodPanel 墙和 4 组 8 列 3 号，并把场景中实际存在的书架网格按原跨数/面数切开、封口、保留原书；两个环形柜切出朝中庭的 90° 缺口。 revised 文件不保存，结果覆盖 `floor-5f.blend` 并导出同目录 GLB。

```sh
blender -b --python tools/cad/augment_revised_5f.py -- \
  --source assets/models/eit-library/cad-v1/floor-5f-revised.blend \
  --data assets/models/eit-library/cad-v1/floor-data.json \
  --out assets/models/eit-library/cad-v1/floor-5f.blend \
  --glb assets/models/eit-library/cad-v1/floor-5f.glb
blender -b --python tools/cad/check_revised_increment.py -- \
  --source assets/models/eit-library/cad-v1/floor-5f-revised.blend \
  --final assets/models/eit-library/cad-v1/floor-5f.blend \
  --data assets/models/eit-library/cad-v1/floor-data.json \
  --out cad/plans/floor-5f-increment-check.json
```

`render_increment.py` 的 `top/middle/wall/contact/ring` 视角输出交付与自检截图。`tests/unit/floor-5f-increment.test.ts` 对成品 GLB 的节点名、8 体块、4 墙、32 个新 3 号列、拆分数量、90° 环形缺口及书脊朝向作回归检查。

## 5F 标注切除与自然书列（第九轮）

`refine_round9_5f.py` 读取当前 `floor-5f.blend`，以 `floor-5f-revised.blend` 中完整环形书盒为内容来源，执行绿叉组删除、粉色组双面化、中间体块竖直切除、四段弧形木板补齐、方块统一尺寸、经典斜墙柜朝向修正。环形柜不用等角切分：先合并所有层书盒的角度区间，只在完全无书的间隙设置列边界。

```sh
blender -b --python tools/cad/refine_round9_5f.py -- \
  --source assets/models/eit-library/cad-v1/floor-5f.pre-round9.blend \
  --original assets/models/eit-library/cad-v1/floor-5f-revised.blend \
  --data assets/models/eit-library/cad-v1/floor-data.json \
  --out assets/models/eit-library/cad-v1/floor-5f.blend \
  --glb assets/models/eit-library/cad-v1/floor-5f.glb \
  --report cad/plans/floor-5f-round9-build.json
blender -b --python tools/cad/check_round9_5f.py -- \
  --blend assets/models/eit-library/cad-v1/floor-5f.blend \
  --build-report cad/plans/floor-5f-round9-build.json \
  --out cad/plans/floor-5f-round9-check.json
```

`render_round9.py` 输出 top/ring-left/ring-right/middle/classic 五个视角；最终 rings 和 classic 用左右两幅合成。注意 `BVHTree.FromObject` 使用对象局部坐标，墙距测量必须先乘 `wall.matrix_world.inverted()`，否则会把父级标高误算为墙缝。

## 已知约定与限制

- 墙体按图层语义给定厚度与高度（结构墙 0.24 m、幕墙 0.16 m、隔墙 0.10–0.12 m、玻璃隔断 0.05 m），与图纸双线轮廓近似，不重建精确墙厚；门洞按门扇图块宽度在墙段中断开。
- 书架由平面图中 1000 × 450 mm 的书架底部矩形识别，按 1 m 间距聚合成书架排；阅览桌（1800×600）与座椅（450×400）按 layer 0 矩形落位。
- 楼板取结构墙与幕墙点的凸包；3F/5F 按 `A-看线` 圆开出中庭洞口并设玻璃栏杆，2F 不开洞（第十一轮后 2F 改为中庭圆板，见上节）。
- 2F 中心区在 CAD 中是设计稿的成排阅览桌椅，与 2026-12-08 实馆照片不符：2F 只沿用 CAD 的 R=10.5 m 圆、20 根柱（方位 9°+18°k）与拱券尺寸，室内书架/书桌/圆台/帆船按照片与用户口述重建（`refine_2f_atrium.py`）。
- 楼梯中心取图纸成对 r=1400 扶手弧的中点，Blender 端建模为螺旋踏步近似；电梯为井道内轿厢示意。
- 原始图纸中另有多份未与主平面坐标对齐的家具/书架详图副本，本流程只使用与建筑主平面同坐标的矩形，避免把出图副本误当成实馆位置。
