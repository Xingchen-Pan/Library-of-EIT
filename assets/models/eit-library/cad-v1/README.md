# EIT 图书馆 CAD 楼层资产（eit-cad-v1）

`cad/` 中三张 AutoCAD 平面布置图（2F、3F、5F）的 Blender 源文件与发布用 GLB。书架、墙体、门洞与门扇、中庭、房间文字来自图纸；室内风格参考 2026-12-06 拍摄的 5F 现场照片（古典圆形中庭：黄铜＋深色木饰面＋米白石材＋白色穹顶＋拱形书龛；阅览区：黑色金属书架＋木层板＋彩色书＋暖色台灯＋拼花木地板）。2F 于 2026-12-08 按 `photos/2F/` 实馆照片重建为中庭研习大厅（见下文“2F 中庭”）。原始图纸与提取过程见[CAD 提取工具](../../../../tools/cad/README.md)。

## 风格实现（eit-cad-v1 第三轮）

| 部位 | 处理 |
| --- | --- |
| 楼板/地面 | 米白大理石楼板；5F 南北阅览区叠加程序生成的篮纹拼花木地板（内嵌纹理）。2F 为 R=10.95 m 圆板，内嵌 3.10/7.19/9.85 m 三道深色石环与 36 道径向石缝。 |
| 墙体 | 米白石材；结构墙底部加 0.16 m 深色木踢脚；门套与门扇为深色木，配黄铜把手。2F 圆墙为 0.45 m 厚、2.8 m 高，20 个半圆拱券壁龛（深 0.35 m）。 |
| 中庭 | 3F/5F 楼板开半径 10.5 m 圆洞；黄铜立柱＋深木扶手＋黄铜横杆＋石质压边；地面两道深色石inlay 环。 |
| 5F 圆形中庭 | 下方为素面圆柱鼓墙＋两道暖光灯带与底环（**无书龛环**，按实馆复核删除）；上方不建穹顶（按需求隐藏）。 |
| 2F 中庭 | 两级圆台（Ø4.8/Ø2.8 m）＋宁波帆船＋8 本展书；四圈微弧形胡桃木书架共 32 个、8 张弧形书桌各带 6 座；每象限 2 个贴墙弧形书架（最北两个 2 列）。 |
| 书架 | 按实馆 7 种书架类型建模，见下表；每个书架仍是 `kind=shelf` 的可拾取节点。 |
| 房间 | 5F 中间环 28 个无关房间改为逐间封闭体块（楼面 z=0 到 2.8 m，轮廓按墙体包络），删除 CAD 内隔墙/门洞/管井/洁具/家具，统一放进 `5F_Room_Blocks` 集合。2F 无房间。 |
| 家具 | 长桌：木桌面＋黑色单柱底座＋白色台灯（灯杆/灯座/灯罩）；座椅四种布色；按图纸桌模块自动补齐长边座位；环形书柜内置圆桌＋4 椅。2F 为弧形书桌＋皮革座椅＋黄铜立柱书靠。 |
| 标识 | 5F 电梯厅「5F 阅览区」、北侧「经典阅览室」、南侧「英文小说」标牌（中文字体转网格）；2F 圆台「请勿触摸展品」小牌与船艉「寧波」。 |
| 绿化 | 中庭四角白色花盆＋绿色植物体块（5F 按需求隐藏）。 |

### 5F 书架类型（按实馆照片与手写分布图）

