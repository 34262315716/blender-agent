---
name: modifiers
description: 用修改器栈做形变与批量复制：细分/实体化/倒角/布尔/阵列/晶格/置换/简易形变/蒙皮，含栈顺序纪律与应用方法；匹配「加个细分」「倒个角」「阵列排一排」「晶格弯一下」「置换做地形」「蒙皮长树枝」「应用修改器」
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 修改器（modifiers）

## 什么时候用

要可回改的形状（厚度、倒角、孔洞、重复排列、不规则起伏），且同一参数后面还会反复调时用修改器。
修改器**从上到下依次执行**；顺序错一次，参数怎么调都救不回来。

## 输入

- 对象名 + 现有栈：`bkit_query target=object what="modifiers" name=对象`
- 参数目标值（下表是视频实测的典型量级）
- 布尔/缩裹/晶格需要**被引用的物体**先存在

## 步骤

### 1. 四个基础修改器

| 修改器 | 命令 | 实测参数 |
|---|---|---|
| 表面细分 | `modifier.add type=SUBSURF levels=2 render_levels=2` | Catmull-Clark；视图 1 / 渲染 2 |
| 实体化 | `modifier.add type=SOLIDIFY thickness=1.0 offset=1` | 简单型；1 m；偏移 1；边缘填充 |
| 倒角 | `modifier.add type=BEVEL width=0.11 segments=7` | 边模式；0.11 m；7 段；角度 30° |
| 布尔 | `modifier.add type=BOOLEAN object="柱体.001" operation="DIFFERENCE" solver="EXACT"` | 差值；物体；准确 |

螺母那组实测：实体化 `thickness=0.6 offset=-1.0000`；倒角 `width=0.06 segments=5`；刀具体 `柱体.004`。

### 2. 顺序纪律

~~~text
正确：实体化 → 布尔 → 倒角     （先加厚、再挖洞、最后倒角 → 洞边也有倒角）
错误：实体化 → 倒角 → 布尔     （倒角在挖洞前 → 洞边没有倒角）
~~~

改顺序：`modifier.move {name:"Bevel", index:1}`，移完 `what="modifiers"` 读回。

### 3. 阵列：三种偏移

| 偏移 | 命令 | 单位 |
|---|---|---|
| 相对 | `ARRAY count=24 relative_offset_factor=[0,0,1.8]` | 比例（1.8=错开 1.8 个自己） |
| 恒定 | `ARRAY count=4 constant_offset_displace=[1,0,0]` | 米 |
| 物体 | `ARRAY count=8 offset_object="纯轴"` | 由空物体决定，**累计** |

物体偏移的旋转/缩放是逐份累计：空物体转 39.9°，第 n 片就是 39.9°×n。

### 4. 晶格形变（lattice 域已可用）

~~~text
1. bkit_edit domain=lattice verb=create props={"name":"晶格"}       # 参数查 catalog
2. bkit_edit target=晶格 domain=lattice verb=set props={"resolution_u":3,"resolution_v":2,"resolution_w":3}
3. bkit_edit target=晶格 domain=lattice verb=set_point props={"index":..., "co":[...]}
4. bkit_edit target=叶子 domain=modifier verb=add props={"type":"LATTICE","object":"晶格"}
~~~

要点：晶格要**包住**物体；分辨率 3×2×3 才有中间控制点；栈序 `阵列 → 晶格 → 镜像`（先形变再镜像，两半都弯）。

### 5. 置换（纹理引用已可用）

~~~text
1. 先加密：meshx.subdivide cuts=30（平面）或 modifier.add SUBSURF levels=5（立方体）
2. modifier.add type=DISPLACE
3. modifier.set name=Displace props={"texture":"云絮"}     # 纹理名
4. modifier.set name=Displace props={"strength":1.0,"mid_level":0.5,"direction":"NORMAL"}
~~~

实测：平面 → 细分 30 → 置换（强度 1.000、中间值 0.500）；石头 → 立方体 + 细分 5 + 沃罗诺伊（尺寸 0.25→1.22、强度 0.5→0.3、间距矩阵「方形矩阵间隔」）。
**先有顶点再有位移**：4 个顶点的平面加置换几乎没变化，这是故意演示的坑。

### 6. 简易形变与蒙皮（白名单已补）

~~~text
bkit_edit target=杆 domain=modifier verb=add props={"type":"SIMPLE_DEFORM","deform_method":"BEND","angle":0.8,"deform_axis":"X"}
bkit_edit target=骨架 domain=modifier verb=add props={"type":"SKIN"}
~~~

