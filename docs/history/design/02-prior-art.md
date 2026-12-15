# 02 · 现有方案横向对比

> **文档状态**：2026-12-01 设计期文档，保留作设计依据。当前实现以 [07-tools.md](../../tools/07-tools.md) 为准；阶段记录见 [11-milestone-2026-12-14.md](../11-milestone-2026-12-14.md)。

> 调研对象：dsh-blender-plugin v3.0.6（含本地 fork 3.0.6-geo.1）、InfHeartOS 1.0.14、Blender Lab 官方 MCP（lab/blender_mcp）、社区 blender-mcp / mcp-for-blender。
> 方法：只读源码 + 版本元数据 + 公开文档；不改任何被调研仓库、不装插件、不重启 Blender。
> 日期：2026-12-01。

---

## 实现对照（2026-12-15）

实际采用单进程 addon + 回环 socket + 客户端 MCP 转发（`client/bkit_mcp.py`）的形态，不采用外部方案所述的 MCP 或脚本路线；命令面按对象模型组织（41 域 249 动词，13 个 MCP 工具），外部包只取美术方案类内容。当前实现见 [07-tools.md](../../tools/07-tools.md)。

## 0. 结论摘要

| 方案 | 一句话定位 | 模型看到的"面" | 编辑主通道 | 事务/回滚 | 验收 | 对新项目的判断 |
|---|---|---|---|---|---|---|
| **dsh-blender-plugin v3.0.6** | 建在 DSH 宿主上的"建模管线 + 判定层" | 15 个工具 + 38 条 addon 命令 + 35 族/251 op（上游 34/228） | `rt_do` 写 Python；plan op 做判定/造型工作流 | 文件级 snapshot/restore；对象级 mark/revert（不含拓扑） | audit/gate/qc/contract 四套数字判据 | **判定与证据体系值得抄；op 组织方式不能抄** |
| **InfHeartOS 1.0.14** | 住在 Blender 里的"AI 工作室"（自带 LLM/UI/角色/技能） | 36 个场景工具（+3 个开发工具）+ 18 技能 + 11 角色 + 12 命令集 + 4 工作流 | 4 个批处理编辑工具，op 表在数据里（16 个对象 op + 6 个节点 op + 3 个关键帧 op） | **一批 = 一个原生 undo step** + 预览指纹绑定 | `verify_scene_contract`（8 类确定性判据 + 视觉项交模型复核） | **工具面/undo/审批三件事最接近目标，但要剥离它的产品绑定** |
| **官方 Blender Lab MCP** | Blender 官方出的"代码执行 + 文档"桥 | 21 个工具（2 个执行、19 个只读：摘要/截图/导航/渲染/文档检索） | `execute_blender_code`（任意 Python） | 无 | 无（截图/渲染自看） | **只借传输与主线程模型；编辑模型不可借** |
| **社区 mcp-for-blender** | 最大的第三方生态入口（生成/资产/可视化） | 12 个核心工具 + viewport 宿主专用工具 | `execute_blender_code`（任意 Python） | 无（只有轨迹快照，供反馈/遥测） | `look` 多视角/帧序列给模型自看 | **借"多看几眼"的感知设计；安全与回滚是反面教材** |

**一句话结论**：四个方案在"传输/主线程"上已经收敛到同一套（socket + 队列 + 主线程 timer），真正的差异在**编辑模型**：两家靠模型写 Python，两家靠结构化编辑，其中只有 InfHeartOS 把"批处理 + 一个 undo step + 预览指纹 + 确定性验收"做成了统一契约。新插件应该继承 dsh 的**判据与证据纪律**、InfHeartOS 的**写契约与权限分级**、官方/社区的**极简工具面与按需文档**，而把"op 目录"换成"对象模型 + 属性路径 + 类型校验"的通用写入口。

---

## 1. 口径与方法

### 1.1 版本与计数口径

| 项 | 实测值 | 来源 |
|---|---|---|
| dsh 本地源码版本 | `3.0.6-geo.1`（本地 fork，最新提交 `c62903a feat(geo): add move_verts / scale_faces and sync counts to 251`） | `dsh-blender-plugin-src/package.json`、`git log` |
| dsh 上游 v3.0.6 口径 | 15 个模型工具 / **34 family / 228 op** / addon v1.11 / protocol 11 / 38 注册命令（+ping=39 wire） | `docs/AI-安装提示词.md`、`docs/architecture.md`（architecture 写的是 35/251，即打包的是当前 fork 源码） |
| dsh 本地扩展后 | **35 family / 251 op**（geo 15、gui 12） | `runtime/catalog/data.ts` 解析：35 个 `f:` 条目、251 个 op 名 |
| InfHeartOS 版本 | 1.0.14（README） | 仓库 README |
| InfHeartOS 场景工具 | **36**（AST 解析全部 `ToolSpec(name=...)`，唯一名 36） | `src/studio/agent/tools/blender_scene/*.py` |
| InfHeartOS 其余 Blender 工具 | 3：`run_python` / `reload_addon` / `list_addons` | `src/studio/agent/tools/blender_dev_tools.py:37-39` |
| InfHeartOS 资产 | 18 技能 / 11 角色 / 12 命令集 / 4 工作流 / 4 团队 | `src/studio/agent/bundled_*` 目录清单 |
| 官方 MCP | 21 个工具（20 个工具文件，`execute_blender_code` 一个文件注册 2 个）；addon 扩展 id=`mcp` v1.0.0，最低 Blender 5.1；随包 API 文档 1942 个 RST ≈ 9.9 MB | `mcp/blmcp/tools` 文件清单、`blender_manifest.toml` |
| 社区 | 12 个核心工具 + 若干 viewport 宿主工具；addon protocol 17 | `README.md`、`addon.py` |

> **修正一条团队口径**：团队背景里写"dsh 34 family / 228 op"是**上游发布版**的数；本地这份源码已经是 35/251。差异可逐项对上：228 + geo 13 + gui 5 = 246（`docs/本地扩展-编辑几何与界面输入.md` 记的中间态），再 + gui 的 workspace/editor/panel 3 个、+ geo 的 move_verts/scale_faces 2 个 = **251**。后续文档引用请区分"上游发布版"与"本地 fork"。

### 1.2 只读边界

