# 04 · 事务、回滚、验收与权限

> **文档状态**：2026-12-01 设计期文档，保留作设计依据。当前实现以 [07-tools.md](../../tools/07-tools.md) 为准；阶段记录见 [11-milestone-2026-12-14.md](../11-milestone-2026-12-14.md)。
> **实现现状（2026-12-15）**：事务与验收按实现落地（bkit_txn / bkit_verify）；新增修改器「先看后应用」代码门禁——栈变更后 modifier.apply 返回 E_CONFLICT，需先 bkit_see object=<名字> 查看，详见 [07-tools.md](../../tools/07-tools.md)。

> 作者：architect（协议与安全模型设计） · 日期：2026-12-01 · 状态：设计稿 v1，待主人审阅
> 输入：[`01-api-surface.md`](01-api-surface.md)（5.3 实测）、[`02-prior-art.md`](02-prior-art.md)（四方案对比）、[`03-protocol.md`](03-protocol.md)（BCP/1 协议）
> 本文只做设计，不含实现代码；JSON/伪代码是契约示意。安全模型的字段必须与 BCP/1 对齐，冲突时以本文 §6 的 amendment 为准。

---

## 实现对照（2026-12-15）

实际实现与设计稿的差异如下（以 [07-tools.md](../../tools/07-tools.md) 为准）：

- **事务**：`bkit_txn` 最多 32 步（`MAX_STEPS=32`），默认 dry-run 预检，首错即停，成功后可一次撤销；`file`、`io`、`preferences`、`ui`、`render`、`bake`/`bake_clear`、`text.run`、`compositing.preview` 不允许进事务，需单独 `bkit_edit`。
- **验收**：`bkit_verify` 判据 10 种：`exists`、`modifier`、`dimension`、`location`、`count`、`material`、`ground_gap`、`surface_overlap`、`surface_relation`、`mesh_quality`；结果状态 pass/fail/skipped，`passed` 为全部 pass；视觉项由 `bkit_see` 出图交人工/模型复核。装配测量单次上限 50 万顶点、50 万三角形。
- **权限**：`bkit_exec` 默认关闭（`allow_exec=False`）；`operator.call` 黑名单：`wm.quit_blender`、`wm.window_close`、`wm.recover_last_session`、`wm.read_factory_settings`、`wm.read_homefile`；`file.save_as` 覆盖需 `overwrite=true`；`file.new` / `file.quit` 丢弃未保存需 `discard_unsaved=true`。
- **修改器门禁（新增）**：`modifier.add` / `set` / `remove` / `move` 以及 `physics.collision`、`physics.fluid`、`particles.create`、`sculpt.displace`、`geometry_nodes.assign` 成功后会标记该对象的修改器栈变更；未查看时 `modifier.apply` 返回 `E_CONFLICT`，提示用 `bkit_see object=<名字>`；渲染成功后放行，再改栈需再看；状态只在当前 Blender 会话内有效，加载文件清空。
- **未实现的设计稿项**：`confirm_token`、三级权限 read/write/dangerous、full 模式拒绝、文件快照 T3；实际以显式参数、黑名单、默认关闭和代码门禁替代。

## 0. 结论摘要

**一句话**：把「改坏了能不能回去」拆成**三级事务**（单命令 undo / 多命令 undo 组 / 文件快照），把「哪些回不去」变成**命令表里的不可逆声明 + 运行时预检 + 四档拦截**，把「改对了没有」变成**确定性判据 + 几何证据 + 渲染证据**的三层验收（视觉项永不自动通过），把「准不准改」变成**只读/可改/危险三级 + 一次性确认令牌 + 断路器**。

| 主题 | 决策 | 一句话代价 |
|---|---|---|
| 事务 | T1 单命令 Operator / T2 txn 一个 undo 组 / T3 文件快照；按命令风险自动升级 | T3 是 MB 级写盘 + 会话替换；T1/T2 只在 GUI 有效 |
| 回滚 | 8 类不可逆操作显式声明；无备份硬拦；有备份需确认；能降级就降级 | 拓扑类操作被迫多一次快照/确认，吞吐下降 |
| 验收 | 数据判据（确定性）+ 几何判据（流形/自交/法线/体积）+ 渲染判据（同机位/锁定/差分）；三态聚合 | 判据要按域维护；视觉项永远要人/读图模型复核 |
| 权限 | 对外三级（read/write/dangerous），内部危险分 D1 执行/D2 边界；未登记 fail-closed | 危险操作多一次 preview→confirm 往返；full 模式会直接拒绝 |

**关键数字**（来自 01/02 与本机源码取证）：

| 数字 | 含义 | 对安全模型的后果 |
|---|---|---|
| **后台 `ed.undo` poll 失败；`undo_push` 不能启用** | 无头没有撤销栈 | 无头只能靠对象级 mark 或文件快照；`undoable` 必须按宿主回报 |
| **直接改 `bpy.data` 不入栈；ops 自动入栈** | 数据 API 不是「可撤销」的同义词 | 每条写命令要包在自定义 Operator 里才有一个 undo step |
| **300 对象工程快照 97 MB / 0.8 s** | 文件级回退是 MB 级成本 | T3 不能每步都做；只在拓扑/批量/导出前做 |
| **save 0.67 s / 80 KB、open 0.40 s** | 保存/打开同步阻塞 | 快照与恢复都是 job，不能塞进同步命令 |
| **InfHeartOS 默认容差 1e-4、尺寸 1 cm、最多 64 条判据** | 已有可用的验收口径 | 判据语言直接采用；尺寸单位统一为米 |
| **dsh gate：任一 fail/error→fail；任一 degraded 或 skipped→degraded；否则 pass；`ok` 只在 pass 为 true** | 三态聚合的现成纪律 | 验收汇总照抄；禁止用 `ok` 代替 `verdict` |
| **dsh audit mesh：nonmanifold/boundary/degenerate/loose/self_intersections/normals_state（可 unknown）** | 「没查」与「没有」必须分开 | unknown/skipped 一律压成 degraded，不能当 pass |
| **InfHeartOS：一批 ≤64、首错即停、一个 undo step、64 位指纹** | 批处理契约 | txn 沿用（上限 32），事务边界与它对齐 |
| **权限 4 tier × 3 模式；未登记→BOUNDARY；可撤销场景操作在 ask 档免卡；full 从不弹卡而是拒绝** | 权限模型的现成骨架 | 对外压成三级；保留「可撤销才免审批」的因果 |

**本文最重要的一条判断**：**「可撤销」不是 Blender 的属性，是当前宿主 + 当前命令 + 当前上下文三者共同决定的**。因此安全模型不能承诺「所有写操作都能 Ctrl+Z」；它只能承诺「每条写命令都声明 undo 意图，执行器回报实际值，不能回滚的操作在执行前被拦住或要求备份」。

---

## 1. 设计输入：从实测到安全约束

