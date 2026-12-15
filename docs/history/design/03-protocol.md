# 03 · 进程模型与命令协议（BCP/1）

> **文档状态**：2026-12-01 设计期文档，保留作设计依据。当前实现以 [07-tools.md](../../tools/07-tools.md) 为准；阶段记录见 [11-milestone-2026-12-14.md](../11-milestone-2026-12-14.md)。
> **实现现状（2026-12-15）**：工具面为 13 个 MCP 工具、41 个域 249 个动词；确认采用显式参数（如 file.quit 的 discard_unsaved）而非 confirm_token；错误码与参数以 [07-tools.md](../../tools/07-tools.md) 和 bkit_catalog 为准。

> 作者：architect（协议与安全模型设计） · 日期：2026-12-01 · 状态：设计稿 v1，待主人审阅
> 输入：[`01-api-surface.md`](01-api-surface.md)（本机 Blender 5.3 只读实测）、[`02-prior-art.md`](02-prior-art.md)（四方案横向对比）
> 本文只做设计，不含实现代码；文中的 JSON 片段是协议定义与示例，不是可直接运行的实现。
> 协议代号 **BCP/1**（Blender Command Protocol, v1）。它是 bridge 与 Blender 执行器之间的内部协议，**不是** MCP；MCP 只是它的一种宿主适配器（工具面见 t4）。

---

## 实现对照（2026-12-15）

实际实现与设计稿的差异如下（以 [07-tools.md](../../tools/07-tools.md) 和 `bkit_catalog` 为准）：

- **帧格式**：4 字节大端长度 + UTF-8 JSON；请求 `{"id","cmd","args"}`，响应 `{"id","ok","result","error"}`；单帧上限 8 MiB（`MAX_FRAME`）；一请求一帧，无流式/分块。
- **传输与执行**：回环 TCP socket（默认 `127.0.0.1:9878`，端口冲突自动顺延）；一连接一客户端；子线程解析请求，主线程队列执行（timer 泵，单次预算 4 ms、最多 10 条）；可选 token（偏好里设置，默认空表示接受本地客户端）。
- **命令注册**：`sys.ping`、`bkit_txn`、`bkit_verify`、`bkit_see`、`bkit_exec`、`bkit_catalog`、`bkit_query`、`bkit_edit`、`scene.list`、`object.get`、`object.set`。
- **MCP 工具（13 个）**：`bkit_catalog`、`bkit_query`、`bkit_edit`、`bkit_txn`、`bkit_verify`、`bkit_see`、`bkit_content`、`bkit_skill`、`bkit_exec`、`bkit_instances`、`bkit_result`、`bkit_launch`、`bkit_use`。
- **错误码**：实际使用 `E_BAD_ARGS`、`E_NOT_FOUND`、`E_CONFLICT`、`E_FORBIDDEN`、`E_INTERNAL`、`E_UNSUPPORTED`、`E_LIMIT`、`E_OPERATOR`、`E_AUTH`、`E_TIMEOUT`、`E_RESULT_LIMIT`、`E_BAD_FRAME`、`E_BAD_REQUEST`、`E_UNKNOWN_CMD`、`E_TXN`、`E_ROLLBACK` 等；设计稿中的 `E_LOCKED`、`E_CONFIRM_REQUIRED`、`E_DIRTY_FILE`、`E_OVERWRITE`、`E_FILE_HELD` 未实现。
- **确认机制**：没有 `confirm_token`；改用显式参数——`file.save_as` 覆盖需 `overwrite=true`，`file.new` / `file.quit` 丢弃未保存需 `discard_unsaved=true`。
- **超时与结果**：执行超时默认 30 s；超时后结果保留 600 s、最多 256 条、总 16 MiB、单条 2 MiB；`bkit_result` 按 `request_id` 读回。
- **多实例**：每进程一个端口（9878 起顺延），注册表在 `%LOCALAPPDATA%/bkit/instances/<pid>.json`；`bkit_instances` 列窗口，`bkit_use` 选择。
- **启动与关闭**：`bkit_launch` 自动找 `blender.exe`、启用 bkit、等待桥接（`factory_startup` 跳过其他插件）；`file.quit` 回执后 0.15 s 关闭 Blender，丢弃未保存需 `discard_unsaved=true`。
- **目录**：`bkit_catalog` 返回域/动词参数；249 个动词全部有参数说明和示例（`catalog_help.py`）。

## 0. 结论摘要

**一句话**：采用「**厚桥薄端 + 双执行道**」——一个独立 bridge 进程持有协议、鉴权、目录、事务与作业；Blender 进程内的 addon 只做「主线程执行器」；长任务与危险操作路由到 bridge 拉起的无头 worker。三者共用一套 BCP/1。命令粒度用「**单靶步进契约（STSC）**」在 schema 层强制：一个请求 = 一个 step = 一个 target；批量只能走显式 `txn`；协议里没有 Python 字段。

| 决策 | 选择 | 主要代价 |
|---|---|---|
| 进程模型 | bridge（协议/安全/作业/目录）+ addon（执行器）+ 无头 worker（隔离/长任务） | 两个进程、一次握手、多一个运行时；addon 崩溃仍会拖死 Blender |
| 协议分帧 | 4 字节大端长度 + UTF-8 JSON，单帧上限 8 MiB | 比裸 JSON 多 4 字节；需要自己写粘包处理 |
| 请求关联 | 必带 `id`（ULID），响应回显；支持流水线、乱序响应 | 客户端要维护 id→future 表 |
| 超时语义 | `started` 标记区分「没跑」与「跑了没等到」；写命令默认幂等 | 服务端要维护 5 min 幂等缓存 |
| 错误模型 | 三类：`retryable` / `terminal` / `needs_user`，稳定码表 + `needs` + `retry_after_ms` | 码表要长期维护，不能随手加 |
| 命令粒度 | 单靶 step；批量走 `txn`（≤32 步，默认 dry-run）；无 `execute_code` 主通道 | 多目标操作要拆步或显式事务，模型要多一次往返 |
| 撤销 | GUI：自定义 Operator 包一步；无头：txn 日志 + 对象级快照。**不假设 undo 可用** | 数据 API 直接改不进 undo 栈，必须经 Operator 或 `undo_push` |
| 发现 | 三段披露：域 → 命令 → schema；`catalog_hash` + `features` 过滤 | 首次使用多两次目录往返 |

**全文最关键的六个数字**（均来自 t1/t2 实测或源码）：

| 数字 | 含义 | 对协议的后果 |
|---|---|---|
| **2560 个 ops 只有 689 个后台 poll 通过（26.9%）** | ops 是「人在编辑器里的动作」，不是命令 | 命令面建在 `bpy.data`/bmesh/节点 API；ops 只做补丁（§1） |
| **mesh 18/171（对象）→ 145/171（EDIT）；armature 0/49→42/49** | 模式门是十倍的差距 | 每条命令声明 `pre.mode`，执行器「进模式→做→还原」（§3.7/§4） |
| **dsh 泵间隔 0.05 s；InfHeartOS 每 tick 10 任务 / 4 ms** | 主线程泵的粒度决定端到端延迟 | 同步命令预算 <100 ms；>1 s 一律作业化（§2.7） |
| **EEVEE 256² 0.78 s、save 0.67 s、open 0.40 s** | 渲染/保存/打开是同步阻塞 | 这些只能是 job，不能是 call（§3.17） |
| **InfHeartOS 每批 ≤64 条、首错即停、一批一个 undo step、64 位指纹** | 已有的最佳批处理契约 | txn 采用同构语义，上限降到 32（§3.12） |
| **dsh 111 条失败里 68% 是超时；社区 180 s 超时后状态分叉** | 超时是头号故障，不是边缘情况 | `started` + 幂等 + 迟到结果回报（§3.14） |

---

## 1. 设计输入：从实测到协议约束

下表只列**会改变协议形状**的约束；每条都能在 01/02 里找到证据。

| # | 实测约束 | 来源 | 协议要求 |
|---|---|---|---|
| C1 | ops 在后台只有 26.9% 可用；node/graph/action/sequencer 是个位数 | [01] §3.1、§3.3 | 命令面以数据 API 为主；ops 只做 apply/mode_set/join/convert/save 这类补丁 |
| C2 | 模式门：mesh 11%→85%、armature 0%→86%、pose 10%→84% | [01] §3.2 | 每个命令声明 `pre.mode` / `pre.requires`；执行器负责进模式与还原 |
| C3 | 后台 `ed.undo` poll 失败；`undo_push` 也不能启用；直接改 `bpy.data` 不入栈 | [01] §5.4 | 撤销是宿主能力，不是协议承诺；`undoable` 三态（native/none/snapshot） |
| C4 | 渲染/保存/打开/烘焙/导入导出都是同步阻塞 | [01] §5.3 | 长任务 = job（accepted + job_id + progress + cancel + 产物校验） |
| C5 | `-b` 下 timer 不触发；GUI 下才有 0.05 s 泵 | [01] §5.5 | 执行器支持两种泵：`timer`（GUI）与 `blocking`（无头）；协议语义不变 |
| C6 | Python 线程里调 bpy「返回成功」但官方不承诺线程安全 | [01] §5.5 | 只有 I/O 与校验在 worker 线程；所有 bpy 调用回主线程 |
| C7 | 5.3 断代：`Action.fcurves`、`Scene.node_tree`、`SequenceEditor.sequences` 全移除 | [01] §2.3 | 握手带 `features` 与 `version`；命令按 feature flag 披露；不做版本号硬编码 |
| C8 | MCP 响应天花板约 55–60 KB，官方按 32 KB 分片 | [02] §2.3 | 结果软上限 256 KiB、分页游标；目录三段披露，单次 describe ≤24 KB |
| C9 | dsh 协议是裸 JSON、无 id、无帧头、解析失败就等更多数据 | [02] §2.1 + 源码 `server.py` | 长度前缀 + 必带 id + 严格 JSON；坏帧立即断开，不污染后续 |
| C10 | dsh 68% 的失败是超时；社区 180 s 后状态分叉 | [02] §2.1、§2.4 | `started` + 幂等键 + `still_running` + 迟到结果 |
| C11 | InfHeartOS：一批一个 undo step、首错即停、错误点名索引、预览指纹绑定 | [02] §2.2 + `action_tools.py` | txn 语义照抄；指纹升级为「预览与 apply 同一次主线程调用内重算」 |
| C12 | 官方/社区把「任意 Python」当主编辑通道；社区 4 个 CVE | [02] §2.3、§2.4 | 协议无 Python 字段；脚本只做独立逃生通道（§3.19） |
| C13 | dsh 251 个 op 的真实使用率极低（长尾族 0 次），编辑仍回退脚本 | [02] §3.1 | 少工具、多命令、命令表在数据里；目录按需披露 |
| C14 | 同一时刻只有一个 bpy 写者（主线程串行） | [01] §5.5 + 常识 | 多会话并发 = 队列 + 租约 + 优先级，不是并行写 |

