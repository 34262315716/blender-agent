# bkit 变更日志

## 0.3.0 · 2026-12-20 · Agent 工具契约与协作可靠性

### 新增

- `bkit_catalog` 可按任务搜索，返回推荐动词、适用场景和调用示例。
- `bkit_focus {"mode":"assembly"}` 支持多零件装配，同一事务可创建多个对象；默认 `precision` 仍保留逐件焦点约束。
- MCP 回执增加 `structuredContent`，分别报告请求、作业、验收状态；能明确恢复操作时附带 `next_call`。

### 修复

- 写请求入队后再次核对实例和文件身份；多实例未锁定时拒绝写入，避免忙碌窗口导致请求转到另一文件。实例发现、MCP 调用和结果回查可共用 `BKIT_TOKEN`。
- 事务预检区分已检查与未检查的内容，并提前拒绝能识别的无效修改器属性。禁止在事务内执行工作流重置等不可可靠回滚的操作。
- `workflow.review` 接受 `gaps: []`；`workflow.check` 执行实际验收判据，后续编辑会使检查失效。

### 升级注意

- `file.save` 只回写当前文件。另存用 `file.save_as`，覆盖已有文件仍需 `overwrite=true`。
- `workflow.check` 要传 `checks`（格式同 `bkit_verify`）；只有 `passed: true` 或文字证据不能通过。
- 桥接调用 `render.still` / `render.animation` 会返回作业状态，由独立 Blender 进程渲染。用 `render.status` 查询终态，用 `render.cancel` 请求取消。`bkit_see` 仍是同步预览。
- 现有会话结束后一起重载 Blender addon 和 MCP 客户端。默认端口仍为 `9878`。

验证：805 项单元测试与 45 个 Blender 5.3 无头脚本通过，包括 MCP 搜索、装配、测量、预览和异步渲染取消。

## 历史开发记录

### 2026-12-16 · 缩放策略：一律用编辑模式缩放

- `transform.set {scale}` 返回带 `warning`：物体模式缩放会改 obj.scale，项目规则是编辑模式用 `mesh.scale` 缩放几何（obj.scale 保持 1）。
- 技能卡更新（mesh-editing / blender-modeler / workflow / _pack-entry / character-modeling / hard-surface / modeling-practice / modifiers）：缩放一律用 `mesh.scale`，不要用 `transform.set {scale}`；已有非 1 缩放才用 `transform.apply scale`。
- 新增 `ScalePolicyTest` 2 项单测。

### 2026-12-16 · mesh.knife 只沿线段切 + mesh.scale 编辑模式缩放

- `mesh.knife` 重写：不再用无限平面切（每段线段会延长成整条直线），改为把折线插入为边网络并用 `face_split_edgenet` 切共面面：开放折线只沿线段切（含拐点、可跨多个共面面），闭合环用两条桥边接到边界切出内面（会留下桥边）。
- 新增 `mesh.scale`：编辑模式式顶点缩放（围绕中心缩放选中顶点，不改 obj.scale）；物体模式缩放仍用 `transform.set {scale}`。
- 新增真机脚本 `tests/blender_knife_quads_check.py`（折线拐点、闭合不规则四边形、多条折线分块、mesh.scale 不改 obj.scale）。

### 2026-12-16 · 技能包与 MCP 描述同步

- `client/bkit_mcp.py` 的 14 个工具描述都写明配套技能 `bkit-kit`（先 skill 加载，再用 bkit_skill 读卡）。
- 新增 `skills/workflow.md` 固定线性建模流程卡（52 张流程卡）；`_pack-entry.md` 计数与路由更新。
- 移植 InfHeartOS 技能内容：`qa-review`（场景体检）、`rendering`（渲染排障）、`material-authoring`（材质诊断）、`uv-workflow`（UV/烘焙）、`blender-modeler`（实时场景底线）；`workflow` 卡含 planning 与 scene-replication 要点。
- 技能包已同步（107 张卡）。

