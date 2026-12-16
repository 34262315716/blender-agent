# 07 · 工具面

> 2026-12-16 更新。bkit 0.2.0 提供 14 个 MCP 工具，具体编辑能力按域展开（42 域 287 动词）。可用 `bkit_catalog` 查询当前插件支持的动词和参数。

## 工具清单

| 工具 | 职责 | 状态 |
| --- | --- | --- |
| `bkit_catalog` | 查目录：域 → 命令 → schema | ✅ P0 |
| `bkit_query` | 读取场景、对象、修改器、网格几何和拓扑关系 | ✅ P0 |
| `bkit_edit` | 单对象 × 单动词写 | ✅ P0 |
| `bkit_focus` | 单物体聚焦锁：create 自动锁定新物体，改别的物体要 finish | ✅ |
| `bkit_txn` | 批量 ≤32 步，默认预检，成功后可一次撤销 | ✅ P0 |
| `bkit_verify` | 按判据验收 | ✅ P0 |
| `bkit_see` | 相机渲染回传 PNG（MCP 原生 image block）；传 `object` 时自动取景；`viewport=true` 截当前 3D 视口（六种模式均可） | ✅ P0 |
| `bkit_instances` | 列出在线实例、进程 ID、端口和文件路径 | 客户端 |
| `bkit_use` | 为后续 MCP 调用选择 Blender 实例 | 客户端 |
| `bkit_launch` | 查找 blender.exe 并启动 Blender（自动启用 bkit），等待桥接就绪 | 客户端 |
| `bkit_skill` | 列出或读取建模技能卡 | 客户端 |
| `bkit_content` | 列出或读取命令集、角色、工作流 | 客户端 |
| `bkit_exec` | 在 Blender 内运行 Python | 默认关闭，受 `allow_exec` 控制 |
| `bkit_result` | 按 request ID 读取超时任务的最终结果 | 客户端 |

`bkit_instances` 列出窗口。`bkit_use` 可用 PID、唯一文件路径片段或 `latest` 锁定当前实例。选取失败、窗口关闭、切换文件后需重新选择。空目标恢复自动选择最新在线实例。

`bkit_launch` 自动查找 `blender.exe`（`BKIT_BLENDER` 或 `blender` 参数可覆盖），启动 Blender 并启用 bkit，等待桥接就绪；已有活着的桥接会直接复用。`factory_startup` 传 `--factory-startup`，跳过其他插件与用户偏好。

### Blender 内连接状态

在 3D 视图按 `N` 并打开 **bkit** 页签，可查看插件版本、loopback 服务监听状态和端口。MCP 请求按次建立连接，因此面板同时显示最近请求时间和累计请求数；“正在监听”表示服务已就绪，不表示某个客户端一直保持连接。可从面板停止或重新启动 bridge。

`bkit_txn` 正式执行也会预检。执行需要对象模式、全局撤销及至少两步撤销历史容量。文件、导入导出、渲染、界面、偏好、烘焙、运行文本和合成预览需单独调用。运行中失败且已撤销返回 `E_TXN`，恢复失败返回 `E_ROLLBACK`，请先核对场景。

## 参数

```jsonc
// 多窗口时先看列表，再选择唯一匹配的文件。检查 selected.file 与 selected.pid
{"name": "bkit_instances", "arguments": {}}
{"name": "bkit_use", "arguments": {"target": "workbench.blend"}}

// 查目录
{"name": "bkit_catalog", "arguments": {}}
{"name": "bkit_catalog", "arguments": {"domain": "modifier"}}
{"name": "bkit_catalog", "arguments": {"domain": "modifier", "verb": "add"}}

// 读
{"name": "bkit_query", "arguments": {"target": "scene",  "what": "list", "limit": 50}}
{"name": "bkit_query", "arguments": {"target": "object", "what": "get",  "name": "Base01"}}
{"name": "bkit_query", "arguments": {"target": "object", "what": "modifiers", "name": "Base01"}}
{"name": "bkit_query", "arguments": {"target": "object", "what": "geometry", "name": "Base01", "limit": 20}}

// 写：target 是单个字符串，传数组会被拒绝
{"name": "bkit_edit", "arguments": {
  "target": "Base01", "domain": "modifier", "verb": "add",
  "props": {"name": "Bevel", "type": "BEVEL", "width": 0.002}
}}
```

`bkit_query` 的 `what` 还支持 `faces`、`edges`、`neighbors`、`loops`、`connected`、`path`、`vertices`、`mesh_quality`、`uv_quality`、`surface_relation`。拓扑与质量查询参数放入 `props`。`scene.list` 的 `visible` 表示当前视图层的可见性。

- `uv_quality`：读指定或当前 UV 层，返回 `islands`、`uv_area`、`texel_density`（min/max/mean，`resolution` 默认 1024）和 `overlaps`（重叠面对数、涉及面数、样例）。共边不算重叠；回执是近似检测，镜像等故意重叠需人工判断。
- `meshx.lod {levels:3}` 生成 `<名字>_LOD1..n`（默认 ratio 0.5/0.25/0.125，可用 `ratios` 覆盖），`meshx.collision_proxy {mode:"HULL"|"DECIMATE"}` 生成 `<名字>_COL` 并放进 `COL_Collision`。

`scene.list` 和 `object.geometry` 都按 `limit` / `offset` 分页。`scene.list` 返回 `offset` 和 `next_offset`（最后一页为 `null`）；`object.geometry` 用单一游标跨面与边，翻页拼接与一次读完一致，末页之后返回空集。

### 查参数和批量读取

`bkit_catalog` 同时指定 `domain` 和 `verb` 时保留 `props` 类型表，增加 `label`、`target_kind` 和 `parameters`。每个参数按已知信息提供 `description`、`enum`、`default`、`required`。缺少 `default` 或 `required` 时不能据此推断默认值或可选性。部分参数依赖其他参数，例如 `transform.snap` 在 `VERTEX` 和 `SURFACE` 模式需要 `to`，`space` 默认 `LOCAL`。按世界轴吸附时显式传 `WORLD`。

有 `example` 时，它是 `bkit_edit` 的参数对象。替换对象名、索引和文件路径后使用。`material.assign` 会追加材质槽，已有的活动槽会保持原位。

一次读取多个结果时，单独传 `queries` 数组。以下四项只需一次往返。