---

## 2. 进程模型

### 2.1 三个候选

#### 方案 A：单宿主内嵌（协议终点在 addon 里）

```
MCP 客户端 ──loopback HTTP(MCP, Bearer)──> Blender addon（协议 + 执行 + 目录 + 作业）
                                              └─ 主线程 timer 泵 → bpy
```

- 谁碰 bpy：只有 addon，且都在主线程。
- 这是 InfHeartOS 的形态：addon 自带 MCP server、自带 agent，工具与 bpy 同进程。
- 优点：部署一个 zip；无跨进程握手；延迟最低（一次 loopback + 一次入队）；GUI 上下文（area/视口/选区）天然完整。
- 缺点：协议/目录/安全逻辑的任何升级都要重载 addon；addon 崩溃 = Blender 崩溃（未保存工作一起丢）；多客户端要靠 addon 自己写鉴权与仲裁；长任务无法移出进程；无头要另写一套宿主。

#### 方案 B：厚桥薄端（协议终点在独立 bridge）

```
MCP 客户端 ──stdio/HTTP──> bridge（Python 进程：协议/鉴权/目录/事务/作业/审计）
                              ├──TCP(BCP/1, token)──> Blender addon（执行器：队列+主线程+上下文守卫+diff）
                              └──spawn──> blender -b worker（同一执行器，blocking 泵）
```

- 谁碰 bpy：addon 与 worker；bridge 永不 import bpy。
- 优点：协议层可脱离 Blender 单测；bridge 崩溃可重启，Blender 无感；目录/工具面/审计/多客户端集中；addon 升级频率降低；能编排无头进程。
- 缺点：两个进程、两个日志、一次版本握手；多一个 Python 运行时与安装步骤；addon 崩溃仍是 L0（见 §2.6）。

#### 方案 C：双执行道（GUI lane + headless lane，统一协议）

C 不是独立于 B 的第三种拓扑，而是 B 的**执行分布策略**：bridge 把命令路由到「用户正在用的 GUI 实例」或「自己拉起的无头实例」。

```
                      ┌── GUI lane：addon in Blender（有 undo、有 area、有人在看）
bridge ──route(cmd)──┤
                      └── headless lane：blender -b worker（无 undo、无 area、可并行、可杀）
```

- 优点：长任务不冻 UI；危险操作可隔离；GUI 与无头同协议；可以并行多个 worker。
- 缺点：两条道的能力不等价（undo/area/timer/viewport），必须用 `capabilities` 暴露；测试矩阵翻倍；两个进程同时写同一 `.blend` 会互相覆盖（必须禁止或租约）；每个 worker 一份完整 bpy 运行时与场景副本，内存随场景线性增长（本机未实测，**待测**）。

### 2.2 六维代价对照

| 维度 | A 单宿主内嵌 | B 厚桥薄端 | C 双执行道（B + headless） |
|---|---|---|---|
| **主线程阻塞** | 所有执行都在 Blender 主线程；长任务直接冻 UI | 校验/序列化/目录移出主线程；**但 bpy 执行仍在主线程**，长任务照样冻 UI | 长任务/危险操作移到独立进程；GUI 主线程只跑 <100 ms 的轻命令 |
| **崩溃隔离** | L0：插件 bug = Blender 崩 = 未保存工作丢 | L1：bridge 崩可重启；addon 崩仍 L0 | L2：headless 作业崩只丢该作业；GUI lane 仍是 L0 |
| **多会话并发** | 自己写队列/鉴权/仲裁；单进程只能串行写 | bridge 统一 session/租约/409；写仍串行（一个 bpy） | 不同 worker 可并行；同一场景仍单写者 |
| **端到端延迟** | 最低：客户端→addon→队列→主线程（约一次 loopback + 0–50 ms 泵等待，量级估计） | +1 跳（bridge→addon，本机 TCP 亚毫秒级，量级估计）；+握手一次 | GUI lane 同 B；headless 有冷启动（t1 口径：无头进程冷启动秒级） |
| **部署/升级** | 一个 zip；升级要重启 Blender | 装 bridge（Python 运行时）+ addon；bridge 可独立升级 | 同 B + 无头进程管理（端口/日志/回收） |
| **能力一致性** | GUI 能力完整；无头要另写 | 协议统一；无头仍要另写宿主 | 同一执行器代码、两种泵；差异用 `capabilities` 显式暴露 |

### 2.3 推荐形态

**采用 B + C 的组合，并按阶段落地**（§2.11）。目标拓扑：

```
┌──────────────┐   MCP(stdio/http)   ┌──────────────────────────────┐
│ DSH / 任意    │ ──────────────────> │ bridge（Python，标准库 only） │
│ MCP 客户端    │ <────────────────── │  · BCP/1 服务端              │
└──────────────┘                     │  · session / lease / audit   │
                                     │  · catalog / schema 校验     │
                                     │  · txn 编排 / job 编排       │
                                     └───────┬──────────────┬───────┘
                                             │ BCP/1(TCP)   │ spawn
                                             ▼              ▼
                                   ┌─────────────────┐  ┌──────────────────┐
                                   │ Blender GUI      │  │ blender -b worker │
                                   │ addon 执行器      │  │ 同一执行器代码     │
                                   │ timer 泵 0.05 s  │  │ blocking 泵       │
                                   └─────────────────┘  └──────────────────┘
```

三条边界必须写死：

1. **bridge 永不 import bpy**。它只认识命令、schema、指纹与结果；这样它能在 CI 里跑，也能在 Blender 没启动时给出可诊断错误。
2. **addon 不信任 bridge 以外的连接**。监听 127.0.0.1，握手 token 每次 Blender 启动随机生成，写进实例发现文件（仅当前用户可读）。
3. **命令的语义在 bridge 与 addon 之间只有一份定义**。命令表（名称/参数/前置/效果/撤销/预算）用 Python 数据模块维护，bridge 与 addon 共用同一份代码或同一份生成物；握手比对 `catalog_hash`，不一致拒绝服务（§3.3）。

### 2.4 为什么不是纯 A（逐条代价）

- **升级代价**：协议、目录、错误码、工具面都在改；A 每改一次都要重载 addon，用户正在编辑的场景会被打断。dsh 的经验是 addon 协议 11 版、后端与 addon 必须同步升级；社区协议 17 版与 MCP 版本手工对齐。把变化快的部分放在 bridge，是降低升级耦合的直接手段。
- **故障域**：A 里任何协议解析 bug 都与用户的 `.blend` 同生共死；B 里协议 bug 只让 bridge 重启。
- **多客户端**：A 要在 addon 里写 Bearer、租约、409、审计；这些逻辑不该住在渲染线程旁边。
- **长任务**：A 无法把 EEVEE 渲染、布尔、烘焙移出进程；只能「阻塞 + 告诉用户等着」。C 的 headless lane 是唯一真解。
- **可测试性**：A 的协议只能在 Blender 里测；B 可以用假执行器把分帧、幂等、超时、错误分类全部测完。

**但 A 有一个 B 换不来的优点：部署最简单。** 所以它在阶段 1 仍然有价值（§2.11），只是协议字段必须按最终版设计，避免二次返工。

### 2.5 为什么不是「外部万能执行」（官方/社区路线）

即 bridge 或 addon 接受任意 Python/表达式，结构化只是外包装。这条路被排除的理由不是「不够强」，而是它同时破坏四件事：

1. **不可回滚**：一段脚本改了 40 个对象，失败在第 30 行，undo 栈是脚本自己造成的；没有 step 边界可以回退。
2. **不可审计**：日志只能记「执行了一段代码」，无法回答「它到底改了哪个对象的哪个属性」。
3. **不可强制单操作**：只要存在万能入口，模型就会滑过去——dsh 的实测是 251 个 op 里有 5 个新族长尾使用 0 次、编辑仍回退 `rt_do` 写 Python。这是路径依赖，不是模型能力问题。
4. **安全面失控**：官方弱沙箱只挡 4 个 op + `sys.exit`；社区 safe mode 只覆盖 MCP 一条路径，socket 仍接受任意代码。这类「事后黑名单」不能作为承诺。

结论：脚本保留为**显式逃生通道**（§3.19），默认关闭、只在白模会话或无头 lane 开放、每次需确认、结果标记 `undoable=false`。它不在主命令表里。

### 2.6 崩溃隔离分级（诚实版）

| 级别 | 形态 | 崩溃时丢什么 | 代价 |
|---|---|---|---|
| **L0** | 命令在 Blender 进程内执行（A 的全部、B/C 的 GUI lane） | 未保存的场景改动 + 当前 Blender 会话；Python 异常可捕获，C 层段错误/OOM 不可 | 零额外进程；延迟最低 |
| **L1** | 协议进程分离（bridge） | bridge 的未完成请求；Blender 无感，可重连 | 一次握手 + 重连逻辑 |
| **L2** | 执行进程分离（headless worker） | 该作业的产物与内存；GUI 会话完全不受影响 | 冷启动 + 场景副本内存 + 无 GUI 上下文 |

**必须写清的事实**：外部 bridge **不是**崩溃隔离，只是协议隔离。真正保护用户未保存工作的只有 L2。因此协议要求：

