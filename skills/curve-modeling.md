---
name: curve-modeling
description: 用曲线做管子/藤蔓/弯叶，用父子级把零件挂成一棵树，用蒙皮修改器长分叉树枝；匹配「曲线做管子」「藤蔓」「弯叶」「倒角深度」「父子级」「蒙皮树」「NURBS 权重」
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 曲线建模 · 父子级 · 蒙皮

## 什么时候用

要做管状/藤状/线状东西（曲线 + 倒角比一截截建圆柱快一个数量级）；要让零件跟着一个物体动（父子级）；要做反复分叉的树枝/鹿角（蒙皮）。

## 输入

- 路径关键点坐标（从参考图量或用户给）
- 管径（米）、截面段数、是否需要封盖
- 分支结构（几个分叉、每段多粗）

## 步骤

### 1. 建曲线

| 类型 | 命令 | 适合 |
|---|---|---|
| 贝塞尔 | `curve.create kind="BEZIER" points=[[0,0,0],[0,0,1]]` | 要精确经过某点、要控制杆 |
| NURBS | `curve.create kind="NURBS" points=[...]` | 平滑长弧，少点就够 |
| 路径 | `curve.create kind="PATH" points=[...]` | 弯叶/藤蔓主路径 |

改点：`curve.set_point index=1`，可传 `co` / `handle_left` / `handle_right` / `radius` / `tilt` / **`weight`（NURBS 权重，已可用）**。
加点 `curve.add_point index=2`；删点 `curve.remove_point index=1`；闭合 `curve.cyclic closed=true`。

### 2. 倒角成管（四参数全可用）

~~~text
bkit_edit target=藤蔓 domain=curve verb=bevel props={"depth":0.1,"resolution":4,"fill_mode":"FULL"}
bkit_edit target=藤蔓 domain=curve verb=bevel props={"bevel_mode":"OBJECT","bevel_object":"贝塞尔圆"}
bkit_edit target=藤蔓 domain=curve verb=bevel props={"bevel_mode":"PROFILE","bevel_profile":"曲线.001"}
~~~

| 参数 | 实测值 | 说明 |
|---|---|---|
| `depth` | 0.1 m | **半径**不是直径 |
| `resolution` | 4 | 截面圆段数（不是路径平滑度） |
| `fill_mode` | FULL | 封盖 |
| `taper_object` | — | 用另一条曲线控制粗细变化（参数存在，用法未确认） |

逐点粗细：`curve.set_point index=2 radius=0.5`（人类 Alt+S；0.5 = 该点一半粗）。
物体模式与 depth 互斥：切到 OBJECT/PROFILE 后 depth 失效。

### 3. 曲线修改器：让网格沿曲线弯

~~~text
1. curve.create kind="PATH" points=[[0,0,0],[0,1,0],[0,2,0.5]]
2. modifier.add target=叶子 type=CURVE object="路径曲线"
3. modifier.set target=叶子 name=Curve deform_axis="Z"
4. curve.set_point 改控制点 → 模型跟着弯
~~~

形变轴选错会把模型拧歪，设完先 `bkit_see`；曲线删了模型弹回。

### 4. 父子级（已可用）

~~~text
bkit_edit target=叶子 domain=object verb=parent props={"parent":"藤蔓","parent_type":"OBJECT","keep_transform":true}
bkit_edit target=叶子 domain=object verb=parent_clear props={}
~~~

规则：一个父级可以有多个子级，一个子级只能有一个父级；换父级是替换不是叠加。
`parent_type="VERTEX"` 可让子级跟着父级某个顶点走（配合 `parent_vertices`）。

### 5. 蒙皮（白名单已补）

~~~text
1. object.create name=枝条（传 verts/edges 的边链）
2. bkit_edit target=枝条 domain=modifier verb=add props={"type":"SKIN"}
3. mesh.set_skin_vertex（逐点半径，参数查 catalog）
4. bkit_edit target=枝条 domain=modifier verb=add props={"type":"SUBSURF","levels":1}
5. 平滑着色要勾蒙皮面板开关，右键平滑对它无效
~~~

顺序：**蒙皮在前、细分在后**；反了皮套在密网格上，分叉处会烂。

### 6. 一条藤蔓的完整链路（父子级已可用）

~~~text
1. curve.create name=藤蔓 kind=PATH points=[[0,0,0],[0,0,1],[0.4,0,2],[0.2,0,3]]
2. curve.bevel depth=0.03 resolution=4 fill_mode="FULL"
3. object.create name=叶子 shape=plane size=0.3
4. 沿曲线采样 8 个点（t=0..1），算每个点的位置与切线
5. 逐个 object.duplicate → transform.set（位置=采样点，rotation=切线朝向）
6. 逐片 parent 到藤蔓：object.parent parent="藤蔓" parent_type="OBJECT" keep_transform=true
7. 之后移动藤蔓，整串叶子跟着走
~~~

第 4 步是 AI 必须自己做的部分：人类把叶子父级到曲线、勾「顶点（基于三点）」就自动跟随，bkit 只能先算好 8 个落点。

## 判据

- 加倒角后 `what="get"` 的 dimensions 两轴 ≈ 2×depth
- 曲线修改器加完面数不变但 dimensions 变化（形变不是重建）
- 父子级后移动父级，`bkit_query` 读子级 location 应跟着变
- `bkit_see` 渲一帧：管子无折角（分段够）、无开口（封盖生效）

## 常见坑

- **depth 是半径**：要 0.2 m 粗的管，depth 给 0.1。
- **resolution 是截面段数**，路径平滑靠曲线自身 `resolution_u`。
- **曲线属性只有选中曲线时才出现**：bkit 直接给 target，别把 target 写成网格对象。
- **挪模型要连曲线一起挪**：否则二次形变；两者都设了同一父级就一起动。
- **父子级不是集合**：只想一起显示/隐藏用 `collection`。
- **蒙皮半径与曲线半径是两个入口**：蒙皮用 `mesh.set_skin_vertex`，曲线用 `curve.set_point radius`，别混。

## 缺口与绕行

| 缺什么 | 怎么绕 | 绕不了怎么办 |
|---|---|---|
| 2D 曲线填充模式（2D 轮廓拉成面） | 快照未列 `fill_mode` 的 2D 取值，**未确认**；先查 `bkit_catalog domain=curve verb=bevel` | 2D 填充若确实不支持，改用网格重建轮廓面 |
| 曲线布尔/切割 | 无 | 先用 `curve.convert_to_mesh` 转网格，再用 `mesh` 域操作 |

原缺口里「曲线倒角四参数 / NURBS 权重 / 父子级 / SKIN 白名单」**均已补**，直接用上面命令。
