# 09 · 待补功能 TODO

> 基线：2026-12-11 实跑 `bkit_catalog` 的 41 域版本。
> 来源：Kurt Blender 教程 7 集的「§AI 视角」逐条映射——人类建模动作里还没有对应动词的部分。
> 每条四段：现状 / 影响 / 修法 / 验收。按「影响多少日常建模动作」排序。

---

## 已完成（2026-12-04 ~ 12-11，不再列入 TODO）

选择集 `mesh.select`、删除 `mesh.delete`、填充 `mesh.fill`、山格填充 `mesh.grid_fill`、桥接 `mesh.bridge`、局部顶点变换 `mesh.transform`、融并 `mesh.merge`、环切 `meshx.loop_cut`、拓扑邻接查询（query: neighbors / loops / connected / path）、面几何属性（query: geometry）、应用修改器 `modifier.apply`、应用缩放 `transform.apply`、父子级 `object.parent` / `parent_clear`、晶格域 `lattice`、曲线倒角四参数 `curve.bevel`、NURBS 权重、SIMPLE_DEFORM / SKIN 白名单、纹理引用（DISPLACE.texture）。

---

## P1 · 高频缺失

### 1. 挤出变体（沿法线 / 各自挤出 / 流形）
- **现状**：`mesh.extrude` 只接 `{faces, offset}`，是「沿指定向量平移挤出」一种。
- **影响**：做角色（鼻子、耳朵、手指）和硬表面（散热片、齿）时，「沿法线挤出」和「各个面独立挤出」是最常用两种；只能用 offset 替代，形状会歪。教程 2.2 专门讲了这四个变体。
- **修法**：`mesh.extrude` 加 `mode: "REGION" | "ALONG_NORMAL" | "INDIVIDUAL" | "MANIFOLD"`；ALONG_NORMAL 时 offset 作为长度标量。
- **验收**：同一组面，REGION 挤出得到一个连通坨，INDIVIDUAL 得到每个面各自一团，ALONG_NORMAL 沿各自法线。

### 2. 断开 rip（V）
- **现状**：无动词。
- **影响**：把一条边拆成两半、留出缝（做开口、撕边、布料褶皱起手）。
- **修法**：`mesh.rip(verts=[...])`，bmesh 层用 `bmesh.ops.split_edges`。
- **验收**：一个立方体的竖边 rip 后，顶点数 +1（或边数变化），两侧分离且都能单独选中。

### 3. 对象可见性 / 可选性
- **现状**：`object` 域只有 create / rename / delete / duplicate / parent / parent_clear，没有 hide_viewport / hide_render / hide_select。
- **影响**：布尔刀具、参考模型、临时辅助物体都藏不住；视口里越堆越乱。教程 2.7/2.8 都用到。
- **修法**：`object.set_visible(target, viewport=bool, render=bool, selectable=bool)`，分别写 `hide_viewport` / `hide_render` / `hide_select`。
- **验收**：设 viewport=false 后 query 里能读到状态，渲染仍可见。

### 4. 3D 光标
- **现状**：无 `scene.cursor`。`meshx.set_origin type="CURSOR"` 因此永远落在原点。
- **影响**：绕轴复制、按光标对齐、把原点设到某个位置——教程 2.4/2.5 反复用。
- **修法**：`scene.cursor(location=[x,y,z], rotation=[...])`，写 `scene.cursor.location`。
- **验收**：设光标到 (2,0,0) 后 `set_origin type="CURSOR"` 的原点确实在 (2,0,0)。

---

## P2 · 常用但可绕

### 5. 吸附 snap
- **现状**：无。
- **影响**：物体对物体、顶点对顶点、落在面上——人类靠 Ctrl 拖拽完成，AI 只能算坐标，稍微一偏就浮空或穿模。
- **修法**：`transform.snap(target, mode="VERTEX"|"SURFACE"|"GRID"|"CURSOR", to=<目标>, axis="X"|"Y"|"Z"|"ALL")`。
- **验收**：两个立方体，snap SURFACE 后包围盒在指定轴上刚好接触（间隙 0）。

### 6. 衰减编辑（proportional editing）
- **现状**：无。
- **影响**：拖动一个顶点带动周围顶点平滑变形（做丘陵、布料、有机过渡）。
- **修法**：`mesh.transform` 加 `falloff: {radius, type: "SMOOTH"|"LINEAR"|"SPHERE"|"ROOT", invert: bool}`，内部按到中心距离加权。
- **验收**：把立方体顶面中心点抬高 0.5，falloff radius=1 时周围顶点按距离递减偏移。

### 7. 旋绕 spin
- **现状**：无。
- **影响**：绕轴复制旋转出环形阵列（教程 2.4 花朵就是「旋绕 步数 7 / 角度 350° / 轴 Z」）。
- **修法**：`mesh.spin(center=[...], axis="Z", steps=7, angle=350, use_duplicate=true)`。
- **验收**：一个花瓣旋绕 7 步 350° 得到环形花，首尾留 10° 缺口。

### 8. 关联复制 Alt+D
- **现状**：`object.duplicate` 无 linked 参数，只能硬复制。
- **影响**：改一个全变（栏杆、砖块、链条）。
- **修法**：`object.duplicate(target, linked=true)`，共用同一个 mesh datablock。
- **验收**：linked 复制两个，改其中一个顶点，另一个同步变。

### 9. 参考图 Image Empty
- **现状**：`object.create` 不支持 empty 图片。
- **影响**：按参考图建模时，最直接的办法是把图放进场景当底（教程 2.8 小狐狸第一步）。
- **修法**：`object.empty_image(name, path, size=5.0, depth="FRONT", opacity=0.22)`，写 `empty_display_type="IMAGE"` + `empty_image_offset` + 图像颜色 alpha。
- **验收**：加载一张 jpg，视口/渲染里能看到半透明参考图，且不参与渲染遮挡（可设 hide_render）。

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
| 第一批 | 挤出变体、对象可见性、3D 光标、rip | 都是「每做一个模型都会碰到」的 |
| 第二批 | 吸附、旋绕、关联复制、参考图 | 工作流级，缺了会系统性错位 |
| 第三批 | 衰减编辑、LoopTools 圆环 | 造型辅助 |
| 不做 | 交互式 knife | AI 用不上，bisect 已覆盖效果 |

---

## 备注

- 所有条目都应是**数据层实现**（`bpy` / `bmesh`），不依赖 GUI。
- 补的时候照现有模式：新建 `domains_*.py` 或在原域加动词 + `plan.py` 的白名单 + `tests/` 用例（≥3 个含异常路径）+ 真机无头冒烟。
- 装完记得重启 Blender 才生效（落盘 ≠ 生效）。