```json
{
  "name": "bkit_query",
  "arguments": {
    "queries": [
      {"target": "scene", "what": "list", "limit": 10},
      {"target": "object", "name": "Cube", "what": "bounds"},
      {"target": "object", "name": "Cube", "what": "neighbors", "props": {"index": 0}},
      {"target": "object", "name": "Cube", "what": "path", "props": {"from": 0, "to": 4}}
    ]
  }
}
```

每批 1–32 项，返回 `results`，顺序和单查结果结构保持一致。禁止嵌套。一项出错时整批失败，错误信息用 `queries[下标]` 标明位置，下标从 0 开始。总响应接近 8 MiB 时返回 `E_LIMIT`，此时拆批或缩小分页。将同一网格的拓扑查询排在一起，切换网格会替换邻接图。包围盒和邻接图都只在这次读取中复用。

以下示例预检一个对象的创建和倒角。确认预检通过后，保持 `steps` 不变，将 `dry_run` 改为 `false` 才会修改场景。再次执行同一批会遇到对象重名。

```json
{
  "name": "bkit_txn",
  "arguments": {
    "dry_run": true,
    "steps": [
      {"target": "Block01", "domain": "object", "verb": "create", "props": {"shape": "cube", "size": 1}},
      {"target": "Block01", "domain": "modifier", "verb": "add", "props": {"name": "Bevel", "type": "BEVEL", "width": 0.002}}
    ]
  }
}
```

## verify 判据

| kind | 参数 | 说明 |
| --- | --- | --- |
| `exists` | `target` | 对象已链接到当前场景 |
| `modifier` | `target`, `name` | 修改器存在 |
| `dimension` | `target`, `expected` | 尺寸在容差内（默认 1e-3） |
| `location` | `target`, `expected` | 位置在容差内 |
| `count` | `expected` | 场景对象数 |
| `material` | `target` | 至少一个材质槽 |
| `ground_gap` | `target`，可选 `plane_z`、`expected`、`tolerance` | 最低点世界 Z 减水平基准面的 Z，负值代表沉底。基准和预期间隙默认均为 0 |
| `surface_overlap` | `target`、`other`，可选布尔值 `expected` | 比较两个不同网格的表面，默认期望没有相交 |

返回 `{"passed": bool, "results": [...]}`。每条有 `status`（pass/fail/skipped），测量成功后给出 `expected`、`actual`，数值判据另有 `delta`。判断是否合格请读 `passed`。某项测量出错时该项为 `fail`，带 `code`，其余项目继续执行。

### 装配测量

`bkit_query` 以 `target="object"`、`what="bounds"` 和 `name` 查询当前场景与视图层内的网格。结果包含世界坐标下的 `min`、`max`、`center` 和沿世界轴的 `size`。计算使用当前帧求值后的顶点，包含父级变换和已生效的修改器。测量前退出网格编辑模式。

下例假设每个 Blender 单位为 1 米，支撑面在 Z=0.75。要求底脚高出支撑面 0.5 毫米，允许误差 0.05 毫米，同时检查它与台面的表面是否相交。

```json
{
  "name": "bkit_verify",
  "arguments": {
    "checks": [
      {"kind": "ground_gap", "target": "Foot", "plane_z": 0.75, "expected": 0.0005, "tolerance": 0.00005},
      {"kind": "surface_overlap", "target": "Foot", "other": "TableTop"}
    ]
  }
}
```

`ground_gap` 的 `actual` 是有符号间隙，`delta` 是实测减预期。单项 `tolerance` 优先，其次使用请求级容差，默认 0.001。测量只检查高度，不能证明零件位于桌板范围内或受到了支撑。

`surface_overlap` 用世界空间 BVH 检查三角面。`face_pairs` 按求值网格的多边形索引对去重，`samples` 最多返回 8 对。索引只用于定位，不能直接用于原网格编辑。完全包含的物体也可能没有表面交点。该判据不测实体重叠体积、最短距离或共面贴合。

单次请求累计最多 50 万个顶点、50 万个用于构树的三角形。`surface_overlap` 先排除世界包围盒分离的对象和三角形分块，再用 BVH 检测。每对网格剩余候选三角形组合上限为 6400 万，最多记录 25 万个相交面索引对。同一次验收中，重复检查同一顺序的对象对会复用检测结果，分别判断各自的 `expected`。`E_LIMIT` 表示本次没有得出结论。可将多个检查拆开请求，单对超限时需另行检查。

## see

```json
{"name": "bkit_see", "arguments": {"width": 640, "height": 480}}
```

用场景相机渲染成 PNG 返回 base64；渲染后恢复原本的分辨率与格式。320×240 实测 1.34 秒、48KB，属于同步阻塞，后续要作业化。

可选用 `camera`（对象名，须是 CAMERA）、`engine`（按 `scene.render.engine` 的枚举校验）、`samples`（EEVEE 写 `taa_render_samples`，CYCLES 写 `cycles.samples`）、`path`（绝对路径；给了就写文件，返回 `{"path","bytes","mtime"}` 而不是 base64）。渲染后相机、引擎、采样、分辨率、格式、filepath 全部还原。

传 `object`（网格对象名）时按求值后的世界包围盒自动取景：临时建相机、三分之四视角，渲染后删除，不需要场景相机，也不能与 `camera` 同时传。渲染成功后该对象的修改器栈会被标记为已查看。

## modifier 观看门禁

`modifier.add` / `set` / `remove` / `move` 成功后会记录该对象的修改器栈变更；其他会添加修改器的动词（`physics.collision`、`physics.fluid`、`particles.create`、`sculpt.displace`、`geometry_nodes.assign`）同样记录。此后直接执行 `modifier.apply` 会返回 `E_CONFLICT`，错误消息提示用 `bkit_see object=<名字>` 查看效果。`bkit_see` 渲染成功后解除；之后再改一次栈就需要再看一次。状态只在当前 Blender 会话内有效，重新加载文件会清空。

## 工作流门禁、视口视角与状态摘要（2026-12-16）