### 2026-12-16 · 编辑结果附带状态摘要

- `bkit_edit` 与 `bkit_txn`（正式执行）的返回值统一带 `state`：当前 `mode`、`focus`、`active`、`workflow`（phase / edit_count / review_every / checked_object，未激活为 null）以及所编辑网格对象的 `verts` / `edges` / `faces` 总数与 `selected` 选中计数（非网格对象只给 name/type）。调用方不用再单独查询就能看到每步结果。

### 2026-12-16 · 编辑模式下默认作用于当前选区

- `mesh.delete` / `mesh.fill` / `mesh.rip` / `mesh.spin` / `mesh.set_skin_vertex` 省略元素参数时默认使用当前选区（编辑模式；没有选区时保持原回退：fill 用边界边、spin/skin 用全部）。`meshx.separate type=SELECTED` 在 EDIT 模式下读取实时面选区。
- 编辑模式 `mesh.select` 兼容 tuple 形态的 bmesh 元素（单元测试假身）；`what=selection` 在编辑模式下 mode 回退读 context.mode。
- 新增真机脚本 `tests/blender_selection_defaults_check.py`（transform/delete/spin/rip/fill/skin/separate 七项选区默认）；单测新增 `EditSelectionDefaultTest` 5 项。

### 2026-12-16 · 工作流门禁、视图控制与编辑模式看见能力

- 新增 `workflow` 域（9 个动词）：`start` / `measure` / `plan` / `review` / `check` / `finish` / `done` / `state` / `reset`，阶段状态机 measure → plan → model → verify → done。
  - 门禁（E_GATE）：workflow 激活后，非 model 阶段拒绝一切编辑；每 `review_every` 次编辑未 `workflow.review` 拒绝下一次编辑；当前焦点物体未 `workflow.check passed=true` 前拒绝释放焦点；激活期间 `bkit_exec` 被拒。
  - 计划是数据：`workflow.plan {parts:[{name, approach?, acceptance?}], review_every?}`，每件做法可不同；`workflow.review {gaps:[...]}` 重置计数；`workflow.check {passed, evidence?}` 记录自检证据。
- 新增 `ui.view`：自由设视角 `direction`（front/back/left/right/top/bottom/iso/iso_back）或 `yaw`/`pitch`，`object` 取景、`location`、`distance`、`perspective`（PERSP/ORTHO）；返回 view_rotation/view_location/view_distance/view_perspective。
- 修复 `ui.jump_to_object` 写 `space.view_location`（SpaceView3D 无此属性）→ 改用 `space.region_3d`；`ui.screenshot` / `bkit_see viewport=true` 的 region override 改选 WINDOW 区域（原取 regions[0]=HEADER）。
- `bkit_query` 新增 `target=object what=selection`：只读返回当前模式、选中点/边/面索引与统计（OBJECT 与 EDIT 模式都可用）。
- 统一「当前选中」语义：`mesh.transform` / `mesh.extrude` / `mesh.inset` / `mesh.bevel` / `mesh.triangulate` 省略元素参数时默认作用于当前选区（无选区时回退全部）。
- `client/bkit_mcp.py`：`bkit_see` 返回的 `result.image` 改为 MCP 原生 image content block（`{type:"image", data, mimeType:"image/png"}`），文本 JSON 去掉 base64；模型可直接看到图片。
- 新增测试：`tests/test_workflow_view.py`（18 项）、`tests/blender_workflow_view_check.py`、`tests/blender_viewport_modes_check.py`（GUI 六模式 OBJECT/EDIT/SCULPT/VERTEX_PAINT/WEIGHT_PAINT/TEXTURE_PAINT 视口快照均返回 PNG）。

### 2026-12-16 · 环线工作流与取景能力