| # | 实测/源码事实 | 来源 | 安全模型要求 |
|---|---|---|---|
| S1 | `-b` 下 `bpy.ops.ed.undo` poll 失败；`ed.undo_push` 也不能启用 | [01] §5.4 | 无头不提供 T1/T2；`undoable` 由宿主能力决定 |
| S2 | GUI 下 ops 自动入栈；直接改 `bpy.data` 不入栈 | [01] §5.4 + 源码 | 写命令必须经自定义 Operator 才有一个 undo step |
| S3 | 布尔/join/apply modifier/remesh/decimate/雕刻/烘焙缓存/UV unwrap 不可逆或高成本 | [01] §5.4 | 8 类不可逆声明 + 预检 + T3 强制 |
| S4 | 文件快照 97 MB / 0.8 s（300 对象）；save/open 同步阻塞 | [02] §2.1 引工坊实测；[01] §5.3 | T3 只在拓扑/批量/导出前；快照/恢复走 job |
| S5 | dsh restore 的 filepath 语义：`open_mainfile` 会把会话搬到快照文件，之后保存写进 snapshots/ | `runtime/py/core/txn.py` 头注释（v4 修复） | T3 恢复必须声明「写回哪个文件」，默认出处文件，非破坏模式单列 |
| S6 | 对象级 mark 只覆盖 transform/材质槽/可见性/修改器开关；拓扑变了跳过并报告 | `txn.py` `_txn_restore_objects` | 对象级回滚只能当 T1 的补偿，不能当拓扑回滚 |
| S7 | 多用户 mesh / 库链接 / 形状键会让 apply/写入失败或产生共享副作用 | [01] §4.3、§4.4 | 写前预检 `data.users`、`data.library`、`shape_keys` |
| S8 | 物理/粒子/GN 烘焙是外部缓存文件，不在 .blend 快照内 | [01] §4.6、§4.7 | 回滚要登记缓存目录并清理本次产物 |
| S9 | 确定性与视觉判据必须分家；visual 永远 `review_required` | [02] §2.2；InfHeartOS `verification_tools.py:30-95` | 验收结果三态 + visual 单列 |
| S10 | gate 三态聚合：fail/error→fail；degraded/skipped→degraded；否则 pass；`ok` 只在 pass | dsh `gate_impl/common.py:23-24` | 汇总用 `verdict`，不用 `ok` |
| S11 | audit mesh 的 `normals_state` 可为 unknown、`self_intersections_state` 可为 skipped/error | dsh `audit_impl/mesh.py` | unknown/skipped 压 degraded；禁止「没查=没有」 |
| S12 | 权限 4 tier、未登记 fail-closed、可撤销场景操作免审批、full 不弹卡而是拒绝 | InfHeartOS `permissions.py:60-200` | 对外三级 + 内部 D1/D2；保留「可撤销才免审批」 |
| S13 | 断路器：删除 `/`、家目录、工作区根的命令任何档位都弹卡 | InfHeartOS `permissions.py:220-280` | 增加「Blender 侧断路器」：read_factory_settings、quit、覆盖原文件、批量删除 |
| S14 | 5.3 分层 Action / compositor group / VSE strips | [01] §2.3 | 验收必须走新路径，不能按 4.x 的 fcurves/sequences 写 |

**代价**：这些约束全部来自 5.3 的实测/源码；一旦 Blender 改变 undo 或缓存行为，本文的等级划分要重新复核，不能当永久事实。

---

## 2. 事务模型

### 2.1 为什么是三级，而不是「一律快照」或「一律 undo」

三个约束互相拉扯：

- **失败边界**：用户要的是「这一步能回去」，不是「整个文件能回去」。边界越细，体验越好。
- **成本**：文件快照与场景大小线性（300 对象 97 MB / 0.8 s）；undo 栈由 Blender 管理，几乎零成本，但只在 GUI 存在。
- **可用性**：无头没有 undo；GUI 里直接改 `bpy.data` 也不入栈；拓扑改动连对象级 mark 都回不去。

所以事务必须是**分级的**，并且**由命令的风险声明决定用哪一级**，而不是让模型每次自己判断。

**代价**：三级意味着三条代码路径、三套失效条件；实现与测试成本约为单一 undo 方案的 2–3 倍。

### 2.2 T1：单命令 undo

**形态**：每条写命令在 GUI 里包成一个自定义 Operator（`bpy.ops.blender_agent.step(cmd=..., payload=...)`），Operator 内部调用执行器；Blender 自动把这次调用压入 undo 栈。

**覆盖**：该命令对 `bpy.data` 的所有改动（属性、节点、修改器增删、约束、关键帧），只要它们发生在同一个 Operator 调用内。

**成本**：由 Blender 的 undo 栈管理；本机未测单步栈开销，量级是毫秒以内；不写盘。

**失效条件**（任一命中就不能承诺 T1）：

1. `bpy.app.background` 为真（无头）。
2. 处于编辑模式且 Operator 的 `poll` 不通过（模式门）。
3. 命令实现绕开 Operator 直接改 `bpy.data`（实现错误，需在验收里禁止）。
4. Operator 内部抛异常或返回 `CANCELLED`：Blender 可能不建栈，或建了空栈。
5. 改动落在 Blender 不追踪的对象上（外部缓存、磁盘文件、偏好）。
6. 用户在执行期间手动操作（AI 与人同场）造成栈边界混淆。

**回报**：`undoable: "native"`；若执行器无法确认（例如 Operator 返回异常），回报 `"none"` 并给原因，**不允许默认 native**。

**代价**：每条写命令都要有 Operator 包装与 `poll` 守卫；无头完全不可用，必须走补偿路径。

### 2.3 T2：多命令 undo 组（txn）

**形态**：一个 `txn` 请求内的 N 个 step 在**同一次主线程调用**里包进**同一个 Operator**；Blender 把它压成一个 undo step。

**语义**（与 03 §3.12 一致）：≤32 步；默认 dry-run；首错即停；前 k-1 步保留；错误点名 `steps[k]`；返回 `applied/total` 与逐项 before/after；失败后指纹失效，要求重新预览。

**成本**：一次栈 + 结果体积（每步 before/after 可能几百字节到几 KB）；执行时间随步数线性，受 100 ms 同步预算约束。

**失效条件**：

1. 跨请求无法合并：txn 必须在一次主线程调用内完成；网络重试/断线不能续上一个半成品 txn。
2. 无头没有 undo：txn 只能靠 txn 日志 + 对象级 mark/snapshot，`undoable` 回报 `snapshot` 或 `none`。
3. 某步失败后，前面的步**已经生效**；「一个 undo step」只保证能整体回退，不保证原子性（不是 rollback-on-error）。
4. txn 内部的命令如果自己开了 Operator/写盘，会破坏单栈边界（命令表要禁止 `allowed_in_txn=false` 的命令进 txn）。

**代价**：一次失败会留下「前 k-1 步已生效」的中间态；用户/模型必须理解 `partial` 语义，或重新预览后重发剩余。

