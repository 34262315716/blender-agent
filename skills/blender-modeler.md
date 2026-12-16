---
name: blender-modeler
description: 通用建模：编辑模式、修改器栈、集合、精度建模、吸附、实例化、法线与清理；匹配「建模」「modeler」「白模」「修改器」「清理」「集合」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 通用建模（Blender Modeler）

所有 Blender 几何工作的基础技能，默认非破坏式。

## 什么时候用

- 白模与一级/二级形体
- 专业卡没覆盖的通用网格编辑
- 场景组织、集合、实例
- 修改器栈管理
- 清理：合并、法线、松散几何
- 吸附与数值输入的精度建模

## 核心流程

```text
1. 场景设置     → 集合、尺度参考、命名
2. 白模         → 基本体、镜像、阵列
3. 形体精修     → 编辑模式或修改器编辑
4. 修改器栈     → 非破坏细节
5. 清理         → 合并、法线、流形检查
6. 交接         → UV/材质或专业卡
```

bkit 动词：`object.create` / `meshx.primitives` / `transform.set` / `mesh.extrude` / `mesh.inset` / `mesh.bevel` / `mesh.loop_cut` / `mesh.transform` / `meshx.merge_by_distance` / `meshx.recalc_normals` / `meshx.shade` / `modifier.add` / `modifier.set` / `modifier.apply` / `collection.create` / `collection.assign`。

## 场景组织

```text
COL_Project
├── COL_Reference      # 尺度参考、正交图
├── COL_Blockout       # 临时白模
├── COL_Geo            # 最终几何
├── COL_Collision      # 碰撞代理
└── COL_Instances      # 实例化空物体/集合
```

命名：`SM_` 前缀。

## 修改器栈原则

推荐顺序（从下到上）：

```text
1. Mirror          # 对称
2. Array           # 重复
3. Solidify        # 厚度
4. Boolean         # 切割（导出前尽量保持活动）
5. Bevel           # 边缘细节
6. Weighted Normal # 硬表面着色
7. Subdivision     # 只在拓扑支持时
```

**规则：**
- 布尔保持活动直到导出准备
- 拓扑定稿后才应用镜像
- 没有支撑循环不要叠多个细分
- 复杂修改器在对象自定义属性里记录用途

## 编辑模式要点

`mesh.*` / `meshx.*` 和查询（`vertices` / `faces` / `mesh_quality` 等）在 OBJECT 和 EDIT 模式下都能用，不需要先退出编辑模式；`bkit_see viewport=true` 可截当前 3D 视口看实时效果。

| 操作 | 什么时候用 | bkit |
| --- | --- | --- |
| 挤出 | 从面加厚度 | `mesh.extrude` |
| 内插 | 面板线、边框 | `mesh.inset` |
| 环切 | 加分辨率 | `mesh.loop_cut` / `meshx.loop_cut` |
| 切割 | 自定义切线 | `mesh.bisect` / `mesh.free_cut` |
| 连续切割 | 共面区域上的连续折线 / 多条折线切缝（只沿线切，闭合环可切出内面） | `mesh.knife` |
| 按距离合并 | 清理重复点 | `meshx.merge_by_distance` |
| 重算法线 | 修着色问题 | `meshx.recalc_normals` |

## 精度建模

- 按需要开网格/顶点/边吸附（`transform.snap`）
- 精确尺寸用数值输入
- 模块化对齐把游标放世界原点（`scene.cursor`）
- 布尔前应用缩放（`transform.apply`）
- 建筑精度用正交视图

## 实例化策略

| 方法 | 用途 |
| --- | --- |
| 关联复制（Alt+D） | 相同道具，可做变化 |
| 集合实例 | 模块化套件 |
| 几何节点 | 程序化散布 |
| 阵列修改器 | 线性重复 |

重复元素优先用实例而不是复制几何。

## 自定义法线

- 按角度开启自动平滑（硬表面 30°–60°）
- 硬表面用 Weighted Normal 修改器，不加几何
- 明确标记锐边控制倒角
- 重拓扑交接前清除自定义分离法线

## 清理清单

- [ ] 按距离合并（默认阈值 0.0001m）
- [ ] 删除松散几何
- [ ] 删除内部面
- [ ] 重算法线朝外
- [ ] 修改器依赖缩放时应用缩放
- [ ] 验证流形（除非有意，否则无洞）
- [ ] 检查三角面数对比预算

## 判据

- `bkit_query what=mesh_quality` 无缺陷
- `bkit_query what=geometry` 面数符合预算
- 修改器栈顺序正确（`bkit_query what=modifiers`）
- `bkit_see` 出图检查

## 禁止

- 剪影没批准就删白模
- 过早应用所有修改器
- 留默认名（Cube.001）
- 没有尺度参考就建模
- 跳过清理阶段

## 缺口与绕行

- 自动平滑用 `meshx.auto_smooth {angle}`。
- 清除自定义法线用 `meshx.clear_custom_normals`。
- 集合实例用 `object.instance {collection}`（对象须是 EMPTY）。

## 编辑模式「看见」与选区（2026-12-16）

- 只读查选区：`bkit_query {target: "object", what: "selection", name: "<物体>"}` → 当前模式 + 选中点/边/面索引与计数。
- 点线面操作省略元素参数时默认作用于当前选区（无选区回退全部）：先 `mesh.select` 再 `mesh.transform` / `extrude` / `inset` / `bevel` / `triangulate` / `spin` / `set_skin_vertex`；编辑模式下 `mesh.delete` / `fill` / `rip` 也默认用选区，`meshx.separate type=SELECTED` 读实时面选区。
- 视口视角：`ui.view {direction: "front"|"iso"|..., object: "<物体>", distance, perspective: "PERSP"|"ORTHO"}`；`yaw`/`pitch` 可绕轨道角度。
- 视口快照：`bkit_see {viewport: true}` 不渲染、即时返回 PNG（六种 Blender 模式均可用）；`ui.shading {type: "SOLID"}` 去掉材质/灯光干扰。
- 每次编辑返回值带 `state` 摘要（mode、focus、active、workflow 进度、网格 verts/edges/faces 与 selected 选中计数），不用再单独查询。
- **缩放一律用 `mesh.scale`**（编辑模式缩放：改顶点、不动 obj.scale）；不要用 `transform.set {scale}` 做物体模式缩放（会改 obj.scale 数字，返回带 warning）。

## 操作实时场景的底线（移植自 InfHeartOS blender-scripting-guidelines）

- 先看再动：`bkit_query` 先读场景/对象，`bkit_see` 看画面；改后必看，不描述没看过的结果
- datablock vs object：mesh data 可被多个对象共享（链接复制），改 data 会影响所有用户
- active vs selected：bkit 的 target 是名字，不依赖选区；`operator.call` 这类 bpy.ops 会用 active/selection
- mode 与 context 依赖：编辑模式/物体模式切换用 `meshx.mode`；bpy.ops 需要正确的 area/region 上下文
- depsgraph 更新：改完属性后 `view_layer.update()` 才反映到 evaluated
- 坐标空间与旋转模式：local/world；rotation_euler vs rotation_quaternion vs rotation_mode
- 三套可见性系统：hide_viewport / hide_render / hide_select（`object.set_visible` 的 viewport/render/selectable）
- 单位：`stage.units`；1 单位 = 1 米

