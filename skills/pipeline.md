---
name: pipeline
description: 从参考图到交付的完整流程与验收：参考图分析、相机匹配、三层几何（剪影→体块→细节）、材质灯光、对照迭代、验收清单；匹配「按参考图建」「还原」「像这个」「验收」「检查」「交付前」
tools: bkit_query bkit_edit bkit_txn bkit_verify bkit_see
---

# 建模流程与验收

## 什么时候用

按参考图建模、完成后验收、交付前自检。本卡讲「先做什么、后做什么、交付前查什么」；具体动词分别去 `blockout`、`mesh-editing`、`modifiers`、`material-authoring` 等卡查。

## 流程

### 逐件完整制作（默认策略）

场景由多个物体组成时，**不要先给整个场景搭粗模再回头细化**：

1. 先列物体清单（名称、尺寸、位置、参考图里的样子）
2. 一件一件做：每个物体单独走完「剪影 → 体块/面板 → 细节 → 材质 → 自检」，`bkit_see` 出图或 `bkit_verify` 量尺寸通过后，再做下一件
3. 全部物体完成后，才统一组装、摆位、查穿插（`assembly`）

原因：粗模先摆好后整体布局很难再调；一件件做完整更稳，也更容易定位问题。`blockout` 只用于**单个物体**的形状起步，不是整场景粗模。

补充规则：

- **一次只做一个物体**。每个物体要多次操作、逐步细化（剪影 → 体块 → 细节 → 材质 → 对照），不是几下生成就完事；门把手这种小细节也要做到位。
- **参考图先分块**：用 `python scripts/crop_reference.py <大图> --grid 3x3 --out <目录>` 或 `--box x0,y0,x1,y1 --name 门` 裁出局部图，边看局部图边做；不要指望一张大图吃下所有细节。
- **参考图不清晰时**：按现实逻辑、比例和风格合理推断细节（例如门把手的形状、铰链位置），并在交付说明里标注哪些是推断的。

### 修正循环（每个物体的工作循环）

每个物体按这个循环反复做，直到和参考图对得上：

1. **看**：读该物体的局部参考图（`scripts/crop_reference.py` 裁出来的），看清形状、比例、细节、材质
2. **想**：列出这个物体要用的 bkit 工具/动词和搭配顺序（如 object.create → mesh.extrude → mesh.bevel → modifier.add → material.create/assign）
3. **做**：用 `bkit_edit` / `bkit_txn` 按顺序执行一系列动作
4. **看**：`bkit_see object=<名字>` 出图（或 `bkit_verify` 量尺寸）
5. **对比**：和参考图逐项对比，列出差距（比例、轮廓、细节、材质）
6. **继续**：按差距修正/补细节，再回到第 4 步；直到通过才做下一个物体

### 0. 参考图分析（动手前必须写）

先把图看懂再动 Blender，写一份简短分析：

| 类别 | 从图里读什么 |
| --- | --- |
| 主体 | 是什么、主角还是配角、朝向 |
| 剪影 | 整体形状语言（方/圆/锥）、主要体块 |
| 比例 | 长宽高比、各部件占比 |
| 相机 | 角度（3/4、侧、俯仰）、镜头感、主体占画面比例 |
| 灯光 | 主光方向、补光强弱、轮廓光、环境色 |
| 材质 | 金属/漆面/玻璃、粗糙度（哑光/半光/亮）、做旧程度 |
| 配色 | 5–8 个关键色（亮面、暗面、凹槽、装饰、发光、环境） |
| 特征 | 贴花、窗户、天线、特有结构 |
| 氛围 | 工业、恐怖、电影感、复古、干净科幻 |

### 1. 相机匹配（先定机位再建细节）

机位错了，后面所有对比都是错的。先建相机并锁定：

```text
camera.create name=CAM_Hero location=[x,y,z] lens=35
camera.set name=CAM_Hero active=true
```

对照参考图调机位和焦距，主体占画面比例要对上。渲染对比：`bkit_see camera=CAM_Hero`。

### 2. 几何匹配（三层，从大到小，逐个物体做）

**对每一个物体**按三层从大到小做（不是先给整个场景摆方块）：

- **第一层 剪影**：只做大体块，比例对；单位锁定（1 单位 = 1 米）；渲染一次对照剪影
- **第二层 体块/面板**：横向肋、纵向加强筋、腰线、凹槽、内插面板、台阶；**用倒角/斜面打破 90° 直角**，别一路方盒子
- **第三层 细节**：管线、通风口、天线、窗户、灯、贴花；实例化小件，别堆 200 个一样的小方块在原点

反模式：细节堆在原点没定位；正模式：每个零件命名、定位、挂到父级。

### 3. 材质

按参考图提取的配色建材质，控制独有材质数量（主角资产 8–12 个以内）。细节见 `material-authoring` 卡。
**发光件单独材质**：别在共享的结构材质上做发光动画（会把整个外壳烧白）。

### 4. 灯光

先对主光方向，再调强度：

| 参考灯光 | 做法 |
| --- | --- |
| 强日光、硬阴影 | `light.create type=SUN`，energy 3–8，angle 2–5° |
| 太空/环绕 | 世界背景压暗（strength 0.08–0.15），别用平灰背景 |
| 轮廓光 | 背后上方加一盏面光/聚光 |
| 补光 | 低强度补光或轻微环境光，别死黑 |
| 环境球/星云 | 世界着色器或占位球体 |

### 5. 渲染与调色

| 项 | 预览 | 成品 |
| --- | --- | --- |
| 引擎 | EEVEE | Cycles 或 EEVEE |
| 运动模糊 | 关 | 参考图有才开 |
| 景深 | 参考图浅景深才开 | 对焦主体 |
| 色彩管理 | AgX | 匹配参考对比度 |
| 曝光 | 调到底壳可读 | 别过曝成白 |

