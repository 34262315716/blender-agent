---
name: mesh-editing
description: 改网格拓扑：选择/删除/填充/山格填充/桥接/挤出（区域/沿法线/各自）/内插/倒角/环切/融并/断开撕裂/局部顶点变换，全部有原生动词；匹配「挤出」「内插」「倒角」「环切」「挖洞」「封口」「桥接」「删面」「合并点」「选一圈」「撕开」「断开」；改拓扑不可逆，能用修改器先用修改器
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 网格编辑

## 什么时候用

改底层拓扑时用：从基础体长出手脚耳朵、给管件加分段、把两个开口接起来、挖洞/封口、删掉多余的面、移动一组顶点。
能靠修改器出效果的先试 `modifiers`（非破坏）；只有必须动顶点/面时才用 `mesh`。

## 输入

- 对象名（`bkit_query target=object what=list` 确认存在且是 MESH）
- 要改的**索引**：面/边/顶点索引从 query 拿，不要凭位置猜
- 要动的范围：先用 `what=neighbors|loops|connected|path` 把拓扑关系查出来

## 步骤

### 1. 先查拓扑，再动手

~~~text
bkit_query target=object what=vertices name=对象 props={"source":"ORIGINAL","space":"WORLD","axis":"Z","min":0}  # 坐标筛选，可分页
bkit_query target=object what=faces    name=对象 limit=500     # 面索引 + 顶点
bkit_query target=object what=edges    name=对象 limit=500     # 边索引 + 顶点
bkit_query target=object what=geometry name=对象               # 面中心/面积/法线
bkit_query target=object what=neighbors name=对象 face=12      # 邻接
bkit_query target=object what=loops     name=对象 edge=37      # 边环
bkit_query target=object what=connected name=对象 face=12      # 连通块
bkit_query target=object what=path      name=对象 face_a=3 face_b=9  # 最短路径
~~~

`neighbors/loops/connected/path` 的参数名以 `bkit_catalog` 为准（快照未列全，调用前查一次）。
`vertices` 支持 `source=ORIGINAL|EVALUATED`、`space=LOCAL|WORLD`、`axis` 配合 `min/max` 筛选；`limit/offset` 可分页。只有 `ORIGINAL` 的索引可用于编辑。`mesh_quality` 可查边界边、非流形边、游离边、孤立顶点和零面积面。

`surface_relation` 可估算两个表面的距离、相交、包含与方向性支撑；开网格的包含结果为 `null`，支撑估计不代表稳定。

### 2. 选择：用 mesh.select 落地

~~~text
bkit_edit target=对象 domain=mesh verb=select props={"faces":[3,4,5],"mode":"ADD"}
bkit_edit target=对象 domain=mesh verb=select props={"mode":"NONE"}        # 清空
~~~

`mode` 的取值（SET/ADD/SUB/TOGGLE/NONE 之类）以 catalog 为准；除 select 外，多数动词仍支持直接传 `faces`/`edges` 索引，**直接传索引更省一步**。

### 3. 常用操作：全部有动词

