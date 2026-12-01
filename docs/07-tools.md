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

## 域表

| 域 | 动词 | props |
| --- | --- | --- |
| `transform` | `set` | `location` / `rotation_euler` / `scale`（vec3） |
| `modifier` | `add` / `set` / `remove` / `move` | `name` / `type` / `*`（任意修改器属性） |
| `object` | `create` / `rename` / `delete` / `duplicate` | `type` / `shape`(cube/plane/sphere/cylinder/empty) / `size` / `location` / `name` |
| `mesh` | `extrude` / `bevel` / `inset` / `triangulate` | `offset`(vec3) / `width` / `segments` / `thickness` |
| `material` | `create` / `assign` / `clear` | `color`(vec3) / `name` |
| `constraint` | `add` / `set` / `remove` | `type` / `name` / `*` |
| `light` | `create` / `set` / `remove` | `type`(SUN/POINT/SPOT/AREA) / `energy` / `color` / `location` |
| `camera` | `create` / `set` / `remove` | `lens` / `location` / `rotation` / `active` |
| `world` | `create` / `set` / `activate` / `remove` | `color` / `strength` |
| `scene` | `set` | `engine` / `resolution_x` / `resolution_y` / `resolution_percentage` / `samples` / `filepath` |
| `node` | `add` / `link` / `set` / `remove` / `list` | `type` / `name` / `from_node` / `from_socket` / `to_node` / `to_socket`（可加 `*_node_type` 按类型定位，中文界面用得上） |
| `animation` | `keyframe` / `list` / `delete` / `clear` | `data_path` / `frame` / `value`（5.3 的 layered action 已适配） |
| `io` | `export` / `import` | `format`(obj/fbx/gltf/stl) / `path` |
| `text` | `create` / `write` / `run` / `list` / `remove` | `code`（`run` 受 allow_exec 控制） |

扩展方式：在 `addon/bkit/domains.py` 的 `DOMAINS` 里加一行，`catalog` 与 `edit` 自动支持。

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