- 拓扑/布尔/remesh/decimate/大网格/渲染/烘焙默认路由 headless（可被用户显式改回 GUI，但要确认）。
- GUI lane 的危险命令执行前打 checkpoint（对象级 mark 或文件快照，按成本选）。
- 执行器捕获所有 Python 异常 → `E_INTERNAL` + 截断 traceback + `ref`；不允许裸栈直接回给模型。

### 2.7 主线程预算与泵

主线程是唯一能碰 bpy 的地方，桥再厚也不能改变这一点。**外部进程能挪走的是参数校验、目录检索、结果整形、日志与作业编排；挪不走的是 bpy 执行本身。** 这条认知决定预算设计：

| 类别 | 预算 | 处理 |
|---|---|---|
| 微命令（读属性、设单个 transform、开关可见性） | <10 ms | 同步，直接执行 |
| 轻命令（改一组属性、加修改器、改约束） | <100 ms | 同步；执行器测量 `t_main_ms`，超预算记 `slow_command` |
| 中命令（apply modifier、join、小网格布尔、UV 投影） | 100 ms–1 s | 同步但必须显式 `confirm_slow`，或转 job |
| 长命令（渲染、保存、打开、导入导出、烘焙、大网格） | >1 s | **只能 job**；GUI lane 拒绝同步执行 |

泵的实现约束（来自 C5）：

- GUI：`bpy.app.timers` 单 timer，间隔 50 ms（与 dsh 一致）；每 tick 取最多 10 条或最多 4 ms（InfHeartOS 口径），超预算让出，避免 UI 卡顿。
- 无头：timer 不触发，改用 **blocking pump**——执行器主循环阻塞取队列；协议语义完全不变，只是「谁调用 `drain()`」不同。
- 读命令可以插队到写命令之前（避免一个大写操作把「看一眼」也堵住）；同一 target 的写命令严格 FIFO。

### 2.8 多会话与写者模型

Blender 的 bpy 是进程级单例，主线程本质串行。因此「并发」在协议里的准确含义是：

- **同一 GUI 实例**：所有写命令串行；读命令可与写交错（仍在主线程，但很快）。多客户端共享一个实例时，写需要租约（holder + scope + TTL + 409），scope 用 `object:名` / `collection:集合` / `domain:modifier` 这类声明式字符串。
- **多个 GUI 实例**（用户开了两个 Blender）：bridge 按 `instance_id` 路由；每个实例独立 session、独立租约。
- **headless worker**：每个 worker 一个 session、一个场景副本；不同 worker 可并行；同一 worker 内仍串行。
- **同一 `.blend` 被两个进程打开**：默认禁止（bridge 记录文件路径 + mtime + size，冲突则 `E_FILE_HELD`）；用户显式强制时给出「后保存者覆盖」警告。

协议字段：`session`（路由单位）、`lane`（gui/headless）、`holder`（租约持有者）、`scope`。这四项在 t4 的安全模型里细化，但 BCP/1 先把字段留出来。

### 2.9 生命周期、发现与重连

- **谁拉起谁**：DSH 以 stdio 方式 spawn bridge（MCP server 模式）；bridge 连接已有的 GUI addon；需要无头时由 bridge spawn `blender -b`。也支持反向：bridge 以 HTTP 模式常驻，客户端后连。
- **端口**：默认 127.0.0.1，端口从 9876–9896 里挑空闲的（避开 dsh 的 9876/9877/9879，避免与旧插件互撞）；实际端口写进发现文件。
- **发现文件**：`%TEMP%\blender-agent\instances\<pid>.json`，含 `{pid, port, token, blender_version, file, started_at, lane}`；权限限制为当前用户。bridge 读目录发现实例，不靠固定端口猜。
- **握手**：连接后 5 s 内必须完成 `hello/welcome`，否则断开；token 不匹配 → `E_AUTH`；`catalog_hash` 不匹配 → `E_CATALOG_MISMATCH`（bridge 可重新拉目录或要求升级）。
- **重连**：addon 保留最近 256 条已完成响应（ring buffer，TTL 5 min），bridge 重连后可用同一 `id` 取回结果；超过窗口返回 `E_RESULT_EXPIRED`（明确「可能已执行」，不假装没发生）。
- **用户暂停**：保留 dsh 的「AI 操作已暂停」开关；暂停时只读命令放行，写命令返回 `E_PAUSED`（`needs_user`），并在回执里告诉模型「等用户点继续」。

### 2.10 运行时与部署代价

| 选择 | 方案 | 代价 |
|---|---|---|
| bridge 语言 | **Python 3.11+，仅标准库**（JSON/socket/hashlib/subprocess） | 需要 Python 运行时；但与 addon 共用命令表与指纹代码，避免双份 schema 漂移；CI 里可跑 |
| 分发 | bridge 打成 zipapp/单目录；DSH 插件以 `uv`/venv 管理；也可 `python -m blender_bridge` | 用户机器上多一个 Python 环境（若已有 Blender 5.3，其自带 3.13 但不适合跑常驻服务） |
| 备选 | bridge 用 Node/TS（复用 DSH 运行时） | 命令表要 Python/TS 双份，握手要校验两份 schema 的 hash；长期漂移风险高 |

**待实测**：bridge 常驻内存、无头 worker 冷启动与单场景内存、50 ms 泵下的端到端 P50/P95。这些数字决定「默认 lane」策略，必须在实现前补测。

### 2.11 演进路径（协议不变，宿主可换）

| 阶段 | 形态 | 能做什么 | 不能做什么 |
|---|---|---|---|
| **P0（MVP）** | A'：addon 内嵌最小协议服务，GUI only | 单客户端、单步编辑、读/验/看 | 长任务、崩溃隔离、多客户端 |
| **P1** | B：bridge 接管协议与目录，addon 降为执行器 | 多客户端、租约、幂等、作业、可单测 | 长任务仍在 GUI 主线程 |
| **P2** | C：加 headless lane | 渲染/烘焙/大网格外置、危险操作隔离、并行 worker | 更多进程与运维成本 |
| **P3** | 多实例/远程（可选） | 多 Blender、远程 MCP | 鉴权/加密/网络暴露的安全面 |

关键：**P0 的请求/响应 schema、错误码、命令表必须与 P2 完全一致**；A' 只是把 bridge 的逻辑塞进 addon，不是换一套协议。否则 P1 会变成重写。

---

## 3. 命令协议 BCP/1

### 3.1 分层

| 层 | 内容 | 谁负责 |
|---|---|---|
| **L0 帧** | 4 字节大端长度 + UTF-8 JSON；上限 8 MiB | 传输层（bridge/addon 各自实现，代码共用） |
| **L1 信封** | `v/id/kind/session/deadline_ms/idem` | 协议层 |
| **L2 命令** | `cmd/target/args/mode/expect/options` | 命令层（schema 校验 + 执行器） |
| **L3 结果** | `status/data/error/warnings/metrics` | 结果层 |
| **L4 作业/事件** | `job_id/progress/seq/cursor` | 作业层 |
| **L5 安全** | token/tier/confirm/lease/paused | 安全层（t4 细化） |

### 3.2 分帧

```
+--------+--------+--------+--------+------------------------------+
| len(4B, big-endian, uint32)     | JSON UTF-8 (len bytes)       |
+--------+--------+--------+--------+------------------------------+
```

规则：

1. `len` 是 JSON 字节数，不含 4 字节头；`0 < len <= 8 MiB`。超限立即断连并记日志（不尝试解析）。
2. 收方必须处理**半包与粘包**：先读 4 字节，再读满 `len`；不允许「JSON 解析失败就等更多数据」——那是 dsh 的歧义源（一个坏包会永久污染 buffer）。
3. JSON 必须是单个对象（不是数组/标量）；UTF-8 严格解码；非法字节立即 `E_PROTOCOL` 并断开。
4. 同一连接支持流水线：多个请求可连续发送，响应可按完成顺序乱序返回；客户端按 `id` 匹配。**同一 session 的写命令在服务端串行执行**，但网络层不要求停等。
5. 心跳：空闲 30 s 发 `ping`，5 s 内无 `pong` 视为断线；服务端不主动踢只读长连接。

为什么不用换行分隔 JSON：JSON 字符串里可以合法包含换行；长度前缀是唯一无歧义的切分。为什么不用 MessagePack/CBOR：调试成本高，模型/日志不可读；8 MiB 上限内 JSON 的体积可接受（大结果用分页，不靠压缩）。

### 3.3 握手与版本协商

```json
// → bridge 连上 addon 后立即发
{
  "v": "bcp/1",
  "id": "h-01J9Z8",
  "kind": "hello",
  "client": {"name": "bridge", "build": "0.1.0"},
  "auth": {"token": "6f2c...（实例发现文件里的随机值）"},
  "want": {"catalog": true}
}
```

```json
// ← addon 回
{
  "v": "bcp/1",
  "id": "h-01J9Z8",
  "kind": "welcome",
  "host": {
    "instance": "gui-48024",
    "lane": "gui",
    "pid": 48024,
    "blender": "5.3.0",
    "addon": "0.1.0",
    "pump": "timer",
    "file": "E:/file/blender工坊/xxx.blend",
    "dirty": false
  },
  "catalog_hash": "sha256:9a1f...",
  "features": {
    "undo": true,
    "area": true,
    "viewport": true,
    "timers": true,
    "online_access": false,
    "action_layered": true,
    "compositor_group": true,
    "vse_strips": true,
    "mesh_auto_smooth_operator": true
  },
  "limits": {
    "max_frame": 8388608,
    "max_batch": 32,
    "sync_budget_ms": 100,
    "job_ttl_s": 3600,
    "max_page": 200
  }
}
```

规则：

- `v` 用 `bcp/<major>`；major 不兼容，minor 通过字段扩展（未知字段忽略）。
- `catalog_hash` 覆盖命令名、参数 schema、效果声明、撤销/危险等级；两边不一致时 bridge 可以重新拉目录，若仍不一致则 `E_CATALOG_MISMATCH`（提示版本不匹配，不猜测执行）。
- `features` 是**能力探测结果**，不是版本号：`hasattr`/`bl_rna` 检查（5.3 断代、`render.engine` 动态枚举、GP v3 等）。命令披露按 features 过滤（§3.18）。
- `limits` 由宿主给，客户端不得假设；例如无头 lane 的 `undo=false`、`area=false`。