- `meshx.loop_cut` 返回环线索引（ring_verts/ring_edges）；`mesh.transform` 支持 `offset`/`scale` 三轴参数（无需手写矩阵）；`mesh.select` 支持 `box` 局部包围盒选区；`bkit_see` 支持 `objects` 多物体联合取景；object get 返回 mode。
- 焦点锁修复：材质数据块动词（create/duplicate/remove）不再被误拦。

### 2026-12-16 · 单物体聚焦锁与多视角预览

- 新增 `bkit_focus` 工具与 session 焦点状态：object.create 后自动锁定新物体，锁定时编辑其它物体返回 `E_CONFLICT`，`{finish: true}` 释放；`bkit_txn` 一次最多创建一个物体。
- `bkit_see` 新增 `view=angles`：正交多视角拼图（iso/front/right/top 可配），`shading` 支持 solid/clay/material/wireframe/rendered（Workbench）；单格 64..1024，输出 2 列拼图 PNG。

### 2026-12-15 · mesh.knife 连续切割

- 新增 `mesh.knife {face, points | lines}`：在选中的共面区域上按连续折线（`points`）或多条直线（`lines`）切割；起止点可以是面内/边上的任意点，不限于面顶点；每段只切线段真正穿过的共面面片（2D 线段-多边形相交判定），每段用垂直于面平面的平面切。
- 真机 `tests/blender_edit_mode_check.py` 增加 knife 测试（折线 2 段 → 3 面，多条直线，离面点报 E_BAD_ARGS）。

### 2026-12-15 · 编辑模式支持与视口预览

- `mesh.*` / `meshx.*` 与 `vertices` / `faces` / `geometry` / `mesh_quality` / 拓扑查询支持 EDIT 模式：新增 `bkit/mesh_util.py`（`edit_bmesh` / `counts` / `read_mesh`），编辑模式下用 `bmesh.from_edit_mesh` / `update_edit_mesh` 读写，查询用临时快照；不再要求先退出编辑模式。
- `bkit_see viewport=true`（可选 `area`）直接截当前 3D 视口（`screenshot_area`，GUI Blender，不渲染）；无窗口时返回 `E_FORBIDDEN`。
- 单测新增 `tests/test_edit_mode.py`；真机 `tests/blender_edit_mode_check.py` 在 Blender 5.3.0 通过。

### 2026-12-15 · 笔刷与权重绘制（脚本方式）

- `sculpt.brush {brush, center, radius, strength, falloff, delta, normal, iterations}`：命名笔刷（Draw、Clay Strips、Crease、Grab、Inflate、Deflate、Scrape、Dam Standard、Layer、Smooth）映射到现有几何算法。
- `sculpt.stroke {brush, points, radius, strength, ...}`：沿路径逐点应用命名笔刷。
- `data.weight_brush {name, center, radius, weight, strength, falloff}`：球体衰减刷权重（smooth/linear/sphere/root/sharp/constant）。
- `data.weight_smooth` / `weight_normalize` / `weight_clean` / `weight_limit_total`：权重平滑、归一化、清理、限制影响数。
- 动词 269 → 276；单测 753 项通过（新增 5 项 `tests/test_sculpt_weight.py`）；真机 `tests/blender_sculpt_weight_check.py` 在 Blender 5.3.0 通过。

### 2026-12-15 · 能力补齐（技能卡缺口反推）