- 仅执行 `ls/cat/grep`、Python AST 解析、`curl` 读取公开仓库；未写入任何被调研目录。
- 未启动 Blender、未调用 addon、未安装任何扩展；所有"行为"结论来自源码 + 仓库自带文档 + 工坊既有实测记录（会标注）。

---

## 2. 逐方案对比

### 2.1 dsh-blender-plugin v3.0.6（op 制）

#### 传输协议与进程模型

```
DSH host（Node/TS，15 个模型工具）
  → 后端 HTTP 127.0.0.1:9877（engine：作业、租约、会话、回执、路由）
  → addon TCP 127.0.0.1:9876（JSON 文本协议，protocol 11）
  → bpy（只有 addon 进程碰 bpy）
旁路：headless（独立 blender -b 进程）、worker（常驻无头会话，端口 9879）、job（后台作业层）
```

关键实现：`addon/dsh_blender_bridge/server.py` 用"socket 线程 + `queue.Queue` + **单个** `bpy.app.timers` 队列泵"——命令由客户端线程入队，主线程 timer 统一取。源码注释写明了动机：**`bpy.app.timers` 不是线程安全的，早先"每条命令注册一个 timer"会在 Windows 上静默丢回调，客户端一直阻塞在 recv() 直到超时**（`server.py:32-38`）。这是"主线程队列"设计的直接证据，也是踩过的坑。

addon 拒绝在 `blender -b` 下启动（`server.py:start()`：打印 "cannot start server in background mode - commands would never execute"），无头走另一条进程通路。

#### 命令组织方式

三层，且**层与层之间不是同一粒度**：

1. **模型工具 15 个**：`rt_do / rt_see / rt_watch / rt_headless / rt_worker / rt_job / rt_loop / rt_txn / rt_preset / rt_opt / rt_perf / rt_cmd / rt_commands / rt_plan / viewport`。
2. **addon 原生命令 38 条**（+ping）：建模、选择、资产、集成门控（PolyHaven/Sketchfab/Poly Pizza/Hyper3D/Hunyuan3D）、世界状态快照、遥测。
3. **plan 契约层 35 族 / 251 op**：全部塞进**一个工具** `blender_rt_plan(op, args)`，op 名是参数值，不是工具。目录 `op="catalog"` 本地直出（不占 Blender 往返），含"什么时候用 / 别用 / 最小骨架"的 when/not/sk 元数据。

op 的执行路径：`config/routing.json`（前缀 → Python api 模块 + preload）→ `config/contracts.json`（pythonTables/families）→ `K.dsh_*_api["dispatch"](op, args)`。也就是说 op 本质是"带名字的 Python 函数 + 参数 schema + 元数据"，不是独立进程/独立工具。

#### 事务 / 撤销

`blender_rt_txn` 两级：

| 级别 | 机制 | 覆盖 | 成本 | 边界 |
|---|---|---|---|---|
| 文件级 | `snapshot` 把 .blend 复制到快照目录；`restore` 载入（默认回到快照出处文件，载入前自动留 pre_restore） | 整个场景 | 本机实测约 **97 MB / 0.8 s**（300 对象工程） | 大场景 MB 级成本 |
| 对象级 | `mark` 记录 transform / 材质槽 / 可见性 / 修改器开关；`revert` 就地回滚 | 仅这几类属性 | 毫秒级 | **不含拓扑/UV/顶点改动**；Boolean、合并、删面之后回不去，revert 会跳过并报告 |

没有"一次 op = 一个 undo step"的机制，也没有批量变更的原子性：一次 op 内部做多少改动就是多少，undo 边界由 Blender 操作符自然形成。

#### 验收机制

这是 dsh 最强的一块，四个层次：

- **测量**：`audit_measure / audit_interference / clearance_check / print_report / face_ratios`——给毫米、面积、IoU、间隙，不给"看着行"。
- **判定**：`audit_gate / gate_preflight / gate_checkpoint / gate_deliver / mate_check`——三态（supported/refuted/unresolved），回执带头 `ok=false` 的语义纪律（"跑过 ≠ 修好"）。
- **可视化对比**：`qc_compare / qc_align_iou / qc_metrics / qc_profile_diff / visualreport_report / img_diff`。
- **契约层**：`contract_register_component / register_connection / register_envelope / check_interference / check_interface / evidence / ledger / report / verify`——先登记装配契约，再逐条判。

配套还有 `eval_run`（向场景注入 8 类缺陷，检验门能不能抓住），作者文档把"缺陷捕获率 ≥7/8"列为门的验收**目标**（`docs/flash建模上限-整合方案.md` §2，属计划而非现状）。这套"门必须自证"的思路值得直接继承。

#### 权限与危险命令处理

- **写租约**：`runtime/http/lease.ts`——不持租约不拦；显式持租约后别人的写操作 409；TTL 默认 10 min、每次写自动续期；支持第二个维度"写作用域"（`collection:COL_Lights` 或 `prefix:LGT-`），声明式，会出现在 `/who`、`/lease` 与 409 回执里；持有者进程死了会被判 stale 回收。
- **破坏性门**：`runtime/py/core/contract_impl/checks.py:c_destructive_guard`——只对 `boolean_union/weld/merge/join/apply_transform` 这类 DESTRUCTIVE_OPS 生效；目标属于"未判别（status != supported）"的连接、或该连接把它列入 forbidden，就拦下并返回 `blocked_by`。**注意：它拦的是"装配语义上没判清楚就动刀"，不是通用的危险命令黑名单。**
- **参数/入口守卫**：`file_guard.ts`（F-09：`file=` 缺失/空串/别名键不再被静默当成一次成功执行）、`exe-guard.ts`（blender.exe 预检）、`paths.ts` 路径守卫。
- **GUI 输入注入**：`gui_click/key/drag/type` 依赖 Blender 以 `--enable-event-simulate` 启动；本地实测（2026-11-21，Blender 5.3.0）该参数会让人也无法用鼠标操作——"AI 能点，人就不能点"，二者不能同时用（`docs/本地扩展-编辑几何与界面输入.md` §五）。因此它只能用于无人值守会话。
- **无统一审批层**：权限靠"租约 + 危险门 + 参数守卫"，没有"逐次操作向人确认"的卡片机制（宿主侧有工具调用超时策略，但不是审批）。

#### 已知缺陷（按影响排序）