中途动画预览卡顿：EEVEE + 低采样 + 关运动模糊。

### 6. 对照迭代（每阶段做一次）

```text
1. bkit_see（或 ui.screenshot 截视口）出图
2. 对照参考图列差距（最多 5 条，按优先级）
3. 改
4. 再出图
5. 通过或最多 3 轮
```

**差距优先级（从高到低）**：机位/构图 → 剪影/比例 → 太扁太方（缺第二层体块）→ 材质太单一/明度不对 → 灯光方向/曝光 → 缺特征件 → 微细节密度。

## 验收清单（交付前逐条对）

能查的用工具查，不能查的写明「需脚本/人工」，别假装通过：

| 项 | 怎么查 | 工具 |
| --- | --- | --- |
| 真实尺寸、原点位置 | `bkit_query bounds`、`object.get` | ✅ |
| 缩放归 1 | 读 scale；`transform.apply` 应用 | ✅ |
| 网格质量：边界边/非流形/孤立点/零面积面 | `bkit_query what=mesh_quality` | ✅ |
| 无重复点 | `meshx.merge_by_distance` 后查面数 | ✅ |
| 法线朝外 | 检查着色 | 部分 |
| 材质槽无空槽、命名规范 | `shading.material_slots` | ✅ |
| 装配：浮空/穿插/支撑 | `bkit_verify ground_gap / surface_overlap / surface_relation` | ✅ |
| 面数预算 | `bkit_query object.get` 读面数 | ✅ |
| 灯光/曝光/剪影对照 | `bkit_see` 出图对比参考 | ✅ |
| UV 岛重叠率、Texel Density | `bkit_query what=uv_quality`（共边不算重叠；镜像等故意重叠需人工判断） | ✅ |
| 引擎导入验证 | 需目标引擎 | ❌ 需目标引擎 |

## 禁止

- 不写参考图分析就动手
- 不跳过相机匹配直接做细节
- 不跳过对照迭代就宣布完成
- 不能查的项目不假装通过——写明「未验证」
- 禁止先做全场景粗模再回头细化；每个物体要单独做完整再组装

## 单物体聚焦锁（2026-12-16）

- 工具层有单物体聚焦锁：`object.create` 之后自动锁定这个新物体（`bkit_focus` 可查/切换）；锁定时编辑别的物体会返回 `E_CONFLICT`。
- 所以建场景必须一件一件来：当前物体做完 → `bkit_focus {finish: true}` → 再创建下一件。一次 `bkit_txn` 最多创建一个物体。
- 同一物体可以连续调用多次编辑/查询工具（PTC 同一程序里顺序执行）。
- 预览可用 `bkit_see view=angles object=<物体> shading=solid` 一次出四视图对照。

## 工作流门禁（2026-12-16）

用 `workflow` 域把「测量 → 计划 → 逐件建模 → 强制回顾 → 验收」做成工具层硬门禁（opt-in，未 `workflow.start` 前不生效）：

```text
workflow.start {reference: "参考图路径"}
workflow.measure {data: {部件: 尺寸/比例/位置}}        # 测量表 → 进入 plan 阶段
workflow.plan {parts: [{name, approach, acceptance}], review_every: 5}   # 冻结计划 → model 阶段
# 逐件建模：object.create（自动聚焦）→ 点线面编辑 ...
workflow.review {gaps: ["差距1", "差距2"], reference: "局部裁切图"}    # 每 review_every 次编辑必须回顾原图
workflow.check {checks: [{kind: "dimension", expected: [1, 2, 0.1]}]} # 实测当前件，检查 passed
bkit_focus {finish: true} → 下一件
workflow.finish → workflow.done
```

- 门禁（E_GATE）：非 model 阶段拒绝编辑；每 `review_every` 次编辑未 review 拒绝下一次编辑；焦点物体未 check 通过拒绝释放/切换焦点；激活期间 `bkit_exec` 被拒。
- 计划是数据：每件 `approach` / `acceptance` 可不同；冻结的是外层节奏，不是每件步骤。
- 门禁只管节奏，不限制动词选择；点线面动词照常用。

## 编辑模式「看见」与视角（2026-12-16）

- `bkit_query {target: "object", what: "selection", name: "<物体>"}`：只读返回当前模式 + 选中点/边/面索引与统计（OBJECT/EDIT 都可用）。
- 点线面操作（`mesh.transform` / `extrude` / `inset` / `bevel` / `triangulate` / `spin` / `set_skin_vertex`）省略元素参数时默认作用于当前选区；无选区时回退全部。编辑模式下 `mesh.delete` / `fill` / `rip` 也默认用选区；`meshx.separate type=SELECTED` 读实时面选区。
- `ui.view {direction: "front"|"iso"|..., object: "<物体>", distance, perspective: "PERSP"|"ORTHO"}`：自由设视口视角；`ui.view {yaw, pitch}` 可绕轨道角度。
- 视口快照：`bkit_see {viewport: true}`（或 `ui.screenshot`）直接截当前 3D 视口，不渲染、不吃光效；OBJECT/EDIT/SCULPT/VERTEX_PAINT/WEIGHT_PAINT/TEXTURE_PAINT 六种模式都返回 PNG。
- `bkit_see` 返回的图片走 MCP 原生 image block，模型可直接看到；`ui.shading {type: "SOLID"}` 可去掉材质/灯光干扰。
- 每次编辑（`bkit_edit` / 正式执行的 `bkit_txn`）返回值带 `state`：mode、focus、active、workflow 进度（phase/edit_count/review_every）与所编辑网格的 verts/edges/faces 总数和 selected 选中计数——一步一反馈，不必额外查询。

