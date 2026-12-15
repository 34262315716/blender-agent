# 05 · 开发图与里程碑 DAG

> **文档状态**：2026-12-01 设计期文档，保留作设计依据。当前实现以 [07-tools.md](../../tools/07-tools.md) 为准；阶段记录见 [11-milestone-2026-12-14.md](../11-milestone-2026-12-14.md)。
> **实现现状（2026-12-15）**：实际为 41 个域、249 个动词、13 个 MCP 工具；734 项单元测试、34 个 Blender 5.3.0 真机脚本通过。本文的 36/128/202 条命令与 5/8/8 个工具是 12-01 的设计估算，不是当前数字。

> 项目：让 AI Agent 接管 Blender 的自研插件（工作名 **Blender Agent Takeover**，下称 BAT）。
> 输入：[01-api-surface.md](01-api-surface.md)、[02-prior-art.md](02-prior-art.md)、[03-protocol.md](03-protocol.md)、[04-safety.md](04-safety.md)。
> 本文件回答四件事：先做什么、做到什么算完成、依赖谁、会死在哪。
> 阶段约束：当前仍是设计评审期，只读；实现从 S 阶段开始，且必须过 gate。目标宿主 Blender **5.3.0**（E:/program/BLENDER/blender.exe），单机单用户，不暴露公网。

---

## 实现进度（2026-12-15）

- **实际规模**：41 个域、249 个动词、13 个 MCP 工具；734 项单元测试通过；34 个 `tests/blender_*.py` 真机脚本在 Blender 5.3.0 通过。
- **阶段落地**：S/P0/P1/P2 对应的域已实现——object / modifier / constraint、mesh / geometry nodes / material / texture / world / light / camera / curve / UV / collection / IO / asset，以及动画 / 绑定 / 渲染 / 合成 / VSE / 物理 / 粒子 / 雕刻 / 蜡笔等都在 41 个域内。
- **数字口径**：本文的 36/128/202 条命令与 5/8/8 个工具是 2026-12-01 的设计估算，不是当前数字；当前数字以上面为准。
- **验证命令**：`python -m unittest discover -s tests -p 'test_*.py' -q`；每个 `tests/blender_*.py` 用 `blender -b --factory-startup --python-exit-code 7 --python <脚本>` 运行。

## 0. 结论摘要

- **路线分四段**：S（可行性冲刺）→ P0（最小可用）→ P1（主要建模域）→ P2（动画/渲染/合成 + 发布硬化）。S 不过不写 P0；P0 不过不开放 P1 新域。
- **P0 = 协议 + 执行器 + 3 个域 + 事务 + 验收 + 5 个工具**：BCP/1 帧/信封/目录/指纹，addon 主线程执行器，object / modifier / constraint 三域，txn + snapshot + undo，verify.contract，36 条命令。演示脚本见 §4.1，全程 0 行 Python。
- **P1 = 建模覆盖面 + 双执行道**：mesh / geometry nodes / material / texture / world / light / camera / curve / UV / collection / IO / asset 共 12 域，加 bridge、headless worker、job 层，累计 128 条命令、8 个工具。
- **P2 = 动画/绑定/渲染/合成/VSE/物理/粒子**，加实验性 sculpt/GP 与发布硬化，累计约 202 条命令。
- **规模**：110 个任务 / **340 理想人日**；不限人力的关键路径 **86 理想日**；建议 2 人 + 20% 缓冲，约 **6–6.5 个月**到 v1.0。只做 P0 约 2 个月，只做 P0+P1 约 4.5 个月。
- **三个必须先买到的确定性**：S01 自定义 Operator 的 undo 边界、S02 props 受限路径的执行期错误率、S04 bridge 运行时与分发方式。任一项失败都会改变 P0 形状，不能带着猜进入实现。
- **最重要的裁剪原则**：协议形状、事务/撤销诚实性、验收判据、权限 fail-closed 四项不能砍；域可以少做、晚做、标 degraded，但不能假做。

### 0.1 里程碑总览

| 阶段 | 一句话目标 | 新增域 | 期末命令数 | DSH 工具 | 理想人日 | Gate |
| --- | --- | --- | --- | --- | --- | --- |
| **S** | 把 6 个会改变 P0 形状的未知测掉 | 0 | 0 | 0 | 16 | SG |
| **P0** | Agent 不写脚本完成一次可回滚的精细编辑 | 3（+2 只读探针） | 36 | 5 | 93 | Q04 |
| **P1** | 覆盖主要建模域，长活走 headless/job | +12 | 128 | 8 | 127 | Q14 |
| **P2** | 动画/渲染/合成可用，发布硬化 | +10 | 约 202 | 8 | 104 | Q24 |
| **合计** | 25 个域，命令表数据化，单步可回滚 | 25 | 约 202 | ≤10 | **340** | — |

> 域计数口径：P0 的 object / modifier / constraint 是三域；scene 与 mesh 在 P0 只做只读探针，不单独计域。P1 的 node_tree 与 node 合并为“几何节点”一域；IO 与 asset 分开计两域（命令表中合并为一行便于阅读）。P2 的 rigidbody/collision/cloth/fluid/field 合并为“物理”一域。

### 0.2 排期估算（理想贪心，不含返工与评审等待）

| 配置 | S 完成 | P0 gate | P1 gate | P2 gate | 总理想日 |
| --- | --- | --- | --- | --- | --- |
| 1 人 | 16 | 117 | 236 | 340 | 340 |
| 2 人 | 9 | 57 | 119 | 172 | 172 |
| 3 人 | 6 | 39 | 81 | 118 | 118 |
| 4 人 | 6 | 34 | 64 | 94 | 94 |
| 不限人力（理论下限） | 4 | 32 | 60 | 86 | 86 |

- 日历折算：理想人日 × **0.65**（AI 协作系数）× 1.2（缓冲），按每周 5 个工作日。
- 2 人：P0 约 **9 周**，P0+P1 约 **19 周**，到 v1.0 约 **6–6.5 个月**。
- 1 人：P0 约 **4 个月**，到 v1.0 约 **12 个月**。
- 上述数字是模型值，不是承诺；每个 gate 后按实测重估一次，偏差 >20% 触发重排（§9.2）。

### 0.3 三个必须先过的未知（S 阶段）

| # | 未知 | 为什么会影响 P0 | 失败回退 |
| --- | --- | --- | --- |
| 1 | 自定义 Operator 能否稳定形成**一个** undo step | 决定 T1 是否存在；失败则 P0 只能接受 snapshot-only 或对象级 mark | 降级 undoable=snapshot，调整 P0-A4 |
| 2 | props 受限路径的执行期错误率 | 决定“通用写入口”是否成立；失败则回到为域写专用命令 | 高频域补专用 set 子命令 + 类型适配层 |
| 3 | bridge 的运行时与分发 | 决定 P1 是否真能双进程；失败则 P0/P1 都退化为单进程 | 单进程 + 无头 worker 直连；协议不变 |

---

## 1. 范围、口径与不变量

### 1.1 继承的硬决定（本文件不再讨论，只做落地）

以下来自 02/03/04，已是设计结论；开发图只负责把它们变成任务与验收。

1. **进程模型**：厚桥薄端 + 双执行道。P0 允许单宿主内嵌（A），但协议按 C 设计；P1 加 bridge 与 headless worker，协议形状不变（03 §2、§2.11）。
2. **协议 BCP/1**：4 字节长度前缀 + UTF-8 JSON（8 MiB 上限）、ULID id、hello/welcome/features/limits、started 标记、幂等缓存、错误三分类、取消三模式（03 §3）。
3. **命令粒度 STSC**：1 请求 = 1 step = 1 target × 1 动词 × ≤32 属性；txn 是唯一多 target 入口，≤32 步、默认 dry-run、首错即停（03 §4）。
4. **无 Python 主通道**：主命令表不允许 source/script/exec/eval 字段；escape.exec 独立命名空间，仅白模/无头 + 确认（03 §3.19）。
5. **事务三级**：T1 单命令 undo、T2 txn undo 组、T3 文件快照；无头不假设 undo；拓扑/烘焙/导出强制快照或确认（04 §2）。
6. **验收**：判据语言（≤64 条、容差 1e-4、尺寸 1 cm）+ 三态聚合 + 视觉项永远 review_required；判据与 CommandDef 同源（04 §4）。
7. **权限**：对外 read/write/dangerous，内部映射 4 tier；未登记 fail-closed 到 BOUNDARY；confirm_token 绑定 cmd/target/fp，TTL 60 s，一次性；D2 断路器（04 §5）。
8. **工具面 ≤10**：blender_catalog / blender_read / blender_do / blender_txn / blender_job / blender_see / blender_undo / blender_session；能力增长放命令表，不放工具表（03 §6.3、02 §6）。
9. **目录三段披露**：domains ≤2 KB、list ≤6 KB/域、describe ≤24 KB/次；默认不加载全量目录（03 §3.18）。
10. **主线程纪律**：socket 线程只入队，单 timer 泵按预算取；同步命令 <100 ms，>1 s 一律 job；每 tick ≤8 ms（03 §2.7，参考 InfHeartOS 4 ms/10 任务）。

### 1.2 估算口径

| 项 | 口径 |
| --- | --- |
| 1 人日 | 6 小时有效编码/测试/文档；不含评审等待、沟通、环境故障 |
| 包含 | 单测、契约测试、命令表与判据更新、必要文档、真机验证 |
| 不包含 | 返工、跨版本兼容、UI 面板、安装器美化、训练/教程视频 |
| AI 协作系数 | 0.65（仅用于日历折算；人日本身不折） |
| 缓冲 | 20%（gate 前预留；不计入任务人日） |
| 精度 | ±30%；S gate 后用 S01–S06 实测重估一次 |
| 版本 | Blender 5.3.0 / Python 3.13.13；4.x 不在 v1 承诺 |

### 1.3 Gate 规则

- Gate 不是“演示能跑”，是“**证据 + 决策 + 未决项**”三件套。缺证据视为未通过。
- Gate 材料固定：① demo 日志/录屏与可复现脚本；② 指标表（延迟、内存、错误率、覆盖率）；③ 缺陷清单与分级；④ 未决项与下一步。
- Gate 未过：只允许修复与补证据，**不开启下一阶段的新域**；已开的域冻结在只读/实验标记。
- 唯一例外：P1 的 B01（bridge 骨架）与 B03（headless worker）允许在 K09（协议套件通过）后提前启动，不等 Q04；因为它们不改变 P0 用户面，只影响 P1 工期。
- Gate 结论必须落到一个 tag：v0.1.0-p0、v0.2.0-p1、v1.0.0（或 rc）。

### 1.4 不做什么（v1 边界）

| 不做 | 原因 |
| --- | --- |
| GUI 事件注入 / 鼠标接管 / --enable-event-simulate | 会夺走用户的鼠标；dsh 实测代价已记录（02 §2.1、03 §2.5） |
| 公网/远程绑定、多用户服务、无鉴权 socket | 社区 4 个 CVE 的直接教训；本插件只监听 127.0.0.1 + token |
| 把 Python 当主编辑通道 | 与“禁止到处写脚本”冲突；回滚/审计/验收都不可控 |
| 伪装后台 undo | 5.3 后台 undo 实测不可用；只能诚实回报 snapshot/none |
| 文件快照当唯一回滚 | 97 MB/0.8 s 的量级不能每步做；且外部缓存不回滚 |
| 覆盖用户当前 .blend / 在 dirty 或编辑模式写入 | 会静默丢用户未保存内容；预检 + 确认 + 副本 |
| 4.x 全兼容、UI 自绘面板、资产市场 | v1 不做；先把协议与命令面做对 |
| 用“任务形状”造命令（vehicle_loft / qc_compare 之类） | dsh 228 op 覆盖不全的根因；能力按对象模型切 |

---

## 2. 全局完成定义（DoD）

### 2.1 任务 DoD（每个任务都适用）

