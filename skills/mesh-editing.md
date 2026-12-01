---
name: mesh-editing
description: 直接改网格拓扑（挤出、倒角、内插、三角化）；匹配「挤出」「环切」「倒角」「细分」「改拓扑」；注意这是不可逆操作，优先用修改器
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 网格编辑

## 什么时候用

只有在修改器做不了、或者必须改底层拓扑时才用。能用 `modifier` 的地方先试修改器。

## 工具

| 动词 | props | 说明 |
| --- | --- | --- |
| `extrude` | `offset`(vec3) | 所有面挤出并沿向量移动 |
| `bevel` | `width`, `segments` | 所有边倒角 |
| `inset` | `thickness` | 所有面内插 |
| `triangulate` | – | 三角化 |

## 流程

1. `bkit_query` 先读对象类型与面数，确认它是 MESH
2. 一次只做一个动词，改完立即 `bkit_query` 读回顶点/面数
3. `bkit_see` 渲一帧看效果
4. 不满意就 Ctrl+Z——但注意：**bkit_edit 走的是直接写 data，不进 Operator 的 undo 组**，按下之前先确认这次改动你想不想要

## 禁止

- 不要连续多次 `mesh.*` 不加验证：每次改完都要读回数字
- 不要用 mesh 操作替代修改器：倒角、布尔、细分优先用 `modifier`
- 不要用它做批量对象：一次一个对象