| 类型 | 数量 | 形态 | 图纸/照片来源 |
| --- | --- | --- | --- |
| 1号书柜 | 30 | 双面岛式书架：3 跨 × 6 层、高 2.3 m、深 0.58 m，深炭灰钢框＋浅灰端板与书标牌；对角区 4 组（每组 5 排）＋南侧 10 排。 | `photos/shelf/1号书架*.jpg`；手写图注记 |
| 2号书柜 | 14 | 双面矮书架：4 层、高 1.25 m、深 0.56 m，深灰框＋浅银顶檐，端板带白色书标牌与深红告示牌；对角区 4 组（每组 3 排）＋南侧 2 排斜向。 | `photos/shelf/2号书架*.jpg`；手写图注记 |
| 3号书柜 | 39 | 单面靠墙书架：6 层、高 2.35 m、深 0.45 m，深炭灰钢框＋深色背板；东西两侧 16 排（独立排）＋墙挂单面单元 19 处＋第六轮补建 4 处（3 跨）。 | `photos/shelf/3号书架（6行8列）.jpg`；手写图注记 |
| 古典书柜（3列5行） | 2 | 胡桃木古典书柜：3 跨 × 5 层、高 2.85 m，凹槽壁柱＋叠级檐口＋拱形楣板＋带线脚踢脚。 | `photos/shelf/经典阅览室内古典书架.jpg`；北侧斜墙 |
| 古典书柜（5行） | 11 | 同上风格的长墙书柜段（1～3 跨 × 5 层），落在北墙 CAD 三联线书架符号处。 | 同上；北墙符号 |
| 微弧形古典书架（6层4列） | 8 | 弧形胡桃木古典书架：4 跨 × 6 层、高 2.7 m、弧半径 11.35 m、跨度 21.2°，中庭四周每象限 2 个，开口朝外。 | `photos/shelf/微弧形古典书架.jpg`；用户口述位置 |
| 环形书柜 | 2 | 环形矮书架：半径 1.9 m、3 层、高 1.05 m，深炭灰框＋实心外背板，书口朝内，内置圆桌与 4 把椅子；西北角 10 列、东北角 8 列。 | `photos/shelf/环形书架*.jpg`；用户口述位置 |

### 2F 中庭书架与书桌（2026-12-08）

| 类型 | 数量 | 形态 | 半径 / 方位 |
| --- | --- | --- | --- |
| `arc-low` 第一圈 | 4 | 3 行 × 6 列、高 1.15 m、深 0.45 m；厚出挑台面、线脚踢脚、凹槽壁柱，书口朝中庭 | 背板 4.43 m，方位 45°/135°/225°/315°（组合体居中于 3.10–6.475 环带） |
| `arc-low` 第二圈 | 8 | 3 行 × 4 列、高 1.15 m、深 0.45 m | 背板 7.80 m，每象限一对、跨对角留 3° 缝（组合体居中于 6.475–9.85 环带）；**每架后各一张书桌** |
| `arc-low` 第三圈 | 12 | 2 行 × 2 列、高 0.95 m、深 0.40 m；无书桌 | 背板 10.85 m（20 拱券壁龛内 12 个开间），方位 36/54/72、126/144/162、216/234/252、288/306/324 |
| `arc-wall` 贴墙 | 8 | 6 层 × 4 列（最北 2 个为 2 列）、高 2.70 m、深 0.45 m、灰白套书 | 背板 13.79 m，靠 13.79–14.20 m 连续木环墙 |
| `arc-desk` 书桌 | 12 | 弧形桌：深 0.60 m、桌面 0.78 m、内侧 0.28 m 深书靠＋黄铜立柱；第一圈每桌 6 座、第二圈每桌 4 座 | 外缘 5.04 m（第一圈 4 张）/ 8.41 m（第二圈 8 张）；每张桌与其书架同方位、内边距书架背板 10 mm |
| 外圈补板 | 12 | **13.65–13.79 m 薄板（厚 0.14 m）**，背面贴木墙，前面比书架挑檐退进 0.39 m | 外圈木环墙 4 段（北侧两处切除，开口 337.4–23.7°），保留 4 条轴向通道 |
| 地面环带 | 2 | 宽 0.16 m，`extra_rings_mm = [11250, 12960]` | 分别位于第三圈（拱下）书架外围、第四圈（贴墙）书架内侧，构成回廊边框 |
| 书桌椅 | — | 平桌面（0.78 m）＋紧贴书柜外侧的灯柱：每桌 3–4 根 Ø18 mm 铜柱（深色底板）撑起 Ø26 mm 横向铜管灯，管下 7 mm 暖光灯带，桌面为纯平木面 | 一、二圈 12 张桌通用，按实景侧视图复原 |

全部书架按列拆分为独立网格（`<shelf_id>-C1…Cn`），与 5F 一致；第一圈 6 列、第二圈 4 列、第三圈 2 列、外圈 2/4 列，2F 共 100 个列网格、32 个书架节点、12 张书桌。

2F 材质按实景照片：拱券与地砖奶油暖白（Marble 0.972/0.922/0.792、StoneWall 0.958/0.906/0.778），书柜与木饰面深红木色（WoodPanel 0.185/0.050/0.030、ShelfWood 0.235/0.065/0.038、WalnutDark 0.105/0.028/0.017）；3F/5F 保持原配色（按楼层切换）。验收渲染用 AgX Medium High Contrast + 暖色日光。