弯曲支点 = 物体原点：先用 `meshx.set_origin type="GEOMETRY"` 或 `transform.set` 把原点挪到根部。
蒙皮之后再加 SUBSURF；平滑着色要勾蒙皮面板里的开关，右键平滑对它无效。

### 7. 应用：先看效果，再决定烘焙

**加完修改器不要马上 apply。** 修改器是活的，参数、顺序、开关都能再调；一旦 apply 就烧进网格，改不回来。
默认流程是「加 → 看 → 调 → 再看」，确认外形对了才应用：

~~~text
1. modifier.add ...                                  # 加
2. bkit_query target=object what=bounds name=对象     # 看尺寸/包围盒变化
3. bkit_see camera=... path=...                      # 出图看外形
4. 不对就 modifier.set 调参数 / modifier.move 调顺序 / 关掉 show_viewport 对比
5. 确认后才 modifier.apply                            # 烘焙，不可逆
~~~

> **工具会拦住没看就应用**：修改器栈一变（add/set/move/remove，以及物理碰撞、流体、粒子、置换、几何节点指派加的修改器），直接 `modifier.apply` 会返回 `E_CONFLICT`。用 `bkit_see` 传 `object=<对象名>` 自动取景出图（不用先摆相机），成功后才会放行；之后再改一次栈就要再看一次。只传 `camera` 不会解除门禁。

什么时候**必须**应用：要继续挤面/改顶点（mesh 动词只作用于原始网格）、要交付烘焙结果、要单独调阵列里的某一片。
什么时候**不该**应用：还在试参数、还要改栈顺序、只是想让视图变快（用 `show_viewport` 关掉即可）。

~~~text
bkit_edit target=对象 domain=modifier verb=apply props={"name":"Subdivision"}   # 应用单个修改器
bkit_edit target=对象 domain=transform verb=apply props={"scale":true}            # 应用已有非 1 缩放（新做法：缩放一律用 mesh.scale）
~~~

先 `transform.apply` 再倒角/实体化；应用后 `what="modifiers"` 里该条应消失，`what="get"` 的面数应变成求值后的数量。

## 判据

- `what="modifiers"` 读回栈与参数，顺序与目标一致（倒角在最后一条）
- 体积/面数变化方向正确：实体化让 dimensions 某轴变大、阵列让面数 ×count、布尔让面数变化
- `modifier.apply` 后栈里少一条、`what="get"` 面数变成求值后数量
- `bkit_see` 确认没有异常明暗（布尔 ngon 的典型症状）

## 常见坑

- **布尔会产生 ngon**：平滑着色后明暗错乱，视频原话「布尔慎用」。交付前三角化或加倒角硬化洞边。
- **软表面挖洞别用布尔**：曲面或有细分的模型走手动流程——内插 → 沿法线向内挤 → 删掉底面 → 表面细分，见 `mesh-editing` 第 6 节。布尔只适合硬表面平板。
- **实体化不是给封闭体加厚**：封闭网格会生成内外两层壳，厚度调 0 也不消失。
- **阵列「数量」是总份数**（含原始那份），不是「再复制几份」。
- **物体偏移的阵列不是独立对象**：要单独调一片，先 `modifier.apply` 烘焙（现在可用了）。
- **置换共用纹理**：复制物体会共享纹理，改一张全变；要独立就各自新建。
- **缩放非 1 时倒角变形**：缩放一律用 `mesh.scale`（obj.scale 保持 1）；已有非 1 缩放先 `transform.apply scale`。
- **布尔刀具挪走后洞会跟着挪**：刀具还在场景里才生效，删掉/移走效果就变。
- **`modifier.apply` 不可逆**：应用前先 `bkit_query what="modifiers"` 确认这条就是你要烘焙的。

## 缺口与绕行

| 缺什么 | 怎么绕 | 绕不了怎么办 |
|---|---|---|
| 视图随机色（建模时区分部件） | 无；用 `material.create` 给不同材质色 | 只能靠材质预览区分 |
| 空物体显示类型 | 无法改（`object.empty_image` 只做 IMAGE 型） | 空物体保持默认显示或参考图 |

原缺口里「应用修改器 / 应用缩放 / 纹理引用 / SIMPLE_DEFORM / SKIN / 晶格域」**均已补**，直接用上面命令。
