---
name: procedural-modeling
description: 程序化建模：岩石、建筑、道路、地形、管线、电缆、科幻面板的参数化生成与变化测试；匹配「程序化建模」「procedural」「岩石生成」「参数化」「管线」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 程序化建模（Procedural Modeling）

参数化资产，可艺术指导的变化。优先几何节点，游戏导出前烘焙。

## 什么时候用

- 岩石、悬崖、地形特征
- 模块化建筑生成
- 道路与路径系统
- 管线/电缆网络
- 科幻面板阵列
- 植被摆放系统

## 流程

```text
定义参数 → 搭程序化系统 → 验证变化
    → Realize/烘焙 → 优化 → 导出
```

bkit 动词：`geometry_nodes.create_group` / `add_interface` / `add_node` / `link` / `set_node` / `assign` / `apply`；修改器用 `modifier.add {type:"DISPLACE"|"SUBSURF"|"DECIMATE"|"ARRAY"}`；曲线用 `curve.create` / `curve.bevel`。

## 系统分类

| 系统 | 主要工具 | 输出 |
| --- | --- | --- |
| 岩石 | 几何节点 + 噪波 | 静态网格 |
| 建筑 | 几何节点堆叠 | 模块化部件 |
| 道路 | 曲线 + 几何节点 | 网格条带 |
| 管线 | 曲线转网格 | 网络 |
| 植被 | 散布 GN | 实例/烘焙 |
| 科幻面板 | 阵列 + 随机 | Trim sheet 几何 |

## 岩石生成

```text
基础形状（ico sphere）→ Displace（多尺度噪波）
    → Decimate → Subdivide（选择性）→ Weighted Normal
    → 变化：seed 输入控制所有噪波
```

暴露：`seed`、`scale`、`roughness`、`density`

## 建筑生成

```text
Footprint 曲线 → 挤出楼层 → 窗户布尔图案
    → 阳台概率 → 屋顶类型切换 → 材质 ID
```

游戏套件按楼层模块输出独立网格。

## 道路系统

```text
中心线曲线 → 重采样 → 横截面轮廓
    → 交叉口桥接混合 → UV 跟随曲线
```

## 管线/电缆网络

```text
节点图点 → 最小生成树连接 → 曲线段
    → 轮廓扫掠 → 碰撞偏移 → 限制尺寸范围
```

## 科幻面板

```text
网格细分 → 随机内插/挤出 → 倒角
    → 面板索引 → 材质变化
    → 烘焙到 trim sheet 布局
```

## 变化测试

在参数极值测试：
- 最小尺度/密度
- 最大尺度/密度
- seed 0、42、9999（可复现性检查）

## 游戏导出决策

| 方案 | 什么时候 |
| --- | --- |
| 只在 Blender 保留程序化 | 迭代阶段 |
| Realize 单一变体 | 标准游戏道具 |
| 烘焙多个 seed 作为 LOD 变体 | 背景多样性 |
| 导出节点组到引擎 | 只在引擎支持时 |

## 判据

- seed 暴露且可复现
- 参数极值测试通过
- 导出前已 Realize
- Realize 后跑 `asset-optimization`
- `bkit_see` 出图检查各变体

## 禁止

- 没验证就把未 Realize 的几何节点导出到游戏
- 无限变化不做性能测试
- 需要手工主角质量时用程序化
- 跳过程序化输出的 UV 规划
- 硬编码随机数没有 seed 控制

## 缺口与绕行

- bkit 没有「Realize Instances」专用动词；用 `geometry_nodes.apply` 或 `bkit_exec`。
- 没有最小生成树/曲线重采样专用动词；用 `curve.*` 或 `bkit_exec`。
- 没有节点类型自动补全；先 `geometry_nodes.list` 看现有节点。
- 没有参数极值批量测试；用 `geometry_nodes.set_node` + `bkit_see` 手工测。