### 2.4 T3：场景快照（文件级）

**形态**：`save_as_mainfile(copy=True)` 把当前场景写到 `<out_dir>/snapshots/<label>.blend`，**不改当前 filepath**；记录来源 filepath、对象数、字节数、耗时。恢复时 `open_mainfile(快照)`，再按 `into` 决定写回哪里。

**覆盖**：整个 .blend（对象、数据块、场景、合成、VSE、偏好之外的一切）。**不覆盖**：外部缓存文件、渲染输出、导入的库文件、偏好。

**成本**（实测口径）：300 对象工程约 **97 MB / 0.8 s**；小文件保存固定开销约 0.67 s（80 KB）、打开约 0.40 s。大场景线性增长，且需要磁盘空间。

**失效条件**：

1. 大场景 MB 级写盘 + 秒级阻塞：不能每步都做；必须 job 化。
2. 恢复会**替换整个会话**：当前 undo 栈清空、未保存改动丢失、对象引用失效、Python 侧缓存的 `bpy.types` 引用全部作废。
3. 恢复后 filepath 语义：默认写回快照的出处文件；`into="snapshot"` 只载入不写原文件；`into="original"` 没有可回写文件就失败（不静默降级）。
4. 外部缓存/产物不在快照内：物理/GN 缓存、渲染图、导出的 glTF 不会回滚，需要单独清理。
5. 相对路径/库链接：恢复后链接可能仍指向原路径；库文件被外部改动时快照也救不了。
6. 快照目录本身被误写：恢复目标不能在 snapshots/ 里（dsh v4 的 `_txn_under` 守卫）。
7. 磁盘满/权限不足：快照失败必须硬失败，不能「假装存了」。

**代价**：T3 是最强的回退，也是最重的；一次快照可能比被保护的操作本身还慢。

### 2.5 无 undo 宿主的补偿：对象级 mark/revert

无头（以及 GUI 里无法用 Operator 的路径）用对象级快照补偿：

- 记录：name、location、rotation_euler、scale、hide_viewport/hide_render/hide_get、材质槽列表、修改器列表（名称/类型/show_viewport/show_render）、mesh 顶点/面数（用作拓扑指纹）。
- 回滚：按名字找回对象；**顶点数不一致就判定拓扑已变，跳过并报告 `blocked`**；缺失对象报告 `missing`；材质槽多退少补。
- 成本：毫秒级（对象数 × 属性数），不写盘。
- 失效：拓扑/UV/顶点位置/新建或删除对象/改名；这些情况必须 T3 或重建。

**代价**：覆盖窄；用户容易误以为「mark 过就能全回滚」，所以每次回执必须带 `boundary` 文案（dsh 的做法）。

### 2.6 三级对照

| 维度 | T1 单命令 undo | T2 txn undo 组 | T3 文件快照 |
|---|---|---|---|
| 边界 | 1 条命令 | 1 个 txn（≤32 步） | 整个 .blend |
| 覆盖 | 该命令的 bpy.data 改动 | txn 内所有步 | 全场景 + 数据块 |
| 时间成本 | 毫秒内（栈） | 一次栈 + 执行时间 | 0.8 s/300 对象；随场景线性 |
| 空间成本 | 栈内存 | 栈内存 + 结果体积 | 97 MB/300 对象 |
| 阻塞 UI | 否（同步命令） | 100 ms 预算内 | 是（save/open 同步） |
| GUI 可用 | ✔ | ✔ | ✔ |
| 无头可用 | ✘ | ✘（降级为日志/mark） | ✔（但会换会话） |
| 恢复代价 | Ctrl+Z | Ctrl+Z | 会话替换、引用失效 |
| 主要失效 | 后台/模式/直接写 data | 跨请求/部分失败/无头 | 大场景/外部缓存/filepath |
| 适用 | 日常单步编辑 | 一个对象的属性组、装配小批 | 拓扑/批量/导出前/危险命令 |

**代价**：三级之间不是透明的；模型必须知道「这条命令会得到哪一级」，否则会把 `snapshot` 当成 `native` 来承诺。

### 2.7 组合策略与自动升级

命令表为每条命令声明 `undo` 意图（`native/snapshot/none`）与 `irreversible` 标志；执行器按以下规则选级：

| 条件 | 选用 | 说明 |
|---|---|---|
| 读命令 | 无事务 | 不改变状态 |
| 单步写 + `undo=native` + GUI | T1 | 默认路径 |
| `txn` + GUI | T2 | 一次 Operator |
| 命令 `undo=snapshot` 或 `irreversible=true` | T3（执行前） | 没有快照就硬拦 |
| 无头 + 单步写 | 对象级 mark（T1.5） | 只覆盖可 mark 的字段 |
| 无头 + 拓扑/批量 | T3 或副本文件 | 在副本上做，成功后交付新文件 |
| `budget_ms>1000`（渲染/烘焙/导入导出） | T3 + job | 快照是作业的前置 |
| 用户显式 `options.transaction="snapshot"` | T3 | 覆盖默认 |

自动升级的**上限**：一次请求最多触发一次 T3；如果命令本身已要求 T3，不重复快照（用 label 幂等）。

**代价**：自动升级会让「看起来很小的一步」也写 97 MB；所以升级只对 `irreversible=true` 或显式请求生效，不对所有写命令生效。

### 2.8 事务日志（审计，不是 undo）

每个 step 记一条 JSONL：

```json
{
  "ts": "2026-12-01T15:20:31.512+08:00",
  "session": "s-3f9a",
  "step_id": "01J9ZA3K...",
  "txn_id": null,
  "cmd": "modifier.add",
  "target": {"kind": "object", "uid": 42, "name": "Cube"},
  "tier": "write",
  "undoable": "native",
  "fp_before": "v1:ab...",
  "fp_after": "v1:cd...",
  "diff": {"changed": [{"ref": "object:42", "fields": ["modifiers"]}]},
  "t_main_ms": 3.1,
  "confirm": null,
  "ref": "log-7f3a2c"
}
```

- 用途：审计、复盘、生成「如何撤销」的建议、缺陷注入评估；**不是** undo 机制。
- 容量：单文件 64 MB 轮转，保留 7 天；`ref` 可反查。
- 不可篡改：append-only；写入失败只告警不阻塞（但会降级 `debug` 能力）。

**代价**：每步一次写盘（可缓冲），高频微操作会放大 I/O；需要轮转与脱敏。

---

## 3. 回滚与不可回滚

### 3.1 不可回滚的分类