### 3.4 请求信封

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `v` | string | ✔ | `"bcp/1"` |
| `id` | string | ✔ | ULID；客户端生成；响应原样回显；**幂等键默认值** |
| `kind` | enum | ✔ | `call` / `cancel` / `ping` / `pong`；**job 与 catalog 都走 `kind=call` + `cmd`**，不另设 kind |
| `session` | string | ✔ | 路由单位；由 bridge 分配，客户端不自定义 |
| `deadline_ms` | int | ✖ | 客户端愿意等多久，默认 10000，上限 120000；不是「执行会停」的承诺 |
| `idem` | string | ✖ | 幂等键；默认 = `id`；写命令建议显式给（重试时复用） |
| `cmd` | string | ✔（kind=call） | `domain.verb`，见 §3.7 |
| `target` | object | ✔（按命令） | 见 §3.8；**必须是单值对象，不是数组** |
| `args` | object | ✖ | 闭合 schema；`additionalProperties:false` |
| `mode` | enum | ✖ | `preview` / `apply`，默认 `apply` |
| `expect` | object | ✖ | `{"fp":"v1:..."}`；预览后应用必须带 |
| `options` | object | ✖ | `{"audit":true,"lane":"headless","timeout_action":"job"}` |

示例（单步写）：

```json
{
  "v": "bcp/1",
  "id": "01J9ZA3K7Q2M8V0R5T6Y7B9C1D",
  "kind": "call",
  "session": "s-3f9a",
  "deadline_ms": 5000,
  "cmd": "object.set",
  "target": {"kind": "object", "uid": 42, "name": "Cube"},
  "args": {"props": {"location": [0, 0, 1.0], "hide_render": false}},
  "expect": {"fp": "v1:ab12cd34ef5678901234567890abcdef"},
  "mode": "apply"
}
```

**为什么 `target` 与 `args` 分开**：目标参与指纹与租约 scope，参数只参与 schema 校验；分开后「同一个对象的不同属性」在审计里可聚合，「不同对象」永远不可能混在一个 step 里。

### 3.5 响应信封

`status` 是有限状态机，不是 HTTP 码的复刻：

| status | 含义 | `data` / `error` | 客户端动作 |
|---|---|---|---|
| `ok` | 执行完成且结果可读 | `data` | 继续 |
| `partial` | txn 部分成功（首错即停） | `data` + `error` | 读 `applied/total` 与失败索引；决定重试/回滚 |
| `accepted` | 已转作业，尚未完成 | `job` | 轮询 `job.get` / `job.watch` |
| `queued` | 已入队但未开始（可选） | `position` | 可 `cancel` |
| `rejected` | 执行前被策略/前置拒绝 | `error` | 按 `error.needs` 处理（补参数/确认/换 lane） |
| `failed` | 执行中失败，可能已产生部分效果 | `error` + `data.partial` | 读 `started/undoable`；不要盲重试 |
| `cancelled` | 取消生效 | `data.partial` | 读部分效果 |
| `timeout` | 到达客户端 deadline；`error.code=E_TIMEOUT` | `started` + `error` | `started=false` 可安全重试；`true` 用 idem 或 job |

示例（成功）：

```json
{
  "v": "bcp/1",
  "id": "01J9ZA3K...",
  "kind": "result",
  "session": "s-3f9a",
  "status": "ok",
  "cmd": "object.set",
  "t_main_ms": 3.1,
  "data": {
    "target": {"kind": "object", "uid": 42, "name": "Cube"},
    "before": {"location": [0, 0, 0], "hide_render": false},
    "after":  {"location": [0, 0, 1], "hide_render": false},
    "changed": [{"ref": "object:42", "fields": ["location"]}],
    "created": [],
    "deleted": [],
    "fp": "v1:cd34ef5678901234567890abcdefab12",
    "undoable": "native",
    "readback": {"verified": true}
  },
  "warnings": []
}
```

示例（错误）：

```json
{
  "v": "bcp/1",
  "id": "01J9ZA3K...",
  "kind": "result",
  "status": "rejected",
  "cmd": "modifier.add",
  "t_main_ms": 0.4,
  "error": {
    "code": "E_PRECONDITION",
    "class": "terminal",
    "message": "Object 'Cube' is in EDIT_MESH; modifier.add needs OBJECT mode",
    "detail": {"mode": "EDIT_MESH", "required": "OBJECT"},
    "hint": "先发 object.mode_set 回 OBJECT，或改用 mesh.* 的编辑模式命令",
    "needs": ["object.mode_set"],
    "retry_after_ms": null,
    "ref": "log-7f3a2c"
  }
}
```

### 3.6 结果数据（写入命令的公共结构）

所有写命令的结果共享同一骨架，模型只学一次：

| 字段 | 说明 |
|---|---|
| `target` | 回显实际命中的目标（含 uid 与当前 name，改名后也能对上） |
| `before` / `after` | 只含本命令声明的字段；数组/向量按原类型；浮点量化到 `1e-6`（显示用），指纹另算 |
| `changed` | `[{ref, fields[]}]`；ref 用 `type:uid`，稳定 |
| `created` / `deleted` | 新对象/被删对象的 `{name, uid, type}`；删除是危险操作，必须逐项列出 |
| `fp` | 执行后的新指纹（§3.10） |
| `undoable` | `native` / `snapshot` / `none`（§3.21） |
| `readback` | 可选：执行器回读校验结果（`verified:true/false` + 差异） |
| `warnings` | 非致命：`deprecated`、`slow_command`、`approximate`、`auto_corrected` |
| `note` | 可选的人类可读补充（如 txn 部分失败的处置建议）；不参与机器判断 |

### 3.7 命令定义（CommandDef）

每条命令一条记录；**能力增长 = 加一行**，不是加一个工具。

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | string | `domain.verb`；domain 单数名词；verb 白名单（§3.7.1） |
| `summary` | string ≤80 | 目录 brief 用；不要写参数说明 |
| `target_kind` | enum/array | `object / node_tree / node / material / world / scene / strip / action / armature / bone / mesh / none` |
| `args_schema` | JSON Schema | 闭合；`additionalProperties:false`；见 §4.3 |
| `pre` | object | `{"mode":["OBJECT"],"requires":["object.exists","area:VIEW_3D"]}` |
| `effect` | array | 声明会改的 datablock 类型/对象范围；执行后核对（§4.3） |
| `undo` | enum | `native / snapshot / none` |
| `danger` | enum | `read / write / destructive / boundary` |
| `lane` | enum | `gui / headless / any` |
| `budget_ms` | int | 预估主线程占用；超 100 强制 job 或确认 |
| `cancel` | enum | `pre / cooperative / none` |
| `since` / `until` | string | 协议/版本可用区间（可选） |
| `features` | array | 需要的 feature flag（如 `compositor_group`） |
| `allowed_in_txn` | bool | 是否允许进 txn（默认 true；render/io/job 为 false） |
| `examples` | array ≤3 | 目录 detail 用；每条 ≤200 字符 |

两个真实例子（不是实现代码，是数据）：

```python
CommandDef(
    name="modifier.add",
    summary="给对象加一个修改器（类型 + 初始设置）",
    target_kind=["object"],
    args_schema={
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": MODIFIER_TYPES},   # 启动时反射生成
            "name": {"type": "string", "maxLength": 63},
            "settings": {"type": "object", "additionalProperties": True},
        },
        "required": ["type"],
        "additionalProperties": False,
    },
    pre={"mode": ["OBJECT"], "requires": ["object.exists", "object.editable"]},
    effect=["object:modifiers"],
    undo="native",
    danger="write",
    lane="any",
    budget_ms=20,
    cancel="pre",
    allowed_in_txn=True,
)
```

```python
CommandDef(
    name="object.set",
    summary="设置一个对象的属性子集（transform / 可见性 / 显示类型等）",
    target_kind=["object"],
    args_schema={
        "type": "object",
        "properties": {
            "props": {
                "type": "object",
                "minProperties": 1,
                "maxProperties": 32,
                "additionalProperties": True,   # 路径由 §3.9 的受限语法校验
            }
        },
        "required": ["props"],
        "additionalProperties": False,
    },
    pre={"mode": ["OBJECT"], "requires": ["object.exists"]},
    effect=["object:transform", "object:visibility"],
    undo="native",
    danger="write",
    lane="any",
    budget_ms=10,
    cancel="pre",
    allowed_in_txn=True,
)
```

#### 3.7.1 动词白名单

`get / list / set / add / remove / rename / link / unlink / insert / delete / move / duplicate / apply / convert / select / assign / clear / bake / export / import`

- 动词只描述「操作形状」，不描述「Blender 功能」。Blender 新增 83 种修改器里的第 84 种，`modifier.add` 不用改，`enum` 由启动反射生成。
- 不允许 `execute / run / eval / script / python / expr` 这类动词。schema 里也不存在这些字段；`additionalProperties:false` 会直接拒绝。
- 新增域（例如 `particle`）是加一个 domain 模块 + 若干 CommandDef，不改工具面、不改协议。

### 3.8 目标寻址

```json
[
  // 每行是一个独立的 target 引用；实际请求的 target 只允许一个
  {"kind": "object", "uid": 42, "name": "Cube"},
  {"kind": "object", "name": "Cube.001"},
  {"kind": "node_tree", "name": "Geometry Nodes", "owner": {"kind": "object", "uid": 42}},
  {"kind": "node", "tree": "Shader Nodetree", "node": "Principled BSDF", "owner": {"kind": "material", "name": "Metal"}},
  {"kind": "strip", "scene": "Scene", "name": "Strip"},
  {"kind": "bone", "armature": {"kind": "object", "name": "Rig"}, "name": "spine.001"},
  {"kind": "scene", "name": "Scene"}
]
```

规则：