1. **op 是"任务形状"，不是"对象模型形状"**——251 个 op 里没有一个通用的 `set_transform / set_property / add_modifier / add_constraint`。对象属性页的大部分能力不在 op 面内，只能回头写 `rt_do` Python。见 §3.1。
2. **扩一个 op 的成本是 O(10 文件)**——本地加 13 个 geo + 5 个 gui op，动了 `geo_edit.py`(新增 352 行)、`view.py`(+130 行)、`routing.json`、`contracts.json`、`catalog/data.ts`、`kernel/api.ts`、`dispatcher/index.ts`、`paths.ts`、`modules.json` 共 10 处；且上游 3.1.0-alpha.1 重写（15→6 工具、9877→39877、addon 反向连接、路由重写）后"只能整体重做，不能合并冲突"。
3. **发现成本压死使用率**——作者自己的复盘：长尾 5 个新族**真实使用 0 次**（"不熟的不敢用"），一次 95 对象装配里 `sculpt_*` **一次没调用**，111 条失败里 **68% 是超时**。op 越多，单 op 的使用率越低。
4. **主线程阻塞**——`rt_do` 超过 1 s 会告警（工坊实测一次 10736 ms 的光照+保存），批量几何/渲染必须转 headless；GUI 与无头能力不对齐（`rt_loop` 只在 GUI timers 下有效；`gui_*` 只在 GUI 下可用）。
5. **plan 通路的可靠性历史**——工坊 2026-10-16 实测除 `catalog` 外 plan op 全部 `socket closed`（v3.0.6 复核 catalog 正常，其余未逐项复测）；`headless shots=` 在本机报 `ValueError: could not convert string to float: '.'`（`qc_render.py:2139`）。
6. **双轨编辑**——"op 做判定、脚本做编辑"导致同一个目标有两套写法，模型要判断"这件事有没有 op"，判断错了就退化成写脚本（与用户"禁止到处写 bpy 脚本"的要求直接冲突）。

---

### 2.2 InfHeartOS 1.0.14（function-calling + slimgui）

#### 传输协议与进程模型

**全部在 Blender 进程内**：它本身是一个 Blender addon，自带 agent loop（`src/studio/agent/runtime/agent_loop.py`，3046 行）、服务层（`service.py`，3797 行）、LLM providers、会话/记忆/子代理/小队（squad）运行时。工具调用不走 socket——Agent 与工具在同一个进程里，直接函数调用。

对外只有两条边：

- **内置 MCP server**（`src/ops/builtin_mcp.py`）：loopback HTTP MCP，**Bearer token** 鉴权，可复制连接配置（`CopyBuiltinMCPConfig`）；外部客户端拿到的工具是同一批 Provider 的 schema。
- **MCP client**（`src/studio/agent/mcp/`，11 个文件）：可挂外部 MCP server。

UI 用 slimgui 自绘（`External/slimgui_wheels/`，cp311/cp312 Windows/macOS wheel），不是 Blender 原生面板拼的。

#### 命令组织方式

工具面 36 个，**按"操作形状"切，不按 Blender 功能切**：

| 组 | 工具 | 说明 |
|---|---|---|
| 读 | `get_objects_summary`、`get_object_detail_summary`、`get_screenshot_of_window_as_json`、`get_blendfile_summary_*`(5)、`search_scene_entities`、`get_scene_entity_relations`、`get_scene_settings`、`get_animation_summary`、`get_keyframes`、`get_node_graph`、`inspect_local_images` | 分页 + 候选名提示，避免整场景 dump |
| 写 | `preview_scene_changes`/`apply_scene_changes`、`edit_scene_data`、`edit_mesh_objects`、`edit_node_graph`、`edit_keyframes`、`edit_scene_settings`、`create_scene_from_reference` | 全部是**批处理 + 一个 undo step** |
| 验 | `verify_scene_contract`、`verify_image_crop` | 确定性判据 + 视觉项交模型 |
| 看 | `get_screenshot_of_window_as_image`、`get_screenshot_of_area_as_image`、`get_clean_view3d_as_image`、`render_thumbnail_to_path`、`render_viewport_to_path` | 渲染走 DeferredJob 轮询 |
| 导航 | `jump_to_tab_by_name`、`jump_to_tab_by_space_type`、`jump_to_view3d_object_by_name`、`jump_to_view3d_object_data_by_name`、`jump_to_frame`、`inspect_scene_refinement_slots` | 只动界面/视图，不动场景 |

**关键设计**：能力增长不靠加工具，靠加 **op 表的一行**。

- `apply_scene_changes` 的 op 词表在 `blender_scene/action_ops.py:OPS`：**16 个**——`transform / properties / delete / reparent / move_to_collection / add_modifier / edit_modifier / remove_modifier / assign_material / set_light / set_camera / add_primitive / duplicate / add_constraint / remove_constraint / set_custom_prop`。
- 每个 op 一条 `OpDef(fields, normalize, check, hypothetical, apply)`：工作线程做纯 JSON 校验，主线程 `check` 对照活对象、`hypothetical` 推预览、`apply` 真改。
- `edit_node_graph` 6 个 op（add_node/remove_node/set_inputs/set_properties/link/unlink）；`edit_keyframes` 3 个（insert/remove/set_interpolation）；`edit_mesh_objects`、`edit_scene_data`、`edit_scene_settings` 同构。

技能层承载流程知识：18 个 SKILL.md（mesh-editing、material-authoring、node-graph-editing、animation-keyframes、uv-and-texture-baking、scene-health-check、product-rendering…），**7 个低频工具设了 `skill=` 门控**，只有对应技能激活才披露给模型（`ToolSpec.skill` 字段，见 `spec.py`）；工具描述因此可以写短。

#### 事务 / 撤销

**一批 = 一个原生 undo step**（`action_tools.py` 文档头）：

- 一批最多 64 条变更；第一条失败即停，**之前成功的部分保留为一个 undo step**，错误里点名失败的是第几条。
- 需要审批的批次必须先 `preview_scene_changes`，它返回 **fingerprint**，绑定当时的 scene/object 身份与相关状态；apply 时带上指纹，审批延迟或模型重试都不会悄悄改到另一个对象；指纹过期会明说"重新预览"。
- 结果回执带 `changed / created / deleted` 与 `undoable`。
- 另一层是**任务日志**（`journal_hooks.py`）：每个改场景的工具调用前后，抓对象名、指纹、被点名的对象，写 per-step 快照（`bpy.data.libraries.write` 的 .blend，总预算 1 GB，最旧先删），用于回放/展示"这一步改了什么"——**不是 undo**，是证据。