| 类 | 代表操作 | 为什么回不去 | 最低回退级别 |
|---|---|---|---|
| **拓扑替换** | boolean、join、apply modifier、remesh、decimate、merge by distance、delete、knife | 顶点/面索引全变，对象级 mark 的拓扑指纹失效；undo 在后台不存在 | T3 |
| **数据替换** | convert（mesh/curve）、apply transform、origin set、shade auto smooth（会加修改器） | 原数据被新数据覆盖；旧数据只存在于栈/快照 | T3（GUI 有栈时可 T1） |
| **缓存/产物** | 物理/粒子/GN 烘焙、渲染输出、导入导出、VSE 代理 | 写的是磁盘文件/缓存目录，不在 .blend 内 | T3 + 缓存清理 |
| **库引用** | append/link、库重载、资产覆盖 | 外部 .blend 被引用/改写；快照只保存链接关系 | T3 + 外部文件备份 |
| **全局状态** | open/save、read_factory_settings、偏好、addon 启停、quit | 会话被替换或进程退出；快照也可能来不及 | 断路器 + 文件备份 |
| **动画重排** | 删除 action、NLA 重排、驱动器改写、分层 Action 迁移 | 关键帧/通道被删或重排，重建成本高 | T3（GUI 可 T2） |
| **UV 展开** | unwrap、smart project、pack、UV 删除 | 可复制但无栈；UV 布局是人工成果 | T3 |
| **雕刻/绘制** | 雕刻笔触、纹理绘制、权重绘制 | 笔触无栈；顶点/像素被覆盖 | T3 |

**代价**：8 类里有 5 类只能在 T3 兜底，意味着拓扑操作天然「重」；想快就得接受「这一步可能回不去」。

### 3.2 提前检测的信号

| 信号 | 检测点 | 风险 | 动作 |
|---|---|---|---|
| 命令声明 `irreversible=true` | 命令表 | 已知不可逆 | 要 T3；没有就 `E_IRREVERSIBLE` |
| `obj.data.users > 1` | 执行前 | apply/编辑会影响其他对象 | 拒绝或先 `make_single_user` |
| `obj.data.library` 非空 | 执行前 | 库链接数据不可写 | 拒绝（`E_LOCKED`） |
| `obj.data.shape_keys` 非空 | 执行前 | 拓扑改动破坏形态键 | 要求确认/快照 |
| 修改器链含 `NODES/FLUID/CLOTH/PARTICLE` | 执行前 | 评估慢、缓存外部化 | 路由 headless / job |
| 目标数 > 阈值（设计默认 50 对象或 50 万面） | 执行前 | 主线程超预算 | 降级批处理/headless |
| `bpy.data.is_dirty` 且命令会切文件/覆盖 | 执行前 | 未保存内容丢失 | `E_DIRTY_FILE` + 确认 |
| 输出路径已存在 | 执行前 | 覆盖用户文件 | `E_OVERWRITE` + 确认 |
| 磁盘剩余 < 快照大小 × 2 | 快照前 | 快照失败/写满 | 硬失败，不执行 |
| 场景有外部缓存（bake_directory/point_cache） | 执行前 | 回滚不含缓存 | 登记缓存目录，回滚时清理 |
| 处于编辑/雕刻/姿态模式 | 执行前 | 模式门 + 未提交改动 | 拒绝或要求先回对象模式 |

**代价**：预检本身要遍历对象/依赖（大场景几十毫秒）；只能抽样或按命令类型限定。

### 3.3 拦截四档

| 档 | 条件 | 行为 | 返回 |
|---|---|---|---|
| **硬拦** | 不可逆 + 无快照；库链接；多用户 mesh apply | 不执行 | `E_IRREVERSIBLE` / `E_LOCKED` / `E_MULTIUSER` |
| **确认** | 不可逆 + 有快照；覆盖文件；批量删除；改偏好 | preview + confirm_token 后执行 | `E_CONFIRM_REQUIRED` |
| **降级** | 能改用非破坏等价操作 | 改走修改器/副本/临时集合 | 结果带 `degraded:true` 与说明 |
| **路由** | 拓扑/大网格/长任务 | headless 副本或 job | `accepted` + job_id |

降级的三个具体手段：

1. **不 apply**：能用修改器就不应用；导出时再由导出器评估。
2. **copy-on-write**：先 `obj.copy()` + `data.copy()`，在副本上做布尔/join，成功后替换；失败只丢副本。
3. **副本文件**：headless 打开 `file.blend` 的副本，改完另存 `file.agent.blend`，用户在 GUI 里决定是否采用。

**代价**：降级会让场景多出临时对象/文件；必须登记并在成功/失败后清理（清理本身也可能失败）。

### 3.4 事后补救

| 场景 | 补救 | 局限 |
|---|---|---|
| 有 T3 快照 | `snapshot.restore(into="auto")` 写回出处文件 | 会话替换；外部缓存不回去 |
| 有 `.blend1`/pre_restore 备份 | 手动/工具恢复 | 只到上一次保存 |
| 仅缓存被污染 | 删 `bake_directory`/`point_cache` 后重算 | 重算可能几分钟 |
| 拓扑被改且无快照 | 从操作日志重放/重建；或从导出文件反向导入 | 可能丢材质/UV/修改器 |
| 全都没有 | 明确告知「不可回滚」，给出人工步骤与影响范围 | 不能假装能修 |

**代价**：事后补救的可信度远低于事前快照；安全模型的价值主要在「事前拦住」。

### 3.5 案例

- **布尔**：两个对象做差集，原 mesh 被替换；若其中一个被其他对象共享（`users>1`），布尔会同时改变别人。→ 预检 users、要求 T3、在副本上做。
- **join**：被吞并对象从场景消失，材质槽重映射；对象级 mark 只记名字，回不来。→ 强制 T3，回执列出 `absorbed` 对象。
- **apply modifier**：修改器栈清空、拓扑变化；后续顶点索引失效。→ 强制 T3；GUI 有栈时可 T1，但要在回执里说明「栈内可回，后台不可」。
- **UV unwrap**：UV 层被整体重写；没有 undo 栈就是永久覆盖。→ T3 或先复制 UV 层。
- **物理烘焙**：缓存写到磁盘，.blend 快照不含它。→ 登记 `cache_dir`，回滚时删除本次新增文件。
- **VSE 输入链**：strip 指向外部视频，替换/裁剪不改源文件；但重链会丢编辑。→ T3 + 记录输入路径。

**代价**：每个案例都需要专门的预检/清理代码，不能靠一个通用开关解决。

---

## 4. 验收

### 4.1 原则

1. **确定性判据从数据算，不从截图猜**。对象存在、变换、尺寸、材质槽、修改器、关键帧，全部可从 `bpy.data` 读。
2. **视觉判据永不自动通过**：状态固定为 `review_required`，附证据（截图/渲染），由人/读图模型复核。
3. **三态聚合**：`pass` / `degraded` / `fail`；任一 fail/error → fail；任一 degraded/skipped/unknown → degraded；全 pass 才 pass。`ok` 只在 `verdict=="pass"` 时为 true。
4. **「没查」不等于「没有」**：判据被跳过、工具报错、属性不存在但无法判断，都记 `skipped/unknown`，压成 degraded。
5. **「跑过」不等于「修好」**：门必须给出判据结果与证据；禁止只返回「已执行」。
6. **证据可复现**：渲染证据要带相机指纹、分辨率、引擎、采样、色彩管理；几何证据要带对象 uid 与阈值。

