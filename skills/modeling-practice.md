---
name: modeling-practice
description: 五个小模型串成一套完整练习（蘑菇/树桩/花朵/树干/龟背竹），提炼五条可复用造型套路；匹配「练手」「建模练习」「从头做一个场景」「这个形状该用什么方法」
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 建模练习（modeling-practice）

## 什么时候用

要从零做一个完整小场景、不知道从哪下手；或拿到一个形状，想判断它属于哪条套路。
本卡不教参数，教**选路**：五条套路各对应一类形状。

## 输入

- 场景清单（要哪几样东西）
- 每样的方向性描述（直立/下垂/分叉/带洞/贴曲面）
- 总尺寸与摆放位置

## 步骤

### 开工前（五条套路共用）

~~~text
1. bkit_query target=scene what=list            # 场景干净，无残留
2. stage.units（METRIC / scale_length=1.0）    # 单位统一
3. collection.create name=练习                  # 所有对象都 assign 进去
4. 建一个 1 m 立方体当标尺再删掉                 # 确认视口单位与数字对得上
5. 每个模型做完就命名（英文/拼音）+ 归集合
~~~

### 套路 1：变形流（蘑菇）——基础体 + 修改器改形

适合规整几何、只需弯/鼓/拉长的东西。

~~~text
1. object.create shape=cube（或 cylinder）
2. modifier.add type=SUBSURF levels=2
3. 读顶点改坐标，捏出伞形
4. modifier.apply name=Subdivision            # 应用后可继续挤面
5. modifier.add type=SIMPLE_DEFORM deform_method=BEND angle=0.8 deform_axis=X
6. 原点=弯曲支点：先 meshx.set_origin type="GEOMETRY" 或 transform.set
7. 两个方向弯 → 叠第二个 SIMPLE_DEFORM
~~~

### 套路 2：生长流（树桩）——从一个体反复挤出

适合有根系、有分叉的东西。

~~~text
1. object.create shape=cylinder（顶点 12 起）
2. 拉长 → 数圈 mesh.extrude 往外长根
3. 分叉：mesh.inset + mesh.extrude 两连击
4. 从主体剥一块：meshx.separate type=SELECTED faces=[...]
5. 底面拉平：读顶点 → mesh.transform 把 z 归零
~~~

### 套路 3：复制流（花朵）——一个单元绕轴复制

适合中心对称的重复结构。

~~~text
1. 做一个花瓣：object.create shape=plane → SUBSURF levels=2 → 改顶点成花瓣
2. 花瓣偏到一侧（轴心落在根部）
3. 自己算矩阵（bkit 无旋绕）：
   for i in range(7): angle = -320°/7 * i
     object.duplicate → transform.set location=R(angle)@p, rotation_euler=[0,0,angle]
4. 视频实测：7 步 × 320° → 8 瓣（第 8 瓣与原始重合，所以步数 7）
~~~

### 套路 4：包裹流（树干 + 缩裹）——薄片贴曲面

适合在曲面上铺一层东西。

~~~text
1. 底体：object.create shape=cylinder → 挖空（mesh.delete 或重建）
2. 薄片：从底体 separate 一块面，或单独建平面
3. 薄片先加密：meshx.subdivide cuts=...
4. modifier.add type=SHRINKWRAP target="树干"
5. 再 modifier.add type=SOLIDIFY thickness=0.01   # 先缩裹贴合，再加厚度
~~~

### 套路 5：描边流（龟背竹）——参考图 + 逐点摆

适合不规则、带洞、带豁口的有机轮廓。

~~~text
1. object.create name=叶 shape=plane
2. meshx.subdivide cuts=... 出够多的点
3. 按参考图坐标逐个 mesh.transform（人类「选边 → E → 挪点」的数字化）
4. 打洞：mesh.inset + mesh.extrude 往里推
5. 多余边：mesh.delete kind="EDGE" 或 mesh.merge 融并
6. 加厚度：modifier.add type=SOLIDIFY thickness=0.01
7. 边缘圆：modifier.move SUBSURF 到 SOLIDIFY 下面
~~~

### 选用表

| 形状特征 | 套路 | 主用动词 |
|---|---|---|
| 规整体只改形 | 变形流 | SUBSURF + SIMPLE_DEFORM + apply |
| 有分叉/根系 | 生长流 | mesh.extrude + meshx.separate |
| 中心对称重复 | 复制流 | object.duplicate + transform.set |
| 薄片贴曲面 | 包裹流 | SHRINKWRAP + SOLIDIFY |
| 不规则带洞轮廓 | 描边流 | subdivide + mesh.transform + delete/merge |

## 判据

- 每个模型能被单独选中、单独移动：`what=list` 列全
- 比例一致：`dimensions` 与场景尺度对得上（别做出 10 m 的蘑菇）
- 顶部/底部不悬空：`bkit_verify location` 抽查 z
- `bkit_see` 全景图无互相穿插

## 常见坑

- **面越少越好控制**：视频原话「再复杂的模型，建模时也尽量让面少一点」。
- **先定方向再定数量**：阵列/旋绕/挤出都一样。
- **原点决定形变结果**：弯曲、旋绕、镜像全看原点。
- **物体模式缩放过先 `transform.apply scale`**。
- **参考图用独立集合**：人类关「可选」，bkit 只能隐藏集合。
- **做完一个就命名 + 归集合**：五个模型不整理，后面找不到。

## 缺口与绕行

| 缺什么 | 怎么绕 | 绕不了怎么办 |
|---|---|---|
| 吸附（面投射/旋转对齐目标） | `bkit_query what=geometry` 拿面中心与法线，自己算落点与朝向 | 需要「拖一下自动贴面」的手感**做不了** |
| 比例编辑（衰减编辑） | 逐点 `mesh.transform` | 拖一点带一片的连带变形**做不了** |
| 旋绕工具（Spin） | 自己算旋转矩阵 + `object.duplicate` | 需要旋绕参数实时可调时**做不了**（矩阵写死） |
| 参考图 empty | 平面 + 贴图材质 | 描图体验**做不了** |
| 切刀 knife / 断开 rip | 无端面；用 `mesh.delete` + `mesh.fill` 近似 | 自由切割与真正撕开**做不了** |
| LoopTools 圆环 | `mesh.inset` 近似 | 方孔变真圆**做不了** |
| 3D 光标 | 无；直接用坐标参数代替 | 需要游标当中心时**做不了**（但可用坐标代替） |

原缺口里「应用修改器 / 删除 / 父子级」**均已补**，可直接用。

## 附：练习验收清单

~~~text
□ 五个模型各自命名、在独立集合
□ dimensions 合理（蘑菇≈0.3 m、树桩≈1 m、花≈0.2 m、树干≈2 m、龟背竹叶≈0.5 m）
□ 全部原点在底部
□ 没有对象带非 1 的 scale
□ 渲一张全景：无穿插、无悬空
~~~
