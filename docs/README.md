# bkit 文档索引

文档按用途分三个目录，避免全部堆在同一个地方：

| 目录 | 内容 | 状态 |
| --- | --- | --- |
| [design/](design/) | 设计期文档（2026-12-01）：API 探测、方案对比、协议、安全、路线图、评审、分流 | 设计依据；实现现状见 tools/07-tools.md |
| [tools/](tools/) | 当前工具面说明：MCP 工具、参数、错误处理、修改器观看门禁 | 随实现更新 |
| [history/](history/) | 能力记录与阶段总结：建模能力记录、能力缺口核对、阶段总结 | 按时间归档 |

## design/（设计稿）

- [01-api-surface.md](design/01-api-surface.md)：Blender 5.3 的 bpy 能力全景（只读探测）
- [02-prior-art.md](design/02-prior-art.md)：现有方案横向对比
- [03-protocol.md](design/03-protocol.md)：BCP/1 进程模型与命令协议设计
- [04-safety.md](design/04-safety.md)：事务、回滚、验收与权限设计
- [05-roadmap.md](design/05-roadmap.md)：开发图与里程碑 DAG
- [06-review.md](design/06-review.md)：对抗性评审（54 条发现）
- [08-triage.md](design/08-triage.md)：评审分流（真问题 / 伪问题）

## tools/（当前实现）

- [07-tools.md](tools/07-tools.md)：MCP 工具清单、调用示例、参数、错误处理、修改器观看门禁

## history/（能力记录与总结）

- [09-todo-gaps.md](history/09-todo-gaps.md)：建模能力记录（12-11 历史批次）
- [10-capability-review.md](history/10-capability-review.md)：能力缺口核对（12-13，含 12-14 补齐）
- [11-milestone-2026-12-14.md](history/11-milestone-2026-12-14.md)：2026-12-14 阶段总结

## 当前实现速览

- 41 个域、249 个动词、13 个 MCP 工具
- 734 项单元测试；34 个 `tests/blender_*.py` 真机脚本在 Blender 5.3.0 通过
- 修改器先看后应用由代码门禁保证；`bkit_see object=<名字>` 自动取景并解除门禁
- 逐项变更见 [CHANGELOG.md](../CHANGELOG.md)