2F 圆台、帆船与展书参数记录在 `details.atrium_hall`：地坪 R=14.35 m、三道等距石环 R3.10/6.475/9.85、中庭拱券 R=10.5 m、20 拱券、壁柱宽 0.75 m、起拱 1.0 m、壁龛深 0.35 m；外圈木环墙 R13.79–14.20、8 个贴墙书架；回廊两侧环带 R11.25 / R12.96；圆台 Ø4.8 m（顶 0.95 m）与 Ø2.8 m（顶 1.20 m）；船长 3.60 m、宽 0.84 m、艏朝东北 45°、三桅 2.30/3.50/2.45 m；8 本展书按 45° 均布在 R=2.05 m。二维图见 `cad/plans/floor-2f-atrium.png`，三维验收图见 `cad/plans/model-2f-hall-{top,aerial,eye,ring3,boat}.png`，布局自检见 `cad/plans/floor-2f-layout-check.json`。


> 风格为“近似还原”，不追求照片级复刻：柱式、线脚、藻井雕花、真实布料与石材纹理未逐一建模。预览图见 `cad/plans/model-5f-{overview,atrium,top,tabletop,reading,north}.png`，书架类型特写见 `cad/plans/model-5f-shelf-{no1,no3,classic,curved,ring}.png`（`tools/cad/render_model.py` 渲染）；书架类型分布图见 `cad/plans/floor-5f-plan.png`（带图例）。

## 文件

| 路径 | 说明 |
| --- | --- |
| `floor-data.json` | 由 DWG 派生的楼层几何：楼板凸包、墙段（已按门洞断开）、书架排、入口、竖向交通、房间名、门扇、中庭/家具/楼梯细节和标定点。Blender 构建、SVG 与清单都以它为准。 |
| `build_floor.py` | Blender 4.5 无头构建脚本，读取 `floor-data.json`，输出 `.blend` 与未优化 GLB。 |
| `floor-{2f,3f,5f}.blend` | Blender 源文件（未优化资产）。 |
| `floor-{2f,3f,5f}.source.glb` | Blender 直接导出的未优化 GLB。 |
| `public/models/eit-library/cad-v1/floor-{2f,3f,5f}.glb` | glTF Transform 优化后的发布 GLB。 |
| `public/models/eit-library/cad-v1/floor-{2f,3f,5f}.plan.svg` | 二维平面图，`viewBox` 使用图纸毫米坐标。 |
| `public/models/eit-library/cad-v1/manifest.json` | 版本化楼层清单：模型 URL、二维原点/比例/轴向、楼面标高、书架映射、入口/连接点和三个标定点的实测误差。 |

## 坐标约定

- 二维图纸单位为毫米，`+x` 向右、`+y` 向下（南），上北下南。
- 三维世界单位为米、Y 轴向上；`+X` 对应图纸 `+x`，`+Z` 对应图纸 `+y`。
- 模型原点为 `transform.plan_origin`（图纸毫米），楼层节点 Y 坐标为 `elevation_m`。
- `plan → model`：`[(px - origin_x) / 1000, elevation_m, (py - origin_y) / 1000]`。

## 重新构建

需要 Blender 4.5（脚本使用其 Python API）和 Node.js。发布 GLB 使用 glTF Transform 4.5.1；不启用 Meshopt/Draco，Three.js 的 GLTFLoader 不需要额外解码器。

```sh
blender -b --python assets/models/eit-library/cad-v1/build_floor.py -- \
  --data assets/models/eit-library/cad-v1/floor-data.json --floor 3F \
  --blend assets/models/eit-library/cad-v1/floor-3f.blend \
  --glb assets/models/eit-library/cad-v1/floor-3f.source.glb

npx --yes @gltf-transform/cli@4.5.1 optimize \
  assets/models/eit-library/cad-v1/floor-3f.source.glb \
  public/models/eit-library/cad-v1/floor-3f.glb \
  --compress false --flatten false --join false --instance false \
  --simplify false --palette false --resample false \
  --texture-compress false --weld true --prune true --sparse true

bun run assets:floor:generate
bun run assets:floor:verify
```

5F 另需先跑精简/补全、书架重提与室内贴合后处理（删穹顶绿植与外圈柱墙、房间体块化、补墙断口、删悬空杂物、按手写图重建书架清单、内墙/墙挂书架/弧形与环形朝向）：

