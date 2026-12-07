# 5F 环形书架等弧长重建（第十轮，2026-12-07）

在你手改后的 `floor-5f.blend` 上，只重建了 `5F-C101` 与 `5F-C102` 两个环形书架；其他对象未改动。

## 结果

| 项目 | 左环 5F-C101 | 右环 5F-C102 |
| --- | ---: | ---: |
| 列数 | 10 | 8 |
| 半径 | 2.374 m（由 1.900 增大） | 1.900 m（保持） |
| 每列圆心角 | 27.000° | 33.750° |
| 每列弧长 | 1.118721 m | 1.119192 m |
| 列内弧长差 | 0.000 mm | 0.000 mm |
| 两环弧长差 | 0.471 mm |  |
| 层数 / 高度 | 3 层 / 1.050 m | 3 层 / 1.050 m |
| 进深 | 0.350 m | 0.350 m |

- 两环均保留原来的 90° 中庭方向缺口，缺口方向不变。
- 每列按统一角度分段；书在列内重新排布，并留出列边距，未切书、未跨列。
- 三层均有书，书脊位于外弧面，朝外。
- 沿用 `ShelfCharcoal`、`WhiteMetal` 与既有书本材质。
- 左环放大后与周边书架、桌椅及墙体无碰撞。

## 文件

- 最终模型：`assets/models/eit-library/cad-v1/floor-5f.blend`
- 最终 GLB：`assets/models/eit-library/cad-v1/floor-5f.glb`
- 本轮改动前手改备份：`assets/models/eit-library/cad-v1/floor-5f.pre-ring10.blend`
- 等弧长自检：[floor-5f-round10-check.json](floor-5f-round10-check.json)
- 验收图：[左右环合成图](floor-5f-round10-rings.png)
- 单环近景：[左环](floor-5f-round10-ring-101.png)、[右环](floor-5f-round10-ring-102.png)

## 验证

- `ROUND10 CHECK PASS`
- 每列书盒越界 0，三层空层 0。
- 每列高度 18.000–19.050 m，与修改前一致。
- 完整仓库检查：33 项测试全部通过。