- `workflow` 域（9 动词）把「测量 → 计划 → 逐件建模 → 强制回顾 → 验收」做成 opt-in 门禁：`workflow.start` 后进入 measure，`workflow.measure` 记录测量表进入 plan，`workflow.plan {parts, review_every}` 冻结计划进入 model；`workflow.review {gaps}` 记录与原图的差距并清零编辑计数；`workflow.check {passed, evidence}` 记录当前件自检；`workflow.finish` → verify，`workflow.done` → done，`workflow.reset` 退出。未激活时一切照旧。
- 门禁（E_GATE）：非 model 阶段拒绝编辑；每 `review_every` 次编辑未 review 拒绝下一次编辑；焦点物体未 check passed=true 拒绝释放/切换焦点；激活期间 `bkit_exec` 被拒。计划是数据，每件 approach/acceptance 可不同。
- `ui.view`：设视口视角（direction 或 yaw/pitch、object 取景、location、distance、perspective）；`bkit_see viewport=true` / `ui.screenshot` 在 OBJECT/EDIT/SCULPT/VERTEX_PAINT/WEIGHT_PAINT/TEXTURE_PAINT 六种模式都返回 PNG，region override 取 WINDOW。`bkit_see` 的图片以 MCP 原生 image block 返回。
- `bkit_query what=selection`：只读返回当前模式 + 选中点/边/面索引与统计。点线面动词省略元素参数时默认作用于当前选区（无选区回退全部）。
- 每次 `bkit_edit` / 正式 `bkit_txn` 的返回值带 `state`：mode、focus、active、workflow 进度与所编辑网格的 verts/edges/faces 总数及 selected 选中计数。

## 域表

| 域 | 动词 | props |
| --- | --- | --- |
| `transform` | `set` / `snap` | `location` / `rotation_euler` / `scale`（vec3）/ `mode`(GRID/CURSOR/VERTEX/SURFACE) / `to` / `axis`(ALL/X/Y/Z) / `grid_size` / `space`(LOCAL/WORLD，默认 LOCAL) |
| `modifier` | `add` / `set` / `remove` / `move` | `name` / `type` / `*`（任意修改器属性） |
| `object` | `create` / `rename` / `delete` / `duplicate` / `instance` / `instance_clear` / `empty_image` / `set_visible` / `set_display` | `type` / `shape`(cube/plane/sphere/cylinder/empty) / `size` / `location` / `rotation` / `scale` / `collection` / `verts`+`faces`+`edges`（自定义网格） / `name` / `linked`（Alt+D 关联复制） / `path`+`depth`+`opacity`（参考图）/ `viewport` / `render` / `selectable` / `empty_display_type`+`empty_display_size` |
| `mesh` | `extrude` / `bevel` / `inset` / `triangulate` / `spin` / `bisect` / `circle` / `transform` | `offset`(vec3) / `mode`(REGION/ALONG_NORMAL/INDIVIDUAL) / `width` / `segments` / `thickness` / `faces`(索引) / `edges`(索引) / `center`+`axis`+`steps`+`angle`（旋绕，angle 是度，steps ≤256）/ `plane_co`+`plane_no`+`clear_inner`+`clear_outer`（切分）/ `verts`+`radius`（圆环化）/ `matrix`+`center`+`falloff_radius`+`falloff_type`（衰减变换） |
| `material` | `create` / `duplicate` / `assign` / `clear` / `remove` | `color`(vec3) / `metallic` / `roughness` / `alpha` / `name` / `new_name`（复制） |
| `constraint` | `add` / `set` / `remove` | `type` / `name` / `*` |
| `light` | `create` / `set` / `remove` | `type`(SUN/POINT/SPOT/AREA) / `energy` / `color` / `location` |
| `camera` | `create` / `set` / `remove` | `lens` / `location` / `rotation` / `active` / `sensor_width` / `sensor_fit`(AUTO/HORIZONTAL/VERTICAL) / `shift_x` / `shift_y` / `dof` / `focus_distance` / `aperture_fstop` |
| `world` | `create` / `set` / `activate` / `remove` | `color` / `strength` / `hdri`（绝对路径，加载环境纹理） |
| `scene` | `set` / `cursor` / `create` / `list` / `delete` | `engine` / `resolution_x` / `resolution_y` / `resolution_percentage` / `samples` / `filepath` / `random_colors`（视图随机色）/ `view_transform` / `look` / `exposure` / `gamma` / `file_format` / `location`+`rotation`（游标） / `activate` / `force` |
| `node` | `add` / `link` / `set` / `remove` / `list` | `type` / `name` / `from_node` / `from_socket` / `to_node` / `to_socket`（可加 `*_node_type` 按类型定位，中文界面用得上） |
| `animation` | `keyframe` / `list` / `delete` / `clear` / `action_list` / `action_create` / `action_assign` / `driver_add` / `driver_remove` / `driver_list` / `loop_check` | `data_path` / `frame` / `value` / `interpolation`（CONSTANT/LINEAR/BEZIER 等）/ `name`（Action）/ `index` / `expression`（驱动） |
| `io` | `export` / `import` | `format`(obj/fbx/gltf/stl/usd/alembic) / `path` / `axis_forward` / `axis_up` / `apply_rotation` / `options`（透传导出器参数）/ `objects`（只导出指定对象） |
| `text` | `create` / `write` / `run` / `list` / `remove` | `code`（`run` 受 allow_exec 控制） |
| `collection` | `create` / `assign` / `unlink` / `move` / `set_visible` / `list` / `delete` | `parent` / `object` / `objects`(名字数组) / `viewport` / `render` / `children` / `force` |
| `file` | `save` / `save_as` / `new` / `quit` | `path`(绝对路径) / `copy` / `relative` / `overwrite` / `empty` / `discard_unsaved` |
| `vse` | `create_editor` / `add_movie` / `add_image` / `add_sound` / `add_effect` / `set` / `trim` / `split` / `remove` / `list` / `set_render` | `path` / `channel` / `frame_start` / `frame_end` / `length` / `name` / `type`(effect) / `*`(strip 属性) |
| `grease_pencil` | `create` / `add_layer` / `add_frame` / `set_stroke` / `list` / `to_mesh` | `object` / `layer` / `frame` / `points` / `radius` / `color`(vec4) / `cyclic` / `location` |
| `ui` | `screenshot` / `area_type` / `workspace` / `jump_to_object` / `shading` / `list_areas` / `view` | `area`(VIEW_3D 等) / `index` / `path` / `type` / `name` / `object` / `direction`(front/back/left/right/top/bottom/iso/iso_back) / `yaw` / `pitch` / `location` / `distance` / `perspective`(PERSP/ORTHO) |
| `preferences` | `addon_enable` / `addon_disable` / `get` / `set` / `list_addons` / `theme` | `module` / `save` / `path`(点分) / `value` / `preset` |
| `render` | `set` / `still` / `animation` / `status` / `cancel` | `engine` / `resolution_x` / `resolution_y` / `resolution_percentage` / `samples` / `filepath` / `film_transparent` / `fps` / `frame_start` / `frame_end` / `passes`（diffuse/glossy/normal/z/ao 等）/ `denoising` / `file_format` / `path` / `frame` |
| `compositing` | `enable` / `create` / `node_add` / `node_link` / `node_set` / `node_remove` / `node_list` / `preview` | `enabled` / `name` / `replace` / `type` / `location` / `from_node` / `from_socket` / `to_node` / `to_socket` / `node_type` / `path` / `*` |
| `stage` | `units` / `gravity` / `activate` / `list` / `frame` | `system` / `scale_length` / `length_unit` / `value` / `name` / `current` / `start` / `end` |
| `workflow` | `start` / `measure` / `plan` / `review` / `check` / `finish` / `done` / `state` / `reset` | `reference` / `data` / `parts` / `review_every` / `gaps` / `render` / `object` / `passed` / `evidence` / `reset` |

