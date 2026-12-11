# 09 · 待补功能 TODO

> 基线：2026-12-11 实跑 `bkit_catalog` 的 41 域版本。
> 来源：Kurt Blender 教程 7 集的「§AI 视角」逐条映射——人类建模动作里还没有对应动词的部分。
> 每条四段：现状 / 影响 / 修法 / 验收。按「影响多少日常建模动作」排序。

---

## 已完成（2026-12-04 ~ 12-11，不再列入 TODO）

选择集 `mesh.select`、删除 `mesh.delete`、填充 `mesh.fill`、山格填充 `mesh.grid_fill`、桥接 `mesh.bridge`、局部顶点变换 `mesh.transform`、融并 `mesh.merge`、环切 `meshx.loop_cut`、拓扑邻接查询（query: neighbors / loops / connected / path）、面几何属性（query: geometry）、应用修改器 `modifier.apply`、应用缩放 `transform.apply`、父子级 `object.parent` / `parent_clear`、晶格域 `lattice`、曲线倒角四参数 `curve.bevel`、NURBS 权重、SIMPLE_DEFORM / SKIN 白名单、纹理引用（DISPLACE.texture）。

**P1 四项（2026-12-11）**：挤出变体 `mesh.extrude mode`（REGION / ALONG_NORMAL / INDIVIDUAL）、断开 `mesh.rip`、对象可见性 `object.set_visible`、3D 光标 `scene.cursor`。

**P2 四项（2026-12-11）**：吸附 `transform.snap`（GRID / CURSOR / VERTEX / SURFACE）、关联复制 `object.duplicate {linked}`、参考图 `object.empty_image`、旋绕 `mesh.spin`。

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

## P3 · 边角

### 10. 切刀 knife（K）
- **现状**：无。
- **影响**：交互式在面上画刀切出新边。**这是交互工具，AI 用起来价值有限**——同样效果通常能用 `mesh.fill` + `bmesh.ops.bisect_plane` 或 `meshx.loop_cut` 达到。
- **修法**：`mesh.bisect(plane_co, plane_no, clear_inner=false, clear_outer=false)` 更实用；纯交互式 knife 可不做。
- **验收**：bisect 一个立方体，切面处新增一圈顶点与一个 n-gon 面。

### 11. LoopTools 圆环
- **现状**：无。
- **影响**：把一排点排成正圆（做轮毂、管道口）。属于第三方 addon（LoopTools）能力，不是 Blender 原生。
- **修法**：`mesh.circle(verts=[...], radius=null)` 自实现（算中心与平均半径，按角度重排）。
- **验收**：把 8 个散点排成半径 1 的正八边形。

### 12. 空物体显示类型
- **现状**：只读。
- **修法**：`object.set_display(target, empty_display_type="PLAIN_AXES"|"SPHERE"|"CUBE"|"IMAGE"...)`。
- **验收**：改成 SPHERE 后视口显示球。

### 13. 视图随机色
- **现状**：无。
- **影响**：视口按对象随机上色，用来分辨相邻部件。
- **修法**：`scene.set(random_colors=true)` 或 `shading` 域补一个开关。
- **验收**：开启后 object.color 各不相同。

---

## 补全优先级建议

| 批 | 内容 | 理由 |
|---|---|---|
| 第一批 | ~~挤出变体、对象可见性、3D 光标、rip~~（**已完成 2026-12-11**） | 都是「每做一个模型都会碰到」的 |
| 第二批 | ~~吸附、旋绕、关联复制、参考图~~（**已完成 2026-12-11**） | 工作流级，缺了会系统性错位 |
| 第三批（下一批） | 衰减编辑、LoopTools 圆环、bisect 切面 | 造型辅助 |
| 不做 | 交互式 knife | AI 用不上，bisect 已覆盖效果 |

---

## 备注

- 所有条目都应是**数据层实现**（`bpy` / `bmesh`），不依赖 GUI。
- 补的时候照现有模式：新建 `domains_*.py` 或在原域加动词 + `plan.py` 的白名单 + `tests/` 用例（≥3 个含异常路径）+ 真机无头冒烟。
- 装完记得重启 Blender 才生效（落盘 ≠ 生效）。
