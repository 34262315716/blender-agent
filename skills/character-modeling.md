---
name: character-modeling
description: 按参考图做角色（头/身子/五官/尾巴）：细分摆形、删半边、镜像三纪律、配件按头对称、曲线尾巴、父子级收尾；匹配「角色建模」「做只小动物」「按图捏头」「镜像对称」「做耳朵」「做只狐狸」
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 角色建模（character-modeling）

## 什么时候用

做对称的有机角色白模（动物、人物头部、身体），有正/侧参考图可以描。
只覆盖白模：不含 UV、绑定、毛发、材质细化。

## 输入

- 正视图 + 侧视图参考图（没有就让用户提供，别估比例）
- 大致尺寸与头身比
- 是否对称（对称才走镜像流程）

## 步骤

### 1. 参考图（object.empty_image）

人类参数（视频 t=150 面板逐字读到）：

| 字段 | 值 |
|---|---|
| 尺寸 | 5 m |
| X 向偏移量 / Y | -0.20 / -0.50 |
| 深度 | 前（盖在模型前面） |
| 不透明度 | 0.223 |
| 图像 | cover1.jpg（sRGB） |

```text
object.empty_image {path:"...cover1.jpg", size:5.0, depth:"FRONT", opacity:0.223,
                    location:[0,-0.5,0]}
```

depth=FRONT 会开 show_in_front，描图时挡在模型前面；描完用
`object.set_visible {viewport:false}` 或 `{render:false}` 收掉。

### 2. 头部：细分 → 摆形 → 应用 → 删半边 → 镜像

~~~text
1. object.create name=狐狸头 shape=cube size=1
2. modifier.add type=SUBSURF levels=2
3. 读顶点 → 按参考图改坐标（此时是低模）
4. modifier.apply name=Subdivision            # 应用细分（已可用）
5. mesh.delete kind="VERT" indices=[x>0 的所有顶点] context="VERTS"
6. modifier.add type=MIRROR name=Mirror
7. modifier.set name=Mirror use_clip=true      # 范围限制，防中间点被拉过界
8. meshx.shade smooth=true
~~~

镜像三纪律：
- **先镜像后细分**：先细分后镜像，中线出硬棱 → `modifier.move name=Mirror index=0`
- **勾范围限制**：`use_clip=true`
- **配件要设镜像物体**：`mirror_object="狐狸头"`

### 3. 耳朵：挤出 + 耳窝

~~~text
1. bkit_query what="faces" → 选头顶两侧 4 个面
2. mesh.extrude offset=[0,0.15,0.35] faces=[...]        # 拉出耳朵
3. mesh.inset thickness=0.02 faces=[耳朵内侧 2 面]
4. mesh.extrude offset=[0,0,-0.03] faces=[内插出的面]    # 往里推做耳窝
5. meshx.shade smooth=true
~~~

可用 `mesh.slide {edge, verts:[一个端点], factor:0..1}` 沿边滑动耳朵边界点；factor=1 会与另一端点重合，但不会焊接。也可直接给坐标。

### 4. 身子：细分 1 → 挤腿/手 → 镜像

~~~text
1. object.create name=狐狸身子 shape=cube size=1
2. modifier.add type=SUBSURF levels=1
3. modifier.apply name=Subdivision
4. 读顶点 → 把顶上一圈 z 拉平（等价人类 SZ0）→ mesh.transform 或重建
5. mesh.extrude offset=[0,0,-0.4] faces=[底面]          # 长腿
6. mesh.extrude offset=[0.1,0,0.2] faces=[侧面]         # 长手
7. modifier.add type=MIRROR name=Mirror + set use_clip=true
8. modifier.move name=Mirror index=0                    # 镜像在细分之前
~~~

做手时面太少选不准：先 `modifier.apply` 把细分烘焙，或用 `mesh.inset` 从大面里长出小块。

### 5. 五官：配件单独做 + 按头镜像

~~~text
1. 鼻子：object.create shape=cube → SUBSURF levels=3 → 改顶点捏形
2. meshx.set_origin type="GEOMETRY"                    # 原点归几何中心
3. 眼睛：object.create shape=cube → SUBSURF levels=2 → 压扁 → 旋转贴合
4. modifier.add type=MIRROR name=Mirror
5. modifier.set name=Mirror mirror_object="狐狸头"     # 按头的中心线对称
~~~

没设 `mirror_object` 时眼睛按自身原点镜像 → 看起来「加了镜像没反应」。

### 6. 尾巴：曲线 + 倒角

~~~text
1. curve.create name=尾巴 kind=PATH points=[[0,0.6,0],[0.3,0.6,0.4],[0.5,0.6,0.9]]
2. curve.bevel depth=0.12 resolution=6 fill_mode="FULL"
3. curve.set_point index=0 radius=1.4      # 根粗
4. curve.set_point index=2 radius=0.6      # 尖细
~~~

### 7. 收尾：集合 + 应用缩放 + 父级

~~~text
1. collection.create name=狐狸 → collection.assign object=狐狸头/身子/鼻子/眼睛/尾巴
2. transform.apply scale=true（有任何非 1 缩放时）
3. object.parent parent="狐狸头" parent_type="OBJECT" keep_transform=true   # 身子/配件挂到头下
4. 空物体总控用 `object.create` 配合 `type="EMPTY"` 创建，再逐件设置父级。
~~~

## 判据

- 全部部件在同一集合：`what=list` 能看到
- 镜像后 X 尺寸是半边宽度的 2 倍
- `what="modifiers"` 能读回 mirror_object 字段
- `bkit_see` 正/侧两视图比例与参考图接近、无穿模

## 常见坑

- **先镜像后细分**，反了中线硬棱。
- **镜像必勾范围限制**：否则调中间点会把另一半拉裂。
- **配件镜像前先 `set_origin GEOMETRY`**。
- **眼睛镜像要设 mirror_object**。
- **缩放一律用 `mesh.scale`（编辑模式缩放，不动 obj.scale）**；若已有非 1 缩放（旧做法）必须 `transform.apply scale`，否则后续修改器全变形。
- **不要用中文命名**：名字要能稳定引用。
- **小配件细分到 3 级就够**：再高面数暴涨且不好改。

## 缺口与绕行

| 缺什么 | 怎么绕 | 绕不了怎么办 |
|---|---|---|
| 不规则网格按 X 坐标筛半边顶点 | 用 `bkit_query what=vertices` 配 `source:"ORIGINAL"`、`space`、`axis`、`min/max` 和分页，再将索引交给 `mesh.delete` | 每次拓扑修改后重新查询；EVALUATED 顶点索引不可直接用于编辑 |

参考图用 `object.empty_image`，单独隐藏用 `object.set_visible`，圆环化用 `mesh.circle`。
