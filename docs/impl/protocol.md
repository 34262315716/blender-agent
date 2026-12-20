# 协议与执行（当前实现）

> 2026-12-15 更新。本文写当前实现；设计稿见 [03-protocol.md](../history/design/03-protocol.md)。

## 架构

- MCP 客户端（DSH 等）→ `client/bkit_mcp.py`（stdio MCP server，转发到回环 socket）→ Blender 内 addon 的 socket server（子线程解析）→ `executor` 主线程队列（timer 泵）→ `commands` 分发 → `domains*` 执行。
- 一个请求 = 一个对象 × 一个动词；批量走 `bkit_txn`。
- 主线程唯一：所有 bpy 操作在主线程执行；socket 线程只解析与排队。

## 帧格式

- 4 字节大端长度 + UTF-8 JSON。
- 请求 `{"id": str, "cmd": str, "args": object}`；响应 `{"id": str, "ok": bool, "result": any, "error": {...}}`。
- 单帧上限 8 MiB（`MAX_FRAME`）；一请求一帧，无流式/分块。

## 连接与鉴权

- 默认监听 `127.0.0.1:9878`，端口被占用时自动顺延。
- 一连接一客户端。设置 `BKIT_TOKEN` 后，修复版 Blender 与 MCP 共同使用该凭据；不匹配返回 `E_AUTH`。
- 执行超时默认 30 s；超时后结果保留 600 s、最多 256 条、总 16 MiB、单条 2 MiB；`bkit_result` 按 `request_id` 读回。

## 命令与工具

- addon 注册命令：`sys.ping`、`bkit_catalog`、`bkit_query`、`bkit_edit`、`bkit_txn`、`bkit_verify`、`bkit_see`、`bkit_exec`、`scene.list`、`object.get`、`object.set`。
- MCP 工具（13 个）：`bkit_catalog`、`bkit_query`、`bkit_edit`、`bkit_txn`、`bkit_verify`、`bkit_see`、`bkit_content`、`bkit_skill`、`bkit_exec`、`bkit_instances`、`bkit_result`、`bkit_launch`、`bkit_use`。
- 域与动词：41 个域、249 个动词，定义在 `addon/bkit/domains*.py` 的 `DOMAINS` 表；每个动词声明属性类型，`validate` 在写入前校验。
- 目录：`bkit_catalog` 返回域/动词/参数（类型、说明、默认、枚举、示例）；`catalog_help.py` 为全部 249 个动词提供参数说明与示例。
- 查询：`bkit_query` 支持 `scene.list`、`object.get`、`bounds`、`modifiers`、`geometry`、`faces`、`edges`、`vertices`、`neighbors`、`loops`、`connected`、`path`、`mesh_quality`、`uv_quality`、`surface_relation` 等；批量 `queries` 最多 32 条。

## 多实例与启动

- 每个 Blender 进程一个端口，注册表在 `%LOCALAPPDATA%/bkit/instances/<pid>.json`，可通过 `BKIT_HOME` 覆盖根目录。
- `bkit_instances` 列出在线实例（pid、port、file、started）；`bkit_use` 用 pid、文件路径片段或 `latest` 选择窗口。
- `bkit_launch` 始终用出厂设置启动，并直接从修复版目录加载 addon；已有修复版桥接可以复用。`BKIT_BLENDER` 或参数可指定 Blender 路径。
- 多实例没有锁定时拒绝写入，单实例首次写入自动锁定。写请求入队后，在 Blender 主线程再次校验进程和文件身份；身份改变返回 `E_CONFLICT`。
- `file.quit` 在回执发出后 0.15 s 关闭 Blender；有未保存内容需 `discard_unsaved=true`。

## 错误码