1. **uid 优先于 name**。uid 是执行器维护的会话内稳定 id（`object.session_uid` 一类的映射），重命名不影响寻址；name 只是可读别名与兜底。
2. 找不到 → `E_NOT_FOUND` + `did_you_mean`（编辑距离/前缀，最多 5 个候选）+ `needs:["object.select"]`（如果确实需要人点选）。
3. 名字有歧义（多场景同名）→ `E_AMBIGUOUS`，要求带 `scene` 或 `owner`。
4. **不读 `context.active_object` / 选中集**：命令必须自带 target；执行器内部临时设置 active/select，执行后还原。这是「不依赖隐式状态」的硬要求（C2/C14）。
5. 目标被删除 → `E_TARGET_GONE`（`terminal`，但提示「重新读取场景」）。

### 3.9 参数的两形态：专用命令 + 受限属性路径

这是本协议最重要的覆盖性取舍。

**问题**：Blender 有 83 种修改器、29 种约束、587 种节点、11 种纹理、25 种 strip。为每种写 schema 是线性的、永不收敛的（dsh 的老路）。

**方案**：

1. **高频/高风险操作有专用命令**：`modifier.add/remove/set`、`constraint.add/remove/set`、`node.add/remove/link/unlink`、`keyframe.insert/remove/set`、`material.assign`、`object.set`。它们有类型/枚举校验与语义化参数。
2. **长尾属性走 `props` 受限路径**：`object.set` / `modifier.set` / `constraint.set` / `node.set` 接受 `props` 字典，key 是受限路径语法：
   - `"location"`、`"hide_render"`、`"color"`（当前 target 的直接属性）
   - `"settings.width"`（子结构；用于修改器/约束/节点输入）
   - `"modifiers[Bevel].width"`（按名字索引；名字不存在 → `E_NOT_FOUND`）
   - 不允许函数调用、不允许 `__`、不允许越过 target 的 datablock。
3. **执行期用 RNA 反射校验**：属性存在、可写、类型匹配（int/float/bool/enum/string/vector/color）、枚举取值在 `bl_rna` 的 items 里；指针类型（`data`、`material`、`parent`）**不允许**通过 props 写，必须走专用 link/assign 命令（安全与语义）。
4. 每次 `props` 最多 32 个 key，必须同一 target；超限 → `E_TOO_MANY_PROPS`（提示拆步或 txn）。

**代价**：`props` 的错误直到执行期才发现（schema 只能校验「是对象、key 是字符串」）。缓解：
- `mode=preview` 时执行器受控地「试写 + 回滚」或调用 `bl_rna` 校验，返回每个 key 的 `ok/warn/error`；
- 错误里带 `did_you_mean`（`bl_rna` 属性名近似）；
- 常见属性在 `catalog.describe` 的 examples 里给出，模型不需要猜。

**为什么不把 `props` 做成任意属性路径 + 任意值**：那等于把「任意 Python 赋值」换了个 JSON 皮；必须限制在 target 的 datablock 内、限制指针写、限制 key 数。

### 3.10 指纹（fp）

定义：

```
fp = "v1:" + sha256(canonical_json(projection))[:32]
projection = {
  "scene": <name>,
  "target": {"uid":..., "name":..., "type":...},
  "xform": [量化到 1e-4 的 matrix_world],
  "props": {命令类别相关的属性白名单},
  "deps": {parent/约束目标/修改器引用对象的 uid+name},
  "users": {关键 datablock 的 users 数}
}
```

规则：

- **同一次主线程调用内重算**：preview 返回 fp；apply 到达时，执行器先重算当前 fp，与 `expect.fp` 比对，再做任何写入。这样不存在「检查完到写入之间被改」的 TOCTOU 窗口。
- 不匹配 → `E_STALE_FP`（`retryable`，`needs:["preview"]`），返回 `expected/current`，让模型重新预览；**绝不「尽力应用」**。
- 量化容差：位置/旋转/缩放 1e-4；颜色 1e-3；字符串精确。避免浮点抖动导致误报。
- fp 只覆盖「命令会碰的投影」，不是全场景 hash；大场景成本可控（对象级投影，**目标 <1 ms，待实测**）。
- fp 不是安全凭证，只是并发/漂移检测；不要把它当 MAC 用。

### 3.11 预览 → 应用

```
模型/客户端                      执行器（主线程）
   │  mode=preview                 │
   ├──────────────────────────────>│ 校验 schema / pre / 活上下文
   │                               │ 计算 hypothetical（before/after 预览）
   │<──────────────────────────────┤ 返回 {plan, fp, warnings}
   │                               │
   │  （人确认 / 模型检查）          │
   │  mode=apply + expect.fp       │
   ├──────────────────────────────>│ 重算 fp → 比对 → 执行 → 回读
   │<──────────────────────────────┤ 返回 before/after/fp/undoable
```

- `preview` **不得有副作用**：不写 bpy.data、不切换模式（需要模式判断时用只读检查）、不改选中。做不到「零副作用」的命令（如 apply modifier 的评估）必须标 `preview: "shallow"`，明确告知可能不精确。
- `apply` 不带 `expect.fp` 时：如果是单步且在同一主线程调用内完成校验与写入，允许（InfHeartOS 的 one-step 模式）；但客户端一旦跨请求，必须带 fp。
- 需要用户确认的动作：`preview` 返回 `confirm_token`（一次性、TTL 60 s、绑定 fp）；`apply` 带上才执行。token 由安全层签发（t4）。

### 3.12 批量：`txn`

`txn` 是**唯一**允许一次请求涉及多个 target 的入口；它本身也是一条命令。

```json
{
  "v": "bcp/1",
  "id": "01J9ZB...",
  "kind": "call",
  "session": "s-3f9a",
  "cmd": "txn",
  "args": {
    "dry_run": true,
    "on_error": "stop",
    "steps": [
      {"cmd": "object.set", "target": {"kind": "object", "uid": 42},
       "args": {"props": {"location": [0, 0, 1]}}},
      {"cmd": "modifier.add", "target": {"kind": "object", "uid": 42},
       "args": {"type": "BEVEL", "settings": {"width": 0.01, "segments": 2}}}
    ]
  }
}
```

语义（照抄 InfHeartOS 的已验证契约，上限从 64 降到 32）：

| 规则 | 说明 |
|---|---|
| 上限 | 32 步（`limits.max_batch`）；超限 `E_BATCH_TOO_LARGE` |
| 默认 dry-run | 不带 `dry_run:false` 时只返回 plan + fp，不写任何东西；这是「批量必须显式」的第二道门 |
| 单靶 | 每个 step 仍是一个 target；step 内部不允许再嵌套 txn |
| 首错即停 | 第 k 步失败，前 k-1 步保留；错误点名 `steps[k]` 与命令名 |
| 一个 undo step | GUI：整批包在一个自定义 Operator 里（§3.21）；无头：写一条 txn 日志 + 对象级快照 |
| 逐项结果 | `applied/total`、`changed/created/deleted`、每步 `before/after` |
| 部分失败 | `status=partial` + `error` + `note`（「前 k-1 步已应用，形成一个 undo step；请重新预览后重发剩余」） |
| 白名单 | 只有 `allowed_in_txn=true` 的命令能进；render/io/job 一律拒绝 |
| 跨场景 | 默认禁止（同一 scene/view_layer）；跨场景拆 txn |

**为什么上限是 32 而不是 64**：主线程预算 100 ms 的保守估计 + 结果体积（每步 before/after 可能不小）；32 足够覆盖「给一个对象加 3 个修改器 + 设 5 个属性」这类真实批次。可在 `limits` 里由宿主调大。

### 3.13 错误模型

#### 3.13.1 三类（客户端只按这三类决策）

| class | 含义 | 客户端动作 |
|---|---|---|
| `retryable` | 瞬态，重试可能成功 | 指数退避重试；写命令必须带同一 `idem` |
| `terminal` | 重试也不会变，必须改输入/环境 | 不要重试；按 `hint/needs` 修正 |
| `needs_user` | 需要人确认/裁决/操作 | 停下来问人；不要自动绕过 |

`E_INTERNAL` 单独归 `terminal`（但对开发者是可复现 bug），必须带 `ref` 日志定位。

#### 3.13.2 码表（P0 必须实现）

| 码 | class | 触发 | `needs` 示例 |
|---|---|---|---|
| `E_PROTOCOL` | terminal | 帧非法/JSON 非法/字段类型错 | — |
| `E_AUTH` | terminal | token 不匹配 | — |
| `E_VERSION` | terminal | major 不兼容 | `upgrade` |
| `E_CATALOG_MISMATCH` | terminal | 命令表 hash 不一致 | `catalog.refresh` / `upgrade` |
| `E_UNKNOWN_CMD` | terminal | 命令不存在/未披露 | `catalog.search` |
| `E_ARGS` | terminal | schema 校验失败 | — |
| `E_TOO_MANY_PROPS` | terminal | 单步 props 超过 32 个 key | `txn` |
| `E_BATCH_TOO_LARGE` | terminal | txn 步数超过 `limits.max_batch` | `txn` |
| `E_NOT_FOUND` | terminal | target/子对象不存在 | `object.select` / `did_you_mean` |
| `E_AMBIGUOUS` | terminal | 同名多候选 | `scene` / `owner` |
| `E_TARGET_GONE` | terminal | 目标已被删除 | `read` |
| `E_PRECONDITION` | terminal | 模式/选择/area 不满足 | `object.mode_set` |
| `E_TYPE` | terminal | 属性类型/枚举不匹配 | — |
| `E_LOCKED` | needs_user | 对象/资产被锁 | `confirm:unlock` |
| `E_EFFECT_MISMATCH` | terminal | 实际改动超出声明 | `preview`（并报差异） |
| `E_STALE_FP` | retryable | 预览后场景变了 | `preview` |
| `E_BUSY` | retryable | 主线程队列满/执行中 | `retry_after_ms` |
| `E_TIMEOUT` | retryable | 到达 deadline；看 `started` | `job.get` / 同 idem 重试 |
| `E_RATE_LIMIT` | retryable | 请求过密 | `retry_after_ms` |
| `E_DEFERRED` | retryable | 等待依赖图/帧更新 | `retry_after_ms` |
| `E_CANCELLED` | terminal | 取消生效 | — |
| `E_CONFIRM_REQUIRED` | needs_user | 危险操作缺 confirm_token | `confirm:destructive` |
| `E_DIRTY_FILE` | needs_user | 文件未保存且命令会改动/切换 | `confirm:discard` |
| `E_OVERWRITE` | needs_user | 导出/保存会覆盖 | `confirm:overwrite` |
| `E_FILE_HELD` | needs_user | 同一 .blend 被另一个进程持有 | `confirm:force` |
| `E_PAUSED` | needs_user | 用户点了「暂停 AI」 | `resume` |
| `E_PERMISSION` | needs_user | tier 不足/策略拒绝 | `grant:EXECUTE` |
| `E_UNSUPPORTED` | terminal | 当前版本/宿主没有该能力 | `upgrade` / `headless` |
| `E_JOB_GONE` | terminal | 作业过期/被清理 | — |
| `E_RESULT_EXPIRED` | terminal | 重连后结果超出 ring buffer | `read`（重新读取场景，不假设未执行） |
| `E_INTERNAL` | terminal | 未捕获异常 | `report` + `ref` |

