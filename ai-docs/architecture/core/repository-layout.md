# 仓库结构

| 路径 | 职责 |
| --- | --- |
| `src/main.tsx`、`src/App.tsx` | React DOM 挂载、Provider 装配、地图与检索界面 |
| `src/api/`、`public/data/` | Fetch 查询边界和随应用发布的示例数据 |
| `src/spatial/` | 楼层坐标、书架 ID 与分类 |
| `src/stores/` | 当前楼层、选中架号以及切换操作 |
| `src/viewer/` | 二维布局、Three.js 场景和 WebGL 生命周期 |
| `tests/unit/`、`tests/browser/` | 数据与几何测试、生产构建的浏览器测试 |
| `cad/`、`tools/cad/` | 原始 DWG 图纸与一次性提取工具 |
| `assets/models/`、`public/models/` | 按版本保存的建模源文件、发布 GLB、二维平面图和楼层清单 |
| `scripts/floor-assets.ts` | 二维图与清单生成、成品 GLB 语义和标定校验 |
| `ai-docs/three-party/` | 外部服务契约与联调条件 |

新增正式模型时在 `assets/models/` 与 `public/models/` 按版本发布；楼层清单的字段约定见[空间数据与模型](spatial.md)，扩展模块的依赖关系见[Viewer 设计](viewer.md)。