1. **代码**：实现 + 类型/枚举校验 + 错误路径；无空 catch，无静默失败。
2. **单测**：正常、参数错、前置失败至少 3 条；无头 5.3 --factory-startup 可跑。
3. **契约测试**：每个 CommandDef 的 schema、effect、undo、danger、lane、budget 都有断言。
4. **真机证据**：headless 必做；GUI 项在副本文件/空场景做，先征得用户同意，绝不写用户当前文件。
5. **文档**：命令表、判据表、目录 brief、错误码、限制说明同步更新；命令表由 CommandDef 生成，不手写两份。
6. **性能**：实测 budget_ms，偏差 >2× 必须说明；同步命令不得在主线程超 100 ms。
7. **审计**：每个写 step 一条 JSONL（cmd/target/fp/before_hash/after_hash/t_main_ms/undoable/ref）。
8. **回归**：CI 绿；不引入 flaky（同一用例连续 20 次 ≥19 次通过）。

### 2.2 命令 DoD（每条命令）

| 项 | 要求 |
| --- | --- |
| 定义 | name / summary≤80 / target_kind / args_schema / pre / effect / undo / danger / lane / budget_ms / cancel / allowed_in_txn 全填 |
| schema | 闭合，additionalProperties:false；target 单值；props ≤32；无 source/script/exec/eval |
| 判据 | 至少 1 条确定性判据；写命令必须有；视觉项标 review_required |
| 目标 | uid 优先、name 兜底；不读 context.active_object / 选中集；执行器临时设置并还原 |
| 效果 | 声明会改的 datablock 类型/范围；执行后核对，差异报 E_EFFECT_MISMATCH |
| 撤销 | 声明 native/snapshot/none；执行器回报实际值；不得假设 Ctrl+Z |
| 危险 | 按实现判定，不按名字；未登记 fail-closed；D1/D2 与断路器表同源 |
| 测试 | 正常 + 参数错 + 前置失败 + effect 不符 + 权限/确认 至少 5 条 |
| 披露 | 目录 brief ≤80 字符；detail ≤3 个示例；不把长文档写进 schema |

### 2.3 里程碑 Gate DoD

1. **范围**：本阶段承诺的命令/域/工具全部有实现与测试，没有“演示时才在”的补丁。
2. **证据**：§2.4 三件套齐全；指标可复现；demo 脚本可重跑。
3. **质量**：无 blocker；high 缺陷有明确 owner/截止；flaky ≤1%。
4. **文档**：README/quickstart/命令表/已知限制/SKILL 更新；迁移或降级说明写清。
5. **决策**：未决项列表 + 下一阶段范围冻结；tag 打好；回滚路径可用。

### 2.4 证据三件套

| 类型 | 例子 | 存放 |
| --- | --- | --- |
| 机器证据 | JSON 结果、指标表、审计 JSONL、CI 日志、sha256 | E:/file/blender-agent/evidence/<milestone>/ |
| 结构证据 | CommandDef 导出、catalog_hash、判据表、schema | 仓库内 catalog/ 与 docs/ |
| 真机证据 | 5.3 headless 日志 + GUI 截图/帧 + 复现脚本 | evidence/ + probe/（只读副本） |

> **没有真机证据 = 未完成**。模型自述“已通过”不算证据；必须以 5.3 进程的实际返回为准。

---

## 3. S 阶段 · 可行性冲刺（Gate S）

### 3.1 为什么需要 S

03 与 04 留了 13 个开放问题，其中 6 个会改变 P0 的协议形状、命令粒度或事务语义。带着猜进入 P0，最坏的结果不是慢，而是**协议返工**：schema 被模型/工具面依赖后再改是破坏性变更（03 §5.4）。S 阶段用 16 理想人日买确定性，失败也有明确回退。

### 3.2 任务与判定

| ID | 未知 | 方法 | 通过判据 | 失败回退 | 人日 |
| --- | --- | --- | --- | --- | --- |
| **S01** | 自定义 Operator 能否稳定形成一步 undo | GUI 5.3 副本上，自定义 Operator 包住 object.set + modifier.add + constraint.add + 10 步 txn；10 轮，每轮后 bpy.ops.ed.undo() 并比对 datablock；记录内存/耗时/异常 | 10/10 一步还原；txn 10 步仍为一步；单步开销 <5 ms；无崩溃 | 改用 undo_push + 每条写命令对象级 mark；仍失败则 P0 接受 snapshot-only，调整 P0-A4 | 3 |
| **S02** | props 受限路径的执行期错误率 | 57 个非 GP 修改器 × 5 属性、29 约束 × 5 属性、50 个节点类型采样；统计 E_TYPE/E_ARGS/静默错写 | 执行期类型错误 <5%；无静默错写；错误信息可定位到路径 | >5% 的域补专用 set 子命令/类型适配层；P0 只对三域高频属性做专用校验 | 3 |
| **S03** | effect 事后核对的成本 | 300/1000/3000 对象场景，before/after 指纹投影 + 差异；100 次取 p95 | 300 对象 <1 ms；1000 <5 ms；3000 <15 ms | >5 ms 改为抽样或仅拓扑命令开启；effect 核对降级为 warn | 2 |
| **S04** | bridge 运行时与分发 | 对比 Python 标准库 vs Node/TS：安装体积、启动、权限、DSH 插件分发、调试；修订 ADR-02/ADR-01 | 选定运行时 + 分发路径 + 回退；P0 可单进程，P1 平滑加 bridge | DSH 只允许 Node 则 bridge 用 TS；命令表由 Python 生成 JSON 共用 | 2 |
| **S05** | headless 冷启动/内存/并发 | 5.3 -b 冷启动 5 次；3 worker 并发；测 RSS/启动/端口/退出残留/GPU 可用性 | 冷启动 ≤3 s；3 worker 内存有基线；退出无残留进程 | worker 池上限 1；长任务串行；P2 再扩 | 2 |
| **S06** | 5.3 断代 API 能否适配 | 分层 Action、compositing_node_group、VSE strips、auto_smooth 各写 1 个最小适配原型 | 4/4 原型无 AttributeError；P2 命令可在数据层写 | 对应域标 degraded/unsupported；不阻塞 P0/P1 | 3 |
| **SG** | 决策评审 | 汇总 6 份报告；冻结 P0 schema；更新风险登记册；给出 go/no-go | S-A1…S-A7 全过；P0 范围冻结；回退方案签字 | 未过则只修 S，不开 P0 | 1 |

### 3.3 Gate S 验收（S-A）

| 编号 | 判据 |
| --- | --- |
| S-A1 | S01 报告含 10 轮 undo 结果、耗时、失败模式；ADR-09 更新（T1 是否成立） |
| S-A2 | S02 报告含采样量 ≥500、错误率、最差属性清单、专用命令补丁清单 |
| S-A3 | S03 报告含 300/1000/3000 三档 p95；effect 核对开关策略 |
| S-A4 | S04 报告含运行时选型、安装/启动/权限成本、分发路径；ADR-01/02 更新 |
| S-A5 | S05 报告含冷启动、RSS、3 worker 稳定性、退出残留；worker 池上限 |
| S-A6 | S06 报告含 4 个原型代码/日志；适配器形状；P2 风险清单 |
| S-A7 | 决策记录：P0 schema 冻结、命令命名冻结、3 域确认、Go/No-Go 签字 |

### 3.4 依赖与风险

- 6 个任务互相独立，可 2 人并行，4–6 个工作日完成；SG 1 天。
- **风险**：GUI 测试打扰用户正在使用的 Blender。纪律：只用副本文件/工厂空场景；先征得同意；测试完关闭自己开的窗口；不重启用户进程；失败不改用户配置。
- **风险**：S01 在 GUI 上通过、后台不通过。结论必须分宿主记录，不能把 GUI 的 native 外推到 headless。

---

## 4. P0 · 最小可用

### 4.1 目标与演示脚本

**目标**：Agent 不写一行 Python，完成一次“可回滚、可验收、可审计”的精细编辑；每一步都是协议里的一条命令，每一步都能 Ctrl+Z。

演示脚本（GUI 副本 + headless 各跑一次）：

| # | 调用 | 期望 |
| --- | --- | --- |
| 1 | catalog.domains → catalog.list {domain:"object"} | 看到 3 个域与 object 命令清单；预算内 |
| 2 | object.list {limit:20} | 拿到 Cube 的 uid/name；无歧义 |
| 3 | object.set {props:{location:[0,0,1], rotation_euler:[0,0,0.5]}} | 回读一致；effect=transform；undoable=native |
| 4 | modifier.add {type:"BEVEL", settings:{width:0.01, segments:2}} | 修改器在栈中；顺序正确 |
| 5 | modifier.set {props:{"width":0.02}} | 回读 0.02；effect 只改 modifier |
| 6 | constraint.add {type:"TRACK_TO", target:{kind:"object",name:"Empty"}} | 约束存在；target/subtarget 正确 |
| 7 | verify.contract {criteria:[...]} | verdict=pass；证据含数值/几何 |
| 8 | txn {dry_run:true, steps:[3 步]} → txn {dry_run:false} | 先 plan+fp，再执行；一个 undo step |
| 9 | GUI 按一次 Ctrl+Z | 第 8 步的 3 步全部回滚；第 3–6 步不受影响 |
| 10 | snapshot.create → 改坏 → snapshot.restore | 对象数/变换/修改器恢复；pre_restore 备份存在 |
| 11 | session.pause → object.set | 写被拒 E_PAUSED；读仍放行 |
| 12 | blender_undo / 审计日志 | 能看到每步的 cmd/target/fp/undoable/t_main_ms |

### 4.2 范围与“三域”选择

| 范围 | 内容 |
| --- | --- |
| **In** | BCP/1 内核、addon 执行器、object/modifier/constraint 三域、scene.get 与 mesh.inspect 只读探针、txn、snapshot、undo、verify、5 个 DSH 工具、headless 测试模式、CI |
| **Out** | bridge、生产 headless worker 池、多客户端/租约、job 层（除 snapshot 的同步文件操作）、see 视觉证据、render、escape.exec、多版本兼容、UI 面板 |

#### 4.2.1 为什么是 object / modifier / constraint

1. **全在数据层**：三域的核心写入不依赖编辑器 area（modifier.apply 需对象模式，但可用预检/守卫处理），无头与 GUI 同套代码，最适合验证协议。
2. **直接命中 dsh 缺口**：dsh 228 op 没有修改器栈与约束的通用写入口；这三域是“接管”最直接的证明。
3. **能串成完整故事**：选对象 → 变换 → 加修改器 → 调参 → 加约束 → 验收 → 撤销 → 快照，覆盖 props、effect、undo、danger、txn 全部横切层。
4. **与 t3 §6.1 的差异**：t3 的 P0 建议包含 node/keyframe；本文把二者移到 P1/P2。原因是节点 socket 寻址与 5.3 分层 Action 会显著拉长 P0，而它们不影响协议形状的验证。此差异需要在评审时确认（§10 Q1）。

#### 4.2.2 只读探针不是域

- scene.get 提供执行上下文（engine/unit/frame/world/camera），避免每条命令自己拼。
- mesh.inspect 提供几何证据（顶点/边/面/非流形/退化/体积），供 verify 使用；P0 不做网格编辑。

### 4.3 包含的命令族（36 条）

| 层/域 | 命令族 | 条数 | target | danger | undo |
| --- | --- | --- | --- | --- | --- |
| 目录 | catalog.domains / list / describe / hash | 4 | none | read | none |
| 会话 | session.status / pause / resume | 3 | none | read/write | none |
| 对象（读） | object.get / list / inspect | 3 | object | read | none |
| 对象（写） | object.set / add / duplicate / delete | 4 | object | write / destructive | native / snapshot |
| 修改器 | modifier.list / add / remove / set / move | 5 | object | write | native |
| 修改器（应用） | modifier.apply | 1 | object | destructive | snapshot |
| 约束 | constraint.list / add / remove / set / move | 5 | object / bone | write | native |
| 场景 | scene.get | 1 | scene | read | none |
| 网格探针 | mesh.inspect | 1 | object | read | none |
| 事务 | txn | 1 | none | write | native / snapshot |
| 快照 | snapshot.create / restore / list / prune | 4 | scene | write / destructive | snapshot |
| 撤销 | undo.stack / revert | 2 | none | read / write | native |
| 验收 | verify.contract / selfcheck | 2 | any | read | none |
| **合计** | — | **36** | — | — | — |

命名规则（K05 注册表冻结）：