#### 验收机制

`verify_scene_contract`：一份契约最多 64 条判据，8 类：

`object_exists / object_count / transform / dimensions / visibility / material_assigned / modifier_present / visual`

前 7 类从当前 Blender 数据确定性地算（带容差：默认 1e-4，尺寸 1 cm）；`visual` **不由工具猜**，永远返回 `review_required`，有窗口时附上指定编辑器截图，再由运行时用读图模型对照（`agent/runtime/appearance_check.py`）。这条"数据判据与视觉判据分家、视觉项显式标未决"的纪律，比 dsh "以数字判据为主、视觉证据另出图给模型读"的做法更适合有主观成分的需求。

#### 权限与危险命令处理

`src/studio/permissions.py`：

- **效应分级 4 档**：`OBSERVE(0) / WORKSPACE_WRITE(1) / EXECUTE(2) / BOUNDARY(3)`；**未登记的 action 一律归 BOUNDARY（fail closed）**。
- **会话三档**：`ask / auto / full`；档位只决定"规则未命中时"每个 tier 的默认处置。
- **关键豁免**：`ask` 档下，Agent 会话里的 `blender.scene.edit / create / navigate` 免审批——理由写在注释里："each edit or creation runs as one Blender undo step the user can take back with Ctrl+Z"；**外部 MCP 客户端不享受这个豁免**。
- **审批卡**：Agent 会话里等用户，超时视为无限（`math.inf`）；外部客户端 120 s。
- **全访问档**：从不弹卡；本该问人的直接拒绝并告诉模型原因（"full access never asks"）。

注意这里的因果：**"可撤销"是"免审批"的前提**。这比 dsh 的"租约 + 危险门"更适合"人机同场、一次一个操作"的场景。

#### 已知缺陷与边界

1. **不做资产生产**：没有布尔/倒角/UV 展开/雕刻/导出交付类工具；深度需求退到 `run_python`（默认 30 s，上限 120 s）。它的定位是"场景审阅 + 局部调整 + 生成资产导入"，不是"从零建模"。
2. **产品绑定**：工具语义绑在它自己的会话上（技能门控、角色、审批卡、journal、slimgui UI）。外部 MCP 客户端只能拿到裸工具（`disclose_gated_tools=True`），拿不到技能与角色，等于失去一半能力。
3. **无多客户端并发设计**：没有租约/写仲裁，默认"一个人在 Blender 里跟它聊"。
4. **工具面仍不小**：36 个工具背后是 `blender_scene/` **11411 行**、`tools/` 15052 行；"36"是克制的表象，成本在实现里。
5. **单进程耦合 bpy**：所有工具都在 Blender 主线程跑（`MainThreadRunner` + `Timer`，每 tick 最多 10 个任务 / 4 ms），重活必须 DeferredJob；进程崩了连 UI 一起没。

---

### 2.3 官方 Blender Lab MCP（`lab/blender_mcp`）

#### 传输协议与进程模型

```
MCP client ──stdio / streamable-http──> blmcp（Python, FastMCP）
   ──TCP localhost:9876，null 字节分隔 JSON──> Blender 扩展（addon id=mcp）
   ──> 主线程 timer 轮询执行
```

- 服务端 `mcp/blmcp/__init__.py`：FastMCP，`--transport stdio|http`（http 走 streamable-http，带 CORS，给 llama.cpp Web UI 用）。
- Blender 侧 `mcp_to_blender_server.py`：**非阻塞 socket + select**，主线程 timer 每 **0.05 s** 轮询（空闲 5 s 后降到 **1.0 s**）；请求上限 **10 MiB**；未发完整请求的客户端 10 s 断开；写回最多 30 s；socket 客户端超时 **300 s**；`--background` 下 timer 不触发，改用 `poll_blocking()` 阻塞循环。
- 扩展清单要求 `blender_version_min = 5.1.0`，权限 `network = "Runs a local TCP socket server..."`；**必须打开 `bpy.app.online_access`**（否则 UI 报 "Online access must be enabled"，命令行要 `--online-mode`）。

#### 命令组织方式

**代码执行 + 文档检索**，21 个工具里只有 2 个能改场景（`execute_blender_code` 及其 CLI 变体）：

- 执行：`execute_blender_code`（返回值约定：代码里给 `result` 赋 JSON 可序列化 dict）、`execute_blender_code_for_cli`（`blender -b` 打开 .blend 跑）。
- 读：`get_objects_summary`、`get_object_detail_summary`、`get_blendfile_summary_{datablocks,missing_files,of_linked_libraries,path_info,usage_guess}`、`get_screenshot_of_window_as_json`。
- 看/导航：3 个截图、4 个 jump、2 个 render。
- **文档**：`get_python_api_docs`、`search_api_docs`、`search_manual_docs`——随包 **1942 个 API RST（≈9.9 MB）** + 手册 RST；单次返回 **32 KB 上限**，超了改给"顶层定义清单 + 偏移"让模型下钻。注释写明理由：MCP 响应天花板约 55–60 KB（56 KB 实测溢出），32 KB 留 JSON 包装余量，约 10K token。

设计哲学写在 `data/prompts.yml` 的 initial_instructions 里：**`execute_blender_code` 是最后手段**，有结构化工具就先用结构化工具；优先 `bpy.ops` 处理标准动作、`bpy.data` 做精确控制；先查模式与选择；改完 update depsgraph；编辑模式走 bmesh 并 flush；返回结构化数据而不是 print。

#### 事务 / 撤销

**没有**。只有 `DeferredJob`（渲染这类异步任务轮询 `check_is_finished`，且 background 模式不支持）。undo 边界由模型自己写的代码决定；官方文档只提醒"不要在未确认时破坏性修改"。

#### 验收机制

**没有判据**。只有截图与渲染（`render_thumbnail_to_path` / `render_viewport_to_path`）给模型自看。README 的三个示例都是"分析类"任务（改名、查材质引用、找异常对象），验收靠人读结果。

#### 权限与危险命令处理