```sh
node tools/cad/build_floor_data.mjs   # 从 probe 重建 floor-data
node tools/cad/refine_5f.mjs          # 仅 5F 后处理（含书架类型判定与新增弧形/环形书柜）
python tools/cad/refine_5f_interior.py # 5F 内墙、逐间房间体块、墙挂书架重贴、补建 3 号
# 再对 5F 执行上面的 build_floor / optimize / generate / verify
```

2F 中庭由实馆照片重建，需在构建前运行数据后处理并用厂商脚本出二维图：

```sh
python tools/cad/refine_2f_atrium.py        # 只替换 2F：圆板、32 书架、8 书桌、中庭参数
python tools/cad/render_2f_atrium_plan.py   # 出 cad/plans/floor-2f-atrium.png
# 再对 2F 执行上面的 build_floor / optimize / generate / verify
```

优化时关闭 `flatten`、`join` 和 `compress`，保留 `EIT-Library/层/书架` 节点层级、`extras` 中的业务 ID 与可拾取网格；`verify` 会重新解析成品 GLB，核对重复 ID、跨层误配和标定误差。

## 语义节点

- `EIT-Library`：`kind=building`、`model_version`。
- `2F`/`3F`/`5F`：`kind=floor`、`floor_id`、`elevation_m`；楼层节点放置在该层标高。
- `Shelves/<shelf_id>`：`kind=shelf`、`shelf_id`、`floor_id`、`type`、`type_name`、`bays`、`tiers`、`length_m`、`depth_m`、`rotation_deg`（弧形/环形书架另带 `arc`：圆心、半径、起止角、朝向）；每个书架节点下挂一个可拾取网格。
- `Entrances/<entrance_id>`、`Connectors/<connector_id>`：入口、电梯/楼梯的可识别节点，同样带 `floor_id`。楼梯为螺旋踏步、电梯为黄铜轿厢，井道墙来自墙体图层。
- `Doors/Door_NN`：`kind=door`、`width_m`；门洞已在墙段中断开，门扇按开启 90° 放置。
- `Furniture/Table_NNN`、`Chair_NNN`：阅览桌（木桌面＋黑色单柱底座＋台灯）与座椅（四种布色），共享网格以控制体积；`Chair_Seat_NNN` 为按桌模块补齐的长边座位；`Ring_Nook_*` 为环形书柜内的圆桌与座椅。
- `Atrium_Railing`、`Atrium_Inlay`：`kind=railing` / `floor_inlay`；中庭黄铜立柱＋木扶手＋石质压边，地面深色石 inlay 环。
- `Atrium_Hall`：`kind=atrium_hall`（2F）；其下 `Atrium_Arcade`（`Arcade_Piers`、`Arcade_Arches`、`Arcade_Entablature`；2026-12-08 手改后不建 `Arcade_OuterWall`，拱券为通透柱廊）、`Outer_Ring`（`Outer_Ring_Wall`、`Outer_Ring_Fills`、`Outer_Ring_Skirting`）、`Podium`（`Podium_Base/Body/Top/Upper`、`Podium_Sign`）、`Boat`（`Boat_Hull`、`Boat_Masts`、`Boat_Sails`、`Boat_Rigging`、`Boat_Deck_Details`、`Boat_Transom_Text`）、`Display_Books`、`Display_Boxes` 与 `Atrium_Hall_Inlay`/`Atrium_Hall_Joints`。
- `Shelves/<shelf_id>-C1…Cn`：2F 每个书架按列拆分后的可拾取网格（与 5F 列网格同一约定）；书架语义仍在 `<shelf_id>` 空节点上。
- `Arc_Desks/<desk_id>`：`kind=furniture`、`desk_id`、`seats`、`floor_id`；每个节点下挂一张弧形桌＋书靠＋6 把座椅的合并网格（2F 共 8 个）。
- `Rotunda`：素面圆柱鼓墙、两道暖光灯带与底环（无书龛）。
- `Signs`、`Plants`：楼层/房间/书架标识（中文字体转网格）和中庭绿植（5F 已按需求隐藏绿植）。
- `Room_Blocks`：`kind=room_blocks`；其下 5F 每个无关房间一个 `kind=room_block` 节点（`room_id`、`room_name`、`area_m2`、`height_m`），同属 Blender 集合 `5F_Room_Blocks`。
- `Interior_Walls`：`kind=interior_walls`；`Classic_North_Wall`（经典阅览室北侧外墙内表面，含两段斜墙）与 `Atrium_Ring_Wall_00…07`（中庭回廊 8 段弧形实墙，r 13.8–14.2 m）。

