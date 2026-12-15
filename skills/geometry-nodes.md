---
name: geometry-nodes
description: 几何节点：程序化建模、散布系统、植被、建筑、管线、电缆、可复用节点组；匹配「几何节点」「geometry nodes」「散布」「程序化」「节点组」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 几何节点（Geometry Nodes）

可复用的程序化系统、参数化资产、注意性能的实例化。

## 什么时候用

- 散布系统（石头、植被、碎片）
- 参数化建筑、道路、管线、电缆
- 不单独建模也能产生变化
- 套件装配加随机化
- 大场景的非破坏迭代

## 流程

```text
定义参数 → 搭节点树 → 创建节点组（GN_）→ 测试变化 → 烘焙/实例化决策 → 导出集成
```

bkit 动词：`geometry_nodes.create_group` / `geometry_nodes.add_interface` / `geometry_nodes.add_node` / `geometry_nodes.link` / `geometry_nodes.set_node` / `geometry_nodes.remove_node` / `geometry_nodes.list` / `geometry_nodes.assign` / `geometry_nodes.apply` / `geometry_nodes.delete_group`。

## 节点组规范

- 前缀：`GN_[系统]_[描述]`
- 只暴露必要输入（seed、density、scale range）
- 输入范围写在组名或自定义属性里
- 节点组版本化：`GN_Scatter_Rocks_v02`

## 核心模式

### 散布系统

```text
Mesh Surface → Distribute Points on Faces → Instance on Points
    → Randomize Rotation (Z) → Randomize Scale → Realize (optional)
```

### 建筑生成器

```text
Floor Count (input) → Repeat Mesh → Stack Instances
    → Window Cut Pattern → Material Variation → Output
```

### 电缆/管线

```text
Curve Input → Curve to Mesh (profile) → Subdivide → Set Material
    → Multiple curves from single path node
```

### 岩石群

```text
Ico Sphere → Displace (noise) → Decimate → Instance Scatter
```

## 随机化

| 参数 | 典型范围 |
| --- | --- |
| 缩放 | 0.8–1.2（统一或逐轴） |
| Z 旋转 | 0–360° |
| 密度 | 0.1–2.0 每平方米 |

## 性能

- 大场景用实例，不要全部 Realize
- 限制散布点数量
- 用 LOD 或相机距离控制细节
- 避免循环里重复计算

## 判据

- `geometry_nodes.list {group}` 能看到节点与连线
- 输入接口暴露了必要参数
- 用 `bkit_see` 出图检查散布/生成结果

## 禁止

- 所有实例都 Realize（大场景会爆）
- 节点组不命名不版本化
- 输入参数不加范围说明
- 把几何节点当脚本用（简单重复操作直接用 `meshx` / `mesh` 动词）

## 缺口与绕行

- bkit 的 `geometry_nodes.add_node` 用节点类型标识符，参数通过 `set_node` 的 `*` 传；具体节点类型和输入名需查 Blender 或 `bkit_exec`。
- 节点类型列表用 `geometry_nodes.node_types {pattern}`；现有节点用 `geometry_nodes.list`。
- 没有散布/实例化的专用动词；用节点组实现。
- 没有几何节点烘焙的专用动词；用 `geometry_nodes.apply`。
