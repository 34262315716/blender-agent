# 07 · 工具面

> 原则：不按 Blender 功能造工具，按动词类别造 7 个入口；具体能力放进数据表。
> 加能力 = 表里加一行，工具面不动。

## 工具清单

| 工具 | 职责 | 状态 |
| --- | --- | --- |
| `bkit_catalog` | 查目录：域 → 命令 → schema | ✅ P0 |
| `bkit_query` | 只读：场景、对象、修改器 | ✅ P0 |
| `bkit_edit` | 单对象 × 单动词写 | ✅ P0 |
| `bkit_txn` | 批量 ≤32 步，一个 undo step | ⏳ P0 |
| `bkit_verify` | 按判据验收 | ✅ P0 |
| `bkit_see` | 相机渲染回传 PNG | ✅ P0 |
| `bkit_exec` | 逃生口，需审批 | ⏳ P1 |

## 参数

```jsonc
// 查目录
{"name": "bkit_catalog", "arguments": {}}
{"name": "bkit_catalog", "arguments": {"domain": "modifier"}}
{"name": "bkit_catalog", "arguments": {"domain": "modifier", "verb": "add"}}

// 读
{"name": "bkit_query", "arguments": {"target": "scene",  "what": "list", "limit": 50}}
{"name": "bkit_query", "arguments": {"target": "object", "what": "get",  "name": "Base01"}}
{"name": "bkit_query", "arguments": {"target": "object", "what": "modifiers", "name": "Base01"}}

// 写：target 是单个字符串，传数组会被拒绝
{"name": "bkit_edit", "arguments": {
  "target": "Base01", "domain": "modifier", "verb": "add",
  "props": {"name": "Bevel", "type": "BEVEL", "width": 0.002}
}}
```

## verify 判据

| kind | 参数 | 说明 |
| --- | --- | --- |
| `exists` | `target` | 对象存在 |
| `modifier` | `target`, `name` | 修改器存在 |
| `dimension` | `target`, `expected` | 尺寸在容差内（默认 1e-3） |
| `location` | `target`, `expected` | 位置在容差内 |
| `count` | `expected` | 场景对象数 |
| `material` | `target` | 至少一个材质槽 |

返回 `{"passed": bool, "results": [...]}`，每条带 `status`（pass/fail/skipped）、`expected`、`actual`、`delta`。

## see

```json
{"name": "bkit_see", "arguments": {"width": 640, "height": 480}}
```

用场景相机渲染成 PNG 返回 base64；渲染后恢复原本的分辨率与格式。320×240 实测 1.34 秒、48KB，属于同步阻塞，后续要作业化。

可选用 `camera`（对象名，须是 CAMERA）、`engine`（按 `scene.render.engine` 的枚举校验）、`samples`（EEVEE 写 `taa_render_samples`，CYCLES 写 `cycles.samples`）、`path`（绝对路径；给了就写文件，返回 `{"path","bytes","mtime"}` 而不是 base64）。渲染后相机、引擎、采样、分辨率、格式、filepath 全部还原。

## 域表

| 域 | 动词 | props |
| --- | --- | --- |
| `transform` | `set` | `location` / `rotation_euler` / `scale`（vec3） |
| `modifier` | `add` / `set` / `remove` / `move` | `name` / `type` / `*`（任意修改器属性） |
| `object` | `create` / `rename` / `delete` / `duplicate` | `type` / `shape`(cube/plane/sphere/cylinder/empty) / `size` / `location` / `rotation` / `scale` / `collection` / `verts`+`faces`+`edges`（自定义网格） / `name` |
| `mesh` | `extrude` / `bevel` / `inset` / `triangulate` | `offset`(vec3) / `width` / `segments` / `thickness` / `faces`(索引) / `edges`(索引) |
| `material` | `create` / `assign` / `clear` / `remove` | `color`(vec3) / `metallic` / `roughness` / `alpha` / `name` |
| `constraint` | `add` / `set` / `remove` | `type` / `name` / `*` |
| `light` | `create` / `set` / `remove` | `type`(SUN/POINT/SPOT/AREA) / `energy` / `color` / `location` |
| `camera` | `create` / `set` / `remove` | `lens` / `location` / `rotation` / `active` |
| `world` | `create` / `set` / `activate` / `remove` | `color` / `strength` |
| `scene` | `set` / `create` / `list` / `delete` | `engine` / `resolution_x` / `resolution_y` / `resolution_percentage` / `samples` / `filepath` / `activate` / `force` |
| `node` | `add` / `link` / `set` / `remove` / `list` | `type` / `name` / `from_node` / `from_socket` / `to_node` / `to_socket`（可加 `*_node_type` 按类型定位，中文界面用得上） |
| `animation` | `keyframe` / `list` / `delete` / `clear` | `data_path` / `frame` / `value`（5.3 的 layered action 已适配） |
| `io` | `export` / `import` | `format`(obj/fbx/gltf/stl) / `path` / `axis_forward` / `axis_up` / `apply_rotation` |
| `text` | `create` / `write` / `run` / `list` / `remove` | `code`（`run` 受 allow_exec 控制） |
| `collection` | `create` / `assign` / `unlink` / `move` / `set_visible` / `list` / `delete` | `parent` / `object` / `objects`(名字数组) / `viewport` / `render` / `children` / `force` |
| `file` | `save` / `save_as` / `new` | `path`(绝对路径) / `copy` / `relative` / `overwrite` / `empty` / `discard_unsaved` |
| `render` | `set` / `still` / `animation` / `status` / `cancel` | `engine` / `resolution_x` / `resolution_y` / `resolution_percentage` / `samples` / `filepath` / `film_transparent` / `fps` / `frame_start` / `frame_end` / `path` / `frame` |
| `compositing` | `enable` / `create` / `node_add` / `node_link` / `node_set` / `node_remove` / `node_list` / `preview` | `enabled` / `name` / `replace` / `type` / `location` / `from_node` / `from_socket` / `to_node` / `to_socket` / `node_type` / `path` / `*` |
| `stage` | `units` / `gravity` / `activate` / `list` / `frame` | `system` / `scale_length` / `length_unit` / `value` / `name` / `current` / `start` / `end` |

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
- `file.save_as`：绝对路径；目标已存在要 `overwrite=true`（或 `copy=true` 存副本、不动当前文件路径）。
- `file.new`：脏文件必须 `discard_unsaved=true`；**响应发出后**用一次性 timer 执行 `wm.read_homefile(use_empty=...)`，因为重载会重启 addon 与 server，同步执行会让客户端收不到回执。返回值 `reload_scheduled` 表示有没有排上。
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

## 返回

写命令一律返回 before/after，便于回滚与验收：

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
| `E_TIMEOUT` | 主线程执行超时 |
| `E_INTERNAL` | 未预期异常 |

## 验收标准

模型只靠这 7 个工具描述、不看外部文档，能完成：

> 「给 Base01 加一个 Bevel 修改器，宽度 2mm，然后告诉我它现在有哪些修改器」

流程应为 `catalog → edit → query`，不写一行 Python。