#### 3.13.3 错误字段

```json
{
  "code": "E_STALE_FP",
  "class": "retryable",
  "message": "target changed since preview",
  "detail": {"expected": "v1:ab...", "current": "v1:cd..."},
  "hint": "重新发一次 mode=preview，确认 before/after 后再 apply",
  "needs": ["preview"],
  "retry_after_ms": 0,
  "ref": "log-7f3a2c"
}
```

- `message` 给模型看的一句话；`hint` 给下一步；`detail` 给程序；`needs` 给调度器/UI。
- **不允许**把 Python traceback 原样塞进 `message`；截断 2 KB 放 `detail.traceback`，完整栈进日志文件。
- `E_INTERNAL` 必须带 `ref`，且 `detail` 里带 `cmd/target/fp` 便于复现。

### 3.14 超时、迟到结果与幂等

这是对 dsh「68% 失败是超时」和社区「180 s 后状态分叉」的直接回应。

**规则**：

1. `deadline_ms` 是客户端愿意等的时间；服务端在到点前必须返回，且带 `started`：
   - `started:false` → 命令**尚未执行**，可安全重试（同一个 `idem` 也行）。
   - `started:true` → 已开始执行，**禁止盲目重试**；返回 `job_id`（如果已转作业）或 `E_TIMEOUT` + `retry_after_ms`。
2. **写命令默认幂等**：`idem` 默认等于 `id`；服务端缓存 `(session, cmd, target_ref, idem)` → 结果，TTL 300 s，ring buffer 1024 条。同 idem 重放直接返回缓存结果，`replayed:true`，不重复执行。
3. 超过 TTL 的重放 → `E_RESULT_EXPIRED`，明确「可能已执行，请先 read 场景」，不假装成功也不假装失败。
4. 长任务转作业时，即使客户端断开，作业继续跑；重连后用 `job.get` 取结果。
5. 每个响应带 `t_main_ms`（主线程占用）与 `t_total_ms`；超 `sync_budget_ms` 记 `warnings:["slow_command"]`，为后续调预算提供数据。

**为什么 `started` 必须由执行器给，而不是 bridge 猜**：只有执行器知道「是否已经进入 apply 阶段」。bridge 猜错就会造成重复执行。

### 3.15 取消

```json
{"v":"bcp/1","id":"c-1","kind":"cancel","session":"s-3f9a","target_id":"01J9ZA3K..."}
```

| 状态 | 行为 |
|---|---|
| `queued` | 立即移除，`cancelled:true, state:"queued"`，保证未执行 |
| `running` + `cancel=pre` | 在下一个检查点（命令开始前/步边界）取消 |
| `running` + `cancel=cooperative` | 在命令内部的循环检查点取消（如批量属性应用、逐帧渲染） |
| `running` + `cancel=none` | 返回 `cancelled:false, state:"running"`；渲染/烘焙/保存只能杀进程（headless）或等完 |
| `finished` | 返回 `cancelled:false, state:"finished"` + 结果引用 |

取消是幂等的：重复取消返回同一状态。取消后必须报告**已产生的部分效果**（能枚举就枚举；不能则 `unknown_effects:true`，并建议 read 场景）。

### 3.16 分页与流

- **单响应软上限 256 KiB**（MCP 天花板 55–60 KB 的上游更宽，但给工具层留余量）；超过则分页：
  ```json
  {"data":{"items":["…50 条…"],"page":{"cursor":"c-7f3a:120","returned":50,"total":183}}}
  ```
- 游标是**无状态偏移 + fp**：`cursor = base64(offset + fp)`；fp 变了游标失效（`E_STALE_FP`），避免翻页时场景已变。
- 大列表默认 `limit=50`，最大 `max_page=200`；`order` 由命令定义（name/uid）。
- **流式只用于两类**：作业进度/日志（`job.watch` 长轮询，返回 `seq` 递增的事件批次）与大结果分页。不做 token 级流式（模型不需要逐字）。
- 事件通道可选：`subscribe {topics:["job","scene"], since_seq}`；断线重连带 `since_seq`，缺的事件用「快照 + 从 seq 重放」补齐，不保证 exactly-once。

### 3.17 作业层

状态机：

```
queued ──> running ──> done
                   ├─> failed
                   └─> cancelled
```

| 字段/接口 | 说明 |
|---|---|
| `job.id` | `job-<ulid>`；与请求 id 不同（一个请求可产生一个作业） |
| `job.state` | 上述四态；`done` 后保留 1 h |
| `job.progress` | `{seq, phase, done, total, message, ts}`；`total` 可为 null（不确定） |
| `job.cancel` | `pre/cooperative/none`；`none` 时 UI 应提供「强杀进程」（仅 headless） |
| `job.result` | `{artifacts:[{path, bytes, sha256}], summary, logs_tail}` |
| `job.log_tail` | 最近 8 KiB；不返回完整日志（避免上下文爆炸） |
| `job.get` | 立即返回当前状态；`wait_ms` 可长轮询（≤30 s/次） |
| `job.watch` | 长轮询事件批次；`since_seq` 断点续传 |

作业放置规则（来自 §2.7）：`budget_ms > 1000` 或命令声明 `job_only`（render/save/open/import/export/bake）→ 自动 accepted；GUI lane 直接拒绝同步执行。

### 3.18 注册、目录与按需披露

#### 3.18.1 注册

- 每个域一个 Python 模块：`commands/object.py`、`commands/modifier.py`、……；模块导出 `COMMANDS: list[CommandDef]`。
- 启动时聚合：唯一性检查（重名 → 启动失败，不静默覆盖）、schema 编译、`catalog_hash` 计算、feature 过滤。
- **不允许第三方 addon 注册命令**（安全面与语义一致性）；只允许它们通过 `features` 暴露能力，命令实现由内核维护。
- 命令实现与定义同文件/同目录；新增能力 = 加一条 CommandDef + 一个 apply 函数；工具面不动。

#### 3.18.2 目录三段（省 token 的关键）

| 层级 | 调用 | 返回 | 预算 |
|---|---|---|---|
| 1. 域 | `catalog.domains` | 约 25 行：`{domain, count, one_line}` | ≤2 KB |
| 2. 命令 | `catalog.list {domain}` | 每命令：`{name, summary(≤80), target_kind, danger, undo, lane}` | ≤6 KB/域 |
| 3. 详情 | `catalog.describe {commands:[≤8]}` | 完整 args schema + pre/effect/undo + examples | ≤24 KB/次 |

- `catalog.search {query}`：跨域按名字/摘要/别名检索，返回 ≤10 条 brief；用于「我知道要 bevel，但不知道在哪个域」。
- `catalog.hash`：客户端缓存目录；hash 变了才重拉。
- **默认不加载全量目录**：模型先看域，再选命令，再看 schema。251 个 op 的教训是「一次塞满 = 没人用」（C13）。
- 目录里不写长文档；长文档放技能层（SKILL.md），按任务加载。

#### 3.18.3 披露过滤

- `features` 不满足的命令不出现（5.3 没有 `mesh.auto_smooth` 属性 → 相关命令改走 operator 或隐藏）。
- `lane` 不匹配的命令不出现（headless 没有 `view.*`）。
- `danger=boundary` 的命令默认不出现，除非会话 tier 足够（fail-closed）。
- 披露是「能力发现」，不是「安全边界」：即使目录不显示，服务端仍必须校验（防止手写命令名绕过）。

### 3.19 逃生通道（脚本）

```json
{
  "v":"bcp/1","id":"...","kind":"call","session":"s-3f9a",
  "cmd":"escape.exec",
  "target":{"kind":"none"},
  "args":{
    "source":"import bpy\n...",
    "purpose":"blockout",
    "timeout_ms":30000,
    "confirm_token":"..."
  },
  "options":{"lane":"headless"}
}
```

规则：

- **不在主命令表里**，独立命名空间；目录默认不披露。
- 仅 `tier >= EXECUTE` + `confirm_token` + 仅在 `headless` lane 或会话 `mode=blockout` 时可用；GUI + fine 模式默认 `E_PERMISSION`。
- 脚本内容 hash 与全文进审计日志（用户可查「它到底跑了什么」）。
- 结果 `undoable:"none"`；不参与 effect 核对；返回 `stdout/stderr` 截断 + `result`（脚本可赋 JSON）。
- 超时上限 120 s（InfHeartOS 口径）；超时杀进程（headless）或返回 `E_TIMEOUT` + `started`。
- 这是「白模快速搭建」的唯一入口；精细阶段关闭。

### 3.20 版本与兼容

- **major**：`bcp/1` → `bcp/2` 只在破坏性变更时升（字段语义变、错误类变、帧格式变）；bridge/addon 必须同 major。
- **minor**：新增命令、可选字段、错误码；旧的客户端忽略未知字段/未知命令即可。
- 命令级 `since/until`：目录只披露当前可用的；调用已移除命令 → `E_UNKNOWN_CMD` + `did_you_mean`。
- **5.3 断代**：不按版本号分支；用 `features` + 适配器（`action_layered` / `compositor_group` / `vse_strips` / `mesh_auto_smooth`）。适配器在命令实现内部，协议层不感知。
- 握手 `catalog_hash` 不一致时：bridge 先尝试 `catalog.refresh`；仍不一致 → 拒绝服务并提示升级，**不尝试「兼容执行」**。