| 操作 | bkit 调用 | 关键参数 |
|---|---|---|
| 挤出（区域） | `mesh.extrude {offset:[0,0,0.3], faces:[...]}` | REGION：一坨；offset 米；faces 可省（全选） |
| 挤出（沿法线） | `mesh.extrude {mode:"ALONG_NORMAL", offset:[0,0,0.3], faces:[...]}` | 每个面沿自己法线推，offset 只取长度（可省=0.1） |
| 挤出（各自独立） | `mesh.extrude {mode:"INDIVIDUAL", offset:[...], faces:[...]}` | 每个面自己一团，不共享边 |
| 流形挤出 | `mesh.extrude {mode:"MANIFOLD", offset:[...], faces:[...]}` | 闭合网格上的一个连通部分面集；offset 必须非零 |
| 沿边滑点 | `mesh.slide {edge:12, verts:[一个端点], factor:0.5}` | `factor` 范围 0..1；1 会与另一端点重合，但不会焊接 |
| 面内折线切割 | `mesh.free_cut {face:0, start_vert:0, end_vert:2, points:[[...]]}` | 单个共面多边形内，从边界到边界；1–128 个局部坐标折点 |
| 连续折线切割 | `mesh.knife {face:0, points:[[...]]}` 或 `{lines:[[...],[...]]}` | 只沿线段切（不再延长成整条直线）；开放折线起止在共面区域边界上；闭合环用两条桥边接到边界（会留下桥边）；多条 lines 一次切 |
| 断开撕开 | `mesh.rip {verts:[...]}` 或 `{edges:[...]}` | 优先给 verts（自动取相邻边）；**单条边真机 no-op**，看返回的 `split` 布尔确认有没有撕开 |
| 旋绕复制 | `mesh.spin {center:[x,y,z], axis:"Z", steps:7, angle:350}` | 绕轴扫掠；angle 给**度**；steps 是复制份数（≤256） |
| 平面切分 | `mesh.bisect {plane_co:[0,0,0], plane_no:[0,0,1]}` | 平刀切一刀；`clear_inner`/`clear_outer` 删掉一侧 |
| 圆环化 | `mesh.circle {verts:[...], radius:1.0}` | 把一圈点排成正圆；不传 verts 用当前选择 |
| 衰减变换 | `mesh.transform {verts:[...], matrix:..., center:[0,0,0], falloff_radius:1.0, falloff_type:"SMOOTH"}` | 按到中心的距离加权；不给 radius 就是等量移动 |
| 编辑模式缩放 | `mesh.scale {verts:[...], scale:[2,2,2], center:[...]}` | 围绕中心缩放选中顶点（省略 verts 用当前选区），**不改 obj.scale**；缩放一律用这个，不要用 `transform.set {scale}`（物体模式缩放） |
| 内插 | `mesh.inset {thickness:0.05, faces:[...]}` | thickness 米 |
| 倒角 | `mesh.bevel {width:0.02, segments:2, edges:[...]}` | width 米 / segments 1–6 |
| 环切 | `meshx.loop_cut {at:1, axis:"X"}` | at=第几段、axis=X/Y/Z |
| 融并 | `mesh.merge {verts:[7,9], mode:"CENTER"}` | mode：到中心/游标/塌陷/距离等，取值查 catalog |
| 删除 | `mesh.delete {kind:"FACE", indices:[12], context:"FACES"}` | kind=VERT/EDGE/FACE；context 决定是否连带 |
| 填充 | `mesh.fill {edges:[...]}` | 给一圈边，封成一个面 |
| 山格填充 | `mesh.grid_fill {edges:[...]}` | 边数必须偶数 |
| 桥接 | `mesh.bridge {edges_a:[...], edges_b:[...], segments:1}` | 两圈边在同一物体 |
| 局部顶点变换 | `mesh.transform {verts:[...], ...}` | 参数结构查 catalog（快照未列全） |
| 分离 | `meshx.separate {type:"SELECTED", faces:[...]}` | LOOSE=按连通块，SELECTED=按面 |
| 合并物体 | `meshx.join {objects:["A"], name:"B"}` | 名字数组 |
| 三角化 | `mesh.triangulate {faces:[...]}` | 省略=全选 |

**索引一律来自 query**；批量做多步用 `bkit_txn`（≤32 步，先 dry_run）。

### 4. 一个完整例子：六边螺母

~~~text
1. object.create name=螺母 shape=cylinder size=1
2. 自己算 6 个顶点坐标 → mesh.transform 或重建网格把它们排成正六边形
3. mesh.inset thickness=0.15 faces=[顶面, 底面]          # 上下各内插一圈
4. mesh.extrude offset=[0,0,-0.35] faces=[新内圈面]       # 挤厚度
5. mesh.delete kind="FACE" indices=[内圈面] context="FACES"   # 挖孔
6. mesh.bevel width=0.02 segments=2 edges=[上下两圈边]
7. meshx.shade smooth=true
~~~

### 5. 参数怎么给

人类 Ctrl+B 后滚轮调段数、鼠标拉宽度；AI 一次给死并读回：

~~~text
bkit_edit target=对象 domain=mesh verb=bevel props={"width":0.02,"segments":2,"edges":[36,37]}
bkit_query target=object what=edges name=对象 limit=500   # 边数应约为原来 (2×segments+1) 倍
~~~

宽度典型 0.005–0.03 m；超过 0.05 m 要确认不是把零件倒没了。

### 6. 挖洞：软表面走手动，不走布尔

布尔适合硬表面平板；**曲面或有细分的软表面挖洞用手动流程**，拓扑干净，细分后洞沿不会炸面。