扩展方式：在 `addon/bkit/domains.py` 的 `DOMAINS` 里加一行，`catalog` 与 `edit` 自动支持。独立模块（本轮 `domains_render.py` / `domains_compositing.py` / `domains_stage.py`）在 `domains.py` 末尾 `DOMAINS.update(...)` 注册，效果相同。

## 建模缺口补齐（2026-12-04）

异形件实测暴露的缺口，本轮补齐或部分补齐的部分：

### 自定义网格：`object.create` 的 verts/faces

```json
{"target": "SidePanel", "domain": "object", "verb": "create",
 "props": {"verts": [[0,0,0],[0.6,0,0],[0.6,0.02,0],[0,0.02,0]],
           "faces": [[0,1,2,3]], "location": [0,0,0.9]}}
```

- `verts` 可以嵌套（`[[x,y,z],...]`）或平铺（`[x,y,z,x,y,z,...]`）；`faces` 是顶点索引列表，支持任意边数，索引越界/自重复/退化（<3 边）直接 `E_BAD_ARGS`。
- `edges` 可省略（由面推出），也可以显式给 `[[a,b],...]`。
- 单次上限 200k 顶点 / 200k 面 / 每面 4096 边，避免一帧 JSON 把主线程卡死。
- 返回 `{"created","type","collection","verts","edges","faces","source":"verts"}`，可直接和 `bkit_query what="faces"` 对账。
- 校验在 `validate()` 里做（`precheck`），所以 `txn dry_run` 也能提前拦住坏数据，不会留下半个 mesh datablock。

### 对象引用：修改器 / 约束

`BOOLEAN`、`MIRROR`、`CURVE`、`SHRINKWRAP`、`LATTICE`、`ARRAY`、`ARMATURE`、`HOOK`、`CAST`、`DISPLACE`、`MESH_DEFORM`、`SURFACE_DEFORM`、`VOLUME_DISPLACE`、`WARP` 的对象型属性现在收**名字**：

```json
{"target": "Base", "domain": "modifier", "verb": "add",
 "props": {"name": "Cut", "type": "BOOLEAN", "object": "CutterBox", "operation": "DIFFERENCE"}}
```

- 表在 `addon/bkit/plan.py` 的 `MODIFIER_REFS` / `CONSTRAINT_REFS`；`BOOLEAN.collection` 收集合名。
- 找不到返回 `E_NOT_FOUND`，消息带属性路径（`modifier 'Cut'.object: no object named 'CutterBox'`）。
- 返回值新增 `refs`（解析了什么）与 `normalized`（别名归一），老字段不变。

### 集合：`collection` 域

`create`（可给 `parent`）、`assign` / `unlink` / `move`（`object` 或 `objects` 数组；`move` 会从其它集合里解链）、`set_visible`（`viewport` / `render` / `children`）、`list`、`delete`（非空要 `force`，对象不删）。`object.create` / `object.duplicate` 也接受 `collection`，建出来直接进集合。

### 文件与场景：`file` 域 + `scene` 新增动词

- `file.save`：有 `path` 就存到那，没有就存回当前 `bpy.data.filepath`（无路径时 `E_BAD_ARGS`，提示用 `save_as`）。
- `file.save_as` 使用绝对路径。目标已存在时必须指定 `overwrite=true`。`copy=true` 保持当前文件路径，另存副本同样需要明确允许覆盖。
- `file.new` 会检查 Blender 和插件记录的未保存状态。有未保存工作时，只有明确传入 `discard_unsaved=true` 才允许排队。`reload_scheduled=true` 仅表示已排队，等待期间拒绝新写入。执行前会复核文件路径、场景和未保存标记。重载后重新查询实例和场景，再继续编辑。
- `file.quit` 在回执发出后关闭 Blender（`quit_scheduled=true`）。有未保存工作时同样要求显式 `discard_unsaved=true`；想保留改动先调 `file.save` / `file.save_as` 再关闭。
- `scene.create` / `list` / `delete`：新建空场景、列场景（对象数/引擎/相机/是否激活）、删场景（最后一个不让删，删激活场景要 `force`）。

### io.import 的轴与旋转

```json
{"domain": "io", "verb": "import", "props": {"format": "obj", "path": "E:/x.obj",
  "axis_forward": "-Z", "axis_up": "Y"}}
```

- `axis_forward` / `axis_up` 接受 `X/Y/Z/-X/-Y/-Z`（也认 `NEGATIVE_Z`），按格式转成 importer 的关键字：OBJ/STL 用 `forward_axis`/`up_axis`，FBX 用 `axis_forward`/`axis_up`；glTF 固定 Y-up，传了直接报错。关键字按 `operator.get_rna_type()` 过滤，Blender 版本差不会炸。
- 默认 `apply_rotation: true`：导入后把对象的旋转与缩放**烘进顶点**（位置保留为原点），`rotation_euler` 归零，几何在世界里就是正的。带形态键的对象跳过并在 `skipped` 里说明。
- 返回 `{"imported","format","objects","axis","rotation_applied","skipped"}`。

