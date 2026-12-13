# 09 · 待补功能 TODO

> 本文保留 12 月 11 日的历史批次。当前优先级见 [12 月 13 日能力核对](10-capability-review.md)。

> 基线：2026-12-11 实跑 `bkit_catalog` 的 41 域版本。
> 来源：Kurt Blender 教程 7 集的「§AI 视角」逐条映射——人类建模动作里还没有对应动词的部分。
> 每条四段：现状 / 影响 / 修法 / 验收。按「影响多少日常建模动作」排序。

---

## 已完成（2026-12-04 ~ 12-11，不再列入 TODO）

选择集 `mesh.select`、删除 `mesh.delete`、填充 `mesh.fill`、山格填充 `mesh.grid_fill`、桥接 `mesh.bridge`、局部顶点变换 `mesh.transform`、融并 `mesh.merge`、环切 `meshx.loop_cut`、拓扑邻接查询（query: neighbors / loops / connected / path）、面几何属性（query: geometry）、应用修改器 `modifier.apply`、应用缩放 `transform.apply`、父子级 `object.parent` / `parent_clear`、晶格域 `lattice`、曲线倒角四参数 `curve.bevel`、NURBS 权重、SIMPLE_DEFORM / SKIN 白名单、纹理引用（DISPLACE.texture）。

**P1 四项（2026-12-11）**：挤出变体 `mesh.extrude mode`（REGION / ALONG_NORMAL / INDIVIDUAL）、断开 `mesh.rip`、对象可见性 `object.set_visible`、3D 光标 `scene.cursor`。

**P2 四项（2026-12-11）**：吸附 `transform.snap`（GRID / CURSOR / VERTEX / SURFACE）、关联复制 `object.duplicate {linked}`、参考图 `object.empty_image`、旋绕 `mesh.spin`。

**P3 五项（2026-12-11）**：平面切分 `mesh.bisect`、圆环化 `mesh.circle`、衰减编辑 `mesh.transform` 的 falloff、空物体显示类型 `object.set_display`、视图随机色 `scene.set {random_colors}`。

---

## P1 · 高频缺失（2026-12-11 已清空）

四项全部落地并有单测 + 真机冒烟。真机实测备忘（下次改这块先看）：

- **`mesh.extrude mode`**：REGION 一次挤出多面共用一个 cap；ALONG_NORMAL 逐面用 Newell 法线算出的方向推长度（offset 取 length，缺省 0.1）；INDIVIDUAL 走 `bmesh.ops.extrude_discrete_faces` 再整体平移。真机对照：两面 REGION → 14 顶点，INDIVIDUAL → 16 顶点。
- **`mesh.rip`**：`bmesh.ops.split_edges` 需要一条**连续边缝**才分出两侧；**单条边在真机是 no-op**（源码按「未标记边」给顶点周围面分组，单边分不出两组）。按 `verts` 给会取该顶点的全部相邻边，是更稳的主路径。返回 `split` 布尔 + `warning` 标明是否真的撕开。
- **`object.set_visible`**：`viewport` / `render` / `selectable` 写 `hide_*`，EMPTY 也可隐藏，至少给一个标志。
- **`scene.cursor`**：`location` + `rotation`（欧拉），`set_origin type="CURSOR"` 已实测原点精确落在光标处。

---

## P2 · 常用但可绕（2026-12-11 已清空）

四项全部落地，真机回归 `tests/blender_p2_check.py` 通过。实测备忘：

- **`transform.snap`**：吸附的是**物体原点 location**，不是网格顶点。GRID 取整到 grid_size（默认 1.0）；CURSOR 落到 3D 光标；VERTEX/SURFACE 要 `to`，用 evaluated 对象的最近顶点/表面点再换算回世界坐标。`axis` 只改指定分量。有父级时按父空间换算 location。
- **`object.duplicate {linked: true}`**：Alt+D 语义，副本与原件共用同一个 mesh datablock；改一边顶点另一边同步（真机实测）。缺省仍是 Shift+D 硬复制。
- **`object.empty_image`**：参考图空物体。image 挂在 `obj.data`（Object.type 仍是 EMPTY），必须同时设 `use_empty_image_alpha=True` 否则 color 的 alpha 不生效；`depth` FRONT/BACK 映射 `show_in_front`。文件不存在 E_NOT_FOUND。
- **`mesh.spin`**：绕轴扫掠，angle 给**度**（内部转弧度），steps 是复制份数（上限 256）。真机 7 步 350° 单面 → 4v/1f 变 32v/30f。

---

## P3 · 边角（2026-12-11 已清空）

五项全部落地，真机回归 `tests/blender_p3_check.py` 通过。实测备忘：

- **`mesh.bisect`**：平面切分，替掉交互式 knife。真机切立方体：8v/6f → 12v/10f，切环落在平面上；`clear_inner` 删掉一侧。**切面开口不会自动封盖**（真机也一样），要盖面用 `mesh.fill`。`clear_inner` 与 `clear_outer` 同真会被拒（会清空整个网格）。fake 只插切点不切面，所以单测不断言面数。
- **`mesh.circle`**：把选中顶点排成正圆（LoopTools 风格）。**按角度顺序等分**：8 个任意角度的散点也会排成正八边形（相邻夹角 45.000°，误差 <1e-5）；中心是选中顶点的平均值，不是原点。不传 `verts` 时读当前选择。
- **`mesh.transform` + falloff**：`{center, falloff_radius, falloff_type, falloff_invert}`。LINEAR 高度按距离递减（0.5/0.4/0.3/0.2/0.1）；SMOOTH 在 3×3 网格上中心 0.5、边 0.25、角 0.10。不给 radius 时保持原来的等量移动。
- **`object.set_display`**：8 种 empty_display_type + size，非 EMPTY 也能设（Blender 属性对所有 object 存在）。
- **`scene.set {random_colors}`**：开 = 每个对象写随机 `obj.color` + `display.shading.color_type="OBJECT"`；关 = 回 "MATERIAL"，颜色保留。

---

## 补全优先级建议

| 批 | 内容 | 理由 |
|---|---|---|
| 第一批 | ~~挤出变体、对象可见性、3D 光标、rip~~（**已完成 2026-12-11**） | 都是「每做一个模型都会碰到」的 |
| 第二批 | ~~吸附、旋绕、关联复制、参考图~~（**已完成 2026-12-11**） | 工作流级，缺了会系统性错位 |
| 第三批 | ~~衰减编辑、LoopTools 圆环、bisect 切面~~（**已完成 2026-12-11**） | 造型辅助 |
| 暂缓 | 交互式 knife | `bisect` 可切平面，自由折线切割仍有缺口 |

---

## 备注

- 所有条目都应是**数据层实现**（`bpy` / `bmesh`），不依赖 GUI。
- 补的时候照现有模式：新建 `domains_*.py` 或在原域加动词 + `plan.py` 的白名单 + `tests/` 用例（≥3 个含异常路径）+ 真机无头冒烟。
- 装完记得重启 Blender 才生效（落盘 ≠ 生效）。