~~~text
1. mesh.inset faces=[目标面] thickness=0.05
   # 内插一圈，得到洞沿；厚度就是洞沿宽度
2. mesh.extrude faces=[内插出的面] offset=[0,0,-0.1] mode=ALONG_NORMAL
   # 沿法线向内挤出，offset 的长度就是洞深
3. mesh.delete kind=FACE indices=[挤出后最里面那个面]
   # 删掉底面，洞就通了；删的是底面，不是洞沿
4. modifier.add type=SUBSURF levels=2
   # 细分把洞沿磨圆
~~~

要点：
- 内插厚度别太小，太薄细分后洞沿会塌成一条线
- 挤出方向沿法线向内；`offset=[0,0,-0.1]` 配 `ALONG_NORMAL` 时只取长度 0.1
- 删面之后拓扑变了，后续索引要重新 `bkit_query what=faces`
- 挤出后的底面是**纯新顶点**组成的面：查面时顶点索引全大于原顶点数的那个就是它（实测立方体 inset 后原 8 顶点，底面是 12–15）
- 洞沿要是四边面；内插出来的通常就是四边，别在三角面上内插
- 布尔留下的 ngon 细分会出怪面，这是软表面不走布尔的主要原因

### 7. 环切与选择的小抄

~~~text
# 给一个圆柱体加 4 段环切（沿 Z）
bkit_edit target=管 domain=meshx verb=loop_cut props={"at":4,"axis":"Z"}

# 给一端封口：先查那一圈边，再 fill
bkit_query target=object what=loops name=管 edge=12     # 拿到整圈边索引
bkit_edit target=管 domain=mesh verb=fill props={"edges":[12,13,14,15,16,17,18,19]}

# 两个开口桥接（同一边数）
bkit_edit target=管 domain=mesh verb=bridge props={"edges_a":[...],"edges_b":[...],"segments":1}
~~~

`loop_cut` 的 `at` 是「切成几段」不是「切在第几根边」，从中间切要配合后续 `mesh.transform` 挪位置。

## 判据

- 改完拓扑后用 `bkit_query` 的 `what="faces"` 或 `what="edges"` 读回 `total` 和元素索引。`what="get"` 只返回对象属性，不提供面数。
- 倒角后边数约为原来 (2×segments+1) 倍
- 填充/桥接后 `what="faces"` 能列出新面，且新面顶点数与输入边环一致
- `bkit_see` 出一张图：无破面、无黑面（反向法线）
- 分离后场景对象数 +1、原对象面数减少

## 常见坑

- **一次只做一个动词**，改完立刻读回；连续改出问题定位不到是哪一步。
- **把相关步骤放进 `bkit_txn`**。对象模式下启用全局撤销并保留至少两步历史。预检通过后传 `dry_run=false`。收到 `E_TXN` 时先读回网格，再按一次撤销可能影响更早的编辑。
- 挤出、环切、复制等操作超时后，若 `error.state` 是 `running`，等待执行结束并检查结果，避免重复修改。
- **先 `transform.apply` 再倒角**：物体 scale ≠ 1 时 bevel 宽度会被缩放放大缩小。
- **三角化之后选不了环**：`triangulate` 只用于导出前收尾，不要当清理手段。
- **分离后原物体少一块**：想保留原形先 `object.duplicate` 再分离副本。
- **内插厚度是米不是比例**：想要「按面大小成比例」得自己算。
- **山格填充必须偶数边**：奇数边会报错，先 `meshx.subdivide` 或加一条边。

## 缺口与绕行

| 缺什么 | 怎么绕 | 绕不了怎么办 |
|---|---|---|
| 跨多个面连续切刀（K） | `mesh.knife` 在共面区域（可跨多个共面面）只沿线段切；闭合环用桥边接边界；非共面/曲面路径仍不支持 | 曲面/跨朝向路径拆成共面段分别切或重建网格 |
| 挤出到光标（Extrude to Cursor） | `scene.cursor` 设光标 + `mesh.extrude` 算向量偏移 | 交互式拖拽**做不了**，但坐标能算 |
| `meshx.subdivide` 的 cuts 上限 | 未确认；大数值前先小样试（cut=10 已知可用） | 超过上限改用 `mesh.insert` 系列或多段做 |

其余原缺口（选择集、删除、填充、山格、桥接、局部顶点、融并、环切、邻接查询、面几何）**均已补**，直接用上面命令。