### 3.21 撤销契约（必须诚实）

t1 实测：后台 undo 不可用；GUI 下直接改 `bpy.data` 不入栈；`undo_push` 在后台也无效。因此：

| 宿主 | 一次 step 怎么获得 undo 边界 | `undoable` 回报 |
|---|---|---|
| GUI | 命令执行器包在一个**自定义 Operator**（`bpy.ops.blender_agent.step(...)`）里，由 Blender 自动入栈；批量 txn 包在同一个 Operator 调用里 | `native` |
| GUI（无法用 Operator 的路径，如纯数据 API 的批量） | 显式 `bpy.ops.ed.undo_push(message=...)`，需在有效 context；失败则降级 snapshot | `native` 或 `snapshot` |
| 无头 | 无 undo；执行前写 txn 日志（反向操作）或对象级 mark；拓扑类先文件快照 | `snapshot` / `none` |
| 拓扑/烘焙/导出 | 不可回滚；执行前强制快照或要求 confirm | `none`（+ `needs:["confirm:destructive"]`） |

协议要求：**每个写命令必须声明 `undo` 意图；执行器回报实际值**。客户端不得假设「写命令都能 Ctrl+Z」。

### 3.22 安全钩子（字段先定，策略留给 t4）

- `tier`：`OBSERVE/WORKSPACE_WRITE/EXECUTE/BOUNDARY`；未登记命令 fail-closed 到 BOUNDARY。
- `confirm_token`：preview 签发，绑定 `fp + cmd + target + 过期时间`；apply 校验并消费（一次性）。
- `lease`：`holder + scope + ttl_ms`；写冲突 409（BCP 里用 `E_BUSY`/`E_FILE_HELD` 表达）。
- `paused`：用户暂停 AI 时写命令 `E_PAUSED`；只读放行。
- `audit`：每 step 一条记录（cmd/target/fp/before_hash/after_hash/t_main_ms/undoable/ref），落 bridge 的 JSONL；轮转 7 天。

---

## 4. 命令粒度：把「一次一个操作」变成协议约束

### 4.1 为什么必须是协议级，而不是纪律级

用户的要求是「脚本只用于快速白模，精细操作必须一次一个操作地推进，禁止到处写 bpy 脚本」。这不是风格偏好，而是对**失败可恢复性**的要求。把它写成文档/提示词不够，原因有五条，每条都有实测支撑：

1. **模型会退化到最省事的路径**。dsh 有 251 个 op，作者复盘长尾 5 族真实使用 0 次，编辑仍回退 `rt_do` 写 Python。只要协议里存在万能入口，「一次一个操作」就会被绕过。
2. **批量脚本的失败不可局部化**。`join` 只选 1 个对象返回 `CANCELLED` 不抛异常；`modifier_apply` 在多用户 mesh 上同样 `CANCELLED`。一段脚本里这些静默失败会污染后续步骤，而单步命令可以把「CANCELLED 当失败并给原因」。
3. **undo 的最小单元是操作，不是脚本**。GUI 里只有 Operator 边界能稳定入栈；脚本里改 40 个对象，用户按一次 Ctrl+Z 回不到「上一句话之前」。
4. **审计与审批需要「意图 = 效果」一一对应**。一条命令声明 `effect`，执行后核对；脚本无法声明效果，只能事后 diff 整个场景。
5. **上下文经济**。单步 + before/after 让模型每步自检；批量结果又大又难读，模型容易「跑完就算」。

### 4.2 单靶步进契约（STSC）的七条规则

> **定义**：一个 step = 一个 target × 一个动词 × 一组同类属性（≤32 个标量），执行后必须给出 before/after，且（GUI 下）对应一个 undo step。
> 注意：这**不是**「一次一个属性」，也**不是**「一次一个网络往返」；「给一个对象设 location + rotation + scale」仍是一个 step。

1. **单 target**：请求的 `target` 是对象，不是数组；`args` 里如果出现列表，列表项必须属于同一 target（如批量改名的新名字列表），不得夹带第二个对象。
2. **闭合参数**：`additionalProperties:false`；没有 `code/script/python/eval/expr` 字段；未知字段直接 `E_ARGS`。
3. **单步可预览**：`mode=preview` 返回 before/after + fp；**跨请求** apply 必须带 fp（同一次主线程调用内的 one-step 可省略，见 §3.11）。
4. **效果可声明**：`effect` 列出会动的 datablock/对象范围；执行后核对，超出 → `E_EFFECT_MISMATCH`。
5. **批量必须显式**：多 target 只能走 `txn`；`txn` 默认 dry-run、有上限、逐项结果、一个 undo step。
6. **脚本不是命令**：`escape.exec` 独立命名空间、默认关闭、需确认、只在白模/无头开放。
7. **命令表可增长、工具面不增长**：新增能力 = 一条 CommandDef；MCP 工具数保持 ≤10（t4）。

### 4.3 schema 如何强制（具体手段）

**(a) 请求 schema 用 `oneOf` + `const` 分派，target 单值**

```json
{
  "oneOf": [
    {
      "properties": {
        "cmd": {"const": "object.set"},
        "target": {"$ref": "#/$defs/objectRef"},
        "args": {
          "type": "object",
          "properties": {"props": {"type": "object", "maxProperties": 32}},
          "required": ["props"],
          "additionalProperties": false
        }
      },
      "required": ["cmd", "target", "args"],
      "additionalProperties": false
    }
  ]
}
```

（`$defs` 省略；`objectRef` 的完整定义由命令表生成，见 §3.8。）

`objectRef` 是对象，不是数组；如果某命令需要「多项」，schema 里只能出现 `items: {...}, maxItems: 1`（形式上的数组，语义上的单靶），或者直接拒绝、要求走 txn。

**(b) 没有代码字段**

`additionalProperties:false` + 命令表里不存在 `escape` 以外的执行类命令 = 模型无法在 JSON 里塞一段 Python 让执行器跑。这不是「过滤关键词」，是**协议里根本没有这个形状**。

**(c) 批量入口唯一**

只有 `cmd:"txn"` 的 `args.steps` 是数组；`maxItems:32`；每个 step 的 schema 复用单命令定义；step 内不允许 `txn`（递归拒绝）。

**(d) 运行时效果核对**

```
执行前：projection(target) 的轻量快照（对象名/uid/矩阵/关键属性 hash）
执行后：同一投影重算
比较：变化集合 ⊆ effect 声明
违反：E_EFFECT_MISMATCH + 差异清单；若命令可回滚则回滚该 step
```

成本控制：默认只核对 target 与「直接依赖」（parent/约束目标/修改器引用）；完整场景 diff 只在 `options.audit=true` 时开。对 join/boolean/delete 这类「会吞并别的对象」的命令，要求 `args` 里显式列出 `absorb: ["objA","objB"]` 或 `confirm:true`。

**(e) 预算与动词白名单**

- `budget_ms` 超 100 → 执行器拒绝同步执行（转 job 或要求 `confirm_slow`）。
- 动词白名单在注册期校验；出现 `execute/run/eval` 直接启动失败。
- 每次 props 写入 ≤32 key；超限 `E_TOO_MANY_PROPS`。

### 4.4 代价：多 target 的合法场景怎么办

| 场景 | 表达 | 代价 |
|---|---|---|
| 给 20 个对象改名 | `txn` 20 步（每步单靶） | 一次往返；结果 20 条 before/after；上限 32 够用 |
| join 两个对象 | `object.join {target: A, args:{others:[B]}}`（others 是**输入**，不是第二 target；B 会被吞并，需 confirm） | 协议要允许「输入引用」与「写入 target」区分；B 必须在 `effect` 里声明 |
| 删除整个集合 | `collection.delete {target: collection, args:{recursive:true}}` | 一个 target（集合），但要逐项列 deleted；危险等级 destructive |
| 渲染动画 120 帧 | `render.job {target: scene, args:{frames:"1-120"}}` | 一个 target（scene），作业内多帧；不在 txn 里 |
| 批量导入 10 个 glTF | 不能走 txn（io 是 job_only）；要么发 10 个 job，要么专门加一个 `io.import_batch`（内部串行、一个作业） | 需要专门命令；不能用 txn 绕过长任务规则 |

结论：STSC 会让「跨对象批量」多一次显式事务或一个专门命令；这是有意的摩擦，换来失败可定位、可回滚、可审计。

### 4.5 反例：几种绕过尝试会被什么挡住

| 尝试 | 被什么挡住 |
|---|---|
| 在 `args` 里塞 `{"script":"..."}` | `additionalProperties:false` + 无该字段 → `E_ARGS` |
| `target` 传数组，想一次改 10 个对象 | schema `objectRef` 不是数组 → `E_ARGS`；或 `maxItems:1` 拒绝 |
| 用 `object.set` 的 props 写 `parent.data.materials[0]` 越界 | 路径语法禁止跨 datablock；指针属性禁写 → `E_ARGS/E_TYPE` |
| 一条 `modifier.add` 顺手改了材质 | effect 核对发现 `material` 变化不在声明内 → `E_EFFECT_MISMATCH` |
| 用 `escape.exec` 跑一段批量脚本 | 独立命名空间 + tier + confirm + 仅白模/无头；GUI fine 模式 `E_PERMISSION` |

---

## 5. 方案对照与决策记录

### 5.1 三方案对照（汇总）

| 维度 | A 单宿主内嵌 | B 厚桥薄端 | C 双执行道（B+headless） |
|---|---|---|---|
| 拓扑 | MCP→addon | MCP→bridge→addon | MCP→bridge→{addon, worker} |
| 主线程阻塞 | 全部在 GUI 主线程 | bpy 仍在主线程；校验/目录外移 | 长任务外移；GUI 只跑轻命令 |
| 崩溃隔离 | L0 | L1（协议层） | L2（执行层） |
| 多会话 | 自建 | bridge 统一 | bridge 统一 + worker 并行 |
| 延迟 | 最低 | +1 跳（本机亚毫秒级，量级估计） | GUI 同 B；headless 有冷启动 |
| 部署 | 1 个 zip | +Python 运行时 +握手 | +进程管理/端口/日志 |
| 升级 | 重载 addon | bridge 可独立升级 | 同 B |
| 能力一致性 | GUI 完整 | 协议统一 | 同执行器两泵；`capabilities` 显式 |
| 测试性 | 只能在 Blender 里 | 协议可 mock | +无头端到端 |
| 适用 | MVP/单用户 | 目标 | 目标（含长任务） |

