# EIT 图书馆 CAD 楼层资产（eit-cad-v1）

`cad/` 中三张 AutoCAD 平面布置图（2F、3F、5F）的 Blender 源文件与发布用 GLB。书架、墙体、门洞与门扇、中庭、房间文字来自图纸；室内风格参考 2026-12-06 拍摄的 5F 现场照片（古典圆形中庭：黄铜＋深色木饰面＋米白石材＋白色穹顶＋拱形书龛；阅览区：黑色金属书架＋木层板＋彩色书＋暖色台灯＋拼花木地板）。原始图纸与提取过程见[CAD 提取工具](../../../../tools/cad/README.md)。

## 风格实现（eit-cad-v1 第三轮）

| 部位 | 处理 |
| --- | --- |
| 楼板/地面 | 米白大理石楼板；5F 南北阅览区叠加程序生成的篮纹拼花木地板（内嵌纹理）。 |
| 墙体 | 米白石材；结构墙底部加 0.16 m 深色木踢脚；门套与门扇为深色木，配黄铜把手。 |
| 中庭 | 3F/5F 楼板开半径 10.5 m 圆洞；黄铜立柱＋深木扶手＋黄铜横杆＋石质压边；地面两道深色石inlay 环。 |
| 5F 圆形中庭 | 下方为素面圆柱鼓墙＋两道暖光灯带与底环（**无书龛环**，按实馆复核删除）；上方不建穹顶（按需求隐藏）。 |
| 书架 | 按实馆 7 种书架类型建模，见下表；每个书架仍是 `kind=shelf` 的可拾取节点。 |
| 房间 | 5F 中间环 28 个无关房间改为逐间封闭体块（楼面 z=0 到 2.8 m，轮廓按墙体包络），删除 CAD 内隔墙/门洞/管井/洁具/家具，统一放进 `5F_Room_Blocks` 集合。 |
| 家具 | 长桌：木桌面＋黑色单柱底座＋白色台灯（灯杆/灯座/灯罩）；座椅四种布色；按图纸桌模块自动补齐长边座位；环形书柜内置圆桌＋4 椅。 |
| 标识 | 5F 电梯厅「5F 阅览区」、北侧「经典阅览室」、南侧「英文小说」标牌（中文字体转网格）。 |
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

优化时关闭 `flatten`、`join` 和 `compress`，保留 `EIT-Library/层/书架` 节点层级、`extras` 中的业务 ID 与可拾取网格；`verify` 会重新解析成品 GLB，核对重复 ID、跨层误配和标定误差。

## 语义节点

- `EIT-Library`：`kind=building`、`model_version`。
- `2F`/`3F`/`5F`：`kind=floor`、`floor_id`、`elevation_m`；楼层节点放置在该层标高。
- `Shelves/<shelf_id>`：`kind=shelf`、`shelf_id`、`floor_id`、`type`、`type_name`、`bays`、`tiers`、`length_m`、`depth_m`、`rotation_deg`（弧形/环形书架另带 `arc`：圆心、半径、起止角、朝向）；每个书架节点下挂一个可拾取网格。
- `Entrances/<entrance_id>`、`Connectors/<connector_id>`：入口、电梯/楼梯的可识别节点，同样带 `floor_id`。楼梯为螺旋踏步、电梯为黄铜轿厢，井道墙来自墙体图层。
- `Doors/Door_NN`：`kind=door`、`width_m`；门洞已在墙段中断开，门扇按开启 90° 放置。
- `Furniture/Table_NNN`、`Chair_NNN`：阅览桌（木桌面＋黑色单柱底座＋台灯）与座椅（四种布色），共享网格以控制体积；`Chair_Seat_NNN` 为按桌模块补齐的长边座位；`Ring_Nook_*` 为环形书柜内的圆桌与座椅。
- `Atrium_Railing`、`Atrium_Inlay`：`kind=railing` / `floor_inlay`；中庭黄铜立柱＋木扶手＋石质压边，地面深色石 inlay 环。
- `Rotunda`：素面圆柱鼓墙、两道暖光灯带与底环（无书龛）。
- `Signs`、`Plants`：楼层/房间/书架标识（中文字体转网格）和中庭绿植（5F 已按需求隐藏绿植）。
- `Room_Blocks`：`kind=room_blocks`；其下 5F 每个无关房间一个 `kind=room_block` 节点（`room_id`、`room_name`、`area_m2`、`height_m`），同属 Blender 集合 `5F_Room_Blocks`。
- `Interior_Walls`：`kind=interior_walls`；`Classic_North_Wall`（经典阅览室北侧外墙内表面，含两段斜墙）与 `Atrium_Ring_Wall_00…07`（中庭回廊 8 段弧形实墙，r 13.8–14.2 m）。

## 范围说明

- 5F 按需求精简：不建穹顶与绿植；删除最外圈外包柱墩与边缘柱墙；中间环 28 个无关房间（空调机房、卫生间、茶水、储藏、研讨室等）改为逐间封闭体块；补合内部墙体断口；删除悬空门扇/墙碎片；删除中庭下方书龛环；书架按实馆 7 种类型重建（5F 书架 106 = 1号 30 + 2号 14 + 3号 39 + 古典 13 + 微弧形 8 + 环形 2）。第六轮另加室内墙 `Classic_North_Wall`、`Atrium_Ring_Wall`，把经典阅览室长墙书架、斜墙书柜、微弧形书架与环形书柜按实墙/朝向重贴（书架与墙缝 7.4–8.6 mm）。
- 书架类型依据用户手写分布图与 `photos/shelf/` 实景照片判定；CAD 中只有 1000×450 的书架底矩形（含斜向排），古典/微弧形/环形的具体位置由手写图与用户口述确定。

- 2F 图纸没有书架底部矩形。该层交付楼板、墙体、南侧主入口、门扇、座椅和电梯/楼梯点位，书架清单为空。
- 3F、5F 的入口节点分别取电梯厅位置，作为该层公共入口；两层的书架上落位、电梯和楼梯连接点见 `manifest.json`。
- 3F/5F 楼板按图纸 `A-看线` 圆（半径 10.5 m，圆心 43200,49500）开出中庭洞口；5F 为顶层，另建穹顶与下方旋转中庭书龛；2F 为研习大厅楼面，不开洞。
- 门洞按图纸门扇图块（`$DorLib2D$` 等）的位置、朝向和宽度在墙段中断开；门扇为示意开启状态。
- 阅览桌（1800×600）按图纸 layer 0 的家具底部矩形落位；座椅除图纸已绘者外，按桌模块长边自动补齐，便于阅读区呈现。
- 楼梯按图纸 paired r=1400 扶手弧确定中心，建模为上升约半层的螺旋踏步（近似，非精确放样）；电梯为井道内的黄铜轿厢示意。
- 楼面标高 2F = 5.4 m、3F = 9.6 m、5F = 18.0 m 为按 4.2 m 层高登记的假定值，待实馆复核。
- 墙体按双线轮廓近似为等厚体量；门洞已断开；柱式、线脚、藻井雕花、真实布料/石材纹理按风格近似，不追求照片级复刻。
- 三个标定点记录的是成品 GLB 的节点/楼板顶点回算误差，用于验证导出和优化没有破坏位置；实馆现场测量误差仍待外部条件。