- domain.verb，domain 用单数名词，verb 只取 03 §3.7.1 白名单；禁止 execute/run/eval/script/python。
- 每条命令一个 target；多 target 只能走 txn；render/io/job 类 allowed_in_txn=false。
- 长尾属性走 props 受限路径；高频/高风险操作有专用 set；不替 57 个修改器各写一条 schema。
- 命令名描述“对象模型动作”，不描述“任务形状”；新增能力 = 加一行 CommandDef + apply 函数，工具面不动。

### 4.4 验收标准（P0-A）

| 编号 | 判据 | 证据 |
| --- | --- | --- |
| **P0-A1** | 协议一致性：03 §6.2 的 T1–T15 全部通过；hello/features/limits/catalog_hash 稳定；30+10 个错误码可触发 | 一致性套件日志；失败用例 0 |
| **P0-A2** | 命令面：36/36 有完整 CommandDef；schema 闭合；写命令 100% 有确定性判据；57 修改器/29 约束全部可 add/set | catalog 导出 + schema 校验报告 |
| **P0-A3** | 单靶/批量：target 数组被拒；source/script/exec 被 schema 拒；txn ≤32、默认 dry-run、首错即停、partial 点名 steps[k] | T8/T10 + txn 用例 |
| **P0-A4** | 事务：object.set/modifier.add/constraint.add 每步 GUI 一步回滚 10/10；txn 10 步一步回滚；headless 不报 native；snapshot 300 对象 ≤2 s/≤150 MB，restore 后对象/变换/修改器一致 | GUI 录屏 + 快照前后 JSON + 指标 |
| **P0-A5** | 验收：3 域 + txn 判据表；三态聚合（fail/error→fail；degraded/skipped/unknown→degraded；pass 只在全 ok）；视觉项 review_required；selfcheck 8 类 ≥7 | verify 例程 + 注入报告 |
| **P0-A6** | 权限/安全：P1–P12、P18–P20 通过；未登记→BOUNDARY；confirm_token TTL/一次性/绑定；pause 写拒；审计每 step 一条 | 安全用例日志；审计抽样 |
| **P0-A7** | 性能：300 对象下 object.get/list p95 ≤50 ms、object.set ≤30 ms、modifier.add/set ≤50 ms、constraint.add ≤30 ms、txn 10 步 ≤150 ms；tick ≤8 ms；队列延迟 p95 ≤30 ms；modifier.apply 100k 面 ≤1 s（否则 job/确认） | 指标表；主线程采样 |
| **P0-A8** | 真机/无脚本：GUI 5.3 副本 + headless 5.3 各跑 12 步 demo，两次结果一致；0 次 escape.exec；命令模块无 eval/exec/source；用户 .blend 未被写 | 双份日志 + 静态检查 + 文件 mtime/hash |
| **P0-A9** | 工具面/文档：5 工具可被 agent 调用；工具描述 ≤2 KB；catalog 预算 domains ≤2 KB、list ≤6 KB、describe ≤24 KB；SKILL v0；README/quickstart；命令表由 CommandDef 生成 | agent transcript；工具 schema；文档 diffs |

### 4.5 依赖

- 前置：Gate S（SG）通过；S01/S02/S03 的结论已写入 ADR 与 P0 schema。
- 外部依赖：Blender 5.3 可执行文件；Python 3.13；DSH 宿主工具注册方式（S04 确认）。
- 不依赖 P1 的任何产物；P0 的 headless 是“测试模式”（同步泵），不是生产 worker 池。

### 4.6 预计风险

| ID | 风险 | 概率 | 影响 | 触发信号 | 缓解 |
| --- | --- | --- | --- | --- | --- |
| P0-R1 | 自定义 Operator 在 GUI 不稳定/破坏选择集 | 中 | 高 | S01 10 轮 <8 成功 | 回退 undo_push/对象级 mark；P0-A4 降级；保留 native 仅 ops 路径 |
| P0-R2 | props 路径错误率高，模型反复试错 | 中 | 高 | S02 >5%；同命令重试 >2 次 | 高频域补专用命令；错误返回可执行建议；telemetry 标记 |
| P0-R3 | 主线程被 apply/大网格拖住 | 中 | 中 | tick >8 ms；队列积压 | 预检面数；>100 ms 拒绝同步；P1 接 job |
| P0-R4 | 协议 scope creep，P0 做成半个 P1 | 高 | 中 | 新增命令不在 36 条清单 | K09 后冻结 schema；变更走 §9.2；工具面不加 |
| P0-R5 | GUI 测试污染用户工程 | 低 | 高 | 用户 .blend mtime 变化 | 只用副本；dirty/mode 预检；测试前备份；不 open 用户文件 |
| P0-R6 | 5.3 断代属性导致命令不可用 | 中 | 中 | AttributeError | S06 适配器；feature flag；目录不披露 |
| P0-R7 | 测试只在 headless 过，GUI 的 undo/上下文不同 | 中 | 高 | GUI 用例失败 | P0-A8 双跑；GUI 清单单列；不把 headless 结论外推 |
| P0-R8 | 工具描述/schema 太大，模型不用或忘参数 | 中 | 中 | 工具选择错误率 >10% | 目录三段；工具描述 ≤2 KB；SKILL 只写流程；按需 describe |

### 4.7 退出条件

1. P0-A1…P0-A9 全过，或未过项有书面豁免与回退方案（豁免只能来自主人）。
2. 无 blocker；high 缺陷有 owner 与日期；flaky ≤1%。
3. v0.1.0-p0 tag 打好；安装/卸载/回滚说明可复现。
4. P0 的 36 条命令与判据表冻结；任何新增进入 P1 计划，不夹带。
5. 主人用一次真实小任务验收：不写脚本完成建模微调，并能逐步撤销。

---

## 5. P1 · 主要建模域

### 5.1 目标与演示脚本

**目标**：把“能改一个对象”扩展为“能做完一个建模件”。所有域走同一套 BCP/1；长活（布尔、烘焙、导入导出）走 job；GUI 与 headless 同命令集。

演示脚本（命令数约 20，全程 0 行 Python）：

| # | 调用 | 期望 |
| --- | --- | --- |
| 1 | object.list + mesh.inspect | 找到目标件；面数/非流形/体积基线 |
| 2 | mesh.inset / mesh.extrude / mesh.bevel | 拓扑变化符合预期；每步一个 undo |
| 3 | snapshot.create → mesh.boolean（cutter） | 布尔前有快照；布尔后非流形=0（fixture 保证） |
| 4 | mesh.normals + mesh.apply_transform | 法线一致；变换应用；多用户拦截 |
| 5 | node_tree.add + node.add + node.link | 建一个 5 节点 GN 图；不依赖 NODE_EDITOR |
| 6 | modifier.add {type:"NODES", node_group:"..."} | GN 挂到对象；输入 socket 可设 |
| 7 | node.bake（job） | 烘焙完成；artifact 有 sha256；缓存登记 |
| 8 | material.add + material.assign + node.set | Principled 参数回读一致 |
| 9 | image.load + world.set（HDRI） | 色彩空间/强度正确 |
| 10 | light.add + camera.add + camera.set | 灯光/相机数据与 scene 引用正确 |
| 11 | uv.unwrap + uv.pack | UV 岛/重叠 ≤1%；耗时记录 |
| 12 | collection.link | 层级正确；可见性不串 |
| 13 | io.export {format:"glb"}（job） | 文件存在；sha256；导出前 gate=pass |
| 14 | view.capture | PNG+sha256；非空 ≥1%；不改场景 |
| 15 | verify.contract | verdict=pass；mesh/GN/材质/UV/IO 证据齐全 |
| 16 | 断线重连 + job 迟到结果 | 结果不丢；不重复执行 |

### 5.2 范围

| 范围 | 内容 |
| --- | --- |
| **In** | bridge 进程、headless worker 池、job 层、多客户端/租约；mesh（bmesh + 布尔/合并/转换/重网格/法线/应用变换）、几何节点、材质/着色节点、图像/纹理、世界/HDRI、灯光、相机、曲线/文字/体积/点云、UV、集合、IO/资产、see 视觉证据 |
| **Out** | render/合成/VSE/动画/绑定/物理/粒子/雕刻/GP（P2）；生产级 UI；远程服务；4.x 兼容 |

### 5.3 包含的命令族（新增 92 条，累计 128）

| 域 | 命令族 | 条数 | 主要危险 |
| --- | --- | --- | --- |
| 集合 | collection.list / add / remove / link / unlink | 5 | write |
| 网格 | mesh.edit / extrude / inset / bevel / subdivide / merge / delete / boolean / join / convert / remesh / normals / apply_transform / origin | 14 | destructive（布尔/合并/重网格） |
| 节点树 | node_tree.list / get / add / remove / duplicate | 5 | write |
| 节点 | node.list / add / remove / set / link / unlink / interface_add / interface_remove | 8 | write |
| 几何节点 | node.bake | 1 | destructive（缓存/写盘） |
| 材质 | material.list / get / add / remove / set / assign / unassign | 7 | write |
| 图像/纹理 | image.list / get / load / pack / set; texture.list / get / add / remove / set | 10 | write（大图 IO） |
| 世界 | world.list / get / add / remove / set | 5 | write |
| 灯光 | light.list / get / add / remove / set | 5 | write |
| 相机 | camera.list / get / add / remove / set | 5 | write |
| 曲线/文字/体积/点云 | curve.* / text.* / volume.* / pointcloud.* 各 2–3 条 | 10 | write |
| UV | uv.list / add / remove / unwrap / pack / set | 6 | destructive（覆盖 UV） |
| IO/资产 | io.import / io.export; asset.list / link / append | 5 | destructive（写盘/覆盖） |
| 视觉 | view.capture / view.frame | 2 | read（只读场景） |
| 作业 | job.get / wait / cancel / list | 4 | read |
| **合计** | — | **92** | — |

> 命名规则在 K05 冻结；上表是“族”，具体命令名与计数允许在实现时按 target_kind 微调，但不得改变“一命令一目标”的形状；最终计数在 Q14 冻结。

### 5.4 验收标准（P1-A）

| 编号 | 判据 | 证据 |
| --- | --- | --- |
| **P1-A1** | 域与命令：12 域、92 条新命令、累计 128；100% schema/判据/effect/undo/danger；新增域不新增工具 | catalog 导出 + 覆盖率报告 |
| **P1-A2** | 网格：20 个 fixture（挤出/内插/倒角/细分/合并/删除）；10 个布尔；join absorbed 列表；拓扑计数精确；流形输入的最终非流形=0；apply transform 幂等 | 网格用例日志 + JSON 计数 |
| **P1-A3** | 几何节点：5 个 canonical 图（scatter/instance/extrude/curve-to-mesh/boolean）；不在 NODE_EDITOR 下建图；node tree hash 稳定；bake job 产出 artifact | 图 JSON + bake 回执 + sha256 |
| **P1-A4** | 材质/纹理/世界/灯光/相机：5 个材质、3 张图（色彩空间）、1 个 HDRI、4 类灯、相机 DOF；数据回读一致 | 属性 JSON + 截图（review） |
| **P1-A5** | UV/曲线族：10 个图元 unwrap/pack；重叠 ≤1%；曲线/文字/体积/点云 CRUD 回读；字体缺失可诊断 | UV 统计 + 数据 JSON |
| **P1-A6** | 集合/IO/资产：层级正确；glTF/FBX/OBJ roundtrip 的对象/材质计数一致；sha256；覆盖门；缺失库检测 | 导入导出回执 + 文件哈希 |
| **P1-A7** | bridge/headless/job：独立进程 + token；3 种断线重连；worker 池上限；job 3 类（export/GN bake/长布尔）；cancel pre/cooperative；迟到结果；租约 409 | bridge 日志 + job 状态机用例 |
| **P1-A8** | 视觉证据：view.capture 出 PNG；sha256；非空像素 ≥1%；自定义视角不改场景/不改用户视口；review_required | 帧 + 场景前后 hash |
| **P1-A9** | 无头对等：同一套协议用例在 headless 全过；GUI-only 命令隐藏或 E_UNSUPPORTED；能力差异有清单 | 对等报告 |
| **P1-A10** | 安全：04 §7.1 的 20 条用例全过；T3 快照/恢复；拓扑预检；审计完整；无未登记命令 | 安全用例日志 |
| **P1-A11** | 性能：300 对象/1M 面；read p95 ≤50 ms；单写 p95 ≤100 ms；txn 32 步 ≤300 ms；tick ≤8 ms；bridge 内存开销 ≤150 MB；job 不占主线程 | 指标表 + 火焰图/采样 |
| **P1-A12** | 工具/技能/文档/狗粮：8 工具；SKILL v1；10 个真实任务；迁移/限制文档；CI 绿；flaky ≤1% | transcript + 任务报告 + CI |

