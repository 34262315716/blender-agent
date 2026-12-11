# bkit — agent bridge for Blender

让 AI agent **结构化地接管 Blender**：命令走 JSON 协议、单步可回退、每步可验收。

> 状态（2026-12-11）：**41 个域 / 583 个单元测试 / 真机无头冒烟通过**。工具面 9 个 MCP 工具，能力按 `domain` 参数展开；建模技能层 9 张卡（`skills/`），经 `bkit_skill` 按需加载。待补能力见 [docs/09-todo-gaps.md](docs/09-todo-gaps.md)（P1/P2 八项已完成，下一批是 P3 衰减编辑/LoopTools 圆环/bisect）。

## 为什么重造

现有两条路都不理想：

- `dsh-blender-plugin`：251 个 op 按"任务形状"切（vehicle_loft / qc_compare），对象模型缺通用写入口，扩不动
- `InfHeartOS`：36 个工具够用，但绑死自家会话、角色与技能，不能当通用桥
- 官方 / 社区 MCP：编辑靠"模型写 Python"，不可回滚、不可审计

bkit 的立场：**命令按对象模型切，一次一个操作，改动可回退，结果可验收。**

## 当前实现

```
addon/bkit/           Blender 侧（安装为 add-on）
  __init__.py         register / timer 泵
  server.py           回环 socket，解析在子线程
  executor.py         主线程队列（4ms / 10 条预算）
  domains.py          域表：transform / modifier（加能力只加一行）
  commands.py         bkit_catalog / bkit_query / bkit_edit
  protocol.py         4 字节长度前缀 + JSON
client/bkit_client.py 外部客户端与 CLI
tests/                协议单测、服务端端到端、无头 Blender 实测
docs/                 01–08 调研、设计、评审分流
```

## 跑起来

```bash
# 协议 + 服务端（不需要 Blender）
python tests/test_protocol.py

# 无头 Blender：命令逻辑
"E:/program/BLENDER/blender.exe" -b --factory-startup --python tests/blender_commands_check.py

# 无头 Blender：socket 全链路
"E:/program/BLENDER/blender.exe" -b --factory-startup --python tests/blender_e2e.py

# 无头 Blender：P1 动词回归（挤出三模式 / rip / 可见性 / 3D 光标）
"E:/program/BLENDER/blender.exe" -b --factory-startup --python tests/blender_p1_check.py

# 有 Blender 在跑时，从命令行发命令
python client/bkit_client.py sys.ping
python client/bkit_client.py scene.list
python client/bkit_client.py object.set Cube --location 0,0,2
```

实测（Blender 5.3.0 / Windows x64，2026-12-01）：

```
E2E_PING True 5.3.0
E2E_LIST True 3
E2E_SET True [0.0, 0.0, 2.5]
E2E_MISS False E_NOT_FOUND
```

## 设计要点

1. **主线程唯一**：socket 线程只解析与排队，所有 bpy 操作走 `executor.pump()`；timer 每 20ms 泵一次，单次预算 4ms。
2. **单步契约**：一个请求 = 一个对象 × 一个动词，批量走 `txn`（未实现）。
3. **错误即契约**：`E_BAD_FRAME` / `E_BAD_REQUEST` / `E_AUTH` / `E_UNKNOWN_CMD` / `E_BAD_ARGS` / `E_NOT_FOUND` / `E_TIMEOUT` / `E_INTERNAL`。
4. **鉴权**：可选 token，默认只绑 `127.0.0.1`。
5. **可回退**：写命令返回 before/after；GUI 下用自定义 Operator 包一步（未实现）。

## 文档

- [01 API 全景](docs/01-api-surface.md)：Blender 5.3 的 2560 个 ops 里只有 689 个能在无头用
- [02 方案对比](docs/02-prior-art.md)：四方案横向对比与可借鉴清单
- [03 协议](docs/03-protocol.md)：BCP/1 与 STSC 单步契约
- [04 安全](docs/04-safety.md)：T1/T2/T3 事务、不可逆八类、验收判据、权限分级
- [05 开发图](docs/05-roadmap.md)：110 任务 / 340 人日 / 关键路径 86 天
- [06 评审](docs/06-review.md)：54 条发现（其中多数为纸面问题）
- [08 分流](docs/08-triage.md)：真问题 vs 伪问题

## 许可

MIT（待主人确认）。