### 选择集与查询

`mesh.extrude/inset/triangulate` 接受 `faces`（索引数组），`mesh.bevel` 接受 `edges`：

```json
{"target": "SidePanel", "domain": "mesh", "verb": "inset", "props": {"thickness": 0.004, "faces": [0]}}
```

索引来自 `bkit_query what="faces"` / `what="edges"`（带 `limit`/`offset` 分页，返回 `index`、`vertices`，面还有 `material_index`），或者来自你建网格时 `faces` 的顺序。越界索引 `E_BAD_ARGS`，不会改到别处。

### 材质与节点

- `material.create` 支持 `metallic` / `roughness` / `alpha`（0–1 校验），并保证材质里有 Principled BSDF 且接到 Material Output；返回 `{"created","color","color_rgba","principled","set"}`，`principled` 就是节点名。
- `node.set` / `node.remove` 先按名字找，找不到再认 `Principled BSDF` / `Material Output` 这两个常见别名（当该类型节点唯一时），也可以用 `node_type` 显式指定（如 `BSDF_PRINCIPLED`）。都找不到时 `E_NOT_FOUND` 会把现有节点名列出来。

**为什么 `name="Principled BSDF"` 会 E_NOT_FOUND**：节点名是数据层字段，但 Blender 建默认材质时用**界面语言**的标签初始化它 —— 中文界面下节点名实际是「原理化 BSDF」，英文名查不到。`node.type`（`BSDF_PRINCIPLED`）与语言无关，所以节点定位现在以类型兜底；`material.create` 也会把真实的 `principled` 节点名返回，调用方直接用它最稳。

### 修改器参数校验

`modifier.add` / `set` 现在会：

- 校验常用数值：BEVEL `width>=0`、`segments 1..64`；ARRAY `count>=1`、`merge_threshold>=0`；SUBSURF levels、SOLIDIFY offset、SMOOTH factor 等（表在 `plan.MODIFIER_PARAMS`）。
- 归一别名：ARRAY 的 `relative_offset` → `relative_offset_factor`（并置 `use_relative_offset`），`constant_offset` → `constant_offset_displace`（并置 `use_constant_offset`）。
- `setattr` 抛 `TypeError/ValueError/AttributeError` 时转成 `E_BAD_ARGS`（以前是 `E_INTERNAL`），消息带属性名。

### 渲染 / 合成 / 舞台（2026-12-04）

- `render.set` 的 `engine` **按赋值回读**判定，不查枚举：Blender 5.3（本机 5.1.2 同样）的 `render.engine` 枚举只报 `BLENDER_EEVEE`，但赋 `CYCLES` / `BLENDER_WORKBENCH` 都能成功。别名 `EEVEE` / `WORKBENCH` 自动映射；`samples` 按当前引擎写 `cycles.samples` 或 `eevee.taa_render_samples`。
- `render.still` / `animation` 是**同步阻塞**：临时改 `scene.render.filepath`（可带 `frame` / 帧范围），渲染完恢复。`still` 实测 64×64 Workbench 首帧约 1.5 s、后续 10 ms 级；动画按帧数线性增长。客户端自己定 socket 超时，域层不开线程。
- `animation` 的输出命名是 Blender 原生规则：`path` 整体当前缀，再拼 4 位帧号与图片扩展名 —— `anim.png` 得到 `anim.png0001.png`（实测 5.1.2）。返回 `pattern` 说明模板，`files` / `missing` 是逐帧核对的结果。路径带 `#` 时按 `#` 替换、不再追加扩展名。
- `render.cancel` 调 `bpy.ops.render.cancel()` 并包 `try`：这个算子在 5.1.2 上调用会报 `could not be found`，此时返回 `{"cancelled": false, "detail": ...}` 而不是抛错。同步渲染期间无法从同一线程取消，它的价值在后台/残留作业。
- `compositing` 走 Blender 5.3 的 `scene.compositing_node_group`（5.1.2 已实测存在；`scene.node_tree` 已移除）。`create` 建 `CompositorNodeTree`、加 `Image` 输出接口，并连好 `Render Layers → Group Output` 的最小图；之后 `node_add` / `node_link` / `node_set` / `node_remove` 全走节点组数据 API，**不需要 NODE_EDITOR**。`node_set` 先找输入 socket（写 `default_value`）再找节点属性，类型不对转 `E_BAD_ARGS`。
- `preview` 渲染当前合成结果并恢复 `use_nodes` 与输出路径。实测加一个 `CompositorNodeInvert` 后输出文件从 4317 字节变为 3647 字节，确认合成图真的被求值。
- `stage` 补的是 `scene` 域之外的部分：`units`（`unit_settings`）、`gravity`（`value` 取绝对值放到 -Z）、`activate`（切 `window.scene`；无 window 时 `E_FORBIDDEN`）、`list`、`frame`（`frame_set` + 范围）。全部在后台可跑。

### 测试

- `python -m unittest discover -s tests -p "test_*.py"` —— `tests/test_geometry_plan.py`（纯逻辑）、`tests/test_domains.py`（`tests/fake_bpy.py` 假 bpy 跑真实 domain 代码）、`tests/test_render_compositing_stage.py`（render / compositing / stage）、`tests/test_protocol.py`。
- `tests/blender_render_check.py` 要在真 Blender 里跑，覆盖真实渲染（still/animation）、合成节点组与场景单位/重力/帧。
- `tests/blender_geometry_check.py` 要在真 Blender 里跑，覆盖 bmesh 拓扑操作与真实 importer（假 bpy 不覆盖）。


## 能力补齐（2026-12-15）