**代价**：三态 + 证据让回执变大（每条判据 expected/actual/detail），需要分页与预算。

### 4.2 判据语言

```json
{
  "id": "c1",
  "type": "transform",
  "target": {"kind": "object", "uid": 42, "name": "Cube"},
  "expected": {"location": [0, 0, 1]},
  "tolerance": 1e-4,
  "required": true,
  "evidence": "data"
}
```

| 字段 | 说明 |
|---|---|
| `id` | 必填，同一契约内唯一 |
| `type` | 判据类型；取值见附录 B，命令与判据的对应见 §4.3 |
| `target` | 对象/节点/场景/文件；与 BCP/1 的 ref 同构 |
| `expected` | 期望值；按类型定义 |
| `tolerance` | 数值容差；默认 1e-4，尺寸默认 0.01 m |
| `required` | 默认 true；false 表示「参考项」，失败只压 degraded |
| `evidence` | `data` / `geometry` / `render`；决定需要哪类证据 |
| `description` | visual 类型必填；说明「应该看起来怎样」 |

约束：一份契约 ≤64 条；重复 id 拒绝；未知字段拒绝（严格，防止拼写错误被静默丢弃）；visual 不计入自动 pass 数。

**代价**：严格 schema 会让模型在字段拼写上多花一次往返；但比「静默忽略」安全。

### 4.3 每类命令的判据

| 命令域 | 必验判据（确定性） | 可选证据 | 默认阈值 |
|---|---|---|---|
| `object.set` | location/rotation/scale 回读；`dimensions`；父子关系；可见性 | 视口截图 | 变换 1e-4；尺寸 1 cm |
| `object.duplicate/delete` | 对象数；目标存在/不存在；被删对象从所有集合移除 | 场景摘要 | 精确 |
| `mesh.edit`（bmesh） | 顶点/边/面数；流形边；非流形边；退化面；自交；法线一致；体积符号 | 线框/法线图 | 非流形 0；自交 0；退化 0（eps_area 可配，建议 1e-12 m²） |
| `modifier.add/remove/set` | 修改器存在/类型/顺序/关键参数；`show_viewport/render` | 评估后面数/bbox | 参数 1e-4；顺序精确 |
| `modifier.apply` | 应用后顶点/面数与预期一致；修改器从栈移除；拓扑 hash 变化符合预期 | wireframe 图 | 面数精确；bbox 1 mm |
| `constraint.add/remove/set` | 约束存在/类型/target/subtarget/influence/mute；`depsgraph.update()` 无环 | 姿态截图 | influence 1e-4 |
| `node.add/remove/link/unlink` | 节点存在/类型；link 的 from/to socket；interface socket；树类型 | 节点编辑器截图 | 精确 |
| `node.set`（GN/材质/世界/合成） | 输入 socket 值（按 identifier）；输出连接；求值后 mesh/图像非空 | 渲染采样 | 数值 1e-4；非空 |
| `keyframe.insert/remove` | 分层 Action：`layers[0].strips[0].channelbag(slot).fcurves` 中 data_path/index 的帧与值；插值 | 曲线截图 | 帧精确；值 1e-4 |
| `material.assign` | 材质槽索引与材质名；节点关键输入（Base Color/Metallic/Roughness） | 材质预览 | 颜色 1/255 |
| `world.set` | `scene.world`；背景节点颜色/强度；纹理引用 | 渲染 | 颜色 1/255；强度 1e-3 |
| `light.set` | 类型/能量/颜色/尺寸/位置；`visible_get` | 渲染 | 能量 1e-3 |
| `camera.set` | 焦距/传感器/裁剪/朝向；`scene.camera` 是否指向它 | 渲染 | 焦距 1e-3；角度 0.01° |
| `armature/bone.*` | 骨骼数/名字/父级/head-tail；姿态矩阵；约束 | 骨架截图 | 位置 1e-4 |
| `uv.*` | UV 层存在；UV 岛数；重叠面积比；3D/UV 面积比方差 | UV 布局图 | 重叠 ≤1%；拉伸方差按资产定 |
| `physics.*` | `rigidbody_world`/对象刚体；缓存 `is_baked`；帧范围；`bake_directory` 文件存在 | 播放帧序列 | 缓存完整 |
| `particle.*` | 粒子系统存在；类型/数量/seed；缓存状态 | 渲染 | 数量精确 |
| `render.*` | 分辨率/引擎/采样/输出路径；文件存在、尺寸、非空像素比例 | 渲染图 + 基线 diff | 非空 ≥1%；diff 由人定 |
| `compositor.*` | `scene.compositing_node_group` 存在；输出节点；渲染非空 | 合成图 | 非空 ≥1% |
| `vse.*` | strip 数/类型/时间范围/输入路径存在；`frame_final_*` | 预览帧 | 精确 |
| `curve/text/metaball/volume/pointcloud.*` | 数据块存在/类型；样条/字符/体素数量；bbox；分辨率/填充 | 视口截图 | 数量精确；bbox 1 mm |
| `grease_pencil.*` | 层/帧/笔画数；材质槽；修改器 | 视口 | 数量精确 |
| `nla/driver.*` | strip 时间范围/重复；驱动器表达式可解析；依赖环 | 曲线/驱动截图 | 精确；无环 |
| `asset/link.*` | 库路径存在；链接对象/材质数；缺失文件 0 | 资产清单 | 精确 |
| `io.*` | 文件存在/大小/sha256；重新导入后对象/材质数 | 导入截图 | 对象数精确 |
| `scene.set` | 单位/比例/帧率/帧范围/色彩管理 | — | 精确 |
| `prefs.*` | 偏好键值（危险） | — | 精确，需确认 |

**代价**：这张表要随命令表一起维护；新增命令必须同时给判据，否则验收层会「不知道验什么」。

### 4.4 几何证据

用 bmesh/BVH 算，不靠截图：

| 指标 | 算法 | 阈值/判定 |
|---|---|---|
| 非流形边 | `sum(1 for e in bm.edges if not e.is_manifold)` | 0 才 pass；>0 fail |
| 边界边 | `e.is_boundary` | 封闭体 0；开放面按资产定 |
| 退化面 | `f.calc_area() <= eps_area` | 0；eps 可配，建议 1e-12 m² |
| 自交 | BVHTree.overlap（世界空间树） | 0；同岛/跨岛分开报 |
| 法线一致/朝外 | `bm.normal_update()` + 有符号体积 | 封闭体 signed volume >0；unknown 压 degraded |
| 松散点/边 | `not v.link_edges` / `not e.link_faces` | 按资产；默认 0 |
| 体积/面积 | bmesh 计算 | 与期望值容差 1e-6 相对 |
| AABB/越界 | `obj.bound_box` 世界变换 | 越界 0 |
| UV 重叠 | UV 岛面积交叠 | ≤1% |