### 5.5 依赖

- 前置：Gate P0（Q04）通过；S04 的 bridge 选型、S05 的 worker 基线已落地。
- 提前启动例外：B01/B03 可在 K09 后启动，不等 Q04；但不得影响 P0 的 36 条命令冻结。
- 输入：P0 的 CommandDef 注册器、效果核对、事务/权限/验收；P1 只加域模块，不改协议形状。

### 5.6 预计风险

| ID | 风险 | 概率 | 影响 | 触发信号 | 缓解 |
| --- | --- | --- | --- | --- | --- |
| P1-R1 | bridge 分发/权限在 DSH 宿主里不可行 | 中 | 高 | S04 失败或安装即失败 | 单进程 + worker 直连；协议不变；bridge 延后 |
| P1-R2 | headless worker 内存/GPU 冲突 | 中 | 中 | 3 worker OOM/驱动崩 | 池上限 1；串行；GPU 任务独占 |
| P1-R3 | 节点 socket 寻址（identifier/index 两套）错配 | 高 | 中 | link 失败/接错口 | 只用 identifier；启动反射校验；错误带候选 |
| P1-R4 | 布尔/合并的拓扑结果不稳定 | 高 | 中 | 非流形/碎片/面数漂移 | 固定 fixture；版本锁；布尔前快照；失败可回滚 |
| P1-R5 | UV unwrap 耗时/重叠不可控 | 中 | 中 | >10 s 或重叠 >1% | job 化；超时；按资产类型给阈值；允许 review |
| P1-R6 | 导入导出阻塞/覆盖用户文件 | 中 | 高 | 主线程 >1 s；覆盖提示 | 一律 job；输出路径白名单；覆盖确认；sha256 |
| P1-R7 | 5.3 节点/材质 API 漂移 | 中 | 中 | AttributeError/枚举缺失 | feature flag；适配器；目录不披露 |
| P1-R8 | 12 域 scope creep，P1 拖成 P2 | 高 | 中 | 域任务超 20% | 裁剪线（§9.1）；域级 gate；实验标记 |

### 5.7 退出条件

1. P1-A1…P1-A12 全过；实验/降级项有清单与用户可见标记。
2. 128 条命令的 catalog_hash 稳定；工具面 8 个；SKILL v1 可被新会话直接使用。
3. v0.2.0-p1 tag；从 dsh 迁移的对照表可复现。
4. 主人用一次真实建模任务验收：建模 + UV + 材质 + 导出，不写脚本，长活不卡 GUI。

---

## 6. P2 · 动画 / 渲染 / 合成

### 6.1 目标与演示脚本

**目标**：从“静态建模件”走到“一个可渲染的短镜头”。P2 分三条支线并行，最后合到发布门：

- **P2A 动画/绑定**：关键帧、分层 Action、NLA、驱动器、骨架/姿态/权重。
- **P2B 渲染/合成/VSE**：EEVEE/Cycles 设置、静帧/序列 job、合成节点组、VSE strip。
- **P2C 物理/粒子/实验域**：刚体/碰撞/力场、布料/流体/软体、粒子、雕刻/GP（实验）、偏好边界。

演示脚本（一个 3 秒镜头）：

| # | 调用 | 期望 |
| --- | --- | --- |
| 1 | keyframe.insert × 3（相机/物体） | 帧与值精确；分层 Action 可读 |
| 2 | action.set 插值 + nla.add | 曲线可回读；NLA 时间范围正确 |
| 3 | armature.add + bone.add × 3 + pose.set | 骨骼/姿态矩阵正确；模式守卫 |
| 4 | weights.assign | 权重和=1；无未分配顶点（fixture） |
| 5 | render.settings + render.still | EEVEE 出图；artifact+sha256；非空 |
| 6 | render.sequence（3 帧，job） | 进度/取消；帧序列完整 |
| 7 | compositor.group.add + node.link + comp.render | 合成输出非空；5.3 入口正确 |
| 8 | vse.strip.add × 3 + vse.set | 时间范围/输入存在；预览帧 |
| 9 | physics.rigidbody + physics.bake（job） | is_baked；缓存登记；seed 可复现 |
| 10 | particle.add + particle.bake | 数量/seed/缓存正确 |
| 11 | verify.contract | 动画/渲染/合成/物理证据齐全 |
| 12 | 回滚：T3 快照 + 缓存清理 | 场景恢复；本次缓存被删；外部缓存标记 |

### 6.2 范围

| 范围 | 内容 |
| --- | --- |
| **In** | 动画（keyframe/action/nla/driver）、绑定（armature/bone/pose/weights）、渲染（EEVEE/Cycles、静帧/序列、job）、合成（5.3 compositing_node_group）、VSE（strip/时间线/预览帧）、物理（刚体/碰撞/力场/布料/流体/软体 + bake/cache）、粒子、雕刻（实验）、GP 数据、偏好/插件边界（断路器） |
| **Out** | UI 面板/工作区布局；音频混音/调色台；运动跟踪（GUI-only）；远程渲染农场；4.x 兼容；资产市场 |

### 6.3 包含的命令族（新增 74 条，累计约 202）

| 域 | 命令族 | 条数 | 主要危险 |
| --- | --- | --- | --- |
| 动画 | keyframe.insert / set / remove / list; action.list / get / add / remove / set; nla.add / remove / set / move; driver.add / remove / set / list | 17 | write（drivers 可执行表达式） |
| 绑定 | armature.add / remove / set; bone.add / remove / set / list; pose.set / list; weights.assign / auto | 11 | write / destructive（自动权重） |
| 渲染 | render.settings / still / sequence / cancel | 4 | destructive（写盘/GPU） |
| 合成 | compositor.group.add / remove; compositor.set; comp.render | 4 | write |
| VSE | vse.scene.get; strip.add / remove / set / move; vse.preview | 6 | write（输入路径） |
| 物理 | rigidbody.world.add / remove / set / get; rigidbody.object.set; collision.set; cloth.set; fluid.set; field.add / remove / set / list; physics.bake; physics.cache.clear / list | 15 | destructive（烘焙/缓存/写盘） |
| 粒子 | particle.add / remove / set / bake | 4 | destructive（烘焙） |
| 雕刻 | sculpt.brush / stroke / remesh / mask | 4 | destructive（拓扑） |
| GP | gpencil.layer.add / remove; gpencil.frame.add / remove; gpencil.stroke.add | 5 | write |
| 偏好 | prefs.get / set; addon.enable / disable | 4 | boundary（D2） |
| **合计** | — | **74** | — |

> 雕刻与 GP 在 v1 标“实验”：目录披露但默认 tier 更高；不满足验收时只标 degraded，不阻塞发布。VSE 只做数据层 + 预览帧，不做音频混合。

### 6.4 验收标准（P2-A）

| 编号 | 判据 | 证据 |
| --- | --- | --- |
| **P2-A1** | 动画：10 个 fixture；分层 Action（layers/strips/channelbag）帧与值精确；插值类型回读；NLA 时间范围；driver 可解析/无环 | 动画 JSON + 曲线截图 |
| **P2-A2** | 绑定：5 个 rig；edit_bones/pose/权重；模式守卫（OBJECT/EDIT/POSE）；headless 可跑；约束 target/subtarget 正确 | 骨骼/姿态矩阵 + 模式日志 |
| **P2-A3** | 渲染：EEVEE + Cycles 各 1 张静帧 + 3 帧序列；artifact+sha256；同机位 hash；非空 ≥1%；diff 基线；cancel 有效 | 帧 + 指标 + job 日志 |
| **P2-A4** | 合成：5 个节点图；5.3 compositing_node_group；输出节点；渲染非空；节点编辑不依赖编辑器 | 合成图 JSON + 帧 |
| **P2-A5** | VSE：10 个 strip；时间范围/frame_final；输入存在；预览帧；缺失文件可诊断 | strip JSON + 预览帧 |
| **P2-A6** | 物理/粒子：5 个模拟；bake job；is_baked；缓存登记/清理；seed 可复现；帧范围正确 | bake 回执 + 缓存清单 |
| **P2-A7** | 实验域：sculpt/GP 有实验标记；GP 层/帧/笔画 CRUD；prefs 断路器；addon 启停的重启语义写清；不阻塞 gate | 实验清单 + 用例 |
| **P2-A8** | 覆盖矩阵：25 域 ≥23 覆盖；剩余 2 个为边界/实验；每域有“做/不做/降级”结论 | 覆盖表 |
| **P2-A9** | 安全：20/20 用例；CVE 检查清单；无高危；只监听 127.0.0.1 + token；审计完整；D2 断路器 | 安全报告 + 审计抽样 |
| **P2-A10** | 性能：500 对象/2M 面；read/write p95 同 P0/P1；渲染/烘焙 job 不占主线程；内存/磁盘有上限 | 指标表 + 资源曲线 |
| **P2-A11** | 发布：zip/安装/卸载/回滚；版本矩阵；样例场景；命令参考（自动生成）；SKILL v2；迁移说明 | 发布包 + 安装日志 |
| **P2-A12** | 狗粮/门：7 天 ≥20 个真实任务；无 blocker；性能回归 ≤10%；缺陷收敛；v1.0.0 tag | 任务报告 + 缺陷表 |

### 6.5 依赖

- 前置：Gate P1（Q14）通过；S06 的 5.3 适配器结论；P1 的 camera/compositor node 基础、job 层、see。
- 支线可并行：P2A 动画/绑定、P2B 渲染/合成/VSE、P2C 物理/粒子；最后统一到 Q21 安全评审与 Q23 狗粮。
- 不依赖 P1 未完成的域；若 P1 裁剪了某域，P2 对应验收标 degraded。

### 6.6 预计风险

| ID | 风险 | 概率 | 影响 | 触发信号 | 缓解 |
| --- | --- | --- | --- | --- | --- |
| P2-R1 | 5.3 分层 Action API 复杂，keyframe 写错层 | 高 | 中 | fcurve 读不到/值错位 | S06 原型；适配器；fixture 锁版本 |
| P2-R2 | 骨架/姿态的模式门导致 headless 失败 | 高 | 中 | EDIT_ARMATURE 下 ops 失败 | 数据 API + 模式守卫；temp_override；对等测试 |
| P2-R3 | 渲染 GPU/驱动/内存问题 | 中 | 高 | 渲染崩溃/黑图/OOM | 引擎探测；EEVEE 默认；Cycles 可选；job 隔离 |
| P2-R4 | 合成 5.3 入口（compositing_node_group）与 4.x 记忆不同 | 中 | 中 | AttributeError/空输出 | 适配器；feature flag；样例锁定 |
| P2-R5 | VSE 大量 GUI-only，数据层覆盖不全 | 中 | 中 | strip 操作需 area | 只承诺数据层；预览帧；GUI-only 明确标 unsupported |
| P2-R6 | 物理缓存不确定/外部文件不回滚 | 高 | 中 | 两次 bake 不一致；缓存残留 | seed 固定；缓存登记；回滚删本次缓存；T3 |
| P2-R7 | 雕刻依赖视口，无头不可用 | 高 | 中 | brush_stroke poll 失败 | 标实验；优先 headless 降级；不阻塞门 |
| P2-R8 | 安全评审/打包拖到最后 | 中 | 高 | Q21/Q22 无时间 | Q21/Q22 在 P2 开始 2 周内启动，不等域全完 |
| P2-R9 | 25 域摊薄质量，每域都半成品 | 高 | 高 | 域验收通过率 <80% | 域级 gate；裁剪线；宁可标 degraded 不假通过 |

### 6.7 退出条件

