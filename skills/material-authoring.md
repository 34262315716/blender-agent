---
name: material-authoring
description: 创建和编辑材质与节点树；匹配「材质」「上色」「节点」「原理化」「粗糙度」「贴图」
tools: bkit_query bkit_edit bkit_see
---

# 材质制作

## 工具

| 域 | 动词 | 说明 |
| --- | --- | --- |
| `material` | `create`（color）/ `assign` / `clear` / `remove` | 建材质、赋给对象 |
| `node` | `add` / `link` / `set` / `remove` / `list` | 材质节点树编辑 |

## 流程

1. `material.create` 建一个带颜色的原理化材质
2. `material.assign` 赋给目标对象，`bkit_query object.get` 确认 slots
3. 要加纹理：`node.add`（如 `ShaderNodeTexNoise`）→ `node.link`（注意：中文界面节点名是「原理化 BSDF」，用 `to_node_type: "BSDF_PRINCIPLED"` 定位）
4. `node.set` 改输入值（Scale、Roughness 这些是 socket，不是节点属性）
5. `bkit_see` 渲一帧看效果

## 判据

- `bkit_query object.get` 的 material_slots 里有目标材质
- `node.list` 能看到新加的节点
- 渲染图里颜色/质感符合预期

## 禁止

- 不要用 `bkit_exec` 写节点树：`node.*` 已经覆盖增删连改
- 不要一次改多个 socket：一次一个，改完看渲染
