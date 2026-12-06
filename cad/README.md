# CAD 原始图纸

本目录保存图书馆室内平面布置图的原始 DWG，作为 `assets/models/eit-library/cad-v1/` 三维资产的唯一几何来源。

| 文件 | 楼层 | 版本 |
| --- | --- | --- |
| `I-10-02-二层平面布置、索引图(1).dwg` | 2F | AC1021（AutoCAD 2007），毫米 |
| `I-10-03-三层平面布置、索引图(1).dwg` | 3F | AC1021（AutoCAD 2007），毫米 |
| `I-10-05-五层平面布置、索引图(1).dwg` | 5F | AC1021（AutoCAD 2007），毫米 |

图纸包含建筑底图、室内平面、门窗、楼梯电梯、房间名称和书架底部矩形。图内还保留未与主平面坐标对齐的家具/书架详图副本；提取流程只采用与建筑主平面同一坐标系的书架矩形。

DWG 到 `floor-data.json` 的一次性提取工具见[CAD 提取工具](../tools/cad/README.md)。三维构建、二维平面图和清单校验见[资产说明](../assets/models/eit-library/cad-v1/README.md)。

`plans/` 保存由图纸直接渲染的高分辨率平面图 PNG（`floor-<id>-plan.png`），用 `python tools/cad/render_plan.py` 重新生成；渲染工具与图层着色约定见[CAD 提取工具](../tools/cad/README.md)。