1. P2-A1…P2-A12 全过；实验域有用户可见标记；无 blocker。
2. 25 域覆盖矩阵签字：哪些做、哪些降级、哪些不做，写清原因。
3. 安装包可复现；回滚到 v0.2.0-p1 可用；审计/权限/断路器复查通过。
4. 主人用一次真实镜头任务验收：动画 + 渲染 + 合成 + 回滚，不写脚本。

---

## 7. 全量任务 DAG

### 7.1 约定

- **节点 = 任务**，粒度是“一个人能在 1–6 个理想日内完成并验收”的工作包；**边 = 依赖**，任务必须等所有前置完成。
- **人日**是理想人日（§1.2），包含实现、单测、契约测试、命令表与判据更新；不含返工与评审等待。
- **关键路径**是“不限人力”的最长路径，用来看谁不能拖；实际排期受人力约束，见 §7.7。
- **Gate 任务**（SG / Q04 / Q14 / Q24）本身只占 1–2 天，但它们是硬门：未过不开放下一阶段新域。
- 任务表的“依赖”列就是完整边集；机器可读版本在附录 D，可直接喂给任务调度器/画图工具。
- 任务总数 **110**；总人日 **340**（S 16 / P0 93 / P1 127 / P2 104）。

### 7.2 S 阶段任务（7）

| ID | 任务 | 工作流 | 人日 | 依赖 | 验收锚点 |
| --- | --- | --- | --- | --- | --- |
| S01 | undo Operator 边界实测 | 冲刺 | 3 | — | S-A1；10/10 一步撤销 |
| S02 | props 错误率与覆盖采样 | 冲刺 | 3 | — | S-A2；<5% |
| S03 | effect 投影成本实测 | 冲刺 | 2 | — | S-A3；300/1000/3000 |
| S04 | bridge 运行时与分发 ADR | 冲刺 | 2 | — | S-A4；ADR-01/02 |
| S05 | headless 冷启动/内存基线 | 冲刺 | 2 | — | S-A5；≤3 s |
| S06 | 5.3 断代与 layered Action 样机 | 冲刺 | 3 | — | S-A6；4/4 原型 |
| SG | S 阶段决策评审 | 冲刺 | 1 | S01, S02, S03, S04, S05, S06 | S-A7；schema 冻结 |

### 7.3 P0 任务（41）

| ID | 任务 | 工作流 | 人日 | 依赖 | 验收锚点 |
| --- | --- | --- | --- | --- | --- |
| K01 | 帧/信封/握手 | 协议内核 | 2 | SG | T1/T2/T12 |
| K02 | 错误模型 | 协议内核 | 2 | SG | 30+10 错误码；T2/T12 |
| K03 | id/幂等/started/deadline | 协议内核 | 2 | K01 | T3/T4/T5 |
| K04 | catalog 三段+hash+enum | 协议内核 | 3 | K02, K03 | T11；catalog_hash |
| K05 | 注册器/schema 编译 | 协议内核 | 2 | K02, K04 | T8；重名启动失败 |
| K06 | fp/preview/apply/token | 协议内核 | 3 | K03, K05 | T7；token 绑定 |
| K07 | target 寻址 | 协议内核 | 2 | K03 | uid/name/owner；E_AMBIGUOUS |
| K08 | props 受限路径 | 协议内核 | 3 | K05 | ≤32；类型/枚举；无 eval |
| K09 | 客户端 SDK+协议一致性套件 | 协议内核 | 4 | K01, K02, K03, K04, K06, K07, K08 | T1–T15 15/15 |
| A01 | addon 骨架/队列/timer 泵 | 执行器 | 2 | SG | 单 timer；预算/背压 |
| A02 | 执行器上下文/pre | 执行器 | 3 | A01, K01 | mode/active 还原 |
| A03 | Operator 包一步 undo | 执行器 | 3 | A01, S01 | 10/10；undoable=native |
| A04 | TCP 服务/握手/连接/结果缓存 | 执行器 | 3 | A01, K01 | 127.0.0.1+token；T1/T2/T15 |
| A05 | effect 核对 | 执行器 | 2 | A02, S03 | T9；300 对象 <1 ms |
| A06 | 审计/轮转 | 执行器 | 1 | A02 | 每 step 一条 JSONL |
| A07 | doctor/诊断 | 执行器 | 1 | A04 | 连接/主线程/版本 |
| D01 | object 读 | 域 | 2 | K05, A02 | 分页；uid/name；p95 |
| D02 | object.set/add/dup/delete | 域 | 3 | D01 | transform/visible/parent；effect |
| D03 | modifier 6 命令 | 域 | 3 | D01, K08 | 57 类；顺序/参数 |
| D04 | modifier.apply 预检 | 域 | 2 | D03, A05 | P3/P4；T3 |
| D05 | constraint 5 命令+环检测 | 域 | 2 | D01, K08 | 29 类；target/subtarget |
| D06 | scene.get 只读 | 域 | 1 | K05, A02 | engine/unit/frame/world/camera |
| D07 | mesh 只读探针 | 域 | 2 | D01 | 非流形/退化/体积 |
| X01 | txn 执行器 | 事务/安全 | 3 | K06, D02, A03 | T10；≤32；dry-run；单 undo |
| X02 | snapshot 4 命令 | 事务/安全 | 3 | A01, K06 | 300 对象 ≤2 s/≤150 MB |
| X03 | undo.stack/revert | 事务/安全 | 1 | A03 | headless E_NOT_UNDOABLE |
| X04 | 权限 tier/confirm | 事务/安全 | 2 | K06, K02 | P5/P6/P20 |
| X05 | 预检信号 | 事务/安全 | 2 | A02 | 多用户/库/形状键/dirty |
| X06 | pause/resume | 事务/安全 | 1 | A02, K03 | P19 |
| V01 | 判据语言/求值器 | 验收 | 4 | — | ≤64 条；四类判据 |
| V02 | 3 域判据表 | 验收 | 2 | V01, D02, D03, D05 | 写命令 100% |
| V03 | verify.contract 聚合/证据 | 验收 | 2 | V01, K06, X01 | 三态；P11/P12 |
| V04 | selfcheck 缺陷注入 | 验收 | 3 | V02, V03 | 8 类 ≥7 |
| T01 | DSH 工具面 v0（5 个） | 工具/技能 | 4 | K09, A04, K06 | catalog/read/do/txn/undo |
| T02 | 目录披露/工具描述 | 工具/技能 | 1 | T01, K04 | ≤2 KB；预算 |
| T03 | SKILL v0 | 工具/技能 | 2 | T02 | 6 场景 |
| T04 | agent 端到端 demo | 工具/技能 | 2 | T01, T03, V03, X01 | 12 步；0 脚本 |
| Q01 | CI（headless 5.3） | QA/文档 | 3 | K09, A04, D02 | 协议+域+安全子集 |
| Q02 | 真机回归/300 对象 | QA/文档 | 2 | T04, Q01 | GUI+headless；指标 |
| Q03 | 文档 | QA/文档 | 2 | T01, T03 | README/quickstart/限制 |
| Q04 | P0 gate | QA/文档 | 1 | T04, Q02, V04, X01, X04, Q03, A06, A07, D04, D06, D07, X02, X03, X05, X06 | P0-A1…A9 |

### 7.4 P1 任务（35）

| ID | 任务 | 工作流 | 人日 | 依赖 | 验收锚点 |
| --- | --- | --- | --- | --- | --- |
| B01 | bridge 骨架/发现/鉴权 | bridge/作业 | 4 | K09, A04, S04 | 独立进程+token |
| B02 | bridge↔addon 重连/心跳/租约 | bridge/作业 | 4 | B01, A04 | 3 断线；TTL |
| B03 | headless worker 池 | bridge/作业 | 4 | B01, S05 | 池上限；回收 |
| B04 | job 层 | bridge/作业 | 4 | B01, B03 | 状态机/progress/cancel |
| B05 | 取消/迟到/结果缓存 | bridge/作业 | 3 | B04, K03 | pre/coop；ring |
| B06 | 多客户端/lease | bridge/作业 | 3 | B02, B05 | 409 holder/TTL |
| M01 | bmesh 编辑原语 | 网格 | 6 | Q04, A02, K08 | 6 原语；20 用例 |
| M02 | boolean/join/convert/remesh | 网格 | 5 | M01, X02 | 10 布尔；absorbed |
| M03 | normals/shade | 网格 | 3 | M01 | 法线一致；auto smooth |
| M04 | apply transform/origin | 网格 | 2 | M01, X05 | 幂等；多用户拦截 |
| G01 | node_tree CRUD/interface | 节点 | 4 | Q04, K05 | 4 树类型 |
| G02 | node add/set/link/unlink | 节点 | 4 | G01, K08 | identifier；link 校验 |
| G03 | GN bind/modifier/inputs | 节点 | 3 | G02, D03 | 挂 modifier；求值 |
| G04 | GN bake/job/cache | 节点 | 3 | G03, B04 | artifact；缓存登记 |
| MA01 | material CRUD/assign | 材质 | 3 | Q04, D01 | 槽位/assign |
| MA02 | shader nodes/socket | 材质 | 4 | MA01, G02 | Principled；5 材质 |
| TX01 | image/texture | 纹理 | 4 | Q04, D01 | 色彩空间/pack/大图 |
| W01 | world/env/HDRI | 世界 | 3 | Q04, D01 | 背景节点/强度 |
| L01 | light | 灯光 | 2 | Q04, D01 | 4 类型 |
| C01 | camera | 相机 | 2 | Q04, D01 | 焦距/DOF/scene.camera |
| CV01 | curve/text/volume/pointcloud | 曲线族 | 5 | Q04, D01 | CRUD；字体/VDB |
| UV01 | uv layers/unwrap/pack | UV | 4 | M01, Q04 | 10 图元；≤1% |
| CO01 | collection/hierarchy | 集合 | 3 | Q04, D01 | 层级/链接 |
| IO01 | io import/export job/gate | IO | 4 | Q04, B04 | glTF/FBX/OBJ；sha256 |
| AS01 | asset/link | 资产 | 3 | IO01 | append/link；缺失检测 |
| V11 | 判据扩充 | 验收 | 5 | V02, M02, G03, MA02, W01, L01, C01, UV01, IO01 | 12 域；三态 |
| V12 | 视觉证据 see | 验收 | 4 | Q04, B04 | PNG+sha256；不改场景 |
| V13 | 缺陷注入扩展 | 验收 | 4 | V04, M02, G03, UV01 | 8 类 ≥7 |
| T11 | 工具面 v1（job/see/session） | 工具/技能 | 4 | T01, B04, B05 | 8 工具 |
| T12 | SKILL v1/工作流 | 工具/技能 | 4 | T11, V12 | 建模/导入/导出/排错 |
| T13 | dogfood 10 任务 | 工具/技能 | 5 | T11, T12, V11, V13 | 10 真实任务 |
| Q11 | CI 矩阵/无头对等 | QA/文档 | 3 | Q01, B03, M02 | 同套用例 |
| Q12 | 性能 300 对象/1M 面 | QA/文档 | 4 | Q11, T13 | p95；内存 |
| Q13 | 文档/迁移 | QA/文档 | 3 | T12, Q03 | dsh 映射；限制 |
| Q14 | P1 gate | QA/文档 | 2 | T13, V11, V13, Q11, Q12, Q13, B06, G04, M03, M04, TX01, CV01, CO01, AS01 | P1-A1…A12 |

### 7.5 P2 任务（27）