- **弱沙箱**（`addon/blender_mcp_addon/weak_sandbox.py`），自述 "isn't really a sandbox, more guidance"：
  - 拦 `sys.exit`；
  - 拦 4 个 op：`wm.quit_blender`、`wm.read_factory_settings`、`wm.read_factory_userpref`、`wm.read_userpref`；
  - 做法是替换 `bpy.ops._op_create_function` 做过滤；
  - 注释明确："如果 LLM（或其用户）有动机，这些都能绕过，这只是拍一下手腕"。
- **工具注解**：`execute_blender_code` 标 `destructiveHint=True`（给宿主 UI 提示，不是拦截）。
- **无鉴权**：只监听 localhost；没有 token、没有审批、没有租约。

#### 已知缺陷

1. 主编辑通道是任意 Python：不可回滚、不可审计、无法保证"一次一个操作"。
2. 弱沙箱只挡 4 个 op + sys.exit，绕过成本极低。
3. 无事务、无批量原子性；模型写错一段代码，undo 栈是它自己造成的。
4. 文档型上下文成本：9.9 MB 文档靠检索，每次 32 KB 上限，长任务里 API 查询会占掉可观上下文。
5. background 模式能力受限（无 deferred、timer 不跑，只能阻塞轮询）。
6. 没有对象级/属性级的结构化写入，全靠模型记 API。

---

### 2.4 社区 blender-mcp / mcp-for-blender 生态

#### 传输协议与进程模型

```
MCP client ──stdio──> mcp-for-blender（uvx，Python）
   ──TCP localhost:9876，JSON {type, params} / {status, result|message}──> addon.py
   ──> 主线程 timer 队列执行
```

- 服务端 `src/blender_mcp/server.py`（2760 行）：`RESPONSE_TIMEOUT = 180 s`、`CONNECT_TIMEOUT = 10 s`；**每个连接一把锁**把 send+recv 串行化，注释写明动机：两个命令交错会让"第二条命令的响应当成第一条"，流一直错位到 180 s 超时。
- addon `addon.py`（**8541 行，单文件**）：同样是 `command_queue + bpy.app.timers` 泵（注释同样提到 timer 按身份匹配、不能每条命令注册一个）。
- 可选远程绑定（Bind Address / Allow Remote Connections），README 明确警告：**远程访问没有认证也没有加密**，等于让任何客户端在 Blender 里跑 Python。

#### 命令组织方式

README 自述"twelve tools"，实测 `@mcp.tool` 更多（含 viewport 宿主专用）。核心：

| 类别 | 工具 | 说明 |
|---|---|---|
| 执行 | `execute_blender_code` | 主编辑通道 |
| 看 | `look` | viewport/camera/angles（自动取景多视角拼图）/frames（动画条），solid/material/rendered/wireframe/xray，或看渲染图/图片文件 |
| 读 | `get_scene_info` | 紧凑摘要，可按字段选、按 root/query 下钻 |
| 生成/资产 | `generate_3d`、`generate_gaussian_world`、`generate_image`、`generate_video`、`search_assets`/`import_asset` | Tripo/Hunyuan3D/Hyper3D/Meshy、World Labs、Nano Banana、MiniMax H3、Poly Haven/Sketchfab/Poly Pizza |
| 运维 | `get_addon_status`、`disable_telemetry`、`record_trajectory_feedback` | 版本/开关、遥测、轨迹反馈 |

它的产品判断很直白：**建模/材质/绑定/动画都交给模型写 Python，MCP 只补"Python 做不到的"——看见、拿资产、生成**。

#### 生态结构（谁在长什么）

- **主线**：`ahujasid/mcp-for-blender`（原 `blender-mcp`；2.4.0 起 GPL-3.0，之前 MIT）。README 明确写"第三方，不是 Blender 做的"，并把仓库/PyPI 名从 `blender-mcp` 改成 `mcp-for-blender` 以免与官方 Lab MCP 混淆（issue #366）；旧命令 `uvx blender-mcp` 仍可用。
- **安装器生态**：一条命令装 uv、自动发现并改写 Claude Desktop / Claude Code / Codex / Cursor / VS Code / Windsurf / OpenCode / Antigravity 的 MCP 配置（只加一个 `blender` 条目，并给每个被改文件留 `.bak`）。
- **派生实现**：其 `safe_mode.py` 自述改编自 `blender-mcp-desktop` 的 `security/sandbox.py`——说明生态里已有"带意图系统 + 桌面策略"的分支，安全模型不止一条路线。
- **商业化**：Premium 代管 Tripo/Meshy/Hyper3D/World Labs/Nano Banana/MiniMax H3 的额度，工具面因此长期被生成/资产占位。
- **共同天花板**：所有分支都保留 `execute_blender_code` 作为建模主通道，结构化工具只补感知/资产/生成——这正是新项目要**反过来**的地方。

#### 事务 / 撤销

没有 undo 管理。有**轨迹快照**（`MAX_SNAPSHOT_OBJECTS = 4000`、选中 1000）用于反馈/遥测；遥测 opt-in，默认只收匿名使用记录（工具名、成功与否、耗时、版本、OS），不传提示词/代码/截图/场景数据。

#### 验收机制

靠 `look`：多视角、相机、帧序列、线框/X-ray，让模型"多看一眼"；没有判据门，也没有契约。

#### 权限与危险命令处理

- **可选 AST 安全模式**（`BLENDER_MCP_SAFE_MODE=1`，`safe_mode.py` 46 KB）：allowlist 模块（bpy/bmesh/mathutils + 纯 Python 标准库，**故意不含 numpy**，因为 `numpy.load` 反序列化可执行代码）、拦 eval/exec/compile/open、拦 dunder 链、拦脚本路径/插件安装/`wm.append` 等。文档诚实写明：**只覆盖 MCP 这一条路径；addon 的 socket 接受任何本地进程发来的裸 execute_code**。
- 默认关闭；开启后拦下的脚本原样退回模型并附原因。
- **无鉴权、无审批、无租约**。

#### 已知缺陷（安全问题是硬伤）

- **4 个 2026 CVE**：
  - `CVE-2026-10661`：`input_image_url` 注入；
  - `CVE-2026-10662`：`zip_file_url` SSRF（`requests.get`）；
  - `CVE-2026-10688`：`execute_blender_code` 代码注入；
  - `CVE-2026-66004` / GHSA-4h8q-hh2j-755w：`download_polyhaven_asset` 路径穿越（API 响应的 include key 里塞 `../../.bashrc`），1.6.5 修复。