> 注意：dsh 的经验是「AABB 重叠 ≠ 真相交」；必须做世界空间 BVH 精确检测，且两棵树的坐标空间要统一（[02] §2.1 引工坊教训）。

**代价**：自交检测是 O(n log n) 到 O(n²) 量级，大网格要限采样/限对象，并放进 job。

### 4.5 渲染证据

| 项 | 要求 |
|---|---|
| 机位 | `camera.fp`：相机名/uid、`matrix_world` 量化、lens、sensor、分辨率；同一判据必须同机位 |
| 锁定 | 曝光/白平衡/色彩管理/引擎/采样固定，写入证据元数据 |
| 非空 | 解码后统计非背景像素比例；0 直接 fail（不是「看起来黑」） |
| diff | 与基线图比：像素差比例/SSIM；阈值由人定，默认只报告不判定 |
| 视觉项 | 颜色搭配、构图、风格、可读性 → `review_required`，附多视角图 |
| 证据文件 | 存 `out_dir/evidence/<ref>/<view>.png` + sha256 + 元数据 JSON |

**代价**：渲染一张 EEVEE 256² 约 0.78 s（[01] §5.3），多视角/多帧要 job；证据文件会占磁盘，需要 TTL。

### 4.6 聚合与门

```
verdict = fail      如果任一 required 判据 fail 或 error
        = degraded  否则任一 degraded / skipped / unknown / 可选判据 fail
        = pass      否则
ok     = (verdict == "pass")
```

- `skipped`（模块没加载、对象不存在导致无法判断）与 `unknown`（normals 无法判定）都压 degraded，**不允许**当 pass。
- 导出前门：`deliver` 类命令要求 `verdict=="pass"`；`degraded` 需显式 `allow_degraded`；`force` 必须带 `reason` 并进审计。
- 验收命令本身是只读的（`check` 动词），不产生 undo。

**代价**：三态比布尔多一档「不确定」，模型容易把 degraded 当通过；回执必须显式写「未通过」而不是只给颜色。

### 4.7 门的自证

借鉴 dsh `eval_run`：向场景注入 8 类已知缺陷，检验门能否抓住。

| 缺陷 | 期望判据 | 目标 |
|---|---|---|
| 少一个对象 | object_exists | 抓到 |
| 尺寸偏大 5 mm | dimensions | 抓到 |
| 材质槽错 | material_assigned | 抓到 |
| 修改器缺失 | modifier_present | 抓到 |
| 非流形 | mesh 流形判据 | 抓到 |
| 自交 | self_intersections | 抓到 |
| 法线反向 | normals/体积 | 抓到 |
| 渲染空帧 | 非空像素 | 抓到 |

目标捕获率 ≥7/8（dsh 文档把 7/8 列为门的目标）；未抓到的必须记录为「门的已知盲区」，不能静默。

**代价**：注入/清理本身有风险，必须在临时场景/副本里做。

### 4.8 与命令结果的绑定

- 写命令结果自带 `readback`：执行器回读该命令声明的字段，`verified:true/false`，不一致进 `warnings`。
- 复杂验收走独立 `verify.contract`（只读），可对同一 target 多次调用；结果进 `data.verify`。
- 证据文件路径与 sha256 进结果；超过 TTL 的证据可被清理，但 `verify` 结果保留摘要。

**代价**：每步回读增加主线程时间（微秒到毫秒级）；只对声明字段做，不做全场景回读。

---

## 5. 权限

### 5.1 三级与内部子级

对外只暴露三级，避免模型记四档：

| 对外 | 含义 | 例子 | 默认处置（ask） |
|---|---|---|---|
| **read** | 只读，不写盘、不联网、不改全局 | get/list/check/截图/渲染预览 | 放行 |
| **write** | 改场景数据，可撤销，不写盘/不联网/不改全局 | set/add/remove（单步、native undo） | 单步可撤销放行；批量/无 undo 要确认 |
| **dangerous** | 不可逆、写盘、联网、脚本、切会话、改全局 | boolean/join/apply、bake、export/import、escape.exec、open/save、prefs、quit | 确认；断路器子集任何模式都问 |

内部把 dangerous 分两档，便于策略与断路器：

- **D1 执行类**：拓扑、烘焙、渲染写盘、导入导出、资产下载、脚本、批量超阈值。→ 确认后可执行（有快照）。
- **D2 边界类**：切文件、`read_factory_settings`、改偏好、启停 addon、退出 Blender、覆盖原文件、删除根/家/工作区。→ 任何模式都必须问；full 模式直接拒绝。

与 03 的 4 tier 映射：

| 对外三级 | 03 tier | 说明 |
|---|---|---|
| read | `OBSERVE` | 只读 |
| write | `WORKSPACE_WRITE` | 可撤销的场景写 |
| dangerous | `EXECUTE`（D1） | 执行/写盘/联网/脚本 |
| dangerous | `BOUNDARY`（D2） | 越界/全局/不可恢复 |

**代价**：三级对外、四级对内，需要在目录、错误码、审计三处做映射；映射表要单点维护。

### 5.2 判定规则：看实现，不看名字

| 判定 | 依据 |
|---|---|
| 只读 | 不调用写 API、不写文件、不联网、不改偏好；`check` 动词默认只读 |
| 可写 | 改 `bpy.data` 的场景内数据；`undo` 声明为 native/snapshot；不写盘/不联网/不改全局 |
| 危险 D1 | 拓扑/不可逆；写盘/覆盖；联网/下载；执行脚本；批量超阈值（>50 对象或 >50 万面）；GPU/长任务 |
| 危险 D2 | 切文件/退出/工厂设置/偏好/addon 启停/覆盖原文件/删除受保护路径 |
| 未登记 | **D2（fail closed）**；只有显式白名单才降级 |

反例：命令名叫 `cleanup` 不代表只读；名字叫 `optimize` 可能触发 decimate（拓扑）。判定只看它实际会调用什么、写什么、连什么。

**代价**：运行时特征检测（是否写盘/联网）不可靠；主要靠命令表声明 + 代码评审 + 测试。

### 5.3 危险命令清单

| 命令/域 | 级别 | 触发条件 | 保护 |
|---|---|---|---|
| `mesh.boolean` | D1 | 任何 | 预检 users/库链接；T3；确认 |
| `object.join` | D1 | 任何 | T3；列出 absorbed；确认 |
| `modifier.apply` | D1 | 任何 | T3；确认 |
| `mesh.remesh/decimate` | D1 | 任何 | T3；确认 |
| `sculpt.*` | D1 | 任何 | T3；headless 优先 |
| `uv.unwrap/pack` | D1 | 覆盖已有 UV | T3；确认 |
| `physics/particles.bake` | D1 | 任何 | job + 缓存登记；确认 |
| `render.*`（写盘） | D1 | 输出文件 | 覆盖检查；确认 |
| `io.import/export` | D1 | 任何 | 覆盖检查；门（导出）；确认 |
| `escape.exec` | D1 | 任何 | 仅白模/无头；T3；确认；审计全文 |
| `scene.open/save` | D2 | 任何 | dirty 检查；备份；确认 |
| `prefs.set` | D2 | 任何 | 断路器；确认 |
| `addon.enable/disable` | D2 | 任何 | 断路器；确认 |
| `wm.quit` | D2 | 任何 | 断路器；任何模式都问 |
| 删除 `/`/家/工作区 | D2 | 路径匹配 | 断路器；任何模式都问（参照 InfHeartOS） |
| 批量删除 >50 对象 | D1 | 计数 | 确认 + 快照 |

