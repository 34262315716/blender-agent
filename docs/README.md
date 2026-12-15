# bkit 文档索引

文档按用途分目录：

| 目录 | 内容 | 状态 |
| --- | --- | --- |
| [impl/](impl/) | 当前实现方法：协议与执行、事务/验收/权限、当前进度 | 随实现更新 |
| [tools/](tools/) | 当前工具面说明：MCP 工具、参数、错误处理、修改器观看门禁 | 随实现更新 |
| [history/](history/) | 能力记录与阶段总结：建模能力记录、能力缺口核对、阶段总结 | 按时间归档 |
| [history/design/](history/design/) | 2026-12-01 设计稿：API 探测、方案对比、协议、安全、路线图、评审、分流 | 历史设计依据 |

## impl/（当前实现）

- [protocol.md](impl/protocol.md)：架构、帧格式、连接与鉴权、命令与工具、多实例与启动、错误码
- [safety.md](impl/safety.md)：事务、验收判据、修改器观看门禁、权限与保护
- [roadmap.md](impl/roadmap.md)：当前规模、41 个域清单、验证命令、待办

## tools/（当前工具面）

- [07-tools.md](tools/07-tools.md)：MCP 工具清单、调用示例、参数、错误处理、修改器观看门禁

## history/（能力记录与总结）

- [09-todo-gaps.md](history/09-todo-gaps.md)：建模能力记录（12-11 历史批次）
- [10-capability-review.md](history/10-capability-review.md)：能力缺口核对（12-13，含 12-14 补齐）
- [11-milestone-2026-12-14.md](history/11-milestone-2026-12-14.md)：2026-12-14 阶段总结

## history/design/（设计稿）

- [01-api-surface.md](history/design/01-api-surface.md)：Blender 5.3 的 bpy 能力全景（只读探测）
- [02-prior-art.md](history/design/02-prior-art.md)：现有方案横向对比
- [03-protocol.md](history/design/03-protocol.md)：BCP/1 进程模型与命令协议设计
- [04-safety.md](history/design/04-safety.md)：事务、回滚、验收与权限设计
- [05-roadmap.md](history/design/05-roadmap.md)：开发图与里程碑 DAG
- [06-review.md](history/design/06-review.md)：对抗性评审（54 条发现）
- [08-triage.md](history/design/08-triage.md)：评审分流（真问题 / 伪问题）

## 当前实现速览

- 41 个域、249 个动词、13 个 MCP 工具
- 734 项单元测试；34 个 `tests/blender_*.py` 真机脚本在 Blender 5.3.0 通过
- 修改器先看后应用由代码门禁保证；`bkit_see object=<名字>` 自动取景并解除门禁
- 逐项变更见 [CHANGELOG.md](../CHANGELOG.md)