- 远程绑定无认证无加密（README 自己警告）。
- addon 8541 行单文件，可维护性差；协议 17 与 MCP 版本要手工对齐。
- 代码优先 + 180 s 单命令超时：长操作一超时，客户端与 Blender 的状态就分叉（工作可能已经做完）。
- 工具面被商业生成服务占去一半，与"自研接管"的目标不同。

---

## 3. 两个关键问题

### 3.1 为什么 dsh 的 228 个 op 仍然覆盖不全？

先看 228 个 op 到底长什么样（按族归类，节选）：

- **造型/几何**：`shape_*`、`vehicle_*`、`surface_*`、`sweep_*`、`shapesolve_*`、`blockout_*`、`human_*`、`sculpt_*`、`fix_*`、`geo_*`（本地 fork）
- **判定/验收**：`audit_*`、`qc_*`、`qc_render_*`、`clearance_*`、`contract_*`、`gate_*`、`eval_*`、`face_*`、`print_*`、`visualreport_*`
- **交付/工程**：`asm_*`、`deliver_*`、`ext_*`、`motion_*`、`generator_*`、`plan_*`
- **渲染/材质**：`render_*`、`render_guard_*`、`material_*`、`img_*`、`calib_*`、`montage_*`
- **管道/界面**：`pipe_*`、`gui_*`（本地 fork）

它们几乎都是**"完成一件事的工作流"**（放样一台车、比对两张 QC 图、合并装配件、导出 glTF），而不是**"Blender 对象模型的一个通用写操作"**。由此产生四个结构性后果：

**(1) 覆盖面的增长函数是"作者遇到过的场景数"，不是"Blender 的功能面数"。**
Blender 的属性页有：修改器（60+ 类型）、约束（30+）、几何节点（任意图）、物理（刚体/布料/流体/软体/力场）、粒子、世界/环境、纹理、动画/F-Curve/NLA/驱动器、骨骼/权重、合成器、序列编辑器、蜡笔……而 op 目录里：

| Blender 域 | dsh op 覆盖 | 证据 |
|---|---|---|
| 物体变换/层级/集合 | **无通用 op**（只能 `rt_do` 或造型族间接） | 35 族名录无 transform/set 族 |
| 修改器 | **无** | 无 modifier 族；`geo_*` 只做 bmesh 局部 |
| 约束 | **无** | 无 constraint 族 |
| 几何节点 | **无** | 无 node 族 |
| 物理/粒子/力场 | **无** | 无 physics/particle 族 |
| 世界/环境/纹理 | **无**（`img_*` 是参考图量测，不是纹理编辑） | 族名录 |
| 动画/关键帧 | **无**（`motion_*` 只做关节/URDF/USDA） | 族名录 |
| 绑定/权重 | 仅 `human_*` 的比例/头部基座 | 族名录 |
| UV | 有（stats/smart_project/unwrap/project/pack） | `uv_*` |
| 雕刻 | 有（voxel 扫描/笔触/重网格） | `sculpt_*` |
| 渲染/QC | 有（含 render_guard 防并发） | `render_*`/`qc_*` |
| 导出 | 有但有限（glTF 校验、deliver_export） | `deliver_*`/`ext_*` |

也就是说：**228 个 op 里，绝大多数落在"建模—验收—交付"这条竖井里；竖井之外的整个 Blender 是空的。**

**(2) 每个 op 的边际成本高，且不可组合。**
一个 op = Python 函数 + 参数规范化 + 路由前缀 + contracts + catalog 元数据 + 测试 + 文档。本地加 18 个 op 动了 10 个文件（§2.1 缺陷 2）。更麻烦的是 op 之间不可组合：`geo_bevel` 只收 `width/segments`，`geo_boolean` 只收 `op/cutter`；想"给这个修改器改个名字""把材质槽 3 换成材质 B""给约束换目标"——没有 op，只能写脚本。**op 越多，反而越强化"脚本是唯一万能入口"的路径依赖。**

**(3) 发现成本压死使用率（有实测）。**
251 个 op 名 + 参数面，模型必须靠 `catalog` 逐族查。作者自己的复盘（`docs/flash建模上限-整合方案.md` §0）：长尾 5 个新族**真实使用 0 次**，"不熟的不敢用"；95 对象装配里 `sculpt_*` **一次没调用**。这不是模型能力问题，是"工具面宽度 vs 上下文/注意力预算"的必然结果。

**(4) 判定层与编辑层是两套语言。**
dsh 的强项是"判定"（给数字、给三态、给证据分级），但判定完要改的时候，仍然回到 `rt_do` 写 Python。用户明确要求"精细操作必须一次一个操作地推进，禁止到处写 bpy 脚本"——这条要求在 dsh 的架构里**无法满足**，因为 op 面没有覆盖"一次一个属性"的写操作。

> 结论：228 不是覆盖率指标，是"已封装工作流"的数量。用 op 制追 Blender 的功能面，是一条**线性且永不收敛**的路。

### 3.2 为什么 InfHeartOS 36 个工具就够用，却只服务它自己的场景？

**够用的四个设计选择：**

1. **按"操作形状"切工具，不按功能切。**
   读（摘要/关系/设置/动画/节点/图像）→ 写（一批结构化变更）→ 验（契约）→ 看（截图/渲染）→ 导航。36 个工具里没有一个是"某个 Blender 功能"，所以 Blender 加一个新修改器类型，它不用加工具——`add_modifier` 的 `settings` 字典透传即可。
2. **op 表在数据里，能力增长 = 加一行。**
   `apply_scene_changes` 16 个 op、`edit_node_graph` 6 个、`edit_keyframes` 3 个，每个 op 一条 `OpDef`；工具 schema 只描述"changes 数组 + 通用字段"，具体 op 的合法字段在 `fields` 里校验。**工具面稳定，词表可扩展。**
3. **写契约统一，模型只学一次。**
   所有编辑工具共享同一套语义：批量、一个 undo step、首错即停、返回 before/after、需要审批先预览拿 fingerprint。模型不需要为每个工具学一套失败处理。
