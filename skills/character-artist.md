---
name: character-artist
description: 角色建模：人体解剖、比例、面部拓扑、边循环、服装、头发、动画就绪网格；匹配「角色」「character」「人体」「面部」「服装」「头发」「边循环」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 角色建模（Character Artist）

生产级角色建模，拓扑支持动画。解剖准确或有意风格化。

## 什么时候用

- 人形角色创建
- 面部表情拓扑
- 服装与配件建模
- 头发卡片系统或风格化头发
- 角色比例与风格化

## 流程

```text
参考 → 比例白模 → 身体形体 → 四肢连接
    → 面部特征 → 边循环规划 → 细节
    → 服装（独立网格）→ UV 交接 → 绑定交接
```

bkit 动词：`object.create` / `meshx.primitives` / `meshx.subdivide` / `mesh.extrude` / `mesh.loop_cut` / `mesh.inset` / `mesh.bevel` / `meshx.separate`；镜像用 `modifier.add {type:"MIRROR"}`；对称用 `meshx.join` / `object.duplicate`。

## 比例标准

| 类型 | 头身比 | 备注 |
| --- | --- | --- |
| 写实成人 | 7.5–8 头 | 主角角色 |
| 风格化 | 4–6 头 | 夸张特征 |
| 英雄 | 8–9 头 | 动作游戏 |

先定比例再做细节。

## 边循环策略

关键循环位置：
- 眼睛：同心循环，用于眨眼/表情
- 嘴：至少 3 圈循环，用于唇部形变
- 下颌：沿下颌线的循环，用于开合
- 肩：三角肌循环，用于抬臂
- 肘/膝：3 圈循环防夹紧
- 髋：循环，用于分腿

## 面部结构

- 眼窝：内凹；眉弓明确
- 鼻子：鼻梁宽度匹配内眼角距离（写实）
- 嘴：下唇比上唇饱满（写实）
- 耳朵：对齐眉弓到鼻底
- 头骨基础形体在风格化中可见

## 服装流程

1. 先做身体（或用人体模型）
2. 复制身体面作为服装基础
3. 实体化/挤出做布料厚度
4. 分开网格：`SM_Char_[Name]_Body`、`SM_Char_[Name]_Cloth_[Piece]`
5. 服装不与身体共享 UV
6. 权重从身体传递（见 rigging 卡）

## 头发方案

| 方法 | 用途 |
| --- | --- |
| 头发卡片 | 游戏写实 |
| 曲线发丝 | 影视 |
| 风格化网格 | 低模/风格化 |
| 雕刻 | 主角烘焙 |

## 动画就绪要求

- 形变区域以四边面为主
- 主要形变区域没有极点（挪到隐藏区）
- 脸/颈/关节处边长均匀
- 可替换部件（头、手、装备）用独立对象

## 判据

- 比例符合参考（`bkit_query what=bounds` 量尺寸）
- 形变区域拓扑干净（`bkit_query what=mesh_quality`）
- 服装/配件独立网格
- `bkit_see` 出图对比参考

## 禁止

- 主要形变面用三角面
- 嘴角或内眼角有极点
- 身体与硬表面盔甲做同一个网格（分开）
- 没有参考就做面部相似度
- 面部面数过高再规划 LOD

## 缺口与绕行

- bkit 没有面部拓扑专用工具；用 `mesh.loop_cut` / `mesh.extrude` / `mesh.inset` 手工布线。
- 没有权重传递动词；用 `armature.bind` 或 `bkit_exec`。
- 没有头发卡片/曲线发丝专用动词；用 `curve.create` / `hair_curves.create`。
- 没有参考图投影工具；用 `object.empty_image` 做参考图。
