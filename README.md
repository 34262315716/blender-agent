# bkit — agent bridge for Blender

让 AI Agent 通过 JSON 命令操作 Blender。用 `bkit_query` 读场景，`bkit_edit` 做单次修改，`bkit_txn` 处理需要一起撤销的步骤。

## Agent 使用

默认桥接端口为 `9878`，登记目录为 `%LOCALAPPDATA%/bkit`。在另一份 checkout 并行试用时，为该 MCP 另设 `BKIT_PORT=19978` 和独立的 `BKIT_HOME`；由 `bkit_launch` 启动的 Blender 会继承登记目录，并直接加载该 checkout 的 addon。需要鉴权时在 MCP 进程环境中设置 `BKIT_TOKEN`，启动的 Blender 会继承它。

- 多实例时，先用 `bkit_instances` 列出窗口并通过 `bkit_use` 锁定目标。单实例首次写入会自动锁定；打开或另存为另一文件后要重新选择。
- `file.save` 只回写当前 `.blend`；另存用 `file.save_as`，覆盖现有文件必须指定 `overwrite=true`。事务不接收工作流、通用操作符和外部文件写入。
- 远程 `render.still` / `render.animation` 启动无头任务；通过 `render.status` 读取 `job`，用 `render.cancel` 请求取消。`bkit_see` 仍是同步预览。

Agent 可以用 `bkit_catalog {"search":"渲染分辨率"}` 按目标找操作。`bkit_focus {"mode":"assembly"}` 适用于多零件装配，`precision` 保留逐件焦点门禁。事务默认只做静态预检，不保证 Blender 算子一定成功。MCP 回执保留兼容的文本内容，同时在 `structuredContent` 分开提供 `request`、`job`、`acceptance` 和可用时的 `next_call`。

> 2026-12-16 · **bkit 0.2.0 / 42 个域 / 798 个单元测试 / 43 个真机脚本 / 14 个 MCP 工具**。本阶段收尾见 [阶段总结](docs/history/11-milestone-2026-12-14.md)；逐项变更见 [变更日志](CHANGELOG.md)；工具说明见 [工具说明](docs/tools/07-tools.md)。

## 为什么重造

已有方案在通用编辑、独立运行和结果验收方面各有取舍。

- `dsh-blender-plugin`：251 个 op 按"任务形状"切（vehicle_loft / qc_compare），对象模型缺通用写入口，扩不动
- `InfHeartOS`：36 个工具够用，但绑死自家会话、角色与技能，不能当通用桥
- 官方 / 社区 MCP：编辑靠"模型写 Python"，不可回滚、不可审计

bkit 按对象模型组织命令。Agent 可以在写入后用 `bkit_verify` 检查尺寸、位置和修改器，再用 `bkit_see` 查看画面。

## 当前实现

```
addon/bkit/           Blender 侧（安装为 add-on）
  __init__.py         register / timer 泵
  server.py           回环 socket，解析在子线程
  executor.py         主线程队列（4ms / 10 条预算）
  domains*.py         域表、参数校验与 Blender 操作
  commands.py         命令分发、查询、验收与预览
  txn.py              事务预检与撤销
  session.py          插件未保存标记与延迟重载
  ui.py               3D 视图侧栏里的监听状态、最近请求和服务控制
  assembly.py         世界空间边界和网格表面相交检测
  instances.py        Blender 实例登记
  protocol.py         4 字节长度前缀 + JSON
client/bkit_client.py 外部客户端与 CLI
client/bkit_launch.py 启动 Blender，检查进程与监听端口
client/bkit_mcp.py    MCP 工具声明、目标选择和转发
tests/                协议单测、服务端端到端、无头 Blender 实测
docs/                 文档索引与分类目录（design/ 设计稿、tools/ 工具说明、history/ 能力记录与阶段总结）
```

## 跑起来

启用 add-on 后，在 3D 视图按 `N`，打开 **bkit** 页签。面板显示 bridge 是否监听、端口、最近一次 MCP 请求和累计请求数；这里显示的是服务状态，MCP 每次调用会单独建立连接。