- **顶点色** `data.color_list` / `color_create {name, domain, data_type}` / `color_set {name, color, indices}` / `color_remove {name}`（CORNER/POINT，BYTE_COLOR/FLOAT_COLOR）。
- **集合实例** `object.instance {collection}` / `object.instance_clear`（Blender 5.3 要求对象是 EMPTY）。
- **法线工具** `meshx.auto_smooth {angle}` / `meshx.clear_custom_normals` / `meshx.quad {angle}`（三角面转四边面）。
- **软体** `physics.soft_body {object, enabled}`。
- **烘焙** `texture.bake {object, type, margin, use_selected_to_active, cage_extrusion, max_ray_distance, pass_filter}`。
- **几何节点类型** `geometry_nodes.node_types {pattern}`。
- **修改器类型** 新增 CLOTH、SOFT_BODY、DECIMATE、COLLISION、FLUID、DATA_TRANSFER、VOLUME_TO_MESH、SURFACE_DEFORM、WIREFRAME、BUILD、CORRECTIVE_SMOOTH、LAPLACIANSMOOTH、LAPLACIANDEFORM、MULTIRES。
- **渲染** `render.set {passes, denoising, file_format}`；`scene.set {view_transform, look, exposure, gamma, file_format}`；`world.set {hdri}`；`camera.*` 传感器/移轴/景深。
- **动画** `animation.keyframe {interpolation}`、Action 创建/指派/列表、驱动添加/移除/列表、循环检查。
- **IO** `io.export/import` 支持 usd、alembic；`options` 透传参数；`objects` 只导出指定对象。
- **连续切割** `mesh.knife {face, points | lines}`：在选中的共面区域上按连续折线（或一组折线）切割，只沿线段本身切（不再把每段延长成无限直线）；开放折线起止点在共面区域边界上，可跨多个共面面；闭合环用两条桥边接到边界切出内面（会留下桥边）。
- **编辑模式**：`mesh.*` / `meshx.*` 与 `vertices` / `faces` / `geometry` / `mesh_quality` / 拓扑查询在 OBJECT 和 EDIT 模式下都能用（编辑模式用 `bmesh.from_edit_mesh` / `update_edit_mesh` 和临时快照，不再要求先退出编辑模式）；`bkit_see viewport=true` 直接截当前 3D 视口（GUI Blender，`area` 默认 VIEW_3D）。
- **笔刷与权重** `sculpt.brush {brush, center, radius, strength, falloff}`、`sculpt.stroke {brush, points, ...}`（命名笔刷）；`data.weight_brush {name, center, radius, weight, strength, falloff}`、`data.weight_smooth`、`data.weight_normalize`、`data.weight_clean`、`data.weight_limit_total`。

## 单物体聚焦锁与多视角预览（2026-12-16）

- **`bkit_focus`**：`{"object": "Chair"}` 锁定当前物体；`{"finish": true}` 释放；不带参数查询。`object.create` 成功后自动锁定新物体；锁定时对其它物体的编辑返回 `E_CONFLICT`（提示先 finish）。`bkit_txn` 一次最多创建一个物体。同一物体可以连续多次编辑/查询（PTC 同一程序里多次工具调用）。
- **`bkit_see view=angles`**：正交多视角拼图（默认 iso/front/right/top），`object` 必填，`angles` 可选 front/back/left/right/top/bottom/iso/iso_back，`shading` 可选 solid/clay/material/wireframe/rendered；`width`/`height` 是单格大小（64..1024），输出为两列拼图 PNG。借用 rust-blender-mcp 的 look 视角思路。

- **多物体取景** `bkit_see {objects: [names]}`：把多个网格一起框进同一张图（联合包围盒），不能和 object/camera 同用。
- **按区域选区** `mesh.select {box: {min, max}}`：只选局部空间包围盒内的顶点/边/面（边面要求所有顶点都在盒内），可与显式索引列表叠加。
- **环切返回环线** `meshx.loop_cut` 现在返回 `ring_verts` / `ring_edges` 索引，可直接传给 `mesh.select` 或 `mesh.transform`。
- **按轴拖拽/缩放** `mesh.transform {verts, offset: [dx,dy,dz], scale: [sx,sy,sz]}`：不用手写 4x4 矩阵，缩放围绕 center（默认选中顶点质心）。
- **编辑模式缩放** `mesh.scale {verts, scale: [sx,sy,sz], center}`：只缩放顶点、不改 `obj.scale`；项目规则是缩放一律用这个，`transform.set {scale}`（物体模式缩放）返回 `warning` 提醒。
- **`bkit_query object get`** 增加 `mode` 字段（OBJECT/EDIT）。

## 返回

返回字段取决于动词。`object.create` 返回 `created` 和实际 `type`，`transform.set` 的结果包含 `before` 和 `after`。下面节选位置和缩放字段。

```json
{"target": "Base01", "domain": "transform", "verb": "set",
 "before": {"location": [0,0,0], "scale": [1,1,1]},
 "after":  {"location": [0,0,2], "scale": [1,1,1]}}
```

## 错误码

| 码 | 含义 |
| --- | --- |
| `E_BAD_FRAME` | 帧格式错 |
| `E_BAD_REQUEST` | 缺 id / cmd |
| `E_AUTH` | token 不对 |
| `E_UNKNOWN_CMD` | 命令未注册 |
| `E_BAD_ARGS` | 参数类型或名字错 |
| `E_NOT_FOUND` | 对象/修改器不存在 |
| `E_CONFLICT` | 当前状态不允许操作，例如文件有未保存修改、目标已存在或正在等待重载 |
| `E_FORBIDDEN` | 操作被禁止，例如在事务中保存文件 |
| `E_OPERATOR` | Blender 操作未完成，例如保存被取消 |
| `E_TXN` | 事务执行失败，插件已执行撤销。重新查询场景，避免再撤销一次 |
| `E_ROLLBACK` | 恢复失败，可能仍有部分修改。先核对场景，暂停自动重试 |
| `E_CANCELLED` | 服务停止时请求尚未执行 |
| `E_TIMEOUT` | `error.state=cancelled` 表示排队期间已取消。`running` 表示仍在执行，先核对结果再决定是否重试 |
| `E_INTERNAL` | 未预期异常 |

## 验收标准

Agent 应能根据工具声明和 `bkit_catalog` 的返回完成以下任务。

> 「给 Base01 加一个 Bevel 修改器，宽度 2mm，然后告诉我它现在有哪些修改器」

流程应为 `catalog → edit → query`，不写一行 Python。
## VSE / 蜡笔 / UI / 偏好（2026-12-04）

### VSE（vse 域）