### 5.2 推荐与放弃理由

**推荐 C（= B + headless lane），按 P0→P1→P2 演进。** 理由：

1. 用户的核心诉求（精细单步、可回滚、禁止脚本）需要 bridge 做协议/审计/事务；A 把这些塞进 addon，等于把可测试性与升级解耦都放弃。
2. 长任务（渲染/烘焙/布尔/大网格）是 dsh 的头号故障源（68% 超时）；只有 headless lane 能真正把主线程解放出来。
3. 崩溃隔离只有 L2 是真的；GUI lane 的 L0 风险用「危险命令默认 headless + checkpoint」降低。
4. 协议与工具面变化快，执行器变化慢；分层让升级不必重启 Blender。

**放弃 A 作为终态**：不是因为它慢，而是因为它把故障域、升级、多客户端、长任务四件事都压在一个进程里；P0 可以用它，但协议必须按 C 设计。
**放弃「外部万能执行」**：见 §2.5；它同时破坏回滚、审计、单操作与安全。

### 5.3 决策记录（ADR）

| # | 决策 | 理由 | 代价 | 何时反悔 |
|---|---|---|---|---|
| ADR-01 | bridge + addon 执行器 + headless lane | 协议/安全/作业外移；L2 隔离；可测试 | 两进程、握手、运行时 | 若单机部署成本不可接受，退化到 A'（协议不变） |
| ADR-02 | bridge 用 Python 标准库 | 与 addon 共用命令表/指纹；CI 可跑 | 需要 Python 运行时 | 若 DSH 生态强制 Node，改成 TS 但保留 schema 生成器 |
| ADR-03 | 长度前缀 JSON（BCP/1） | 无粘包歧义；可调试；坏帧可断开 | 4 字节头 + 自己写分帧 | 若单帧 >8 MiB 常见，改流式分片 |
| ADR-04 | 必带 id + 幂等 + started | 直接修 dsh 68% 超时与社区状态分叉 | 缓存与状态机复杂度 | 不反悔（这是硬需求） |
| ADR-05 | 单靶 step + 显式 txn | 失败可定位/可回滚/可审计；防退化 | 多 target 多一次往返 | 若某类批量占主导，加专用批量命令而不是放开 target 数组 |
| ADR-06 | 无 Python 主通道；escape 独立 | 安全与回滚 | 长尾需求要显式逃生 | 不反悔；逃生可加确认，但不进主表 |
| ADR-07 | props 受限路径 + RNA 反射 | 覆盖 83 修改器/29 约束/587 节点而不写 587 个 schema | 错误到执行期才发现 | 若某域错误率过高，为该域补专用命令 |
| ADR-08 | 三段目录 + catalog_hash | 251 op 的教训；省 token | 首次多两次往返 | 若模型已熟练，可缓存整域 |
| ADR-09 | 撤销不假设可用；Operator 包一步 | 后台 undo 实测不可用 | 需要自定义 Operator/快照 | 若 Blender 改变后台 undo 行为，再简化 |
| ADR-10 | 无头与 GUI 同协议、两种泵 | 同代码同语义；无头可测 | 能力差异要显式 | 不反悔 |

### 5.4 最小可行裁剪（如果只做 P0）

**能砍**：bridge、headless lane、租约、多客户端、事件订阅、分页（先限 50 条）、catalog.search。
**不能砍**（砍了就要重写）：请求/响应信封、id、帧头、错误三分类、`started`、单靶 target、txn 语义、指纹、`undoable`、命令表数据化、无代码字段。

理由：前者是宿主能力，后者是协议形状；形状一旦被模型/工具面依赖，后期改就是破坏性变更。

---

## 6. 交给下游

### 6.1 协议实现的 P0/P1/P2 子集

| 优先级 | 内容 |
|---|---|
| **P0** | 帧/信封/id、hello/welcome/features/limits、call/result/error 三分类、单靶 schema、preview/apply/fp、`object.set`/`modifier.*`/`constraint.*`/`node.*`/`keyframe.*` 五域、人读审计日志 |
| **P1** | bridge、txn、job（render/save/open/import/export）、幂等缓存、取消、目录三段、`catalog_hash` |
| **P2** | headless lane、租约/多客户端、事件订阅/长轮询、`escape.exec`、完整 effect 核对、审计轮转 |

### 6.2 协议层验收用例（无 GUI 可跑）

| # | 输入 | 期望 |
|---|---|---|
| T1 | 半包/粘包/两个请求一帧 | 正确切分；不丢不串 |
| T2 | 非法 JSON / 超长帧 | 断开 + `E_PROTOCOL`；后续连接不受影响 |
| T3 | 同 `idem` 重放写命令 | 只执行一次；第二次 `replayed:true` |
| T4 | deadline=1 ms，命令未开始 | `timeout` + `started:false`；可安全重试 |
| T5 | deadline=1 ms，命令已开始 | `timeout` + `started:true` + `job_id`/`retry_after_ms`；不重复执行 |
| T6 | 取消排队/运行/不可取消命令 | 三种状态与部分效果报告正确 |
| T7 | preview 后改场景再 apply | `E_STALE_FP` + 当前 fp |
| T8 | `target` 传数组 / `args` 带 `script` | schema 拒绝（`E_ARGS`） |
| T9 | 命令实际改了 effect 之外的对象 | `E_EFFECT_MISMATCH` + 差异 |
| T10 | txn 第 3 步失败 | `partial`；前 2 步保留；错误点名 `steps[2]`；新 fp |
| T11 | 目录三段字节预算 | domains ≤2 KB、list ≤6 KB、describe ≤24 KB |
| T12 | 未知字段/未知命令/旧 minor 客户端 | 忽略未知字段；`E_UNKNOWN_CMD` + 建议 |
| T13 | 5.3 断代 feature 关闭 | 相关命令不出现在目录；直接调用 `E_UNSUPPORTED` |
| T14 | 用户暂停 | 读放行；写 `E_PAUSED` |
| T15 | 重连后取已完成结果 | ring buffer 内命中；超出 `E_RESULT_EXPIRED` |

### 6.3 与 t4（工具面/安全）的接口约定

- 工具面 ≤10 个：`blender_catalog / blender_read / blender_do / blender_txn / blender_job / blender_see / blender_undo / blender_session`（t4 定稿）。
- 所有工具最终映射到 BCP/1 的 `call`；不得有工具直接拼 JSON-RPC 绕过 schema。
- 安全字段（tier/confirm/lease/paused）在 BCP/1 的信封与命令定义里先留位；t4 只填策略，不改形状。
- 工具描述只写「怎么用」，不写参数表；参数表从 `catalog.describe` 取。

### 6.4 开放问题

1. **bridge 运行时**：Python 标准库 vs Node/TS；取决于 DSH 插件的分发方式（§2.10）。
2. **无头 worker 的内存/冷启动**：未实测；决定「默认 lane」与 worker 池上限。
3. **props 错误率**：长尾属性走 `props` 的执行期错误率有多高？需要 P0 埋点（`E_TYPE/E_ARGS` 统计），再决定是否为高频域补专用命令。
4. **effect 核对成本**：300 对象场景的 target 投影 <1 ms 是估算，需实测；若超 5 ms，改为抽样/仅拓扑命令开启。
5. **自定义 Operator 的 undo 边界**：`bpy.ops.blender_agent.step` 在 GUI 下是否稳定形成一个 undo step（含 props 批量写）？需在 5.3 实测；失败则退回 `undo_push` + 快照。
6. **多实例发现文件的安全**：`%TEMP%` 下 token 的 ACL 是否足够；是否需要改用 named pipe + 用户 SID 校验。

---

## 附录 A · 错误类与重试决策树

```
收到 error
  ├─ class=retryable → 有 idem? ── 是 → 退避重试（写命令必须同 idem）
  │                              └ 否 → 读命令可直接重试；写命令先生成 idem
  ├─ class=terminal  → 不重试；按 needs/hint 修正输入或环境
  └─ class=needs_user → 停下来问人；把 message/hint/needs 原样呈现
```

## 附录 B · 协议版本变更规则

| 变更 | 版本动作 |
|---|---|
| 新增命令 / 可选字段 / 新错误码 | minor（同 major） |
| 改字段语义 / 删字段 / 改错误 class | major |
| 改帧格式 | major |
| 改命令默认值（如 txn 默认 dry_run） | minor + changelog 显式标注 |

## 附录 C · 证据索引

| 结论 | 来源 |
|---|---|
| ops 26.9%、模式门、编辑器门 | [01] §3.1–3.3 |
| 后台 undo 不可用 | [01] §5.4 |
| 渲染/保存/打开耗时 | [01] §5.3 |
| timer 后台不触发、线程不安全 | [01] §5.5 |
| 5.3 断代 | [01] §2.3 |
| dsh 裸 JSON / 无 id / 单 timer 泵 | [02] §2.1；`addon/dsh_blender_bridge/server.py:32-38, 193-210, 240-280` |
| InfHeartOS 64/批、指纹、首错即停 | [02] §2.2；`blender_scene/action_tools.py:1-20, 278-400` |
| InfHeartOS 16 个对象 op、OpDef 字段 | `blender_scene/action_ops.py:109-119, 1086-1121` |
| 官方 32 KB 分片 / 55–60 KB 天花板 | [02] §2.3 |
| 社区 180 s / 连接锁 / 4 CVE | [02] §2.4 |
| dsh 68% 超时、长尾 0 使用 | [02] §2.1、§3.1 |

---

> 下一步：t4 在本文的 L5 安全层与命令表之上定义工具面与权限策略；t5 按 §6.1 的 P0/P1/P2 排开发图。本文的取舍若被推翻，必须同步改 §5.3 的 ADR 与 §3 的 schema，不能只改实现。