## 范围说明

- 5F 按需求精简：不建穹顶与绿植；删除最外圈外包柱墩与边缘柱墙；中间环 28 个无关房间（空调机房、卫生间、茶水、储藏、研讨室等）改为逐间封闭体块；补合内部墙体断口；删除悬空门扇/墙碎片；删除中庭下方书龛环；书架按实馆 7 种类型重建（5F 书架 106 = 1号 30 + 2号 14 + 3号 39 + 古典 13 + 微弧形 8 + 环形 2）。第六轮另加室内墙 `Classic_North_Wall`、`Atrium_Ring_Wall`，把经典阅览室长墙书架、斜墙书柜、微弧形书架与环形书柜按实墙/朝向重贴（书架与墙缝 7.4–8.6 mm）。
- 书架类型依据用户手写分布图与 `photos/shelf/` 实景照片判定；CAD 中只有 1000×450 的书架底矩形（含斜向排），古典/微弧形/环形的具体位置由手写图与用户口述确定。

- 2F 只保留中庭研习大厅（2026-12-08 第十一轮、第十二轮标注、第十三轮更正）：楼板 R=14.35 m 圆板，三道等距石环 3.10/6.475/9.85，内圈 20 拱券柱廊（不建后侧鼓墙、无径向石缝）；32 个微弧形书架（第一圈 4×6 列、第二圈 8×4 列、第三圈 12×2 列置于拱下壁龛、贴墙 8 组 6 层）、12 张弧形书桌（第一圈每架 1 张 6 座、第二圈每架 1 张 4 座）、外圈 12 处补板与连续木环墙、两级圆台（Ø4.8 m 顶 0.95 m / Ø2.8 m 顶 1.20 m，船架为随船向旋转的实心鞍座，船直接落座）、宁波帆船与 8 本展书（无标牌）。原图纸的展厅、研习室、卫生间、电梯厅、南侧主入口等全部删除，因此该层没有入口/电梯/楼梯/门扇语义节点。
- 2F 外圈按用户标注重做：木环墙 R13.79–14.20，12 处补板 13.26–13.79 与 8 个书架背板/挑檐齐平；北侧按红笔切除两段（开口 337.4–23.7°）；书架与书桌、书架与木墙、书架与壁龛的贴合由 `tools/cad/check_2f.py` 自检（0–10 mm）。
- 2F 的四圈半径（4.70/6.75/8.75/10.45 m）、20 扇区方位与书架列数来自 2026-12-08 实馆照片与用户口述；CAD 二层中心仍是设计稿的成排桌椅，仅采用其中 R=10.5 m 圆与 20 根柱（方位 9°+18°k）。列宽按 0.95 m，半径按俯视图标定后取整到 0.05 m（与实馆可能有 ±0.2–0.3 m 偏差）。
- 3F、5F 的入口节点分别取电梯厅位置，作为该层公共入口；两层的书架上落位、电梯和楼梯连接点见 `manifest.json`。
- 3F/5F 楼板按图纸 `A-看线` 圆（半径 10.5 m，圆心 43200,49500）开出中庭洞口；5F 为顶层，另建穹顶与下方旋转中庭书龛；2F 为研习大厅楼面，不开洞。
- 门洞按图纸门扇图块（`$DorLib2D$` 等）的位置、朝向和宽度在墙段中断开；门扇为示意开启状态。
- 阅览桌（1800×600）按图纸 layer 0 的家具底部矩形落位；座椅除图纸已绘者外，按桌模块长边自动补齐，便于阅读区呈现。
- 楼梯按图纸 paired r=1400 扶手弧确定中心，建模为上升约半层的螺旋踏步（近似，非精确放样）；电梯为井道内的黄铜轿厢示意。
- 楼面标高 2F = 5.4 m、3F = 9.6 m、5F = 18.0 m 为按 4.2 m 层高登记的假定值，待实馆复核。
- 墙体按双线轮廓近似为等厚体量；门洞已断开；柱式、线脚、藻井雕花、真实布料/石材纹理按风格近似，不追求照片级复刻。
- 三个标定点记录的是成品 GLB 的节点/楼板顶点回算误差，用于验证导出和优化没有破坏位置；实馆现场测量误差仍待外部条件。