- io：`export` / `import` 支持 `usd`、`alembic`；`options` 透传导出器参数；`objects` 只导出指定对象。
- world：`world.set {hdri}` 加载环境纹理并连到 Background。
- scene：`view_transform` / `look` / `exposure` / `gamma` / `file_format`；render：`passes` / `denoising` / `file_format`（passes 按 5.3 的 direct/indirect/color 展开）。
- camera：`sensor_width` / `sensor_fit` / `shift_x` / `shift_y` / `dof` / `focus_distance` / `aperture_fstop`。
- animation：`keyframe {interpolation}`、`action_create` / `action_assign` / `action_list`、`driver_add` / `driver_remove` / `driver_list`、`loop_check`。
- data：`color_list` / `color_create` / `color_set` / `color_remove`（顶点色）。
- material：`duplicate {new_name}`；object：`instance {collection}` / `instance_clear`（EMPTY 对象）。
- meshx：`auto_smooth {angle}`、`clear_custom_normals`、`quad {angle}`；physics：`soft_body {object, enabled}`。
- texture：`bake {object, type, margin, use_selected_to_active, cage_extrusion, max_ray_distance, pass_filter}`。
- geometry_nodes：`node_types {pattern}`；modifier 类型新增 CLOTH、SOFT_BODY、DECIMATE、COLLISION、FLUID、DATA_TRANSFER、VOLUME_TO_MESH、SURFACE_DEFORM、WIREFRAME、BUILD、CORRECTIVE_SMOOTH、LAPLACIANSMOOTH、LAPLACIANDEFORM、MULTIRES。
- 动词 249 → 269；单测 748 项通过（新增 14 项 `tests/test_new_capabilities.py`）；真机 `tests/blender_new_capabilities_check.py` 在 Blender 5.3.0 通过。

### 2026-12-15 · 适配 arjun988/blender-skills 其余技能卡

- 新增 38 张技术卡（翻译成 bkit 动词）：blender-director、blender-modeler、sculpting、rigging、animation、geometry-nodes、procedural-modeling、retopology、uv-workflow、texture-workflow、materials、lookdev、lighting、rendering、camera-cinematography、compositing、export-pipeline、asset-optimization、lod-pipeline、collision-proxy、character-artist、creature-artist、prop-artist、environment-artist、vehicle-artist、vegetation-artist、archviz、qa-review、scene-assembly、set-dressing、character-archetypes、physics-sim、cloth-sim、vfx-fx、hair-groom、unity-export、unreal-export、godot-export。
- 补上漏掉的两张风格卡：neon-retrofuturism、visual-console-eras。
- 第三方卡 meshy-3d 未接入（需要第三方 API）。
- 技能包入口 _pack-entry.md 更新为 51 张流程/技术卡 + 55 张风格卡（合计 106 张），同步到 DSH 技能目录。
- 适配中发现的 bkit 工具缺口记录在各卡的「缺口与绕行」一节。

### 2026-12-15 · 一键回归脚本、大网格基准与 uv_quality 优化

- 新增 `scripts/run_all_checks.py`：一条命令跑单元测试 + 全部 `tests/blender_*.py`，汇总通过/失败（支持 `--only-unittest` / `--only-blender` / `--blender` / `--pattern` / `--timeout`）。
- 新增 `tests/blender_perf_bench.py`：99856 面网格基准。
- `uv_quality` 优化：UV 用 `foreach_get` 批量提取、重叠检测按平均三角形尺寸自适应网格（原固定 cell_size=0.125）；10 万面耗时 37.2 s → 4.2 s。
- 单测 734 项、真机 35 个脚本全过（`run_all_checks.py` 36 项 42.8 s）。

### 2026-12-15 · 技术文档改写为当前实现

- 新增 docs/impl/protocol.md、safety.md、roadmap.md，写当前实现方法（协议与执行、事务/验收/权限/修改器门禁、当前进度与 41 域清单）。
- 2026-12-01 设计稿移到 docs/history/design/ 作为历史参考；docs/README.md 与 README 文档段同步更新。

### 2026-12-15 · 文档目录重组

- docs/ 按用途分目录：design/（01–06、08 设计稿）、tools/（07 工具说明）、history/（09–11 能力记录与阶段总结）；新增 [docs/README.md](docs/README.md) 索引。
- 设计文档顶部标注「设计期文档」状态，03/04/05 补充实现现状说明；全仓引用路径同步更新。

### 2026-12-15 · 修改器先看后应用门禁 + catalog 补全