| 错误码 | 含义 |
| --- | --- |
| `E_BAD_ARGS` | 参数缺失/类型或取值错误 |
| `E_NOT_FOUND` | 对象/资源不存在 |
| `E_CONFLICT` | 状态冲突（如修改器未查看、文件重载中、名称冲突） |
| `E_FORBIDDEN` | 被禁止的操作（如 `operator.call` 黑名单、`bkit_exec` 未开启） |
| `E_UNSUPPORTED` | 当前 Blender 构建不支持 |
| `E_LIMIT` | 超过容量/预算限制 |
| `E_OPERATOR` | Blender 操作符失败 |
| `E_AUTH` | token 不匹配 |
| `E_TIMEOUT` | 执行超时（结果可用 `bkit_result` 读回） |
| `E_RESULT_LIMIT` | 结果超过单条上限 |
| `E_BAD_FRAME` / `E_BAD_REQUEST` / `E_UNKNOWN_CMD` | 协议层错误 |
| `E_TXN` / `E_ROLLBACK` | 事务执行失败/回滚失败 |
| `E_INTERNAL` | 内部错误 |

设计稿中的 `E_LOCKED`、`E_CONFIRM_REQUIRED`、`E_DIRTY_FILE`、`E_OVERWRITE`、`E_FILE_HELD` 未实现；确认改用显式参数（`overwrite`、`discard_unsaved`）。

## 与设计稿的差异

- 无 `confirm_token`；用显式参数确认。
- 命令面按对象模型组织（41 域 249 动词），不是设计稿的 202 条命令估算。
- 工具面 13 个 MCP 工具。

## 2026-12-15 新增动词

- **io**：`export` / `import` 支持 `usd`、`alembic`；`options` 透传导出器参数；`objects` 只导出指定对象（设置 `use_selection`）。
- **world**：`world.set {hdri}` 加载环境纹理并连到 Background。
- **scene**：`scene.set {view_transform, look, exposure, gamma, file_format}`（色彩管理 + 输出格式）。
- **render**：`render.set {passes, denoising, file_format}`；passes 按 5.3 的 direct/indirect/color 属性展开（diffuse/glossy/transmission/subsurface），volume 走 view_layer.cycles。
- **camera**：`sensor_width`、`sensor_fit`、`shift_x`、`shift_y`、`dof`、`focus_distance`、`aperture_fstop`。
- **animation**：`keyframe {interpolation}`、`action_create` / `action_assign` / `action_list`、`driver_add` / `driver_remove` / `driver_list`、`loop_check`。
- **data**：`color_list` / `color_create` / `color_set` / `color_remove`（顶点色）。
- **material**：`duplicate {new_name}`。
- **object**：`instance {collection}` / `instance_clear`（对象须是 EMPTY）。
- **meshx**：`auto_smooth {angle}`、`clear_custom_normals`、`quad {angle}`。
- **physics**：`soft_body {object, enabled}`。
- **texture**：`bake {object, type, margin, use_selected_to_active, cage_extrusion, max_ray_distance, pass_filter}`。
- **geometry_nodes**：`node_types {pattern}`。
- **modifier 类型**：新增 CLOTH、SOFT_BODY、DECIMATE、COLLISION、FLUID、DATA_TRANSFER、VOLUME_TO_MESH、SURFACE_DEFORM、WIREFRAME、BUILD、CORRECTIVE_SMOOTH、LAPLACIANSMOOTH、LAPLACIANDEFORM、MULTIRES。
- **连续切割**：`mesh.knife {face, points | lines}` 在共面区域上做连续折线/多条直线切割（任意起止点，只切线段穿过的面片）。
- **编辑模式**：`mesh.*` / `meshx.*` 与网格查询支持 EDIT 模式（`bmesh.from_edit_mesh` / `update_edit_mesh`、编辑模式快照），不再要求先退出编辑模式；`bkit_see viewport=true` 截当前 3D 视口（GUI Blender）。
- **笔刷与权重**：`sculpt.brush` / `sculpt.stroke`（命名笔刷映射到 inflate/flatten/grab/smooth 几何算法）；`data.weight_brush`（球体衰减刷权重）与 `weight_smooth` / `weight_normalize` / `weight_clean` / `weight_limit_total`。