- 5.3 只有 scene.sequence_editor.strips（sequences 已移除）；代码 hasattr 双兼容，返回里的 api 字段说明走的是 strips 还是 sequences。
- create_editor 走 scene.sequence_editor_create()；add_movie/add_image/add_sound 用 strips.new_movie/new_image/new_sound(name, filepath, channel, frame_start)，path 必须是存在的绝对路径（不存在 E_NOT_FOUND）。
- add_effect 用 strips.new_effect(name, type, channel, frame_start, length)：5.3 是 length，4.x 是 frame_end，先试 length、TypeError 退 frame_end = frame_start + length - 1。effect 的输入由上方通道自动决定，所以 WIPE 之类需要先在下面通道放好 strip。
- set 接受通配属性，但 frame_final_start/frame_final_end 是只读投影、opacity 在 strip 上实际叫 blend_alpha，两个别名都自动映射（返回 normalized 说明改了什么）。
- trim 写 frame_start/frame_end（结束帧含端点），完后回读 frame_final_start/end；素材比请求短时返回 clamped: true 和实际范围。
- split 是唯一 GUI-bound 的 VSE 动词：没有数据层等价 API，必须 SEQUENCE_EDITOR 区域 + bpy.ops.sequencer.split。后台/无该区域时返回 E_FORBIDDEN（消息指出缺窗口或缺区域）。
- list 返回每条 strip 的 name/type/channel/frame_start/frame_final_start/frame_final_end/mute/path。
- set_render 写 render.filepath（绝对路径）、resolution_x/y、render.fps、scene.frame_start/end，返回 before/after。

### 蜡笔 GP v3（grease_pencil 域）

真实 API 形状（本机 5.3 实测 + 4.5 LTS 文档对照）：

- 集合位置分版本：4.3–4.5 是 bpy.data.grease_pencils_v3（此时 grease_pencils 是 legacy v2）；5.x 是 bpy.data.grease_pencils，grease_pencils_v3 已不存在（AttributeError）。代码先 hasattr(grease_pencils_v3) 再退回 grease_pencils，返回里的 collection 字段说明用了哪个。
- 对象类型是 GREASEPENCIL；数据层：gp.layers.new(name) → layer.frames.new(frame_number) → frame.drawing → drawing.add_strokes([点数量]) → drawing.strokes[i].points[j].position/radius/opacity/vertex_color，stroke.cyclic。点属性是 attribute 视图（drawing.attributes 的 position/radius/opacity/vertex_color），写入时懒创建。
- 域动词：create（建 datablock + object 并 link，可给 location）、add_layer（name/opacity）、add_frame、set_stroke（点串、半径、RGBA，帧不存在会自动建并返回 frame_created）、list（层→帧→笔画数）、to_mesh。
- to_mesh 先走数据层 bpy.data.meshes.new_from_object(obj, ...)（不依赖选中/模式）；没有几何时再退回 bpy.ops.object.convert(target=MESH)；两条都失败才 E_FORBIDDEN 并在消息里列出每一步的问题。
- 5.x 下 GP 材质要用 bpy.data.materials.create_gpencil_data(mat)（本域未封装材质，先记着）。

### UI（ui 域，GUI-only）

- 判定顺序：bpy.context.window 为空 → E_FORBIDDEN「no window: this Blender session has no GUI window」；有窗口但 screen.areas 为空 → E_FORBIDDEN「the window has no areas: background/headless sessions have no editors…」。5.3 后台 window 与 screen 都存在、area 为 None，所以以有没有 areas 为准，而不是只看 window。
- list_areas：screen/workspace + 每个 area 的 index/type/ui_type/x/y/width/height。
- screenshot：按 area（类型名，可加 index 选第几个）+ 绝对 path，temp_override(window/screen/area/[region]) 调 bpy.ops.screen.screenshot_area；失败 E_FORBIDDEN，没落盘 E_INTERNAL，成功返回 path/bytes/宽度/高度。
- area_type：先按 bpy.types.Area.bl_rna 的 type 枚举校验，赋值 area.type；某些构建里只读，退回 area.ui_type，返回 applied_via；都失败 → E_UNSUPPORTED。
- workspace：window.workspace = bpy.data.workspaces[name]（不经 ops）；未知名字 E_NOT_FOUND 并列出可用工作区。
- jump_to_object：找 VIEW_3D，把 space.view_location 设到物体世界位置、view_distance 按包围盒给（max(dimensions)*2.5+1），并选中/激活（不在视图层里时 selected:false，不报错）。
- shading：space.shading.type，枚举按 bl_rna 校验，非法值 E_BAD_ARGS 并列出可用值。

### 偏好（preferences 域）

- get/set 走点分路径：view.ui_scale、filepaths.temporary_directory、addons.bkit.exec_allowed（addons.<module>.<prop> 自动落到该插件的 preferences 上）。set 按当前值的类型校验/转换（bool/int/float/str/定长向量），返回 before/after/needs_save。
- addon_enable/addon_disable：bpy.ops.preferences.addon_enable(module=…)；save=true 才调 bpy.ops.wm.save_userpref() 写盘（默认不写）。返回 enabled/saved/persisted/needs_save/needs_restart；禁用的若是桥接自身（bkit）直接 E_FORBIDDEN，避免把正在响应的连接掐断。
- list_addons：只列已启用的插件（Blender 的 preferences.addons 就是这样），带 bl_info 的 name 与 version。
- theme：preset 为空时列内置主题；给名字时把该主题的可写属性拷进当前主题槽（preferences.themes[0]，跳过 name/只读属性）。这是 best-effort：5.x 没有切换主题的公开 API，写完仍要 save_userpref 才落盘。

### 测试

tests/test_vse_gp_ui_prefs.py（36 个：VSE 10 / GP 8 / UI 7 / 偏好 8 / catalog 3）走 tests/fake_bpy.py 的假 bpy；tests/test_geometry_plan.py 增加 18 个纯逻辑测试（通道/帧/trim/GP 点与颜色/点分路径/类型转换）。



---

## 建模能力补齐（2026-12-04 ~ 12-11）

> 依据：Kurt Blender 教程 7 集的「§AI 视角」逐条映射（人类建模动作 → bkit 动词），共 203 条人类操作。缺口按「多少集独立撞到」排序后分批补。详细待补清单见 [09-todo-gaps.md](../history/09-todo-gaps.md)。

### 批次一：P0 三条