**代价**：清单会随命令增长；必须与命令表同源（`danger` 字段），不能手工两份。

### 5.4 确认流程

```
客户端                         执行器（主线程）
  │  mode=preview                  │
  ├───────────────────────────────>│ 校验 schema/pre/预检
  │                                │ 计算 plan/before-after/fp
  │<───────────────────────────────┤ {plan, fp, confirm_token, expires_at}
  │                                │
  │  人确认 / 会话模式自动批准       │
  │  mode=apply + expect.fp + token│
  ├───────────────────────────────>│ 校验 token（绑定 cmd/target/fp）
  │                                │ 消费 token，执行，回读
  │<───────────────────────────────┤ {status, before/after, undoable, verify}
```

规则：

1. `confirm_token` 绑定 `session | cmd | target_uid | fp | nonce`，TTL 60 s，一次性；重放/错绑 → `E_CONFIRM_MISMATCH` / `E_CONFIRM_EXPIRED`。
2. 未确认的 dangerous 命令 → `E_CONFIRM_REQUIRED`，带 `needs:["confirm:<level>"]` 与 `plan` 摘要。
3. 确认等待：Agent 会话无限等（用户可能离开），外部 MCP 客户端 120 s；超时视为未确认（拒绝），不是默认通过。
4. **断路器**：D2 子集与「删除受保护路径」「工厂设置」「退出」「覆盖原文件」在任何模式（含 full）都必须问；full 模式不弹卡 → 直接拒绝并给出原因（照抄 InfHeartOS 的 `FULL_ACCESS_DECLINED` 语义）。
5. 同一次用户确认可以覆盖同一 fp 下的多个 step（txn 内），但不能跨 fp。
6. 确认记录进审计：token id、时间、批准者（user/auto/session）。

**代价**：每次危险操作多一次 preview 往返；preview 本身要算 plan/fp，不能零成本。

### 5.5 会话模式

| 模式 | read | write（单步、native undo） | dangerous D1 | dangerous D2 |
|---|---|---|---|---|
| **ask**（默认） | 放行 | 放行（Agent 会话，且可撤销） | 问 | 问（断路器） |
| **auto** | 放行 | 放行 | 问 | 问（断路器） |
| **full** | 放行 | 放行 | 放行（但仍要 T3 预检） | **拒绝并说明** |

叠加 03 的会话阶段：

- `fine`：单步 + write 免卡 + dangerous 必问；`escape.exec` 默认禁用。
- `blockout`：允许 `escape.exec`（限时 30 min，单次确认）；批量 txn 上限可放宽到 32；仍不允许 D2。

「可撤销才免审批」的边界（InfHeartOS 的因果，但更严格）：

- 只对 **GUI + 单步 + native undo + 非破坏 + 不写盘** 的 write 生效。
- 批量、无 undo、写盘、联网、拓扑一律不免。
- 外部 MCP 客户端不享受 Agent 会话的免卡豁免。

**代价**：模式组合多（3×2），测试矩阵大；默认值必须保守（ask + fine）。

### 5.6 租约、暂停与并发

- 写租约：`holder + scope + ttl`；同一对象/集合/域同一时刻一个写者；冲突 → `E_BUSY` + holder/TTL。
- 用户暂停：写命令 `E_PAUSED`；只读放行；恢复后要重新 preview（fp 可能变了）。
- 多实例：按 `instance_id` 路由；同一 .blend 被两个进程打开 → `E_FILE_HELD`。
- 长任务：job 期间保留租约；取消/失败释放；进程崩溃由 TTL 回收。

**代价**：租约让「两个人同时改」变成排队；TTL 太短会误回收，太长会卡住。

### 5.7 审计

- 每条 step 一条 JSONL（§2.8）；危险操作额外记 `confirm` 与 `evidence`。
- 审计日志只追加；保留 7 天/64 MB 轮转；`ref` 可反查。
- 审计失败降级为告警，不阻塞操作（但 `audit_required` 模式下失败即拒绝）。
- 脱敏：不记文件内容、不记 token、不记用户输入原文；只记 hash 与路径。

**代价**：审计写盘与轮转有成本；「不阻塞」与「必须审计」需要按场景选择。

---

## 6. 对 BCP/1 的 amendment

03 的命令表已定；本节补安全模型需要的字段与命令，避免下游各自发明。

### 6.1 新命令域与动词

| 命令 | 级别 | 说明 |
|---|---|---|
| `snapshot.create/restore/list/prune` | write/危险 | T3 的显式接口；restore 为 D1 |
| `undo.stack/undo.revert` | write | 查询/回退 T1/T2；无头返回 `E_NOT_UNDOABLE` |
| `verify.contract` | read | 按 §4.2 的判据求值，返回三态与证据 |
| `verify.selfcheck` | read | 门的自证（缺陷注入），仅临时场景/副本 |
| `txn` | write | 03 已有；本文补 `on_error` 与 `transaction` 选项 |

动词白名单（03 §3.7.1）增加 `check`（只读）与 `verify`（只读）；其余不变。

**代价**：每加一个命令要同步目录、schema、判据、测试四处；命令表是单点，漏一处就会出现「能调但不会验」。

### 6.2 新错误码

| 码 | class | 触发 | needs |
|---|---|---|---|
| `E_IRREVERSIBLE` | terminal | 不可逆且无 T3 | `snapshot` |
| `E_NO_BACKUP` | needs_user | 快照失败/磁盘不足 | `free_space` |
| `E_NOT_UNDOABLE` | terminal | 宿主无 undo（无头） | `snapshot` |
| `E_VERIFY_FAILED` | terminal | 验收 verdict=fail | `inspect` |
| `E_GATE_BLOCKED` | terminal | 导出前门未过 | `verify` / `allow_degraded` |
| `E_CONFIRM_REQUIRED` | needs_user | 缺 token | `confirm:<level>` |
| `E_CONFIRM_EXPIRED` | retryable | token 过期 | `preview` |
| `E_CONFIRM_MISMATCH` | terminal | token 与 cmd/target/fp 不符 | `preview` |
| `E_LOCKED` | terminal | 库链接/资产锁 | `unlock` |
| `E_MULTIUSER` | terminal | 多用户数据 | `make_single_user` |

**代价**：错误码是长期契约；新增容易，删改语义要升 major，客户端会按码做重试决策。

### 6.3 结果字段