| ID | 任务 | 工作流 | 人日 | 依赖 | 验收锚点 |
| --- | --- | --- | --- | --- | --- |
| AN01 | keyframe/action | 动画 | 5 | Q14, K08, D01 | 分层 Action；10 fixtures |
| AN02 | NLA/driver | 动画 | 4 | AN01 | NLA/driver；无环 |
| AN03 | anim verify | 动画 | 3 | AN01, V11 | 帧/值/插值 |
| RG01 | armature/bone | 绑定 | 5 | Q14, A02, M01 | edit_bones；模式守卫 |
| RG02 | pose/weights | 绑定 | 5 | RG01, D05 | 矩阵/权重 |
| RG03 | rig verify | 绑定 | 3 | RG02, V11 | 骨骼/姿态 |
| RD01 | render settings | 渲染 | 3 | Q14, C01 | EEVEE/Cycles |
| RD02 | render still/sequence job | 渲染 | 4 | RD01, B04 | still+3 帧；artifact |
| RD03 | render evidence/hash/diff | 渲染 | 3 | RD02, V12 | 同机位；非空 |
| CP01 | compositor group/nodes | 合成 | 4 | Q14, G02, B04 | 5.3 入口；5 图 |
| CP02 | comp render integration | 合成 | 3 | CP01, RD02 | 输出非空 |
| VS01 | strips/timeline | VSE | 5 | Q14, B04 | 10 strip；时间范围 |
| PH01 | rigidbody/collision/fields | 物理 | 4 | Q14, B04 | 刚体/碰撞/力场 |
| PH02 | cloth/fluid/softbody/bake | 物理 | 5 | PH01, B04 | bake；缓存登记 |
| PH03 | particles | 粒子 | 4 | Q14, B04 | 数量/seed/缓存 |
| SC01 | sculpt（实验） | 雕刻 | 5 | Q14, M02, V12 | 视口/降级；不 gate |
| GP01 | grease pencil data | GP | 4 | Q14, K08 | 层/帧/笔画 |
| PR01 | prefs/addon boundary | 偏好 | 3 | Q14, K02, X04 | 断路器；重启语义 |
| V21 | anim/rig criteria | 验收 | 4 | AN03, RG03 | 动画/绑定判据 |
| V22 | render/comp criteria | 验收 | 4 | RD03, CP02 | 渲染/合成判据 |
| V23 | physics criteria | 验收 | 3 | PH02, PH03 | 缓存/帧/seed |
| T21 | SKILL v2/cookbook | 工具/技能 | 4 | T12, V22, V23, VS01 | 动画/渲染/物理配方 |
| T22 | coverage matrix | 工具/技能 | 2 | V21, V22, V23, GP01, SC01 | 25 域覆盖 |
| Q21 | security review/CVE checklist | QA/文档 | 4 | Q14, X04, B06 | 20 用例；无高危 |
| Q22 | packaging/install | QA/文档 | 4 | Q14, T11 | zip/安装/回滚 |
| Q23 | dogfood 7 天+缺陷收敛 | QA/文档 | 5 | T21, T22, Q22 | ≥20 任务；无 blocker |
| Q24 | P2 gate | QA/文档 | 2 | Q23, Q21, Q22, V21, V22, V23, AN02, PR01 | P2-A1…A12；v1.0 |

### 7.6 关键路径

**关键路径（86 理想日，28 个节点）**：

| ID | 任务 | 工作流 | 人日 | 累计 |
| --- | --- | --- | --- | --- |
| S01 | undo Operator 边界实测 | 冲刺 | 3 | 3 |
| SG | S 阶段决策评审 | 冲刺 | 1 | 4 |
| K01 | 帧/信封/握手 | 协议内核 | 2 | 6 |
| K03 | id/幂等/started/deadline | 协议内核 | 2 | 8 |
| K04 | catalog 三段+hash+enum | 协议内核 | 3 | 11 |
| K05 | 注册器/schema 编译 | 协议内核 | 2 | 13 |
| K06 | fp/preview/apply/token | 协议内核 | 3 | 16 |
| K09 | 客户端 SDK+协议一致性套件 | 协议内核 | 4 | 20 |
| T01 | DSH 工具面 v0（5 个） | 工具/技能 | 4 | 24 |
| T02 | 目录披露/工具描述 | 工具/技能 | 1 | 25 |
| T03 | SKILL v0 | 工具/技能 | 2 | 27 |
| T04 | agent 端到端 demo | 工具/技能 | 2 | 29 |
| Q02 | 真机回归/300 对象 | QA/文档 | 2 | 31 |
| Q04 | P0 gate | QA/文档 | 1 | 32 |
| G01 | node_tree CRUD/interface | 节点 | 4 | 36 |
| G02 | node add/set/link/unlink | 节点 | 4 | 40 |
| MA02 | shader nodes/socket | 材质 | 4 | 44 |
| V11 | 判据扩充 | 验收 | 5 | 49 |
| T13 | dogfood 10 任务 | 工具/技能 | 5 | 54 |
| Q12 | 性能 300 对象/1M 面 | QA/文档 | 4 | 58 |
| Q14 | P1 gate | QA/文档 | 2 | 60 |
| RG01 | armature/bone | 绑定 | 5 | 65 |
| RG02 | pose/weights | 绑定 | 5 | 70 |
| RG03 | rig verify | 绑定 | 3 | 73 |
| V21 | anim/rig criteria | 验收 | 4 | 77 |
| T22 | coverage matrix | 工具/技能 | 2 | 79 |
| Q23 | dogfood 7 天+缺陷收敛 | QA/文档 | 5 | 84 |
| Q24 | P2 gate | QA/文档 | 2 | 86 |

**路径解读**：

1. **S01 → SG**：undo 边界是 P0 的第一块多米诺；它决定 T1 是否存在。
2. **K01 → K03 → K04 → K05 → K06 → K09**：协议内核不能跳步；目录/注册器/指纹/套件必须按序。
3. **T01 → T02 → T03 → T04 → Q02 → Q04**：工具面、SKILL、端到端 demo、真机回归、P0 gate；这一段决定“Agent 能不能真的用起来”。
4. **G01 → G02 → MA02 → V11 → T13 → Q12 → Q14**：P1 的节点/材质是长杆；判据扩充与狗粮把“能写”变成“可验收”。
5. **RG01 → RG02 → RG03 → V21**：P2 的绑定链最长；模式门与姿态矩阵是主要不确定性。
6. **T22 → Q23 → Q24**：覆盖矩阵、7 天狗粮、发布门；这一段不能压缩，压缩就是把缺陷放给用户。

**关键路径的使用规则**：

- 关键路径上的任务 slip >2 天 → 立即重排（§9.2），不要用“后面加人”掩盖。
- 非关键任务有浮动，但**浮动不是拖延许可**：如果它喂给 gate，按 gate 日期倒排。
- 关键路径会随人力变化；1 人时几乎全是关键路径，2–3 人时以 gate 表为准。

### 7.7 人力与排期

| 配置 | SG | P0 gate | P1 gate | P2 gate | 总工期（理想日） |
| --- | --- | --- | --- | --- | --- |
| 1 人 | 16 | 117 | 236 | 340 | 340 |
| 2 人 | 9 | 57 | 119 | 172 | 172 |
| 3 人 | 6 | 39 | 81 | 118 | 118 |
| 4 人 | 6 | 34 | 64 | 94 | 94 |
| 6 人 | 4 | 32 | 61 | 87 | 87 |
| 不限人力（CP 下限） | 4 | 32 | 60 | 86 | 86 |

- **推荐 2 人**：1 人内核/协议/执行器（K/A/X/V），1 人域/验收/工具（D/M/G/MA/.../T），QA 与文档共用。P0 约 9 周，P1 约 10 周，P2 约 8 周，含 20% 缓冲约 **6–6.5 个月**。
- **1 人**：能做，但 P0 约 4 个月、v1.0 约 12 个月；适合先做 P0/P1 的裁剪版。
- **3 人**：把 P2 的三条支线拆开（动画/绑定、渲染/合成、物理/粒子），约 4–4.5 个月；代价是协议/域的评审带宽要够。
- **4 人以上**：收益递减；协议与评审会成为瓶颈，不建议超过 4 人。

**工作流负载**：

| 工作流 | 任务数 | 人日 |
| --- | --- | --- |
| 冲刺 | 7 | 16 |
| 协议内核 | 9 | 23 |
| 执行器 | 7 | 15 |
| 域 | 7 | 15 |
| 事务/安全 | 6 | 12 |
| 验收 | 10 | 35 |
| 工具/技能 | 9 | 28 |
| QA/文档 | 12 | 35 |
| bridge/作业 | 6 | 22 |
| 网格 | 4 | 16 |
| 节点 | 4 | 14 |
| 材质 | 2 | 7 |
| 纹理 | 1 | 4 |
| 世界 | 1 | 3 |
| 灯光 | 1 | 2 |
| 相机 | 1 | 2 |
| 曲线族 | 1 | 5 |
| UV | 1 | 4 |
| 集合 | 1 | 3 |
| IO | 1 | 4 |
| 资产 | 1 | 3 |
| 动画 | 3 | 12 |
| 绑定 | 3 | 13 |
| 渲染 | 3 | 10 |
| 合成 | 2 | 7 |
| VSE | 1 | 5 |
| 物理 | 2 | 9 |
| 粒子 | 1 | 4 |
| 雕刻 | 1 | 5 |
| GP | 1 | 4 |
| 偏好 | 1 | 3 |

**并行泳道（2 人建议）**：

| 阶段 | 周（2 人 + 缓冲） | A（内核/协议/执行器） | B（域/验收/工具） | 出口 |
| --- | --- | --- | --- | --- |
| S | 第 1–2 周 | S01/S03/S04 + K01 | S02/S05/S06 + V01 | SG |
| P0 | 第 2–9 周 | K02–K09 + A01–A05 + T01/T02 + Q01 | D01–D07 + X01–X06 + V02–V04 + T03/T04 + Q02/Q03 | Q04 |
| P1 | 第 9–19 周 | B01–B06 + M01–M04 | G/MA/TX/W/L/C/CV/UV/CO/IO/AS + V11–V13 + T11–T13 + Q11–Q13 | Q14 |
| P2 | 第 19–27 周 | AN/RG + RD/CP/VS | PH/SC/GP/PR + V21–V23 + T21/T22 + Q21–Q23 | Q24 |

> 这张表按 2 人 + 20% 缓冲折算（172 理想日 × 0.65 × 1.2 ≈ 134 个工作日 ≈ 27 周）；A/B 的分工可按实际技能互换，gate 顺序不变。


### 7.8 里程碑级 DAG（摘要图）

~~~mermaid
flowchart LR
  S["S：6 个 spike + SG"] --> G0{"SG"}
  G0 --> P0["P0：协议 + 3 域 + 事务 + 验收"]
  P0 --> G1{"Q04"}
  G1 --> P1["P1：12 建模域 + bridge + job"]
  P1 --> G2{"Q14"}
  G2 --> P2["P2：动画/渲染/合成 + 硬化"]
  P2 --> G3{"Q24"}
~~~

> 完整 110 节点/边集见 §7.2–7.5 的任务表与附录 D；上图只画里程碑，不画任务，避免“一屏 110 个框”不可读。

---

## 8. 风险登记册（跨里程碑）

> 分里程碑的风险见 §4.6 / §5.6 / §6.6；本表只列“跨阶段、会改变路线”的风险。概率/影响用 高/中/低；触发信号必须可观察。

