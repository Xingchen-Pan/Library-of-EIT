# Library-of-EIT

东方理工大学图书馆 Web 三维导览前端。目标是让读者从馆藏副本定位到具体书架，并按楼层查看室内路线。当前 React + TypeScript 7 版本提供两层示意书架、馆藏检索和二维 / 三维联动。页面使用本地样例，实际馆藏位置与路线待服务端联调。2F、3F、5F 的 CAD 楼层模型、二维平面图和版本化清单已作为静态资产交付，接入 Viewer 由后续任务完成。

| 文档 | 用途 |
| --- | --- |
| [架构总览](ai-docs/architecture/README.md) | 读者流程、Viewer 模块、空间数据与技术选型 |
| [Go 服务适配](ai-docs/three-party/library-go.md) | 对接独立服务仓库需要的接口与联调条件 |
| [技术规范](ai-docs/standards/README.md) | 依赖基线、测试和 CI 验收 |
| [调研索引](ai-docs/research/README.md) | 技术选择的依据与验证范围 |
| [任务索引](ai-docs/task-index.md) | 查找工作项、创建任务、核对验收状态 |

## 快速开始

需要安装 [Bun](https://bun.sh/)。

```sh
bun install --frozen-lockfile
bun run dev
```

常用命令和依赖说明见[开发指南](ai-docs/development.md)。

## 楼层模型与图纸

| 路径 | 内容 |
| --- | --- |
| [`cad/`](cad/) | 2F、3F、5F 室内平面布置图原始 DWG（AutoCAD 2007，毫米）。 |
| [`assets/models/eit-library/cad-v1/`](assets/models/eit-library/cad-v1/) | Blender 源文件、未优化 GLB 和由图纸派生的楼层几何数据。 |
| [`public/models/eit-library/cad-v1/`](public/models/eit-library/cad-v1/) | 发布用优化 GLB、二维平面图 SVG 和版本化楼层清单。 |
| [`tools/cad/`](tools/cad/) | 从 DWG 生成楼层几何的一次性提取工具与命令。 |

资产版本为 `eit-cad-v1`，坐标约定、构建/优化命令、语义节点和标定说明见[资产说明](assets/models/eit-library/cad-v1/README.md)。5F 风格优化后的预览：整体、中庭、阅览区（`cad/plans/model-5f-*.png`），由 `tools/cad/render_model.py` 渲染。
