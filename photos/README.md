# 室内照片 → 平面图位置

把你拍的图书馆室内照片放到这里，我就能把每张照片对应到楼层平面上的具体区域（书架 / 房间 / 电梯楼梯）。

> **重拍前先看[拍摄指南](SHOOTING.md)**：如何拍标识、每个点位的 5 张法、锚点清单、视频拍法与交付格式。

> **能力说明**：本会话模型可以读图（已用它直接查看 `cad/plans/floor-*-grid.png` 验证）。因此最省事的方式是：把照片按楼层放进 `photos/<楼层>/`，或在对话里直接上传，并告诉我是哪一层；我会逐张看画面内容，结合平面图和书架编号判断区域。下面的网格与清单是**可选的精确标注**——能让我更快核对，也便于把“照片 ↔ 位置”对照记录下来。

## 1. 放照片

按楼层建子目录，把原图放进去（尽量保留 EXIF；微信/QQ 压缩会丢失 GPS 与朝向）：

```
photos/
  2F/   IMG_0001.jpg  IMG_0002.jpg ...
  3F/   ...
  5F/   ...
  video/  5F-01.mp4 ...
  shots.csv       可选：见 shots.template.csv
```

- 支持 jpg / png / webp / tiff / bmp。**HEIC（iPhone）请先转成 JPG**，否则读不了。
- 命名随意；也可以直接把线索写进文件名，如 `3F-B07_朝北.jpg`、`3F-D5_数字工作坊.jpg`。

## 2. 可选：精确标注（推荐对每张图填一行）

打开网格参照图 `cad/plans/floor-<楼层>-grid.png`（橙色网格，列 A–H 自西向东，行 1–8 自北向南），用下面任一方式给出位置：

- **网格**：`cell` 填 `D5` 这类格子编号（一格约 9 m）。
- **书架号**：`shelf_id` 填照片正对/旁边的书架，如 `3F-B07`（平面图上印有编号）。
- **房间名**：`room` 填 `数字工作坊`、`经典阅览室`、`电梯厅` 等。
- **朝向**：`facing` 填 `N/NE/E/SE/S/SW/W/NW` 或方位角（0=北, 90=东），用来画视锥。

复制 `manifest.template.csv` 为 `manifest.csv`，每张照片一行：

| 列 | 必填 | 说明 |
| --- | --- | --- |
| filename | 是 | 照片文件名（含扩展名） |
| floor | 否 | 2F/3F/5F；不填则按所在子目录推断 |
| cell | 否 | 网格编号，如 D5 |
| x_mm / y_mm | 否 | 显式图纸坐标，优先级最高 |
| shelf_id | 否 | 书架号，如 3F-B07 |
| room | 否 | 房间名 |
| facing | 否 | 朝向 N/NE/… 或角度 |
| notes | 否 | 备注，如“入口内侧拍书架墙” |

定位优先级：`x_mm/y_mm` > `shelf_id` > `cell` > `room` > EXIF GPS > 未定位。

## 3. 运行映射（可选）

```sh
python tools/cad/map_photos.py
```

产出：
- `cad/plans/floor-<楼层>-photos.png`：平面图上标出每张照片的站位（绿点=已定位，红点=未定位）和视锥。
- `photos/resolved.csv` / `resolved.json`：每张照片解析出的坐标、**最近的书架/房间/电梯楼梯及距离**、EXIF 摘要。

我会读 `resolved.json` 来核对位置（例如标了“书架区”却落在卫生间会提示），并结合画面内容判断区域。

## 4. 只有拍摄路线时：按顺序推断

若没逐张标注，只告诉我“先内圈、再外圈、都逆时针、从东电梯厅起”，可用路线推断：

```sh
python tools/cad/route_map.py --floor 5F --inner-count 22
```

产出 `cad/plans/floor-5f-route.png`（内圈绿线、外圈棕线、编号点）、`photos/route-5f-provisional.csv` 与 `photos/route-5f-review.md`。结果是**推断**；回复少量「编号 = 实际区域」锚点后，用 `--anchors "1=60700,45300;7=42666,21000"` 重新插值即可精确化。

Windows 自带 OCR 工具（`tools/cad/ocr_photos.ps1`）可尝试识别照片中的房间名/架号，但夜景/远景命中率低，仅供参考。

## 5. 重新生成网格参照图

```sh
python tools/cad/render_plan.py --grid
```

工具与图层约定见 [CAD 提取工具](../tools/cad/README.md)。