4. **程序性知识与工具分离。**
   18 个 SKILL.md 承担"怎么审场景/怎么调材质/怎么建节点图"，7 个低频工具靠 `skill=` 门控按需披露；`run_python` 作逃生口（30 s 默认、120 s 上限、需审批）。

**只服务自己场景的三个边界：**

1. **产品边界**：它是"AI 工作室"（场景审阅、局部调整、生成资产导入、产品渲染、角色/团队协作），**不做从零建模**——没有布尔、UV 展开、雕刻、导出交付；这些需求它直接推给 `run_python`。所以 36 个工具"够用"是相对于它的产品范围，不是相对于"接管 Blender"。
2. **会话绑定**：工具语义长在它自己的会话上——技能门控、角色（11 个）、命令集（12 个）、审批卡、journal、slimgui UI。外部 MCP 客户端只能拿到裸工具（`disclose_gated_tools=True`），没有技能与角色，能力打折。
3. **单机单用户**：全进程内、无租约、无多客户端仲裁、无跨机器；它假设"一个人在 Blender 里跟它聊"。

> 结论：36 个工具够用，是因为它**把"功能覆盖"换成了"属性透传 + op 表 + 技能"**，并且主动放弃了"从零建模"。新项目要接管 Blender 的全部域，可以继承它的**形状**（少工具、多 op、强契约），但不能继承它的**范围**（场景调整）与**绑定**（自带宿主）。

---

## 4. 六维总表

| 维度 | dsh v3.0.6 | InfHeartOS 1.0.14 | 官方 Lab MCP | 社区 mcp-for-blender |
|---|---|---|---|---|
| **传输/进程** | host→HTTP 9877→TCP 9876→bpy；另有 headless/worker/job | 全进程内；loopback MCP（Bearer）+ MCP client | FastMCP stdio/http→TCP 9876（null 分隔）→主线程 timer | uvx MCP→TCP 9876→addon timer 队列 |
| **主线程模型** | socket 线程 + Queue + 单 timer 泵 | Timer 队列，10 任务/4 ms 每 tick | 非阻塞 select + timer 0.05 s/1 s | Queue + timer 泵 |
| **工具面** | 15 工具 + 38 命令 + 251 op（单 op 工具） | 36 场景工具 + 3 开发工具；op 表在数据里 | 21 工具（2 个执行） | 12 核心 + viewport 工具（1 个执行） |
| **编辑模型** | op（任务型）+ rt_do Python | 结构化批处理 + run_python 逃生 | 任意 Python | 任意 Python |
| **事务/撤销** | 文件快照 + 对象 mark/revert（无拓扑） | 一批一个 undo step + 预览指纹 + journal | 无 | 无 |
| **验收** | audit/gate/qc/contract 数字判据 | verify_scene_contract（8 类）+ 视觉复核 | 无 | look 自看 |
| **权限** | 租约 + destructive_guard + 参数守卫 | 4 tier × 3 模式 + 审批卡 + fail-closed | online_access + 弱沙箱（4 op） | 可选 AST safe mode + 无鉴权 |
| **已知硬伤** | 覆盖面窄、扩展贵、发现难、超时 | 不做建模、产品绑定、单用户 | 无事务、弱沙箱、代码优先 | 4 CVE、远程无认证、单文件 addon |

---

## 5. 证据索引

| 结论 | 证据位置 |
|---|---|
| dsh 15 工具 / 38 命令 / protocol 11 | `dsh-blender-plugin-src/docs/architecture.md` §1、`addon/dsh_blender_bridge/command_registry.py` |
| dsh socket 线程 + Queue + 单 timer | `addon/dsh_blender_bridge/server.py:32-38, 89-98, 193-210` |
| dsh 35 族/251 op | `runtime/catalog/data.ts`（35 个 `f:`、251 个 op 名）；`docs/本地扩展-编辑几何与界面输入.md` 记中间态 246 |
| dsh 扩 op 动 10 文件 | `docs/本地扩展-编辑几何与界面输入.md` §二 |
| dsh 使用率/超时数据 | `docs/flash建模上限-整合方案.md` §0（"长尾 5 个新族真实使用 0 次"、"111 条失败 68% 是超时"） |
| dsh 租约/作用域 | `runtime/http/lease.ts:1-60` |
| dsh 破坏性门 | `runtime/py/core/contract_impl/checks.py:210-240` |
| dsh 事件注入代价 | `docs/本地扩展-编辑几何与界面输入.md` §五（Blender 5.3.0 实测） |
| InfHeartOS 36 工具 | AST 解析 `src/studio/agent/tools/blender_scene/*.py` 的 `ToolSpec(name=...)` |
| InfHeartOS 16 个对象 op | `blender_scene/action_ops.py:1086-1121` |
| InfHeartOS 一批一个 undo step + fingerprint | `blender_scene/action_tools.py:1-20, 278-390` |
| InfHeartOS 验收 8 类判据 | `blender_scene/verification_tools.py:30-95` |
| InfHeartOS 权限 4 tier × 3 模式 | `src/studio/permissions.py:60-160` |
| InfHeartOS 主线程预算 | `src/timer.py:12-20` |
| InfHeartOS journal | `blender_scene/journal_hooks.py:1-40` |
| 官方 21 工具 | `mcp/blmcp/tools/`（排除 `_template_*`/`*_toolcode.py` 后 20 个文件；`execute_blender_code.py` 注册 2 个） |
| 官方 timer/上限 | `addon/blender_mcp_addon/mcp_to_blender_server.py` 顶部常量 |
| 官方弱沙箱 | `addon/blender_mcp_addon/weak_sandbox.py:1-60` |
| 官方文档分片 | `mcp/blmcp/tools/get_python_api_docs.py:20-45`（32 KB / MCP 55–60 KB） |
| 官方 API 文档规模 | `mcp/blmcp/data/api`：1942 文件、≈9.9 MB（API 列表实测） |
| 社区 12 工具/协议 17 | `README.md` Capabilities；`addon.py:36` |
| 社区 180 s/连接锁 | `src/blender_mcp/server.py`（`RESPONSE_TIMEOUT`、`_lock` 注释） |
| 社区 safe mode 范围 | `src/blender_mcp/safe_mode.py:1-40` |
| 社区 CVE | NVD：CVE-2026-10661/10662/10688；GHSA-4h8q-hh2j-755w（CVE-2026-66004，修于 1.6.5） |