| ID | 风险 | 概率 | 影响 | 触发信号 | 缓解 | 关联 |
| --- | --- | --- | --- | --- | --- | --- |
| R01 | 自定义 Operator 的 undo 边界不成立 | 中 | 高 | S01 <8/10；GUI 出现多步/不还原 | T1 降级 snapshot；对象级 mark；P0-A4 改写；保留 native 仅 ops 路径 | S01/A03/X01 |
| R02 | props 受限路径错误率高，模型陷入试错 | 中 | 高 | S02 >5%；同命令重试 >2 次 | 高频域专用命令；错误带路径/候选；telemetry 标记；必要时收窄 props | S02/K08/D03/D05 |
| R03 | 主线程被长命令拖住，GUI 卡顿 | 中 | 高 | tick >8 ms；队列 p95 >30 ms；用户能感知卡 | 预算/背压；>100 ms 拒绝同步；P1 job/headless；watchdog | A01/P0-A7/B04 |
| R04 | bridge 运行时/分发在 DSH 宿主不可行 | 中 | 高 | S04 失败；安装/启动/权限不可接受 | 单进程 + worker 直连；协议不变；bridge 延后；TS/Python 双实现 | S04/B01/B02 |
| R05 | 5.3 API 断代导致域不可用 | 中 | 中 | AttributeError/枚举缺失/空输出 | S06 适配器；feature flag；目录不披露；错误可诊断 | S06/K04/G01/CP01 |
| R06 | 模式门/编辑器门让命令只在 GUI 可用 | 高 | 中 | headless poll 失败；E_UNSUPPORTED 增多 | 数据 API 优先；模式守卫；temp_override；GUI-only 明确标 | A02/M01/RG01/UV01 |
| R07 | 拓扑/破坏性操作不可逆，损坏用户工程 | 中 | 高 | 布尔/合并后无法恢复；用户文件 mtime 变 | 预检 + T3 + 确认 + 断路器；多用户/库链接硬拦；副本 | X02/X05/M02/V13 |
| R08 | job/缓存/外部文件回滚不干净 | 高 | 中 | 缓存残留；两次 bake 不一致；导出覆盖 | 缓存登记；回滚删本次；seed 固定；输出白名单；sha256 | B04/G04/PH02 |
| R09 | 判据膨胀或假通过，验收失去意义 | 中 | 高 | 写命令无判据；skipped 被当 pass；视觉项自动过 | 判据与 CommandDef 同源；三态；视觉 review_required；自证 ≥7/8 | V01–V04/V11/V13 |
| R10 | 权限误判，Agent 改到不该改的东西 | 中 | 高 | 未登记命令放行；D2 未弹卡；dirty 文件被写 | fail-closed；看实现不看名字；confirm_token；断路器；pause | X04/X05/PR01 |
| R11 | 目录/工具描述太大，模型不用或乱用 | 中 | 中 | 工具选择错误率 >10%；上下文爆 | 三段披露；≤2 KB 工具描述；SKILL 只写流程；catalog_hash 缓存 | K04/T02/T12 |
| R12 | 多客户端/租约竞争导致写冲突 | 低 | 中 | 409 频繁；状态分叉 | 单写者；lease holder/scope/TTL；幂等；审计 | B02/B06 |
| R13 | 性能/规模不达标（1M 面/500 对象） | 中 | 中 | p95 >2× 预算；内存涨 | 基准场景；job 化；批处理；profile；裁剪非关键证据 | Q12/P1-A11/P2-A10 |
| R14 | 25 域摊薄，每域半成品 | 高 | 高 | 域验收 <80%；用户任务失败 | 域级 gate；裁剪线；degraded 标记；宁可少做不假做 | §9.1/P2-A8 |
| R15 | 安全评审/打包拖到最后 | 中 | 高 | Q21/Q22 无时间；CVE 清单未过 | P2 开始 2 周内启动；CI 安全用例；发布 check list | Q21/Q22/Q24 |
| R16 | 估算/人力不现实，gate 连续延期 | 高 | 中 | 两个 gate 连续 slip >20% | 每个 gate 重估；裁剪线；2 人建议；AI 系数校准 | §9.2 |

---

## 9. 裁剪与变更控制

### 9.1 裁剪线（按“先能用”排序）

| 目标 | 做到哪 | 保留 | 砍掉/延后 | 适用 |
| --- | --- | --- | --- | --- |
| **最短可用** | P0 | 协议/3 域/事务/验收/5 工具 | P1/P2 全部 | 先验证“Agent 能接管精细编辑” |
| **建模优先** | P0 + P1 | 建模 12 域/bridge/job/8 工具 | P2 动画/渲染/合成/物理 | 只做静态资产、导出 |
| **镜头优先** | P0 + P1 核心 + P2A/P2B | mesh/material/camera/动画/渲染/合成 | 物理/粒子/VSE/雕刻/GP | 做短镜头、广告、预演 |
| **完整 v1** | P0 + P1 + P2 | 25 域 | 4.x 兼容/远程/UI | 长期接管 |

**不能砍的四项**：

1. 协议形状（帧/信封/单靶/txn/错误分类）——砍了就要重写。
2. 事务/撤销诚实性（T1/T2/T3、undoable 回报）——砍了就是“假可回滚”。
3. 验收判据与三态——砍了就是“跑完算通过”。
4. 权限 fail-closed / 断路器——砍了就是“Agent 能删用户工程”。

**可以砍/延后的**：curve/volume/pointcloud、asset、VSE、sculpt、GP、prefs、4.x、UI、远程、资产市场。砍掉的域要在目录里明确标 unsupported/degraded，不能静默缺失。

### 9.2 变更触发与重排规则

| 触发 | 阈值 | 动作 |
| --- | --- | --- |
| S gate 失败 | 任一 S-A 未过 | 只修 S；P0 不开；重估 3 天 |
| Gate slip | 任一 gate 比计划晚 >20% | 重排 DAG；先砍 §9.1 的“可砍”；不加新域 |
| props 错误率 | >5% 连续两周 | 收窄 props；补专用命令；调整 P0-A2 |
| 性能 | p95 >2× 预算 | job 化/优化/降采样；调整验收阈值需主人同意 |
| 版本变化 | Blender 5.4/6.0 | 冻结升级；先跑适配矩阵；v1 不追新 |
| 用户优先级变化 | 主人书面改目标 | 暂停当前域；按 §9.1 重选路线；不擅自扩写 |
| 安全高危 | 任一 high | 停止新域；先修；Q21 提前 |
| 人力变化 | ±1 人 | 按 §7.7 重排；不改变 gate 顺序 |

### 9.3 版本与发布策略

| 版本 | 内容 | 协议 | 发布条件 |
| --- | --- | --- | --- |
| v0.1.0-p0 | P0 36 命令/5 工具 | bcp/1 | P0-A1…A9；内部/小范围 |
| v0.2.0-p1 | P1 128 命令/8 工具 | bcp/1（minor 增） | P1-A1…A12；beta |
| v1.0.0 | P2 约 202 命令/25 域 | bcp/1.x | P2-A1…A12；GA |
| v1.1+ | 实验域转正/4.x 适配 | bcp/1.x | 按用户优先级 |

- 协议 major 只在破坏性变更时升；命令增删走 minor；目录 catalog_hash 变化必须可解释。
- 每个版本必须有回滚路径：v1.0.0 → v0.2.0-p1 的安装/数据兼容说明。
- 发布包不包含用户 .blend、缓存、token、审计原文（只带示例与模板）。

---

## 10. 待决问题（评审时请拍板）

| # | 问题 | 选项 | 建议 | 截止 |
| --- | --- | --- | --- | --- |
| Q1 | P0 三域选 object/modifier/constraint，还是按 t3 加 node/keyframe | A 当前三域；B 换入 node；C 五域 | **A**：先证协议，节点/关键帧放 P1/P2 | SG 前 |
| Q2 | bridge 用 Python 标准库还是 Node/TS | A Python；B TS；C 双实现 | **由 S04 定**；默认 A，DSH 分发不允许则 B | SG 前 |
| Q3 | 团队规模 | 1/2/3/4 人 | **2 人**（内核 + 域/验收）；1 人则先做 P0+P1 裁剪版 | 开工前 |
| Q4 | 渲染引擎范围 | A EEVEE；B EEVEE+Cycles；C 全引擎 | **B**：EEVEE 默认，Cycles 可选；Workbench 用于 see | P1 末 |
| Q5 | sculpt/GP 是否阻塞 v1 | A 阻塞；B 实验不阻塞；C 砍掉 | **B**：标实验、目录披露、不 gate | P2 初 |
| Q6 | VSE 深度 | A 数据层+预览；B 完整渲染/音频；C 不做 | **A**：v1 不做音频混合 | P2 初 |
| Q7 | 4.x 兼容 | A 只 5.3；B 5.3+4.5 LTS；C 全 4.x | **A**：v1 只 5.3；4.x 放 v1.1 | P0 前 |
| Q8 | P0 工具数 | A 5 个；B 8 个 | **A**：see/job/session 放 P1 | SG 前 |
| Q9 | Gate 签字人 | A 主人；B 主人+captain；C 团队自签 | **A/B**：主人终审，captain 记录 | 开工前 |
| Q10 | 分发形态 | A DSH 插件；B 独立 bridge+addon；C 两者 | **C**：DSH 插件为主，CLI 便于 CI/无头 | S04 |

---

## 附录 A · 命令族汇总

| 阶段 | 新增命令 | 累计 | 新增域 | 说明 |
| --- | --- | --- | --- | --- |
| S | 0 | 0 | 0 | 只做测量与决策 |
| P0 | 36 | 36 | 3（+2 只读探针） | 协议/对象/修改器/约束/事务/验收 |
| P1 | 92 | 128 | 12 | 建模/节点/材质/纹理/世界/灯光/相机/曲线/UV/集合/IO/资产 |
| P2 | 74 | 约 202 | 10 | 动画/绑定/渲染/合成/VSE/物理/粒子/雕刻/GP/偏好 |

> 命令数允许 ±20% 的实现微调；冻结点是 K05（注册表）与各 gate。新增命令必须同时给 schema、判据、测试、披露四项，否则不算完成。

## 附录 B · 估算与关键路径汇总

| 指标 | 值 | 说明 |
| --- | --- | --- |
| 任务数 | 110 | 见 §7.2–7.5 |
| 总理想人日 | 340 | S 16 / P0 93 / P1 127 / P2 104 |
| 关键路径 | 86 理想日 / 28 节点 | 不限人力下限；见 §7.6 |
| 2 人总工期 | 172 理想日 | P2 gate 172；日历 ≈ 6.5 个月含缓冲 |
| P0 关键路径 | 32 理想日 | S01→…→Q04；2 人实际 57 |
| P1 关键路径 | 28 理想日 | Q04→…→Q14（60−32）；2 人实际 62 |
| P2 关键路径 | 26 理想日 | Q14→…→Q24（86−60）；2 人实际 53 |

**为什么是 340 人日，而不是“写 200 条命令”的直觉值**：

- 测试与判据占约 1/3：每条命令 5 类用例 + 判据 + 缺陷注入。
- 协议/事务/权限是横切层，不能按命令数线性摊。
- 桥/无头/作业层是独立工程量，和域数量无关。
- 真机验证、文档、狗粮、发布硬化都是显式任务，没有藏进“开发”里。

**可能减少**：复用 03/04 的 schema 生成器与测试夹具；2 人并行；AI 协作 0.65 已计入日历。
**可能增加**：5.3 断代适配、布尔/UV/物理的稳定性、渲染驱动问题、安全评审返工。

## 附录 C · 证据与引用

| 引用 | 用途 |
| --- | --- |
| 01 §3.2/§3.3 | 模式门/编辑器门 → 数据层优先、headless 同协议 |
| 01 §4.4–§4.6 | 修改器/约束/节点入口与命令化难点 |
| 01 §5.3/§5.4 | 主线程阻塞、后台 undo 不可用 → 预算与 T1/T3 |
| 01 §6.1–§6.5 | 每域命令面、上下文声明、一次一个操作、长任务、撤销、版本适配 |
| 02 §6 | 工具面 ≤20、通用写入口、验收分家、危险门、脚本只做白场 |
| 03 §3 | BCP/1 帧/信封/目录/错误/取消/作业 |
| 03 §4 | STSC 单靶步进、txn 语义、反例 |
| 03 §6.2 | 15 条协议验收用例（T1–T15） |
| 04 §2 | T1/T2/T3、无 undo 宿主补偿、自动升级 |
| 04 §4 | 判据语言、20+ 域判据、三态、自证 |
| 04 §5 | 三级权限、D1/D2、confirm_token、断路器 |
| 04 §7.1 | 20 条安全用例（P1–P20） |

> 本文件不新增实测数字；所有“5.3 行为”引用 01/03/04 的实测。S 阶段才补新实测；实现阶段的数字以当次 5.3 进程返回为准。

## 附录 D · 机器可读 DAG（JSON）

> 字段：id / ms（S/P0/P1/P2）/ s（工作流）/ d（理想人日）/ deps（前置 ID）。共 110 个节点；可直接用于拓扑排序、画图、任务调度。