- `modifier.add` / `set` / `remove` / `move` 以及 `physics.collision`、`physics.fluid`、`particles.create`、`sculpt.displace`、`geometry_nodes.assign` 成功后会标记该对象的修改器栈已变更；未查看时 `modifier.apply` 返回 `E_CONFLICT`，提示用 `bkit_see object=<名字>`。
- `bkit_see` 新增 `object` 参数：按求值后的世界包围盒自动取景（临时相机，渲染后删除；不需要场景相机，不能与 `camera` 同用）；成功渲染后解除该对象的门禁。
- `catalog_help.py` 补齐 249 个动词的全部参数说明（原缺 99 个动词共 209 个参数位）和全部动词的 `example`（原缺 182 个）。
- 单测 734 项通过（新增 5 项）；真机 `tests/blender_modifier_guard_check.py` 在 Blender 5.3.0 通过。

### 2026-12-14 · file.quit 关闭指令

- `file` 域新增 `quit {discard_unsaved}`：回执发出后关闭 Blender；有未保存工作时必须显式 `discard_unsaved=true`，想保留先 `file.save` / `file.save_as`。`operator.call wm.quit_blender` 仍保持禁止。
- 单测 729 项通过（新增 2 项）。

### 2026-12-14 · bkit_launch 启动工具

- 新增 MCP 工具 `bkit_launch`：自动查找 `blender.exe`（`E:\program\BLENDER\blender.exe` 优先，`BKIT_BLENDER` 或参数可覆盖），启动 Blender 并启用 bkit，等待桥接就绪；已有活桥接直接复用。
- `factory_startup=true` 传 `--factory-startup`：不加载其他插件与用户偏好（避免旧桥接插件干扰），再启用 bkit；`dry_run` 只打印命令。
- 单测 727 项通过（新增 3 项），工具总数 12 → 13。

### 2026-12-14 · UV 检查、LOD 与碰撞代理

- `bkit_query` 新增 `what="uv_quality"`：按 UV 层统计岛数、UV 面积、面级 texel density（min/max/mean）与重叠面对（空间哈希 + 2D 三角形相交判定，共边不算重叠）。`props` 支持 `uv_layer`、`resolution`（默认 1024）、`sample_limit`。
- `meshx.lod {levels, ratios}`：复制对象并用 Decimate 修改器烘焙出 `<名字>_LOD1..n`，原对象不变。
- `meshx.collision_proxy {mode, ratio, collection}`：HULL 凸包或 DECIMATE 简化生成 `<名字>_COL`，放进 `COL_Collision`（不存在则创建）。
- 单测 724 项通过（新增 13 项 `tests/test_uv_lod_proxy.py`）；真机 [tests/blender_uv_lod_proxy_check.py](tests/blender_uv_lod_proxy_check.py) 在 Blender 5.3.0 通过。

### 2026-12-14 · bkit 0.2.0 与能力缺口补全

- Blender 3D 视图新增 bkit 侧栏面板，显示监听状态、端口、最近 MCP 请求和请求数，并提供服务启动/停止控制。
- `bl_info.version` 升为 0.2.0，旧备份副本从 Blender 5.3 add-ons 扫描目录移出并保留归档。
- 补齐按位置分页读顶点、网格质量查询、表面距离/包含/支撑关系、沿边滑动、表面法线旋转对齐、自由折线切割、流形挤出和超时结果读取。
- Blender 5.3.0 集成脚本覆盖斜面、表面穿刺、包含、带孔支撑、顶点分页及 UI 状态面板。

### 2026-12-13 · 工具目录和批量查询