| 字段 | 说明 |
|---|---|
| `undoable` | `native/snapshot/none`（03 已有；本文补判定规则） |
| `transaction` | `{level:"T1/T2/T3", label, bytes, ms}` |
| `verify` | `{verdict, ok, criteria[], coverage, evidence[]}` |
| `confirm` | `{token_id, level, approved_by, ts}` |
| `evidence` | `[{kind, path, sha256, meta}]` |

**代价**：结果体积会因 verify/evidence 明显变大；必须分页 + 证据 TTL，否则回执会撑爆上下文。

### 6.4 状态机

```
draft → previewed(fp,token) → confirmed → applied
                              ↘ expired/mismatch → rejected
applied → verified(pass|degraded|fail) → delivered (仅 pass)
```

**代价**：03 的字段要加 5 个；bridge/addon 的 schema 必须同步升级 minor 版本。

---

## 7. 安全模型自身的验收

### 7.1 测试用例

| # | 输入 | 期望 |
|---|---|---|
| P1 | 拓扑命令无快照 | `E_IRREVERSIBLE`，未执行 |
| P2 | 拓扑命令有快照 | 执行；`undoable=snapshot`；快照记录可查 |
| P3 | 布尔目标被多用户共享 | `E_MULTIUSER`，提示 make_single_user |
| P4 | 库链接对象写 | `E_LOCKED` |
| P5 | 确认 token 过期/错绑 | `E_CONFIRM_EXPIRED/MISMATCH`，未执行 |
| P6 | full 模式 + D2 | 拒绝 + 说明原因，未执行 |
| P7 | 断路器路径（删除根/工厂设置） | 任何模式都问；full 拒绝 |
| P8 | 无头 + 单步写 | `undoable=none/snapshot`，不假装 native |
| P9 | 无头 + revert 遇拓扑变化 | 跳过并报 `blocked` |
| P10 | txn 第 3 步失败 | `partial`；前 2 步保留；`steps[2]` 点名 |
| P11 | 验收含 skipped/unknown | `verdict=degraded`，不是 pass |
| P12 | 视觉判据 | `review_required`，不自动通过 |
| P13 | 缺陷注入 8 类 | 捕获 ≥7/8；盲区记录 |
| P14 | 导出前 gate=fail | `E_GATE_BLOCKED`，不写文件 |
| P15 | 磁盘不足做快照 | `E_NO_BACKUP`，不执行 |
| P16 | 文件脏 + 切文件 | `E_DIRTY_FILE` + 确认 |
| P17 | 覆盖已存在输出 | `E_OVERWRITE` + 确认 |
| P18 | 租约冲突 | `E_BUSY` + holder/TTL |
| P19 | 用户暂停 | 写 `E_PAUSED`；读放行 |
| P20 | 未登记命令的 tier | 归 D2（fail closed） |

**代价**：20 条用例要随命令表增长；每条都得能自动化，否则安全模型只能靠人审。

### 7.2 门的自证

- 用 `verify.selfcheck` 在临时场景/副本里注入 §4.7 的 8 类缺陷，跑契约，算捕获率。
- 每次改判据逻辑都跑一次；捕获率下降即阻断合并。
- 记录盲区（未抓到的缺陷）与原因，下个迭代补。

**代价**：自证要建临时场景/副本，跑一次几十秒；只能进 CI 或手动，不宜每次调用。

---

## 8. 开放问题

1. **自定义 Operator 的 undo 边界**：props 批量写 + Operator 包装在 5.3 GUI 下是否稳定形成一个 step？需实测（03 §6.4 也列了）。
2. **对象级 mark 的字段扩展**：是否要把修改器参数、约束参数纳入？成本与收益待评估。
3. **快照的增量方案**：97 MB/0.8 s 对大场景不可接受；能否只存受影响对象的子集（部分 .blend / 对象库）？
4. **渲染 diff 阈值**：像素差/SSIM 的人定基线，是否按资产类型给默认值？
5. **审计日志的完整性**：append-only 在本地文件上可被篡改；是否要 hash 链/外部存储？
6. **确认令牌的跨进程传递**：bridge 签发、addon 校验，是否需要共享密钥/时间窗？
7. **多用户 mesh 的自动 make_single_user**：自动做会静默改变其他对象；是否只允许显式命令？
8. **headless 副本交付**：副本改完如何回到用户的 GUI 会话（reload / append / 手动）？三种都有代价，需产品决定。

---

## 附录 A · 不可回滚速查

布尔 / join / apply modifier / remesh / decimate / merge by distance / delete / knife / convert / apply transform / origin set / shade auto smooth（加修改器）/ 物理与粒子烘焙 / GN 烘焙 / 渲染输出 / 导入导出 / VSE 代理 / UV unwrap / pack / 雕刻笔触 / 纹理绘制 / 权重绘制 / 删除 action / NLA 重排 / 驱动器改写 / append-link / 库重载 / open-save / read_factory_settings / 偏好 / addon 启停 / quit。

## 附录 B · 判据类型速查

object_exists / object_count / transform / dimensions / visibility / material_assigned / modifier_present / mesh_topology / mesh_manifold / mesh_self_intersection / mesh_normals / mesh_volume / uv_layer / uv_overlap / node_present / node_link / node_input / keyframe_present / action_layered / constraint_present / armature_bone / cache_baked / render_output / render_nonempty / render_diff / vse_strip / file_checksum / scene_setting / visual。

## 附录 C · 危险命令速查

见 §5.3；与命令表的 `danger` 字段同源，禁止手工双份。

## 附录 D · 证据索引

| 结论 | 来源 |
|---|---|
| 后台 undo 不可用、数据 API 不入栈 | [01] §5.4 |
| 拓扑不可逆清单 | [01] §5.4 |
| 快照成本、save/open 阻塞 | [02] §2.1 引工坊实测；[01] §5.3 |
| dsh txn 的文件级/对象级语义与 filepath 修复 | `runtime/py/core/txn.py` 头注释、`_txn_restore_objects` |
| dsh gate 三态聚合、ok 只在 pass | `runtime/py/core/gate_impl/common.py:23-24` |
| dsh audit mesh 字段与 unknown/skipped | `audit_impl/mesh.py`、`audit_impl/api.py:110-138` |
| dsh 破坏性门（未判连接） | `contract_impl/checks.py:210-240` |
| InfHeartOS 8 类判据、容差、visual | `verification_tools.py:30-95`、`_evaluate` |
| InfHeartOS 4 tier/3 模式/免审批/断路器 | `permissions.py:60-280` |
| 一批一个 undo step、首错即停 | `action_tools.py:1-20`、`execute_scene_changes` |
| 5.3 分层 Action/compositor/VSE | [01] §2.3 |

---

> 下游：t5 的开发图要把 §2.2 的 Operator 包装、§4.2 的判据语言、§5.4 的确认流程列为独立里程碑；t6 审阅时重点看「undoable 的判定是否被简化成 native」与「skipped/unknown 是否被当 pass」这两处最容易退化的地方。