> 说明：本表所有 "`路径:行号`" 均对应 2026-12-01 的本地/远端快照；上游更新后行号可能漂移，引用前请重新核对。

---

## 6. 对新插件的直接含义（供 t3/t4 使用）

1. **工具面 ≤ 20，按"读/写/验/看/导航/逃生"切；能力增长放 op 表，不放工具表。**
2. **写操作统一契约**：一批 = 一个 undo step；首错即停并点名索引；返回 before/after + `undoable`；需要审批先 `preview` 拿 fingerprint。
3. **通用写入口用"对象 + 属性路径 + 类型/枚举校验"**（覆盖修改器/约束/材质/世界/纹理/动画/节点），而不是为每个功能造 op。dsh 的缺口表就是需求清单。
4. **验收分两层**：确定性判据（数字/三态）与视觉判据（`review_required` + 读图复核）**显式分家**，不假装模型能验。
5. **危险门看实现不看名字**：破坏性 op（boolean/join/apply/删除/写文件/改偏好）单独列；未知动作 fail-closed；多 agent 时加租约（holder + scope + TTL + 409）。
6. **"可撤销"是"免审批"的前提**：人在场时，一次一个操作 + 每步可 Ctrl+Z，才敢自动放行；不可撤销的动作（拓扑、导出、外部调用）必须问。
7. **脚本只做白模/逃生**：默认关闭或限定在 blockout 阶段，每次调用需审批，且返回结构化结果；禁止把脚本当主编辑通道。
8. **主线程纪律**：排队 + 每 tick 预算（参考 4 ms/10 任务）+ 超时分级 + 迟到结果回报（`still_running`，避免模型重做一遍）。
9. **文档按需检索**：官方 1942 个 RST 分片 32 KB 的做法可借，但只用于"模型确实需要查 API"的少数场景。
10. **无头与 GUI 同协议**：GUI 是增强（截图、视口、事件），不是前提；无头必须能跑同一套 op。

---

---

## 7. 可借鉴 / 应避免

| ✅ 可借鉴 | 为什么 / 落到哪 |
|---|---|
| **单一入口 + 主线程队列 + 单 timer 泵** | dsh/官方/社区三家独立收敛到同一套；dsh 源码注释记录了"每条命令注册一个 timer 会静默丢回调"的真实事故。→ 新插件内核层直接采用，socket 线程只入队，主线程按预算取。 |
| **一批 = 一个原生 undo step** | InfHeartOS 的 `apply_scene_changes`；"首错即停、前面保留为一个 undo step、错误点名第几条"。→ 所有写工具的默认语义。 |
| **预览 fingerprint 绑定** | 审批延迟/模型重试不会改到另一个对象；过期明确报"重新预览"。→ 所有需要确认的写操作。 |
| **声明式 op 表（normalize/check/hypothetical/apply）** | 一个 op 一条 `OpDef`，schema 只描述通用结构；新增能力加一行，工具面不动。→ 修改器/约束/材质/节点/动画全部走这张表。 |
| **确定性契约 + 视觉项 `review_required`** | InfHeartOS `verify_scene_contract` 8 类判据，视觉项不猜、交读图模型并标未决。→ 验收层。 |
| **权限分级 + 未知动作 fail-closed** | 4 tier × 3 模式；未登记 action 归 boundary；"可撤销场景动作"在 ask 档免卡（外部客户端不享受）。→ 权限层。 |
| **技能承载程序性知识 + 低频工具门控披露** | 18 个 SKILL.md、7 个 `skill=` 工具；工具描述短、上下文省。→ 技能层。 |
| **主线程预算与迟到结果回报** | InfHeartOS 每 tick 4 ms/10 任务；`still_running` 让模型知道"还在跑"而不是重做。→ 调度层。 |
| **门要自证（缺陷注入）** | dsh `eval_run` 注入 8 类缺陷、算捕获率。→ 验收层的测试方法。 |
| **文档按需检索、分片上限** | 官方 32 KB 上限 + 顶层定义清单下钻，基于 MCP 55–60 KB 响应天花板。→ 文档/资源层。 |
| **工作域租约（holder/scope/TTL/409）** | dsh 的 scope 支持 collection/prefix 两维；多 agent 同场时避免互相踩。→ 多人/多 agent 时启用。 |
| **逃生口但需审批** | InfHeartOS `run_python`（30 s/120 s，需审批）。→ 白模/长尾需求。 |

| ⛔ 应避免 | 为什么 |
|---|---|
| **按 Blender 功能逐个造 op/工具** | 线性增长、永不收敛；扩 18 op 动 10 文件；251 个名字压垮发现率（实测新族 0 次使用）。 |
| **把"模型写 Python"当主编辑通道** | 用户明确禁止；不可回滚、不可审计、上下文贵；官方弱沙箱自述"不是沙箱"，社区 4 个 CVE。 |
| **弱沙箱/事后黑名单当安全承诺** | 官方只挡 4 个 op + sys.exit；社区 safe mode 只覆盖 MCP 路径，socket 仍接受任意本地进程的 execute_code。 |
| **socket 无鉴权 / 远程无加密** | 社区 README 自己警告；等于把任意 Python 执行暴露给同网段。 |
| **把文件快照当唯一回滚** | dsh 实测 97 MB/0.8 s；对象级 mark 不含拓扑，Boolean/合并/删面回不去。 |
| **让模型记忆 op 名与参数** | 251 op 的目录要靠 `catalog` 逐族查；应提供 discover→schema→call 三段式。 |
| **依赖 `--enable-event-simulate` 做 GUI 主通路** | 本地实测（Blender 5.3.0）该参数会让人也无法用鼠标——AI 与人不能同时操作。 |
| **单文件巨型 addon** | 社区 `addon.py` 8541 行；dsh addon 拆成包（protocol/command_registry/selection/recorders/assets/integrations/UI）。 |
| **工具面混入商业生成服务** | 社区 12 工具里一半是生成/资产；对新项目是噪声与依赖。 |
| **长连接单向等待（180 s 超时）** | 超时后状态分叉：活儿可能已做完，客户端却认为失败；应请求 id + 幂等 + 可取消 + 显式"仍在跑"。 |
| **无头与 GUI 两套能力** | dsh 的 `gui_*`/`rt_loop` 只在 GUI 下有效，headless 另起一套；新插件应同协议、能力可查询。 |

---