- `bkit_catalog` 的动词详情增加参数说明、已知默认值和枚举。63 个调用示例覆盖 41 个域，旧 `props` 类型表保持兼容。
- `bkit_query` 可按顺序批量读取 1–32 项，在请求内复用最近一张网格的拓扑图和求值后的包围盒。单查调用方式不变。
- `bkit_verify` 批量检查 `exists` 时只建立一次场景名称集合。表面相交检测先排除不相交分块，再计算候选组合预算，复用同顺序对象对的结果。
- [调用说明](docs/tools/07-tools.md#查参数和批量读取) · [单测](tests/test_query_batch.py) · [Blender 真机对照](tests/blender_batch_check.py)

691 项单测通过（新增 7 项）。真机 5.1.2 上 9.9 万面网格的拓扑批量读取从 1.542 秒降到 0.486 秒，表面相交检测 139 对面。

### 2026-12-13 · 已有功能复查

本轮处理 [已有功能复查](../../产物/blender-agent审查-20261213/已有功能复查.md) 的 6 项发现，基准为 `codex/assembly-checks` 的 `14b65d9`。插件和桥接协议版本仍为 `0.1.0`。

### 现有工作流需要注意的变化

- `transform.snap` 新增 `space`（`LOCAL` / `WORLD`），默认 `LOCAL` 保持旧行为。回执始终返回 `space`，调用方不必猜坐标系。
- `scene.list` 开始真正使用 `offset`，并返回 `next_offset`；最后一页为 `null`。
- `object.geometry` 的分页改成一个连续游标，翻页拼接与一次读完一致，末页之后返回空集。
- 修改器、约束等属性写入改为整批预校验：任何一项被拒绝时，先前写入的值会恢复；恢复失败返回 `E_PARTIAL` 并把文件标记为未保存。

### 6 项修复与验证入口

| 编号 | 改动后的行为 | 回归覆盖 |
| --- | --- | --- |
| 01 | 属性写入先校验全部参数，运行期失败恢复原值；恢复失败返回 `E_PARTIAL` 并标记未保存 | [属性写入](tests/test_reliability_round2.py)、[真机回归](tests/blender_review_round2.py) |
| 02 | `object.geometry` 用单一游标跨面与边分页，末页之后返回空集 | 同上 |
| 03 | `scene.list` 使用 `offset`，返回 `next_offset` | 同上 |
| 04 | SURFACE 吸附在世界空间求最近点，使用求值后的网格；非均匀缩放和父级缩放都正确 | 同上 |
| 05 | `transform.snap` 新增 `space`，默认 `LOCAL`；回执注明坐标系 | 同上 |
| 06 | `object.create` 先校验形状再分配网格数据块，失败不留孤儿 | 同上 |

### 验证记录

684 项单测通过（新增 16 项）。[真机回归](tests/blender_review_round2.py) 在 Blender 5.1.2 无头进程输出 `REVIEW_ROUND2_OK`，覆盖六项。`blender_commands_check`、`blender_domains_check`、`blender_geometry_check`、`blender_p2_check`、`blender_reliability_check`、`blender_all_domains_check` 退出码均为 0。

### 2026-12-13 · 装配测量

- 新增 `bkit_query` 的 `object.bounds` 查询，可读取求值网格沿世界轴的边界、中心和尺寸。
- `bkit_verify` 新增 `ground_gap` 和 `surface_overlap`，分别测量水平面间隙和两个网格的表面相交情况。验收判据从 6 项增至 8 项，MCP 工具仍为 11 个。
- [装配测量示例](docs/tools/07-tools.md#装配测量) 说明坐标、容差和包含关系的限制。[能力核对](docs/history/10-capability-review.md) 列出待补功能。

668 项单测通过。[装配回归脚本](tests/blender_assembly_check.py) 在 Blender 5.1.2 和 5.3.0 各执行两次。首次在工厂场景建立样例并保存，第二次使用独立进程重开文件，两轮结果一致。

### 2026-12-13 · Blender 协作可靠性

本轮基于 `feat/bkit-full` 的 `a7ce0b5`。插件和桥接协议的版本号仍为 `0.1.0`。使用这批改动时，客户端与 Blender 加载的 `addon/bkit` 应来自同一份代码。

### 现有工作流需要注意的变化

- 用 `bkit_use` 选择 `latest` 会锁定当时的窗口和文件路径。另存为新路径后需要重新选择。传空字符串才会恢复自动选择。
- `bkit_txn` 默认只预检。实际执行传 `dry_run=false`，要求处于对象模式、启用全局撤销且撤销步数至少为 2。文件保存、渲染等操作应在事务外单独调用。
- `file.save_as` 写入已有目标必须显式传 `overwrite=true`，即使同时指定 `copy=true`。副本保留当前文件路径。
- 收到 `E_TIMEOUT` 时检查 `error.state`。`cancelled` 代表命令尚未开始且已取消。`running` 代表仍在执行，先查场景再决定是否重试，尤其要避免重复挤出或复制。

### 13 项修复与验证入口

| 编号 | 改动后的行为 | 回归覆盖 |
| --- | --- | --- |
| 01 | 指定目标不存在、路径匹配多个窗口或进程身份不符时，停止转发。连接建立后再核对 PID 和路径 | [窗口路由](tests/test_client_routing.py) |
| 02 | `file.new` 同时检查 Blender 和插件的未保存状态。等待重载时拒绝新的写命令，执行回调前复核路径、场景和未保存标记 | [文件操作](tests/test_review_domains.py)、[真机回归](tests/blender_reliability_check.py) |
| 03 | 事务预检修改器引用，支持引用前一步创建的对象。运行失败时尝试回到批次前的状态。单独添加修改器失败也会清理新增项 | [真机回归](tests/blender_reliability_check.py)、[对象操作](tests/test_review_domains.py) |
| 04 | 另存副本遵守覆盖开关。保存操作被 Blender 取消时返回 `E_OPERATOR` | [文件操作](tests/test_review_domains.py) |
| 05 | 超时后取消尚在队列中的请求，执行中的请求另行标记。插件停用时清理待执行任务 | [协议与队列](tests/test_protocol.py) |
| 06 | `bkit_see` 在临时设置采样前保存原值，缺少相机时也不会提前改写采样 | [真机回归](tests/blender_reliability_check.py) |
| 07 | 预览回执记录实际渲染相机。预览结束后恢复场景原相机 | [真机回归](tests/blender_reliability_check.py) |
| 08 | 复制前检查目标集合，链接失败清理副本。`verify.exists` 仅认可已链接到当前场景的对象 | [对象操作](tests/test_review_domains.py)、[真机回归](tests/blender_reliability_check.py) |
| 09 | `object.create` 仅支持 `MESH` 和 `EMPTY`，回报真实类型。相机和灯光分别用 `camera.create` 和 `light.create` | [对象操作](tests/test_review_domains.py) |
| 10 | `scene.list` 按当前视图层的综合可见性报告 `visible` | [真机回归](tests/blender_reliability_check.py) |
| 11 | 按回调函数注册和注销 Blender 定时器，避免停用后继续处理队列 | [协议与生命周期](tests/test_protocol.py)、[真机回归](tests/blender_reliability_check.py) |
| 12 | MCP 查询声明补齐 `geometry`、`neighbors`、`loops`、`connected`、`path` 及 `props` | [客户端测试](tests/test_client_routing.py) |
| 13 | 启动器以 `sys.ping` 确认服务，向新进程传递指定端口，并按子进程 PID 找到实际监听端口 | [启动器测试](tests/test_client_routing.py) |

### 验证记录

Windows 下 664 项 Python 单测通过。Blender 5.3.0 的 24 个无头脚本均以退出码 0 结束。部分旧脚本会捕获异常并继续运行，复测时还要核对输出。新增的真机回归在 5.1.2 和 5.3.0 无头进程、5.3.0 独立 GUI 中通过。启动器在隔离的 5.3.0 实例完成启动、查询和复用。

`file.new` 回归覆盖了拒绝、排队、阻止后续写入和注销回调，未执行实际重载。若原文件已经处于未保存状态且调用方明确允许丢弃，单个布尔标记无法区分等待期间又发生的手动编辑。

复测命令见 [README](README.md)，参数和错误处理见 [工具说明](docs/tools/07-tools.md)。