~~~json
[
  {"id":"S01","ms":"S","s":"冲刺","d":3,"deps":[]},
  {"id":"S02","ms":"S","s":"冲刺","d":3,"deps":[]},
  {"id":"S03","ms":"S","s":"冲刺","d":2,"deps":[]},
  {"id":"S04","ms":"S","s":"冲刺","d":2,"deps":[]},
  {"id":"S05","ms":"S","s":"冲刺","d":2,"deps":[]},
  {"id":"S06","ms":"S","s":"冲刺","d":3,"deps":[]},
  {"id":"SG","ms":"S","s":"冲刺","d":1,"deps":["S01","S02","S03","S04","S05","S06"]},
  {"id":"K01","ms":"P0","s":"协议内核","d":2,"deps":["SG"]},
  {"id":"K02","ms":"P0","s":"协议内核","d":2,"deps":["SG"]},
  {"id":"K03","ms":"P0","s":"协议内核","d":2,"deps":["K01"]},
  {"id":"K04","ms":"P0","s":"协议内核","d":3,"deps":["K02","K03"]},
  {"id":"K05","ms":"P0","s":"协议内核","d":2,"deps":["K02","K04"]},
  {"id":"K06","ms":"P0","s":"协议内核","d":3,"deps":["K03","K05"]},
  {"id":"K07","ms":"P0","s":"协议内核","d":2,"deps":["K03"]},
  {"id":"K08","ms":"P0","s":"协议内核","d":3,"deps":["K05"]},
  {"id":"K09","ms":"P0","s":"协议内核","d":4,"deps":["K01","K02","K03","K04","K06","K07","K08"]},
  {"id":"A01","ms":"P0","s":"执行器","d":2,"deps":["SG"]},
  {"id":"A02","ms":"P0","s":"执行器","d":3,"deps":["A01","K01"]},
  {"id":"A03","ms":"P0","s":"执行器","d":3,"deps":["A01","S01"]},
  {"id":"A04","ms":"P0","s":"执行器","d":3,"deps":["A01","K01"]},
  {"id":"A05","ms":"P0","s":"执行器","d":2,"deps":["A02","S03"]},
  {"id":"A06","ms":"P0","s":"执行器","d":1,"deps":["A02"]},
  {"id":"A07","ms":"P0","s":"执行器","d":1,"deps":["A04"]},
  {"id":"D01","ms":"P0","s":"域","d":2,"deps":["K05","A02"]},
  {"id":"D02","ms":"P0","s":"域","d":3,"deps":["D01"]},
  {"id":"D03","ms":"P0","s":"域","d":3,"deps":["D01","K08"]},
  {"id":"D04","ms":"P0","s":"域","d":2,"deps":["D03","A05"]},
  {"id":"D05","ms":"P0","s":"域","d":2,"deps":["D01","K08"]},
  {"id":"D06","ms":"P0","s":"域","d":1,"deps":["K05","A02"]},
  {"id":"D07","ms":"P0","s":"域","d":2,"deps":["D01"]},
  {"id":"X01","ms":"P0","s":"事务/安全","d":3,"deps":["K06","D02","A03"]},
  {"id":"X02","ms":"P0","s":"事务/安全","d":3,"deps":["A01","K06"]},
  {"id":"X03","ms":"P0","s":"事务/安全","d":1,"deps":["A03"]},
  {"id":"X04","ms":"P0","s":"事务/安全","d":2,"deps":["K06","K02"]},
  {"id":"X05","ms":"P0","s":"事务/安全","d":2,"deps":["A02"]},
  {"id":"X06","ms":"P0","s":"事务/安全","d":1,"deps":["A02","K03"]},
  {"id":"V01","ms":"P0","s":"验收","d":4,"deps":[]},
  {"id":"V02","ms":"P0","s":"验收","d":2,"deps":["V01","D02","D03","D05"]},
  {"id":"V03","ms":"P0","s":"验收","d":2,"deps":["V01","K06","X01"]},
  {"id":"V04","ms":"P0","s":"验收","d":3,"deps":["V02","V03"]},
  {"id":"T01","ms":"P0","s":"工具/技能","d":4,"deps":["K09","A04","K06"]},
  {"id":"T02","ms":"P0","s":"工具/技能","d":1,"deps":["T01","K04"]},
  {"id":"T03","ms":"P0","s":"工具/技能","d":2,"deps":["T02"]},
  {"id":"T04","ms":"P0","s":"工具/技能","d":2,"deps":["T01","T03","V03","X01"]},
  {"id":"Q01","ms":"P0","s":"QA/文档","d":3,"deps":["K09","A04","D02"]},
  {"id":"Q02","ms":"P0","s":"QA/文档","d":2,"deps":["T04","Q01"]},
  {"id":"Q03","ms":"P0","s":"QA/文档","d":2,"deps":["T01","T03"]},
  {"id":"Q04","ms":"P0","s":"QA/文档","d":1,"deps":["T04","Q02","V04","X01","X04","Q03","A06","A07","D04","D06","D07","X02","X03","X05","X06"]},
  {"id":"B01","ms":"P1","s":"bridge/作业","d":4,"deps":["K09","A04","S04"]},
  {"id":"B02","ms":"P1","s":"bridge/作业","d":4,"deps":["B01","A04"]},
  {"id":"B03","ms":"P1","s":"bridge/作业","d":4,"deps":["B01","S05"]},
  {"id":"B04","ms":"P1","s":"bridge/作业","d":4,"deps":["B01","B03"]},
  {"id":"B05","ms":"P1","s":"bridge/作业","d":3,"deps":["B04","K03"]},
  {"id":"B06","ms":"P1","s":"bridge/作业","d":3,"deps":["B02","B05"]},
  {"id":"M01","ms":"P1","s":"网格","d":6,"deps":["Q04","A02","K08"]},
  {"id":"M02","ms":"P1","s":"网格","d":5,"deps":["M01","X02"]},
  {"id":"M03","ms":"P1","s":"网格","d":3,"deps":["M01"]},
  {"id":"M04","ms":"P1","s":"网格","d":2,"deps":["M01","X05"]},
  {"id":"G01","ms":"P1","s":"节点","d":4,"deps":["Q04","K05"]},
  {"id":"G02","ms":"P1","s":"节点","d":4,"deps":["G01","K08"]},
  {"id":"G03","ms":"P1","s":"节点","d":3,"deps":["G02","D03"]},
  {"id":"G04","ms":"P1","s":"节点","d":3,"deps":["G03","B04"]},
  {"id":"MA01","ms":"P1","s":"材质","d":3,"deps":["Q04","D01"]},
  {"id":"MA02","ms":"P1","s":"材质","d":4,"deps":["MA01","G02"]},
  {"id":"TX01","ms":"P1","s":"纹理","d":4,"deps":["Q04","D01"]},
  {"id":"W01","ms":"P1","s":"世界","d":3,"deps":["Q04","D01"]},
  {"id":"L01","ms":"P1","s":"灯光","d":2,"deps":["Q04","D01"]},
  {"id":"C01","ms":"P1","s":"相机","d":2,"deps":["Q04","D01"]},
  {"id":"CV01","ms":"P1","s":"曲线族","d":5,"deps":["Q04","D01"]},
  {"id":"UV01","ms":"P1","s":"UV","d":4,"deps":["M01","Q04"]},
  {"id":"CO01","ms":"P1","s":"集合","d":3,"deps":["Q04","D01"]},
  {"id":"IO01","ms":"P1","s":"IO","d":4,"deps":["Q04","B04"]},
  {"id":"AS01","ms":"P1","s":"资产","d":3,"deps":["IO01"]},
  {"id":"V11","ms":"P1","s":"验收","d":5,"deps":["V02","M02","G03","MA02","W01","L01","C01","UV01","IO01"]},
  {"id":"V12","ms":"P1","s":"验收","d":4,"deps":["Q04","B04"]},
  {"id":"V13","ms":"P1","s":"验收","d":4,"deps":["V04","M02","G03","UV01"]},
  {"id":"T11","ms":"P1","s":"工具/技能","d":4,"deps":["T01","B04","B05"]},
  {"id":"T12","ms":"P1","s":"工具/技能","d":4,"deps":["T11","V12"]},
  {"id":"T13","ms":"P1","s":"工具/技能","d":5,"deps":["T11","T12","V11","V13"]},
  {"id":"Q11","ms":"P1","s":"QA/文档","d":3,"deps":["Q01","B03","M02"]},
  {"id":"Q12","ms":"P1","s":"QA/文档","d":4,"deps":["Q11","T13"]},
  {"id":"Q13","ms":"P1","s":"QA/文档","d":3,"deps":["T12","Q03"]},
  {"id":"Q14","ms":"P1","s":"QA/文档","d":2,"deps":["T13","V11","V13","Q11","Q12","Q13","B06","G04","M03","M04","TX01","CV01","CO01","AS01"]},
  {"id":"AN01","ms":"P2","s":"动画","d":5,"deps":["Q14","K08","D01"]},
  {"id":"AN02","ms":"P2","s":"动画","d":4,"deps":["AN01"]},
  {"id":"AN03","ms":"P2","s":"动画","d":3,"deps":["AN01","V11"]},
  {"id":"RG01","ms":"P2","s":"绑定","d":5,"deps":["Q14","A02","M01"]},
  {"id":"RG02","ms":"P2","s":"绑定","d":5,"deps":["RG01","D05"]},
  {"id":"RG03","ms":"P2","s":"绑定","d":3,"deps":["RG02","V11"]},
  {"id":"RD01","ms":"P2","s":"渲染","d":3,"deps":["Q14","C01"]},
  {"id":"RD02","ms":"P2","s":"渲染","d":4,"deps":["RD01","B04"]},
  {"id":"RD03","ms":"P2","s":"渲染","d":3,"deps":["RD02","V12"]},
  {"id":"CP01","ms":"P2","s":"合成","d":4,"deps":["Q14","G02","B04"]},
  {"id":"CP02","ms":"P2","s":"合成","d":3,"deps":["CP01","RD02"]},
  {"id":"VS01","ms":"P2","s":"VSE","d":5,"deps":["Q14","B04"]},
  {"id":"PH01","ms":"P2","s":"物理","d":4,"deps":["Q14","B04"]},
  {"id":"PH02","ms":"P2","s":"物理","d":5,"deps":["PH01","B04"]},
  {"id":"PH03","ms":"P2","s":"粒子","d":4,"deps":["Q14","B04"]},
  {"id":"SC01","ms":"P2","s":"雕刻","d":5,"deps":["Q14","M02","V12"]},
  {"id":"GP01","ms":"P2","s":"GP","d":4,"deps":["Q14","K08"]},
  {"id":"PR01","ms":"P2","s":"偏好","d":3,"deps":["Q14","K02","X04"]},
  {"id":"V21","ms":"P2","s":"验收","d":4,"deps":["AN03","RG03"]},
  {"id":"V22","ms":"P2","s":"验收","d":4,"deps":["RD03","CP02"]},
  {"id":"V23","ms":"P2","s":"验收","d":3,"deps":["PH02","PH03"]},
  {"id":"T21","ms":"P2","s":"工具/技能","d":4,"deps":["T12","V22","V23","VS01"]},
  {"id":"T22","ms":"P2","s":"工具/技能","d":2,"deps":["V21","V22","V23","GP01","SC01"]},
  {"id":"Q21","ms":"P2","s":"QA/文档","d":4,"deps":["Q14","X04","B06"]},
  {"id":"Q22","ms":"P2","s":"QA/文档","d":4,"deps":["Q14","T11"]},
  {"id":"Q23","ms":"P2","s":"QA/文档","d":5,"deps":["T21","T22","Q22"]},
  {"id":"Q24","ms":"P2","s":"QA/文档","d":2,"deps":["Q23","Q21","Q22","V21","V22","V23","AN02","PR01"]}
]
~~~

---

## 附：一页纸给主人

- **先做什么**：S 阶段 6 个实测（约 2 周），再 P0（3 域 + 协议 + 事务 + 验收，约 2 个月）。
- **P0 做成什么样**：Agent 不写脚本，选对象→变换→加修改器→加约束→验收→撤销→快照，每步可 Ctrl+Z。
- **要多久**：2 人 + 20% 缓冲，P0 约 2 个月，建模版约 4–4.5 个月，完整 v1 约 6–6.5 个月；1 人约翻倍。
- **最大风险**：undo 边界、props 错误率、bridge 分发；S 阶段先测掉，失败有回退。
- **不能砍**：协议形状、撤销诚实、验收判据、权限 fail-closed。域可以少做，不能假做。
- **请拍板**：§10 的 Q1（P0 三域）、Q2（bridge 运行时）、Q3（人力）、Q5（实验域是否阻塞）、Q7（只做 5.3）。