| 动词 | 说明 |
|---|---|
| `modifier.apply {name}` | 优先 `bpy.ops.object.modifier_apply`，失败回退数据层（临时关掉其它修改器、只求值目标、换 data）。**必须在 apply 前把 modifier.name/type 读进局部变量**——apply 后 datablock 被释放，再读 .name 在真机抛 UnicodeDecodeError（fake 测不出）。共享网格 E_CONFLICT |
| `transform.apply {scale,rotation,location}` | 内部 `bpy.ops.object.transform_apply`，选中快照 + 只选目标 + finally 恢复；返回 before/after 的 scale 与 dimensions。有父级时给 warning |
| `object.parent {parent,parent_type,parent_bone,parent_vertices,keep_transform}` / `object.parent_clear` | parent_type 支持 OBJECT/ARMATURE/BONE/CURVE/LATTICE/VERTEX；keep_transform 计算 `matrix_parent_inverse` 保持世界坐标；自环/循环/类型不符都有明确错误码 |

### 批次二：网格编辑层（domains_mesh_editing.py）

| 动词 | 参数 | 说明 |
|---|---|---|
| `mesh.select` | verts / edges / faces / mode | mode: SET / ADD / SUB / ALL / NONE / INVERT |
| `mesh.delete` | kind / indices / context | kind: VERT/EDGE/FACE；context: ONLY/FACES/EDGES_VERTS，走 `bmesh.ops.delete` |
| `mesh.fill` | edges | 用一圈边围成面（对应 F） |
| `mesh.grid_fill` | edges / span / offset / simple_blend | 山格填充，**边数必须偶数**，奇数 E_BAD_ARGS |
| `mesh.bridge` | edges_a / edges_b / segments | 桥接两圈边；segments>0 时两圈顶点数必须相等 |
| `mesh.transform` | verts / matrix | 只对指定顶点应用 4×4 矩阵，不动物体变换 |
| `mesh.merge` | verts / mode / distance | mode: CENTER / CURSOR / COLLAPSE / DISTANCE |
| `mesh.rip` | edges / verts | 断开（撕开）沿边剪缝。**真机行为**：`bmesh.ops.split_edges` 需要一条连续的边缝（≥2 条相邻边）才分出两侧；单条边在真机是 no-op。按 `verts` 给会取该顶点的全部相邻边，是更可靠的主路径。返回带 `split` 布尔：`false` 表示没撕开（附带 `warning`），调用方不用自己比 before/after |
| `mesh.spin` | center / axis / steps / angle / faces / use_duplicate | 绕轴扫掠复制。angle 给**度**（内部转弧度），steps 是复制份数（≤256），axis 接受 X/Y/Z 或三分量向量 |
| `mesh.bisect` | plane_co / plane_no / clear_inner / clear_outer | 平面切分；切面**不自动封盖**，要盖用 `mesh.fill`；两个 clear 同真会被拒 |
| `mesh.circle` | verts / radius | 把选中顶点**等分**排成正圆（不是保留原角度）；中心为顶点平均值 |
| `meshx.loop_cut` | at / axis | 环切 |

`neighbors`、`loops`、`connected` 和 `path` 从原始网格建立邻接图。`geometry` 返回面中心、法线、面积与边长。用 [批量查询实测脚本](../../tests/blender_batch_check.py) 在 99,856 个四边面的网格上比较四项拓扑查询，Blender 5.3.0 单次实测从分开调用的 1.586 秒降到批量的 0.489 秒。计时在插件命令层完成，不含 MCP 传输。

> **MCP 客户端契约陷阱**：能力实现后若 `client/bkit_mcp.py` 里 `bkit_query` 的 `what` 枚举没同步放行，新查询调不到——能力有了等于白做。加动词时务必同步检查 client schema。

### 批次三：修改器引用 / 曲线 / 晶格

| 改动 | 说明 |
|---|---|
| `REF_TEXTURE` | `plan.py` 新增引用类型；`MODIFIER_REFS["DISPLACE"] = {texture: REF_TEXTURE, texture_coords_object: REF_OBJECT}`；`_lookup_ref` 加 `bpy.data.textures.get`。缺这一条时 `set texture="云絮"` 一路走到 setattr → TypeError → E_BAD_ARGS，置换修改器等于没加 |
| SIMPLE_DEFORM / SKIN 白名单 | `MODIFIER_TYPES` 补两项；SIMPLE_DEFORM.origin → REF_OBJECT；新增 `mesh.set_skin_vertex {verts, radius}` 写蒙皮半径 |
| `curve.bevel` 四参数 | `bevel_mode` / `bevel_object` / `bevel_profile` / `taper_object`。**5.3 差异**：`Curve.bevel_profile` 是只读 CurveProfile 指针（赋 float 报 AttributeError），实现为 3 点 profile，需 `profile.update()` + `curve.update_tag()` + `view_layer.update()` 才重算 |
| NURBS 权重 | `curve.set_point` 加 `weight` |
| `lattice` 域（新） | create / set / set_point / list / info。**5.3 差异**：`LatticePoint` 没有 radius（只有 co/co_deform/weight_softbody），radius 非 1.0 报 E_BAD_ARGS 并标 `radius_supported=false`；插值是 `interpolation_type_u/v/w` 三个枚举，域里同时写三轴；改分辨率会重置控制点 |

### 规模

`tests/blender_modeling_smoke.py` 覆盖 apply transform / apply modifier / parent / 置换纹理位移 / SKIN / lattice / curve bevel_object / mesh delete 八项。协作可靠性测试和各轮验证结果见[变更日志](../../CHANGELOG.md)。

### 技能层

`skills/` 下 9 张卡，经 MCP 的 `bkit_skill` 按需加载（不加载不占上下文）：

| 卡 | 覆盖 |
|---|---|
| blockout / precision / assembly / material-authoring | 原有四张（白模、精度、装配、材质） |
| mesh-editing | 选择/删除/填充/山格/桥接/挤出/内插/倒角/环切/融并/局部变换 |
| modifiers | 细分/实体化/倒角/布尔/阵列/晶格/置换/简易形变/蒙皮 + 栈顺序纪律 |
| curve-modeling | 曲线做管/藤蔓/弯叶 + 父子级 + 蒙皮 |
| character-modeling | 按参考图做角色（小狐狸全流程） |
| modeling-practice | 五个小模型串成一套练习 + 五条造型套路 |

每张卡都有「缺口与绕行」一节，列出该技能用到但 bkit 还不支持的能力与替代做法。