以下 PowerShell 命令在插件仓库根目录执行。多窗口作业先用 MCP 的 `bkit_instances` 列出候选窗口，再用 `bkit_use` 锁定目标。独立 CLI 使用自己的 `--port` 参数。

```powershell
# 一键回归：单元测试 + 全部 tests/blender_*.py（需要 Blender 5.3）
python scripts/run_all_checks.py

# Python 单元测试
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'

$blenderExe = 'E:\program\BLENDER\blender.exe'

# 无头回归与 socket 全链路
& $blenderExe -b --factory-startup --python-exit-code 7 --python tests/blender_reliability_check.py
& $blenderExe -b --factory-startup --python-exit-code 7 --python tests/blender_e2e.py

# 独立 GUI 回归。脚本会退出这个测试进程，检查输出中有无 RELIABILITY_OK
& $blenderExe --factory-startup --no-window-focus --python-exit-code 7 --python tests/blender_reliability_check.py

# 已有实例时，先核对 ping 返回的 pid 和 file。端口按实际实例填写
python client/bkit_client.py sys.ping --port 9878
python client/bkit_client.py scene.list --port 9878
```

Blender 5.3.0 在 Windows 下的端到端测试输出如下。

```
E2E_PING True 5.3.0
E2E_LIST True 3
E2E_SET True [0.0, 0.0, 2.5]
E2E_MISS False E_NOT_FOUND
```

## 设计要点

1. **主线程唯一**：socket 线程只解析与排队，所有 bpy 操作走 `executor.pump()`；timer 每 20ms 泵一次，单次预算 4ms。
2. **单步契约**：一个请求 = 一个对象 × 一个动词，批量走 `bkit_txn`，默认仅预检。
3. **错误即契约**：`E_BAD_FRAME` / `E_BAD_REQUEST` / `E_AUTH` / `E_UNKNOWN_CMD` / `E_BAD_ARGS` / `E_NOT_FOUND` / `E_TIMEOUT` / `E_INTERNAL`。
4. **鉴权**：可选 token，默认只绑 `127.0.0.1`。
5. **可回退**：事务执行前保留场景状态，运行失败时尝试恢复。可用 `tests/blender_reliability_check.py` 在独立的 `--factory-startup` 进程验证。GUI 测试结束会退出该测试进程。

## 文档

完整索引见 [docs/README.md](docs/README.md)。当前实现方法见 docs/impl/ 与 [工具说明](docs/tools/07-tools.md)。

**当前实现（docs/impl/）**

- [协议与执行](docs/impl/protocol.md)：架构、帧格式、连接与鉴权、命令与工具、多实例与启动、错误码
- [事务、验收与权限](docs/impl/safety.md)：事务、验收判据、修改器观看门禁、权限与保护
- [当前进度与能力清单](docs/impl/roadmap.md)：规模、41 个域清单、验证命令、待办

**工具说明（docs/tools/）**

- [07 工具说明](docs/tools/07-tools.md)：当前 MCP 调用示例、参数、错误处理和修改器观看门禁

**能力记录与阶段总结（docs/history/）**

- [09 建模能力记录](docs/history/09-todo-gaps.md)：建模动词、真机结果和能力边界
- [10 能力缺口](docs/history/10-capability-review.md)：按建模任务梳理后续功能与验收方法
- [11 阶段总结](docs/history/11-milestone-2026-12-14.md)：2026-12-14 阶段收尾

**设计稿（docs/history/design/，2026-12-01）**

- [01 API 全景](docs/history/design/01-api-surface.md)：Blender 5.3 的 2560 个 ops 里只有 689 个能在无头用
- [02 方案对比](docs/history/design/02-prior-art.md)：四方案横向对比与可借鉴清单
- [03 协议](docs/history/design/03-protocol.md)：BCP/1 与 STSC 单步契约
- [04 安全](docs/history/design/04-safety.md)：T1/T2/T3 事务、不可逆八类、验收判据、权限分级
- [05 开发图](docs/history/design/05-roadmap.md)：110 任务 / 340 人日 / 关键路径 86 天
- [06 评审](docs/history/design/06-review.md)：54 条发现（其中多数为纸面问题）
- [08 分流](docs/history/design/08-triage.md)：真问题 vs 伪问题

## 许可

MIT（待主人确认）。
