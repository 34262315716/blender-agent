# 01 · Blender 5.3 bpy 能力全景（只读探测）

> **文档状态**：2026-12-01 设计期文档，保留作设计依据。当前实现以 [07-tools.md](../../tools/07-tools.md) 为准；阶段记录见 [11-milestone-2026-12-14.md](../11-milestone-2026-12-14.md)。

> 探测对象：`E:\program\BLENDER\blender.exe`（Blender 5.3.0，build 2026-11-10，hash `02f0899d78e3`，Python 3.13.13，Windows 11）
> 探测方式：`blender -b --factory-startup -noaudio --python <probe>.py`，独立进程，不加载用户插件、不触碰用户正在使用的 Blender 会话。
> 产出时间：2026-12-01。所有数字均来自本机实测（脚本与原始 JSON 见 `E:\file\blender-agent\probe\`），不是文档转述。

## 实现对照（2026-12-15）

本探测数据仍是当前实现的依据：目标宿主 Blender 5.3.0（build 2026-11-10，hash 02f0899d78e3）。当前实现有 41 个域、249 个动词、13 个 MCP 工具，734 项单元测试与 34 个真机脚本通过；实际命令面见 [07-tools.md](../../tools/07-tools.md)。本文件保留 12-01 的只读探测结果，不做回写。

## 0. 结论摘要

1. **5.3 的可脚本面覆盖全部 20 个域，但 ops 层不是命令面**：全库 **2560 个 bpy.ops / 78 个类别**，在无头且准备好活动对象的上下文里只有 **689 个 poll 通过（26.9%）**。node 类 8/189、sequencer 1/116、graph 0/67、action 0/37、armature 0/49（对象模式）——这些不是"难用"，而是**依赖 GUI 编辑器上下文**。
2. **数据层（`bpy.data` / `bpy.types` / bmesh / 节点树 API）才是可靠的命令面**：修改器、约束、几何节点、材质、世界、灯光、相机、动画曲线、VSE strip、合成节点组都能用纯数据 API 在 `-b` 里完成；ops 只在少数"必须走操作栈"的地方补刀（apply modifier、mode_set、join、convert、保存/打开）。
3. **模式门是第二大坑**：mesh 在对象模式 18/171 通过，进入 EDIT 后 **145/171（85%）**；armature 0/49 → **42/49**；pose 5/51 → **43/51**；UV 2/55 → **40/55**。因此每条命令都必须声明并校验"前置模式/活动对象/选择集"。
4. **窗口上下文决定了一整批域只能 GUI 跑**：NODE_EDITOR、SEQUENCER、GRAPH_EDITOR、DOPESHEET、MASK、UV、OUTLINER、CLIP、ASSET_BROWSER 的 ops 在后台几乎全灭；数据 API 是唯一替代。InfHeartOS 自己就用 `requires_window` 标记了 8 个工具（截图 3、导航 4、窗口布局 1）。
5. **主线程阻塞是架构级约束**：`render.render` 同步返回（EEVEE 256² 0.78 s；64² 首帧 2.31 s），`save_as_mainfile` 0.67 s（80 KB 小文件）、`open_mainfile` 0.40 s，烘焙类（流体/粒子/几何节点）动辄分钟级。命令层必须区分"秒回"与"作业"两类，长任务外置进程或 job 层。
6. **后台没有撤销**：`-b` 下 `bpy.ops.ed.undo` 的 poll 直接失败（"Undo disabled at startup in background-mode"），调用 `ed.undo_push` 也不能启用；撤销栈只在 GUI 会话里存在。新插件的事务模型不能假设 undo 可用，必须自建快照/差异。
7. **5.3 有断代式 API 变更**：`Action.fcurves` 已移除（改为分层 Action + slot + channelbag）、`Scene.node_tree` 移除（改为 `compositing_node_group`）、`SequenceEditor.sequences` 移除（改为 `strips`）、`Mesh.use_auto_smooth` 移除。任何按 4.x 记忆写的命令层都会在 5.3 直接 AttributeError。
8. **现有两套插件都只覆盖了一半的域**：dsh 228 op 强在网格/几何/UV/雕刻/验收/材质/运动学，**修改器、约束、几何节点、物理、粒子、纹理、世界、灯光、相机、合成、VSE、偏好为零**（catalog 原文也写明"不覆盖：生物/有机造型、电影级布光/体积/合成、角色动画绑定"）；InfHeartOS 36 工具强在"对象级结构化编辑 + 节点图 + 关键帧 + 场景设置 + 窗口内导航截图"，**物理、粒子、雕刻、UV、绑定、VSE、IO、偏好为零**。

---

## 1. 探测方法与证据口径

| 探针脚本 | 覆盖内容 | 原始结果 |
| --- | --- | --- |
| `probe/p1_inventory.py` | 版本、构建选项、42 个 data 域、4113 个 RNA 类、2560 个 ops 分类、83 种修改器、29 种约束、587 个节点类、灯光/纹理/strip 枚举 | `probe/p1.json` |
| `probe/p2_domains.py` | 动作分层、合成、VSE、几何节点、材质/世界、灯光/相机、物理、绑定、IO、撤销、上下文覆盖 | `probe/p2.json`、`p2_partial.json` |
| `probe/p3_poll.py` | 2560 个 op 的 `poll()` 全量普查（对象模式，已备好 mesh 活动对象 + 相机 + 灯光） | `probe/p3.json` |
| `probe/p4_modes.py` | 模式门对照（OBJECT / EDIT_MESH / EDIT_ARMATURE / POSE）、VSE、分层 Action、撤销、timer | `probe/p4.json` |
| `probe/p5_render_io.py` | 三渲染器实测、保存/打开耗时、IO 往返、动画/NLA/驱动器、修改器 apply | `probe/p5.json` |
| `probe/p6_threads.py` / `p7_concurrent.py` | 非主线程调用 bpy；渲染期间并发调用 bpy | `probe/p6.json`、`p7.json` |
| `probe/p8_gaps.py` | 对象类型枚举、VSE strip 家族、合成端到端、几何节点烘焙面、资产 append、GP v3、20 个代表性 op 冒烟 | `probe/p8.json` |
| `probe/p9_modal.py` / `p10_sculpt.py` | 模态 op（loopcut）、join/apply/append 边界、雕刻模式、模式枚举 | `probe/p9.json`、`probe/p10.json` |

口径说明：

- `poll()` 只代表"这个 op 在当前上下文里认为自己能跑"，不代表执行一定成功；所以另做了 20+ 个代表性 op 的实际调用（`smoke` 表）。
- 全部探测使用 `--factory-startup`，只启用 Blender 自带默认 addon（cycles、io_scene_gltf2、io_scene_fbx 等），不加载工坊插件。
- 用户正在使用的 GUI Blender 全程未连接、未修改；所有探测都在独立 `-b` 进程内完成。

---

## 2. 运行时底座

### 2.1 版本与构建

| 项 | 值 |
| --- | --- |
| 版本 | 5.3.0（2026-11-10 构建，branch `blender-v5.3-release`） |
| Python | 3.13.13 |
| RNA 类 | 4113 |
| data 域 | 42（objects / meshes / materials / node_groups / actions / ...） |
| bpy.ops | 2560 个，78 个类别 |
| 编译特性 | cycles、fluid、openvdb、usd、alembic、fbx、ply、stl、spz、opentimelineio、opensubdiv、ffmpeg、freestyle、potrace；`openmp=false` |
| 默认 addon | bl_pkg、cycles、io_anim_bvh、io_curve_svg、io_mesh_uv_layout、io_scene_fbx、io_scene_gltf2、pose_library |

### 2.2 API 分层（哪些层适合做命令）

| 层 | 内容 | 稳定性 | 适合做命令吗 |
| --- | --- | --- | --- |
| `bpy.data` | 42 个 datablock 集合（objects、meshes、materials、node_groups、actions…） | 高，版本内基本不变 | **主命令面**：创建/删除/改属性 |
| `bpy.types` | 4113 个 RNA 类型 | 高 | 命令参数与返回值建模 |
| `bmesh` | 网格编辑内核（`bmesh.new()`、`from_mesh`、`to_mesh`） | 高 | **逐顶点/逐面命令**，不依赖编辑模式 |
| 节点树 API | `node_groups.new()`、`nodes.new()`、`links.new()`、`interface.new_socket()` | 高（5.3 合成器换到 group） | 材质/世界/几何节点/合成命令 |
| `bpy.ops` | 2560 个操作符 | 中（随 UI 语义漂移） | **补丁层**：apply、mode_set、join、convert、save/open |
| `bpy.context` | window/screen/area/scene/view_layer/active object/mode | 低（隐式状态多） | 只读守卫，不做命令载体 |
| `bpy.app` | handlers（39 个列表）、timers、msgbus、build_options、is_job_running | 中 | 事件与异步钩子 |
| `bpy.utils` | user_resource、addon 管理、previews | 中 | 路径/插件管理 |

### 2.3 5.3 断代变更（按 4.x 记忆写会直接炸）

| 4.x 写法 | 5.3 实测 | 影响域 |
| --- | --- | --- |
| `action.fcurves` | **AttributeError**；改为 `action.layers[0].strips[0].channelbag(slot).fcurves` | 动画、NLA、驱动器 |
| `action.groups` | 已移除（`Action.bl_rna` 无此属性） | 动画 |
| `scene.node_tree` | **已移除**；改为 `scene.compositing_node_group`（类型 `CompositorNodeTree`） | 合成 |
| `scene.sequence_editor.sequences` | **已移除**；改为 `.strips` | VSE |
| `mesh.use_auto_smooth` | **已移除**；`bpy.ops.object.shade_auto_smooth(angle=…)` 可用（会加 "Smooth by Angle" 修改器） | 网格、材质 |
| `object.type == 'GPENCIL'` | 对象类型枚举里是 `GREASEPENCIL`；数据域为 `bpy.data.grease_pencils`（GP v3） | 蜡笔 |
| `strips.new_effect(name,type,channel,frame_start,frame_end)` | 5.3 签名是 `(name, type, channel, frame_start, length, input1, input2)` | VSE |
| `render.engine` 枚举 | RNA 枚举只报 `BLENDER_EEVEE`，但 `CYCLES` / `BLENDER_WORKBENCH` 可赋值成功（动态枚举） | 渲染 |

补充：`Scene.use_nodes` 仍在（与 `compositing_node_group` 并存），`Material.surface_render_method` 在（EEVEE Next 的 blend 语义），`BlendMethod` 仍可读。

### 2.4 能力总览（数量级）

| 域资源 | 数量 |
| --- | --- |
| 修改器类型 | 83（26 个蜡笔专用，非 GP 57） |
| 约束类型 | 29 |
| 几何节点类 | 292 |
| 着色节点类 | 108 |
| 合成节点类 | 92 |
| 纹理节点类 | 38 |
| 功能节点类 | 57 |
| 节点树类型 | 4（Geometry / Shader / Compositor / Texture） |
| 对象类型 | 16（MESH, CURVE, SURFACE, META, FONT, CURVES, POINTCLOUD, VOLUME, GREASEPENCIL, ARMATURE, LATTICE, EMPTY, LIGHT, LIGHT_PROBE, CAMERA, SPEAKER） |
| 编辑模式 | 14（OBJECT/EDIT/POSE/SCULPT/顶点/权重/纹理绘制/粒子编辑/5 种 GP/SCULPT_CURVES） |
| VSE strip 类型 | 25（含 IMAGE/MOVIE/SCENE/SOUND/MASK/TEXT/COLOR/ADJUSTMENT/…） |
| 灯光类型 | 4（POINT/SUN/SPOT/AREA） |
| 纹理类型 | 11（BLEND/CLOUDS/DISTORTED_NOISE/IMAGE/MAGIC/MARBLE/MUSGRAVE/NOISE/STUCCI/VORONOI/WOOD） |
| IO 格式 | glTF、FBX、OBJ、STL、PLY、USD、Alembic、OTIO、BVH、SVG、SPZ、GP SVG/PDF |

---

## 3. ops 层实测：26.9% 可用，且高度依赖上下文

### 3.1 总量

- 全库：**2560 个 op，78 类**。
- 对象模式 + 已备好活动 mesh / 相机 / 灯光：**689 通过，1871 失败，0 抛异常，通过率 26.9%**。
- 通过率最高的类：fluid 14/14、import/export_scene 2/2、camera 2/2、render 15/16、boid 8/8、workspace 8/8、wm 109/123（89%）、preferences 31/37（84%）、scene 40/48（83%）、object 183/250（73%）。
- 通过率最低的类：graph 0/67、action 0/37、armature 0/49、mask 0/40、console 0/21、lattice 0/8、mball 0/8、pointcloud 0/7、sequencer 1/116（1%）、nla 1/39、node 8/189（4%）、uv 2/55（4%）、sculpt 1/39（3%）、outliner 2/74、view3d 8/70。

### 3.2 模式门（同一批 op，换个模式通过率翻十倍）

| 类别 | 对象模式 | 进入对应模式后 |
| --- | --- | --- |
| mesh | 18/171（11%） | EDIT_MESH：**145/171（85%）** |
| uv | 2/55（4%） | EDIT_MESH：**40/55（73%）** |
| armature | 0/49（0%） | EDIT_ARMATURE：**42/49（86%）** |
| pose | 5/51（10%） | POSE：**43/51（84%）** |

这条直接决定命令协议的形态：**每个 mesh/armature/pose 命令都要带"进模式 → 做 → 回模式"的守卫，或者绕开 ops 用 bmesh/数据 API**。

### 3.3 编辑器门（后台没有 area，这些 ops 基本全灭）

| 需要的编辑器/区域 | 代表类别与通过率 | 说明 |
| --- | --- | --- |
| NODE_EDITOR | node 8/189（4%） | 建节点树/改 socket 用数据 API；ops 里只有 new_node_tree 等 8 个能用 |
| SEQUENCER | sequencer 1/116（1%） | VSE 一律走 `strips.new_*` |
| GRAPH_EDITOR | graph 0/67（0%） | F-Curve 编辑走分层 Action 数据 API |
| DOPESHEET / ACTION | action 0/37、nla 1/39 | 同上 |
| MASK | mask 0/40 | 蒙版走数据 API |
| UV EDITOR | uv 2/55（对象模式） | 编辑模式下 uv.smart_project 等 40 个可用 |
| 3D 视口 | view3d 8/70、sculpt 1/39、paint 6/55 | 雕刻笔触、绘制、视图导航都是视口语义 |
| OUTLINER | outliner 2/74 | 集合/层级操作走数据 API |
| CLIP EDITOR | clip 6/92 | 运动跟踪基本 GUI-only |
| ASSET BROWSER | asset 0/22 | 资产浏览/拖放 GUI-only |

### 3.4 结论

ops 是"人手在某个编辑器里点的动作"，不是"命令"。新插件的命令面若以 ops 为主，等于把 GUI 的隐式状态原封不动搬进协议——这正是 dsh 228 op 仍覆盖不全、且大量 op 只能算"建模专用动作"的根因。

---

## 4. 逐域能力

> 每域固定三块：**bpy 入口**（数据层 / 操作层 / 关键类型）、**现有覆盖**（dsh 228 op、InfHeartOS 36 工具）、**命令化难点**（隐式状态 / 窗口上下文 / 主线程阻塞 / 撤销与版本）。
> 覆盖标记：✅ 直接覆盖；◐ 部分覆盖或需绕路；✗ 无覆盖。

### 4.1 场景与场景设置

**bpy 入口**

- 数据层：`bpy.data.scenes`、`bpy.context.scene`、`scene.render`、`scene.view_settings`、`scene.unit_settings`、`scene.frame_start/end`、`scene.camera`、`scene.world`、`scene.view_layers`、`scene.collection`、`scene.eevee`、`scene.cycles`。
- 操作层：`scene.*` 40/48 通过（83%）；`scene.new` / `scene.delete` 实测 FINISHED；`bpy.ops.wm.read_factory_settings` 可用但会重建 bpy.data（在 GUI 会话里等于重启 addon，工坊已有教训）。
- 关键：场景切换会使之前的对象/数据引用失效；多场景时 `bpy.context.scene` 是隐式当前值。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `audit_scene`、`blockout_*`、`gate_*` 以场景为输入；addon 原生命令有 `get_scene_info`、`get_world_state_snapshot`。**没有**引擎/分辨率/fps/单位/色彩管理/世界/相机的设置命令。 |
| InfHeartOS 36 | ✅ | `get_scene_settings` / `edit_scene_settings`（引擎、分辨率、fps、输出路径与格式、Cycles/EEVEE 采样与设备、帧范围、单位、色彩管理、World 指定与背景、场景相机）；`get_blendfile_summary_*` 5 个。 |

**命令化难点**

- 隐式状态：当前场景、活动 view layer、活动相机；切场景后旧引用作废。
- 窗口上下文：无（场景设置本身不需要 area）。
- 主线程阻塞：`read_factory_settings` / `open_mainfile` 会重建数据并阻塞（实测 open 0.40 s / 80 KB；大文件线性增长）。
- 撤销/版本：数据属性写入不产生 undo 步；5.3 的 `render.engine` 枚举不列 Cycles/Workbench（只能试赋值）。

### 4.2 对象与集合

**bpy 入口**

- 数据层：`bpy.data.objects`、`obj.matrix_world/matrix_local`、`obj.location/rotation_euler/rotation_quaternion/scale/dimensions`、`obj.parent`、`obj.users_collection`、`bpy.data.collections`、`collection.objects.link/unlink`、`obj.hide_viewport/hide_render/hide_get()`、`obj.visible_get()`。
- 操作层：`object.*` 183/250（73%）；`collection.*` 9/16（56%）；`transform.*` 9/27（33%）。实测：`transform_apply`、`duplicate`、`join`（需 ≥2 选中）、`origin_set`、`convert`、`mode_set` 均 FINISHED；`join` 在只选 1 个对象时返回 `CANCELLED`（无报错）。
- 关键：对象 = object + data 双实体；`obj.data` 可能被多对象共享（`data.users > 1`），apply/编辑前必须单用户化。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `blockout_*` 建块、`assembly_*` 合并/扫描、`audit_*` 体检、`gate_*` 交付门；addon `get_selection` / `get_collections` / `get_object_info`。**没有**通用 transform/rename/delete/duplicate/parent 族。 |
| InfHeartOS 36 | ✅ | `apply_scene_changes`：变换、可见性/显示、改名、删除、父子、集合、修改器增删改、材质参数、灯光/相机设置、新建原语、复制、约束、自定义属性，一次调用一个 undo 步；`edit_scene_data`：集合创建/改名/移动/删除、对象 link/unlink、可见性、任意 datablock 改名。 |

**命令化难点**

- 隐式状态：活动对象、选中集合、对象模式、view layer 的集合排除（excluded collection 里的对象"不可见也不可选"）。
- 窗口上下文：无。
- 主线程阻塞：纯数据操作微秒级；但 `mode_set` 在复杂场景/大网格上可能几十毫秒。
- 撤销：ops 会推 undo；直接改数据不会。InfHeartOS 用"一次调用一个 undo 步"的实现值得借鉴（它把批量变更包成单步）。

### 4.3 网格与编辑模式

**bpy 入口**

- 数据层：`bpy.data.meshes`、`mesh.vertices/edges/polygons/loops`、`mesh.attributes`（5.x 的属性域）、`mesh.uv_layers`、`mesh.color_attributes`、`mesh.update()`；**bmesh**：`bmesh.new()`、`bm.from_mesh(me)`、`bm.to_mesh(me)`、`bm.verts/edges/faces`、`bmesh.ops.*`（bevel/inset/extrude/…）。
- 操作层：`mesh.*` 171 个：对象模式 18/171，EDIT_MESH 145/171。实测编辑模式内 `subdivide`、`bevel`、`select_all`、`uv.smart_project` 均 FINISHED。
- 关键：`mesh.vertices` 是只读快照语义（改完要 `update()`）；bmesh 是唯一能稳定做逐元素编辑而不依赖编辑模式的路径。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✅ | `geo_*` 15（bevel/boolean/hole_cut/slots_cut/mirror/linear_array/join/extrude/inset/loop_cut/knife/bridge/move_verts/scale_faces）、`fix_*` 4（repair/decimate）、`sculpt_*` 8、`sweep_*` 4、`surface_*` 11、`uv_*` 7。 |
| InfHeartOS 36 | ◐ | `edit_mesh_objects`：对象级网格操作（apply 一个/全部修改器、join、origin、apply transform、平滑/按角度平滑、曲线/文字转 mesh、重算法线、按距离合并），1–32 个操作一个 undo 步。**没有逐顶点/逐面编辑**。 |

**命令化难点**

- 隐式状态：编辑模式、选择集、活动对象、mesh 单用户；对象模式下的 mesh ops 只覆盖原语创建。
- 窗口上下文：少数 mesh ops（loopcut/knife 等）需要 3D 视口；实测 `bpy.ops.mesh.loopcut("INVOKE_DEFAULT")` 在后台直接 `CANCELLED`（没有 area 启动模态）。
- 主线程阻塞：bmesh 微秒~几十毫秒；百万面网格的布尔/细分可达秒级。
- 撤销：拓扑改动是最难回滚的一类；后台没有 undo，必须快照或重建。

### 4.4 修改器

**bpy 入口**

- 数据层：`obj.modifiers.new(name, type)`、`modifier.type`、`modifier.name`、`show_viewport/show_render`、`modifier.object`/`modifier.node_group`、`obj.modifiers.move(from, to)`、`obj.modifiers.remove(mod)`；评估结果：`obj.evaluated_get(depsgraph)`。
- 操作层：`bpy.ops.object.modifier_apply(modifier=…)`、`modifier_move_up/down`、`modifier_copy`、`modifier_remove`。实测 apply 在对象模式 + 活动对象 + 单用户网格时 FINISHED（0.4 ms；Bevel 应用后 6→26 面），多用户或上下文不对时返回 `CANCELLED`（无报错）。
- 关键：83 种修改器类型（57 非 GP），是覆盖建模域性价比最高的一层。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 没有修改器栈的增删改/排序/apply；`geo_*` 的 bevel/boolean 是"立即应用"的几何操作，不是修改器。 |
| InfHeartOS 36 | ✅ | `apply_scene_changes` 的 modifiers 段支持 add / edit / remove；`edit_mesh_objects` 支持 apply 单个或全部修改器。 |

**命令化难点**

- 隐式状态：活动对象、对象模式、mesh 单用户；apply 会改拓扑，后续顶点索引全部失效。
- 窗口上下文：无（`modifier_apply` 在后台可用）。
- 主线程阻塞：添加/改参数微秒级；apply 与 depsgraph 评估随面数增长（大网格可秒级）。
- 撤销：apply 属拓扑改动，后台不可逆；只能靠快照。

### 4.5 约束

**bpy 入口**

- 数据层：`obj.constraints.new(type)`、`constraint.target/subtarget`、`constraint.influence`、`constraint.mute`、`obj.constraints.remove(c)`；姿态约束：`pose_bone.constraints`。
- 操作层：`constraint.*` 14/18（78%）；实测 `obj.constraints.new("TRACK_TO")` 直接可用（目标为空也能建）。
- 关键：29 种约束；依赖图会因约束成环而报错，需用 `depsgraph` 评估验证。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无约束命令。 |
| InfHeartOS 36 | ✅ | `apply_scene_changes` 的 constraints 段支持增删改。 |

**命令化难点**

- 隐式状态：活动对象/骨骼；约束目标必须是同场景对象。
- 窗口上下文：无。
- 主线程阻塞：微秒级；但评估整个依赖图可能变慢。
- 撤销：数据写入不推 undo。

### 4.6 几何节点（Geometry Nodes）

**bpy 入口**

- 数据层：`bpy.data.node_groups.new(name, 'GeometryNodeTree')`、`ng.nodes.new('GeometryNodeXxx')`、`ng.links.new(out, in)`、`ng.interface.new_socket(name, in_out, socket_type)`、`ng.interface.items_tree`；挂到对象：`mod = obj.modifiers.new(type='NODES'); mod.node_group = ng`。
- 烘焙/缓存：`NodesModifier.bake_target / bakes / bake_directory`；`bpy.ops.object.geometry_node_bake_single`、`geometry_node_bake_pack_single`、`simulation_nodes_cache_bake`、`simulation_nodes_cache_calculate_to_frame`。
- 操作层：`node.*` 8/189（4%）——只有 new_node_tree / new_geometry_nodes_modifier / new_compositing_node_group 等少数"建组"操作可用，节点编辑 ops 全部需要 NODE_EDITOR。
- 关键：292 个 `GeometryNode*` 类，是 5.3 里最大的节点库。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | `generator_*` 是 Python 配方（代码生成参数化件），不是几何节点图；catalog 也没有 GN 族。 |
| InfHeartOS 36 | ✅ | `get_node_graph` / `edit_node_graph`（add_node / remove_node / set_inputs / set_properties / link / unlink，1–64 个编辑一个 undo 步），明确覆盖 geometry nodes node group。 |

**命令化难点**

- 隐式状态：节点组的 `is_modifier` 标志、modifier 与 node_group 的绑定、socket 的 identifier/index 两套寻址、活动节点树。
- 窗口上下文：节点 ops 全部需要 NODE_EDITOR（后台 4%），只能用数据 API。
- 主线程阻塞：建图微秒级；**烘焙/仿真缓存是长任务**（分钟级），且写磁盘缓存。
- 撤销：节点图数据写入不推 undo；烘焙产物是外部文件，回滚要删缓存。

### 4.7 物理（刚体 / 布料 / 流体 / 软体 / 碰撞 / 力场 / 动态绘制）

**bpy 入口**

- 数据层：`scene.rigidbody_world`、`obj.rigid_body`、`obj.soft_body`、`obj.field`（14 种力场）、`obj.modifiers.new(type='CLOTH'/'FLUID'/'COLLISION'/'DYNAMIC_PAINT')`；流体域对象还需 `bpy.data.volumes` 与缓存路径。
- 操作层：`rigidbody.*` 4/13（31%）——实测 `world_add` / `object_add` FINISHED；`fluid.*` **14/14（100%）**（bake_all/bake_data/bake_mesh/free_* 等）；`ptcache.*` 2/7。
- 关键：物理结果是缓存文件（`cache_dir`/`bake_directory`），不是内存状态。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无物理族。 |
| InfHeartOS 36 | ✗ | 无物理工具。 |

**命令化难点**

- 隐式状态：刚体世界（每场景一个）、集合成员、缓存是否已烘焙、当前帧。
- 窗口上下文：无（bake 是数据/操作层）。
- 主线程阻塞：**bake 是长任务**（流体/布料分钟级），必须走 worker/job；`fluid.bake_all` 会阻塞主线程直到结束。
- 撤销：缓存烘焙不可逆；参数改动可回退但缓存失效需重算。

### 4.8 粒子

**bpy 入口**

- 数据层：`obj.particle_systems`、`obj.modifiers.new(type='PARTICLE_SYSTEM')`、`ParticleSettings`（`ps.settings`）、`ps.seed`、毛发模式 `ps.settings.type='HAIR'`。
- 操作层：`particle.*` 12/37（32%）；`object.particle_system_add` 实测 FINISHED；`ptcache.bake` 走缓存层。
- 关键：5.x 仍保留粒子系统，但新项目更推荐几何节点/毛发曲线；两套并存。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无粒子族。 |
| InfHeartOS 36 | ✗ | 无粒子工具。 |

**命令化难点**

- 隐式状态：粒子系统槽、发射体/毛发模式、缓存、当前帧。
- 窗口上下文：粒子编辑模式需要 3D 视口；普通参数编辑不需要。
- 主线程阻塞：bake 长任务；大量粒子求值会让 depsgraph 变慢。
- 撤销：参数可回退，缓存不可逆。

### 4.9 材质

**bpy 入口**

- 数据层：`bpy.data.materials`、`mat.use_nodes`、`mat.node_tree`、`mat.surface_render_method`、`mat.blend_method`、`mat.use_backface_culling`；Principled BSDF 在 5.3 有 34 个输入（含 Thin Wall、Transmission Dispersion、Coat、Sheen、Thin Film 等）。
- 操作层：`material.*` 2/3（67%）；`bpy.ops.material.new()` 实测 FINISHED；材质槽用 `obj.data.materials.append(mat)`。
- 烘焙：`bpy.ops.object.bake` / `bake_image`（Cycles，需 UV，长任务）。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✅ | `material_*` 6：`scan`（读现有）、`build`（12 类程序化预设：金属拉丝/漆面/锈/玻璃/布料/木纹/混凝土/自发光/全息…）、`apply`、`bake`（AO 等烘焙）、`selftest`、`help`。 |
| InfHeartOS 36 | ◐ | `edit_node_graph` 可增删节点/连线/设输入；`apply_scene_changes` 只暴露颜色/金属度/粗糙度/透明/自发光参数；没有材质库/datablock 管理。 |

**命令化难点**

- 隐式状态：活动材质槽、节点树的活动节点、socket 名称与索引、色彩空间。
- 窗口上下文：节点 ops 需要 NODE_EDITOR（后台不可用），数据 API 可建全图。
- 主线程阻塞：建图微秒级；烘焙（Cycles）秒~分钟级。
- 撤销：节点图数据写入不推 undo；烘焙产物是贴图文件。

### 4.10 纹理

**bpy 入口**

- 数据层：`bpy.data.textures`（11 种旧式纹理）、`bpy.data.images`（`image.filepath`、`image.pixels`、`image.pack()`、`image.save()`、`image.colorspace_settings`）。
- 操作层：`texture.*` 3/4（75%）；`image.*` 8/49（16%，多为编辑器操作和文件浏览）。
- 关键：新材质系统里"纹理"主要体现为 Image Texture / Noise / Voronoi 等**节点**，旧式 texture datablock 仍在但主要用于修改器/笔刷。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 没有纹理 datablock/贴图管理；`material_bake` 产出贴图但无后续纹理命令；addon 有 `set_texture`（PolyHaven 下载贴图后套到对象）。 |
| InfHeartOS 36 | ◐ | 节点图里可加 Image Texture / 程序纹理节点；无纹理 datablock 生命周期管理。 |

**命令化难点**

- 隐式状态：图像色彩空间、打包状态、文件路径（相对/绝对）。
- 窗口上下文：无（文件加载/保存是数据层）。
- 主线程阻塞：大图加载/保存/像素读写会阻塞（几十 MB 图像可达秒级）。
- 撤销：图像数据写盘不可回退；pack 可逆。

### 4.11 世界与环境

**bpy 入口**

- 数据层：`bpy.data.worlds`、`world.use_nodes`、`world.node_tree`、`world.color`、`world.mist_settings`、`scene.world`。
- 操作层：`world.*` 1/2（50%）。
- 关键：世界就是一棵 ShaderNodeTree（Background + Output），与材质同构。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无世界命令。 |
| InfHeartOS 36 | ◐ | `edit_scene_settings` 可指定/新建 World、改背景色与强度；`edit_node_graph` 可编辑 world 节点树。 |

**命令化难点**

- 隐式状态：当前场景的世界、节点树。
- 窗口上下文：节点 ops 需 NODE_EDITOR。
- 主线程阻塞：建图微秒级；HDRI 加载秒级。
- 撤销：同上。

### 4.12 灯光

**bpy 入口**

- 数据层：`bpy.data.lights`（POINT/SUN/SPOT/AREA）、`light.energy`、`light.shape`、`light.size`、`light.temperature`、`light.use_shadow`；灯光对象变换在 object 上。
- 操作层：`bpy.ops.object.light_add` 实测 FINISHED；没有独立 `light.*` 类别。
- 关键：Light Probe 是独立对象类型（LIGHT_PROBE），用于 EEVEE 反射/辐照。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | catalog 明确写"不覆盖：电影级布光/体积"。 |
| InfHeartOS 36 | ✅ | `apply_scene_changes` 支持灯光设置（灯光数据 + 对象变换）。 |

**命令化难点**

- 隐式状态：灯光对象 vs 灯光数据、场景活动相机/世界。
- 窗口上下文：无。
- 主线程阻塞：微秒级；EEVEE 阴影/体积求值可能慢。
- 撤销：数据写入不推 undo。

### 4.13 相机

**bpy 入口**

- 数据层：`bpy.data.cameras`、`cam.lens`、`cam.sensor_width`、`cam.shift_x/shift_y`、`cam.dof`（use_dof / focus_object / focus_distance / aperture_fstop / aperture_blades）、`scene.camera`。
- 操作层：`camera.*` 2/2（100%）；`bpy.ops.object.camera_add` 实测 FINISHED。
- 关键：相机对象 + 相机数据分离；`scene.camera` 是渲染入口。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无相机族（qc_render_views 内部建临时相机，但不对模型暴露）。 |
| InfHeartOS 36 | ✅ | `apply_scene_changes` 相机设置；`edit_scene_settings` 指定场景相机。 |

**命令化难点**

- 隐式状态：`scene.camera`、相机对象变换、DOF 焦点对象。
- 窗口上下文：无。
- 主线程阻塞：微秒级。
- 撤销：数据写入不推 undo。

### 4.14 动画（关键帧 / 驱动器 / NLA / 动作分层）

**bpy 入口**

- 数据层：`bpy.data.actions`；5.3 分层动作：`action.layers` → `layer.strips` → `strip.channelbags` → `strip.channelbag(slot)` → `.fcurves`；`obj.keyframe_insert(data_path, index, frame)`、`obj.animation_data.nla_tracks.new()`、`obj.driver_add(path, index)`、`driver.expression`。
- 操作层：`anim.*` 13/68（19%）；`graph.*` 0/67；`action.*` 0/37；`nla.*` 1/39。实测数据 API：`keyframe_insert` 建出 1 layer / 1 strip / 1 slot / 6 条 fcurve；NLA strip 创建成功；脚本驱动器表达式可用。
- 关键：`Action.fcurves` 不存在了；旧的"直接拿 action.fcurves 改"的所有写法在 5.3 全部失效。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `motion_*` 10 是机构/铰接（joints/joint/infer_axis/measure/export_urdf/export_usda），不是关键帧动画；无 NLA/驱动器/时间轴命令。 |
| InfHeartOS 36 | ✅ | `get_animation_summary`、`get_keyframes`、`edit_keyframes`（1–64 个关键帧编辑一个 undo 步，走 F-Curve API，不改对象当前值）、`jump_to_frame`；由 `animation-keyframes` skill 门控。 |

**命令化难点**

- 隐式状态：当前帧、活动 action/slot、NLA 轨道状态、驱动器自动执行开关、帧范围。
- 窗口上下文：曲线/动作/NLA ops 全部需要编辑器；必须走分层 Action 数据 API。
- 主线程阻塞：写关键帧微秒级；评估依赖图随场景复杂度增长。
- 撤销：数据写入不推 undo；关键帧批量编辑要自己包 undo 步（GUI 里用 ops undo_push）。

### 4.15 绑定与骨骼

**bpy 入口**

- 数据层：`bpy.data.armatures`、`arm.edit_bones`（**只在 EDIT 模式有效**）、`arm.bones`、`obj.pose.bones`、`pose_bone.constraints`、`obj.vertex_groups`、`mesh.shape_keys`。
- 操作层：`armature.*` 0/49（对象模式）→ 42/49（EDIT_ARMATURE）；`pose.*` 5/51 → 43/51（POSE）；`object.mode_set` 可用（实测 0.5 ms）。
- 关键：编辑骨骼必须先 `bpy.ops.object.mode_set(mode='EDIT')`；离开编辑模式后 `edit_bones` 清空（实测 2 根骨头建完后 `edit_bones` 变 0，`bones` 2）。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | catalog 明确写"不覆盖角色动画绑定"；无骨骼/权重/形态键命令。 |
| InfHeartOS 36 | ✗ | 无绑定工具。 |

**命令化难点**

- 隐式状态：编辑/姿态/对象模式、活动骨骼、骨骼选择集、bone roll。
- 窗口上下文：部分 armature/pose ops 需要视口；数据 API 可在编辑模式下建骨。
- 主线程阻塞：建骨微秒级；权重/自动绑定在大网格上秒级。
- 撤销：模式切换与拓扑（骨骼）改动都不易回滚。

### 4.16 雕刻

**bpy 入口**

- 数据层：`mesh.attributes`、`bmesh`、`MultiresModifier`、`RemeshModifier`；笔刷数据 `bpy.data.brushes`。
- 操作层：`sculpt.*` 1/39（3%）。实测：`object.mode_set(mode='SCULPT')` 成功（31 ms），但 `bpy.ops.sculpt.brush_stroke` 的 poll 失败（"context is incorrect"）——后台没有 3D 视口区域，笔触起不来。
- 关键：雕刻本质是"视口 + 笔刷 + 事件"的交互域，无头只能走几何算法（bmesh/修改器/重网格）。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✅ | `sculpt_*` 8：scan / setup(体素/动态拓扑) / apply(笔触列表) / filter / mask / remesh / selftest；catalog 声称"无头可跑"。**本机实测 ops 笔触在后台 poll 失败**，其实现需按其源码复核（可能用几何变形替代 ops，或依赖 GUI 会话）。 |
| InfHeartOS 36 | ✗ | 无雕刻工具。 |

**命令化难点**

- 隐式状态：雕刻模式、活动笔刷、笔刷设置、对称、dynatopo 开关。
- 窗口上下文：**强依赖 3D 视口**（brush_stroke poll 失败）。
- 主线程阻塞：大网格笔触/重网格秒~分钟级。
- 撤销：笔触改拓扑，undo 依赖 GUI 栈。

### 4.17 UV

**bpy 入口**

- 数据层：`mesh.uv_layers`、`uv_layer.data`（loop 级 UV）、`bmesh` loops。
- 操作层：`uv.*` 55 个：对象模式 2/55（4%），EDIT_MESH 40/55（73%）；实测 `uv.smart_project` 编辑模式下 FINISHED。
- 关键：UV 操作通常需要"编辑模式 + 选择集"；unwrap 的耗时随面数增长。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✅ | `uv_*` 7：stats / smart_project / unwrap / project / pack / selftest / help；判据是"有 UV 层且零面积 UV 面=0"。 |
| InfHeartOS 36 | ✗ | 无 UV 工具。 |

**命令化难点**

- 隐式状态：编辑模式、面选择、活动 UV 层。
- 窗口上下文：部分 UV ops 需要 UV 编辑器；smart_project 在编辑模式可用。
- 主线程阻塞：unwrap/pack 在大模型上秒级~十秒级。
- 撤销：UV 改动可回退（数据可复制），但后台无 undo。

### 4.18 曲线 / 文字 / 元球 / 体积 / 点云 / 毛发曲线

**bpy 入口**

- 曲线：`bpy.data.curves.new(name, 'CURVE')`、`curve.splines`（POLY/BEZIER/NURBS）、`curve.dimensions`（2D/3D）、`bevel_depth`。
- 文字：`bpy.data.curves.new(name, 'FONT')`、`curve.body`、`size`、`align_x`、`font`；对象类型 `FONT`。
- 元球：`bpy.data.metaballs`；体积：`bpy.data.volumes`（VDB 文件）；点云：`bpy.data.pointclouds`；毛发曲线：`bpy.data.hair_curves`、`bpy.data.curves` 的 `CURVES` 类型。
- 操作层：`curve.*` 5/51（10%）、`font.*` 2/23、`mball.*` 0/8、`pointcloud.*` 0/7、`surface.*` 6/6。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `sweep_*` 沿路径成形、`surface_*` 放样/扫掠/补面；**没有**文字、元球、体积、点云、毛发曲线命令。 |
| InfHeartOS 36 | ◐ | `edit_mesh_objects` 可把曲线/文字转成 mesh；无曲线/文字编辑。 |

**命令化难点**

- 隐式状态：数据类型的差异大；文字依赖字体文件；体积依赖 VDB 路径。
- 窗口上下文：多数 ops 需要编辑模式/视口；数据 API 可建。
- 主线程阻塞：VDB/点云加载随体量增长。
- 撤销：数据写入不推 undo。

### 4.19 蜡笔（GP v3）

**bpy 入口**

- 数据层：`bpy.data.grease_pencils`（GP v3）、`gp.layers`（`layers.new(name)` 实测可用）、`layer.frames`、`layer.opacity`；对象类型 `GREASEPENCIL`；5 种 GP 编辑模式。
- 操作层：`grease_pencil.*` 7/124（6%）；`gpencil.*` 0/7。
- 关键：绘画/笔刷是强交互域；数据 API 能建层/帧，但画线仍需笔刷事件。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无 GP 命令（addon 有 GP 导入导出：`grease_pencil_import_svg` / `export_svg` / `export_pdf`）。 |
| InfHeartOS 36 | ✗ | 只在 `blendfile_summary_usage_guess` 里把 GP 当作用途猜测。 |

**命令化难点**

- 隐式状态：GP 模式（5 种）、活动层/帧、笔刷。
- 窗口上下文：绘制/擦除/填充全部需要视口。
- 主线程阻塞：大量笔画求值慢。
- 撤销：笔画编辑依赖 GUI undo。

### 4.20 渲染

**bpy 入口**

- 数据层：`scene.render.engine`（`BLENDER_EEVEE` / `BLENDER_WORKBENCH` / `CYCLES`）、`resolution_x/y/percentage`、`image_settings.file_format`、`scene.cycles.samples/device`、`scene.eevee.taa_render_samples`、`scene.render.film_transparent`、`scene.view_settings.view_transform`。
- 操作层：`render.*` 15/16（94%）；`bpy.ops.render.render(write_still=True)` 实测可用；`bpy.ops.render.opengl` 需视口。
- 实测耗时：EEVEE 64² 首帧 2.31 s、之后 0.78 s；256² 0.78 s；Workbench 64² 0.05 s；Cycles CPU 64²/1 sample 0.06 s。
- 关键：`bpy.app.is_job_running('RENDER')` 在同步渲染期间返回 False（同步调用不产生 job）；后台渲染由 addon/外部进程负责。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `render_*` 3（lock/status/help，跨进程文件锁）、`render_guard_*` 5（render_state/wait/reset/install/selftest）、`qc_render_*` 3（多视角对照）、`deliver_*` 3。**没有**引擎/分辨率/采样/输出设置命令。 |
| InfHeartOS 36 | ◐ | `render_thumbnail_to_path`、`render_viewport_to_path`（缩略图/视口渲染）；`edit_scene_settings` 可改引擎/分辨率/采样/输出。 |

**命令化难点**

- 隐式状态：当前场景、活动相机、渲染引擎、色彩管理、输出路径。
- 窗口上下文：EEVEE 在后台可渲染（实测通过），Workbench/Cycles 也可；但视口渲染（OpenGL）需要窗口。
- 主线程阻塞：**渲染是同步阻塞**（实测 0.78 s@256²；真实场景分钟级），必须作业化。
- 撤销：渲染不改场景（除了渲染槽/输出文件），但输出文件不可回退。

### 4.21 合成（Compositor）

**bpy 入口**

- 数据层：`scene.use_nodes`、`scene.compositing_node_group`（5.3 的新入口，类型 `CompositorNodeTree`）、`bpy.data.node_groups.new(name,'CompositorNodeTree')`、`ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")`、`CompositorNodeRLayers` / `CompositorNodeComposite` / `NodeGroupOutput`。
- 操作层：`node.*` 里与合成相关的 4 个可用（new_compositing_node_group 等）；节点编辑 ops 需要 NODE_EDITOR。
- 实测：建组 + RLayers → GroupOutput + `render.render` 成功（Workbench 64²，134 ms），输出文件存在。
- 关键：5.3 的 `scene.node_tree` 已移除，必须用 `compositing_node_group`；92 个 `CompositorNode*` 类。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | catalog 明确写"不覆盖…合成"。 |
| InfHeartOS 36 | ◐ | `edit_node_graph` 支持 compositor 节点树（节点/连线/输入），但没有合成输出控制/渲染联动命令。 |

**命令化难点**

- 隐式状态：`use_nodes`、活动合成节点组、输出节点、渲染层。
- 窗口上下文：节点 ops 需要 NODE_EDITOR；数据 API 可建全图。
- 主线程阻塞：建图微秒级；合成随分辨率/节点数增长（渲染时一并计算）。
- 撤销：节点图数据写入不推 undo。

### 4.22 视频序列编辑器（VSE）

**bpy 入口**

- 数据层：`scene.sequence_editor_create()`、`se.strips`（**不是 sequences**）、`se.strips.new_effect(name, type, channel, frame_start, length, input1, input2)`、`new_scene` / `new_image` / `new_movie` / `new_sound`；strip 属性：`type/channel/frame_start/frame_final_start/frame_final_end/blend_type`。
- 操作层：`sequencer.*` 1/116（1%）；所有编辑操作都要求 SEQUENCER 区域。
- 实测：COLOR / TEXT / ADJUSTMENT strip 创建成功；WIPE 需要 2 个输入 strip（报 "Effect takes 2 input strips"）；SCENE 类型不在 `new_effect` 枚举里，要用 `new_scene`。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 无 VSE 命令。 |
| InfHeartOS 36 | ✗ | 无 VSE 工具。 |

**命令化难点**

- 隐式状态：活动场景的 sequence editor、当前帧、strip 输入关系（effect 链）。
- 窗口上下文：**强依赖 SEQUENCER 区域**（116 个 ops 只有 1 个后台可用）。
- 主线程阻塞：建 strip 微秒级；视频解码/预览/渲染随素材增长。
- 撤销：strip 数据写入不推 undo。

### 4.23 IO 与资产

**bpy 入口**

- 导入：`bpy.ops.import_scene.fbx` / `gltf`、`wm.obj_import` / `stl_import` / `ply_import` / `usd_import` / `alembic_import` / `otio_import` / `spz_import` / `grease_pencil_import_svg`、`import_anim.bvh`、`import_curve.svg`。
- 导出：`export_scene.fbx` / `gltf`、`wm.obj_export` / `stl_export` / `ply_export` / `usd_export` / `alembic_export` / `otio_export` / `grease_pencil_export_svg/pdf`。
- 库：`bpy.data.libraries.load(filepath, link=False)`、`bpy.ops.wm.append/link`、`bpy.ops.file.pack_all`、`bpy.ops.file.unpack_all`、`bpy.path.abspath/relpath`。
- 实测：glTF/OBJ/STL/FBX 导出全部成功（cube 场景 1.7–24 KB）；`bpy.data.libraries.load` append 成功；`wm.append` 需要 `directory+filename`（只给 filepath 会报 "nothing indicated"）。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `deliver_*` 3（单位盒归一化 + 多组 OBJ/MTL + manifest md5）、`blockout_export`、`assembly_export`；addon 原生命令 `export_scene`（glb/fbx/obj，含 apply_modifiers）。**没有导入命令**。 |
| InfHeartOS 36 | ◐ | 5 个 `get_blendfile_summary_*`（路径/缺失文件/链接库/数据块/用途猜测）；没有导入导出。 |

**命令化难点**

- 隐式状态：当前文件路径、相对路径基准、选中对象、修改器是否应用。
- 窗口上下文：无（文件选择器是 GUI，路径参数是数据）。
- 主线程阻塞：导出/导入随资产体量线性增长（大场景分钟级），需作业化。
- 撤销：导入会产生新数据（可删）；导出不改场景。

### 4.24 偏好、插件与扩展

**bpy 入口**

- 数据层：`bpy.context.preferences`（`addons`、`edit.use_global_undo`、`filepaths`、`view`）、`bpy.utils.user_resource()`、`bpy.app.build_options`。
- 操作层：`preferences.*` 31/37（84%）——`addon_enable` / `addon_disable` / `addon_install` / `theme_install` 等；`extensions.*` 31/36（86%）。
- 实测：`bpy.ops.preferences.addon_enable(module="cycles")` FINISHED（6.9 ms）。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ✗ | 只有 addon 自身（DSH Blender Bridge），无偏好/插件管理命令。 |
| InfHeartOS 36 | ✗ | 无偏好管理。 |

**命令化难点**

- 隐式状态：偏好是否已保存、addon 是否已加载、重启后是否生效。
- 窗口上下文：无。
- 主线程阻塞：安装/启用插件可能触发磁盘/网络操作。
- 撤销：偏好写盘不可回退（需备份）；启用/禁用 addon 会改变可用 API。

### 4.25 UI、工作区与窗口（GUI-only 面）

**bpy 入口**

- 数据层：`bpy.context.window` / `screen` / `area` / `region`、`bpy.context.window_manager`、`bpy.data.workspaces`、`bpy.data.screens`；`bpy.context.temp_override(area=…, region=…)`。
- 操作层：`workspace.*` 8/8、`screen.*` 23/44、`view3d.*` 8/70、`outliner.*` 2/74、`asset.*` 0/22。
- 实测：`-b` 下 `bpy.context.window` 与 `screen` 存在（Window/Screen("Layout")），但 `area` 为 `None`；`bpy.ops.wm.window_new` poll 失败。
- 关键：截图/导航/布局类是 GUI 会话专属；后台没有 area，不能靠 `temp_override` 凭空造一个。

**现有覆盖**

| 插件 | 覆盖 | 具体情况 |
| --- | --- | --- |
| dsh 228 op | ◐ | `gui_*`（frame/shading/open 等）+ addon `get_viewport_screenshot` + `rt_see`（整窗口/区域截图）；无工作区/布局编辑命令。 |
| InfHeartOS 36 | ✅ | 8 个 `requires_window` 工具：窗口截图、区域截图、干净视口截图、窗口布局 JSON、按名字/类型跳工作区、按对象/数据名在 3D 视口定位；另有 4 个导航工具。 |

**命令化难点**

- 隐式状态：活动窗口/屏幕/工作区/区域、区域类型与 ui_type。
- 窗口上下文：**这是 GUI-only 域的根**；后台全部不可用。
- 主线程阻塞：截图/切换工作区毫秒级，但需要事件循环。
- 撤销：UI 状态不进 undo。


## 5. 横切难点（跨域）

### 5.1 隐式状态清单

| 隐式状态 | 影响的域 | 实测证据 | 命令面的守卫要求 |
| --- | --- | --- | --- |
| 活动对象 + 选择集 | 对象/网格/修改器/约束/UV/绑定 | `join` 只选 1 个对象返回 `CANCELLED`；`modifier_apply` 多用户/上下文不对时 `CANCELLED`（都不抛异常） | 命令参数必带对象名；内部设置 active/select 并恢复原状态；返回前校验 |
| 编辑模式（14 种） | 网格/UV/骨骼/姿态/雕刻/GP | mesh 18/171（对象）→145/171（EDIT）；armature 0/49→42/49；pose 5/51→43/51；uv 2/55→40/55 | 命令声明 `mode` 前置条件；执行"进模式→做→还原"；失败回滚模式 |
| 编辑器区域/类型 | 节点/序列/曲线/动作/NLA/蒙版/大纲/剪辑/资产 | node 8/189、sequencer 1/116、graph 0/67、action 0/37、nla 1/39、mask 0/40、outliner 2/74、clip 6/92、asset 0/22 | 这类域禁止走 ops；改走数据 API（节点树/F-Curve/strip/集合层级） |
| 场景 / view layer / 集合排除 | 全局（可见性、渲染、选中） | excluded collection 中的对象"不可见也不可选"；多场景切换使旧引用失效 | 命令显式带 `scene` / `view_layer`；不依赖 `context.scene` |
| 当前帧 | 动画/物理/粒子/驱动器 | `jump_to_frame`、`keyframe_insert` 都以当前帧为隐含基准 | 命令参数带 `frame`；执行前 set、执行后恢复（或明确声明改变当前帧） |
| 活动材质槽 / 节点树 / 节点 | 材质/世界/合成/GN | 节点 ops 需要 NODE_EDITOR 的活动树/节点 | 命令参数带 `material` / `tree` / `node` 名或路径 |
| 活动 action / slot（5.3 分层） | 动画 | `Action.fcurves` 已移除；`slot.identifier` 是新寻址键 | 命令参数带 `slot`；按 `layer→strip→channelbag(slot)` 解析 |
| 活动相机 | 渲染 | `scene.camera` 为 None 时渲染直接报 "Cannot render, no camera" | 渲染命令显式要求/设置相机，或返回可诊断错误 |
| 文件脏标记 / 路径 | 保存/打开/导入导出 | `bpy.data.is_dirty`；`open_mainfile` 静默丢弃未保存改动 | 打开/关闭类命令前检查 `is_dirty`，必要时要求确认 |
| 撤销栈 | 全局 | 后台 undo 不可用（见 5.4） | 不把 undo 当能力；命令自带 `undoable` 与回滚信息 |
| addon 加载状态 | 全局 API 面 | `read_factory_settings` 会重建 bpy.data，GUI 下等于重启 addon（工坊既有教训） | GUI 会话禁止调用 factory settings；用"只删对象"清场 |

### 5.2 窗口上下文：哪些域只能 GUI 跑

| 编辑器/区域 | 依赖它的 ops（后台通过率） | 无头替代路径 |
| --- | --- | --- |
| NODE_EDITOR | node 8/189（4%） | 节点树数据 API（nodes/links/interface） |
| SEQUENCER | sequencer 1/116（1%） | `se.sequence_editor_create(); se.strips.new_*` |
| GRAPH_EDITOR / DOPESHEET | graph 0/67、action 0/37、nla 1/39 | 分层 Action / F-Curve 数据 API |
| MASK | mask 0/40 | 蒙版数据 API（`bpy.data.masks`） |
| UV EDITOR | uv 2/55（对象）、40/55（编辑模式） | 编辑模式下 subset 可用 + uv_layers 数据 |
| 3D 视口 | view3d 8/70、sculpt 1/39、paint 6/55 | bmesh/几何算法；纯交互（笔触/框选）无法替代 |
| OUTLINER | outliner 2/74 | 集合/对象数据 API |
| CLIP EDITOR | clip 6/92 | 跟踪数据 API（能力有限） |
| ASSET BROWSER | asset 0/22 | 资产库路径 + libraries.load / append |
| TEXT EDITOR | text 3/43 | `bpy.data.texts` |

关键实测：`-b` 下 `bpy.context.window` 与 `screen` 竟然存在（Window / Screen("Layout")），但 `area` 为 `None`。**不能用"window 不为 None"判断是否 GUI**；判据应是"有没有 area/region"或直接检测运行模式（`bpy.app.background`）。

### 5.3 主线程阻塞实测

| 操作 | 实测耗时 | 备注 |
| --- | --- | --- |
| EEVEE 渲染 64×64 首帧 | 2.31 s | 首帧含着色器/管线初始化 |
| EEVEE 渲染 64×64 后续 | 0.78 s | 64² 与 256² 均为 0.78 s（小场景） |
| Workbench 渲染 64×64 | 0.05 s | 最快，适合预览 |
| Cycles CPU 64×64 / 1 sample | 0.06 s | 采样数上去后线性增长 |
| 合成（Workbench 64²，含 RLayers） | 0.13 s | 合成节点组 + 渲染一次 |
| `save_as_mainfile`（80 KB 文件） | 0.67 s | 固定开销为主；大文件线性增长 |
| `open_mainfile`（同上） | 0.40 s | 同上 |
| `object.shade_auto_smooth` | 60 ms | 会新增 "Smooth by Angle" 修改器 |
| `object.mode_set(SCULPT)` | 31 ms | 模式切换本身不便宜 |
| `preferences.addon_enable` | 6.9 ms | 启用已有 addon |
| 四个格式导出（cube，合计） | 333 ms（OBJ 单项 1.6 ms） | 体量线性增长 |

**判定**：`render.render`、`save_as_mainfile`、`open_mainfile`、`bake_*`、导入导出都是**同步调用**——调用线程被占满，GUI 下就是界面冻结。命令层必须把它们标成"作业"，返回 job id + 进度 + 取消 + 产物路径，而不是同步等结果。

### 5.4 撤销与事务：后台没有 undo

实测（`-b`）：

- `bpy.ops.ed.undo` poll 失败：`"Undo disabled at startup in background-mode (call ed.undo_push() to explicitly initialize the undo-system)"`。
- 先调用 `bpy.ops.ed.undo_push(message="probe-start")` 成功，再 `ed.undo()` 仍然 poll 失败：`"Operator bpy.ops.ed.undo.poll() failed, context is incorrect"`。
- `ed.redo` 同样失败。
- GUI 会话的 undo 栈是全局单栈，ops 自动入栈；**直接改 `bpy.data` 不会入栈**（要显式 `undo_push`）。
- 因此三级事务只能是：
  1. **命令级**：GUI 里用 ops（自动 undo）；后台用"数据差异/对象级 mark"。
  2. **组级**：GUI 用 `undo_push` 包一个组；后台用快照（整文件或对象子集）。
  3. **文件级**：`save_as_mainfile` 副本 + `open_mainfile` 回滚（重、会断引用）。

**不可回滚/高成本清单**：布尔、join、apply modifier、remesh/decimate、雕刻笔触、物理/粒子/GN 烘焙缓存、VSE strip 输入链改动、UV unwrap（可复制但无栈）。

### 5.5 线程与事件循环

- 实测：Python 工作线程里 `bpy.data` 读写、`bpy.ops.mesh.primitive_cube_add`、`view_layer.update()` 均返回成功（`FINISHED`）；渲染进行中并发调用 bpy 也返回 `FINISHED`，对象确实创建。
- **但这不等于线程安全**：Blender 官方不承诺 bpy 线程安全，跨线程访问依赖图/上下文属于未定义行为；GUI 会话里线程直接碰 bpy 是已知风险（Blender 不保证线程安全，两套现有插件都用主线程队列规避）。dsh 插件用"主线程队列"、InfHeartOS 用 `MainThreadRunner` + `DeferredJob`，都是同一个结论的工程化。
- 结论：**线程只做 I/O 与队列；bpy 调用全部回主线程**。工作线程可以算几何、读文件、序列化，但不能碰 `bpy.data`/`bpy.ops`。
- timers：`bpy.app.timers.register` 可注册，但 `-b` 没有事件循环，实测 timer 不触发；`wm.redraw_timer` 的 poll 在后台失败。**定时器/帧循环只在 GUI 会话有效**（与工坊"rt_loop 只在 GUI 有效"的经验一致）。
- 异步钩子：`bpy.app.handlers` 39 个列表（render_*、depsgraph_*、undo_*、save_*、load_*、frame_change_* 等）；`bpy.msgbus` 3 个函数（publish/subscribe/clear）；`bpy.app.is_job_running(job_type)` 可查渲染/烘焙等作业状态。

### 5.6 版本漂移（命令层必须做适配层）

除了 2.3 的断代表，还有几处"行为级"差异：

- `render.engine` 的 RNA 枚举只列 `BLENDER_EEVEE`， Cycles/Workbench 只能通过赋值试探；**不要用枚举做能力发现**。
- 节点 socket 的寻址：名称（`inputs["Base Color"]`）与索引（`inputs[0]`）并存，5.x 多次改过 Principled 输入顺序/命名；命令参数应优先用名称，并对缺失 socket 报可诊断错误。
- 对象类型 `GREASEPENCIL` 取代旧 `GPENCIL`；GP v3 的 `data.grease_pencils` 与旧 `gpencil` 并存过渡。
- `scene.sequence_editor.sequences` 改名 `strips`，且 strip 构造签名变了。
- 5.x 的 Action 分层结构（slots/layers/strips/channelbags）是 4.4 之后逐步落地的，5.3 已强制；老脚本/老插件在 5.3 上会直接 AttributeError。

**建议**：插件启动时做一次"能力自检"（像本报告这样反射探测），把 `hasattr`/`bl_rna` 检查结果缓存为 feature flags；命令实现只依赖 flags，不依赖硬编码版本号。

### 5.7 其他实测坑

- `bpy.ops.object.join` 在只选中 1 个对象时返回 `CANCELLED`，不报错；命令层必须把 `CANCELLED` 当失败并给原因。
- `modifier_apply` 在多用户 mesh 或活动对象不对时同样 `CANCELLED`。
- `bpy.ops.wm.append` 只给 `filepath` 会报 `"nothing indicated"`；要同时给 `directory` + `filename`（或走 `bpy.data.libraries.load`）。
- VSE 的 `new_effect` 对 WIPE/GAMMA_CROSS 等需要 `input1/input2`；SCENE 类型必须用 `new_scene`，不在 `new_effect` 枚举里。
- `shade_auto_smooth` 不是纯着色标记，会加修改器（60 ms），后续 apply/导出要考虑它。
- `read_factory_settings` 在 GUI 会话里会重启 addon，导致 9876 通道断开（工坊既有记录）；命令层禁止在 GUI 调用。
- `bpy.app.background` 是判断后台的可靠标志（不要用 `context.window is None`）。

---

## 6. 对自研命令面的硬约束（给 architect 的输入）

> 本节只给"由实测推出的约束"，不替代 t3/t4 的协议与安全设计。

### 6.1 每个域的命令面分层

| 域 | 主命令面（数据 API） | 必须的 ops 补丁 | 长任务/外部 |
| --- | --- | --- | --- |
| 场景设置 | scene.render / view_settings / unit_settings | 无 | open/save |
| 对象/集合 | objects / collections / matrix | join / convert / origin / duplicate | 无 |
| 网格 | mesh + bmesh | mode_set；apply modifier | 大网格布尔/细分 |
| 修改器 | obj.modifiers | modifier_apply | 高面数评估 |
| 约束 | obj.constraints | 无 | 无 |
| 几何节点 | node_groups + interface | geometry_node_bake_* | 烘焙/仿真缓存 |
| 物理 | rigidbody_world / modifiers / field | fluid.bake_* / ptcache | 全部烘焙 |
| 粒子 | particle_systems / settings | particle_system_add | 烘焙 |
| 材质 | materials + node_tree | 无（bake 除外） | Cycles bake |
| 纹理 | textures / images | 无 | 大图 IO |
| 世界 | worlds + node_tree | 无 | HDRI 加载 |
| 灯光 | lights + object | light_add | 无 |
| 相机 | cameras + object | camera_add | 无 |
| 动画 | layered Action / NLA / drivers | 无（GUI undo 时用 undo_push） | 无 |
| 绑定 | armatures（EDIT）/ pose | mode_set；armature 编辑 ops | 权重/自动绑定 |
| 雕刻 | bmesh/修改器（降级） | 无（笔触需视口） | 重网格 |
| UV | uv_layers + bmesh | uv.smart_project（编辑模式） | unwrap/pack |
| 曲线等 | curves/metaballs/volumes/pointclouds | 少量编辑 ops | VDB 加载 |
| GP | grease_pencils + layers/frames | 无（绘制需视口） | 无 |
| 渲染 | scene.render + image_settings | render.render | **渲染作业** |
| 合成 | compositing_node_group | 无 | 渲染时计算 |
| VSE | sequence_editor.strips | 无 | 视频解码/预览 |
| IO | libraries.load / append | import/export ops | **导入导出作业** |
| 偏好 | preferences | addon_enable/disable/install | 重启生效 |
| UI/窗口 | window_manager / workspaces | GUI-only ops | 无 |

### 6.2 每条命令必须声明的上下文

- `target`：对象名（不是"当前选中"）、数据块名、场景/view layer 名。
- `precondition`：`mode`、`requires_active_object`、`requires_selection`、`requires_area`（GUI-only 标记）。
- `expected`：对象/场景指纹（InfHeartOS 的 `expected_fingerprint` 是现成范式），防止"状态漂移"。
- `undoable`：`true`（ops 栈）/ `false`（拓扑/烘焙）/ `snapshot`（需先存快照）。
- `async`：`job`（长任务）或 `sync`（<100 ms）。
- `danger`：只读 / 可改 / 危险（删除、拓扑、覆盖文件、切文件）。

### 6.3 "一次一个操作"如何由协议强制

用户要求"精细操作必须一次一个操作地推进，禁止到处写 bpy 脚本"。实测支持这个判断：ops 的隐式状态太多，批量脚本最容易在模式和选择上翻车。协议层可强制：

1. 一条命令只允许**一个 target**（一个对象/一个节点树/一个场景）与**一组同类属性**；批处理必须显式升级为 `transaction`（带指纹与逐项结果）。
2. **不暴露通用 `execute_code` 作为主路径**；脚本通道单独存在于"白模/危险"级别，默认关闭或需确认。
3. 每条命令返回**结构化 before/after**（InfHeartOS 的 `changed/created/deleted` 结构可借鉴），让模型能自检而不是"跑完就算"。
4. 命令目录按域分组、按需披露（catalog 思路），避免一次性把 200+ 命令塞进上下文。

### 6.4 长任务与阻塞

- 同步命令预算：**<100 ms** 走同步；100 ms–1 s 要警告；>1 s 一律作业化（render/save/open/import/export/bake/大网格操作）。
- 作业接口至少要有：`job_id`、`status`、`progress`、`cancel`、`result`（产物路径 + 校验和）、`log_tail`。
- 渲染/烘焙不要占 GUI 主线程：优先外部 `blender -b` 进程（dsh 已有 worker/job 两层），GUI 只做"看一眼"的视口帧。

### 6.5 撤销与回滚

- 命令级：GUI 里优先用 ops（自动 undo）；后台用对象级 mark/revert（transform/材质/可见性/修改器开关）。
- 组级：`undo_push` 包组（仅 GUI）；后台用文件级快照（`save_as_mainfile` 副本，恢复时注意断引用）。
- 拓扑级（布尔/join/apply/remesh/decimate）：**执行前强制快照**，或在 schema 里标 `undoable=false` 并要求 `confirm`。
- 烘焙/缓存：把缓存目录纳入事务元数据，回滚时删除本次产生的缓存。

### 6.6 版本适配

- 启动自检：版本、`bpy.app.build_options`、关键属性（Action.layers/compositing_node_group/SequenceEditor.strips/Mesh.use_auto_smooth）、引擎可用性（试赋值而非枚举）。
- 适配层：把 `Action` 的"分层/旧式"、`Compositor` 的"node_tree/compositing_node_group"、`VSE` 的"sequences/strips"、`GP` 的"gpencil/grease_pencils"做成薄适配器；命令实现不直接写版本分支。
- 失败可诊断：版本不匹配时返回"缺哪个属性、期望哪个版本"，而不是 AttributeError 栈。

---

### 6.7 一句话给 captain

Blender 5.3 的 20 个域在 API 上都可达，但**可达路径分成两条**：一条是无头可跑的数据层（对象/网格/修改器/约束/节点/材质/世界/灯光/相机/动画/合成/VSE/IO），一条是必须先有编辑器的 ops 层（节点编辑/时间轴/序列/视口/雕刻/绘制）。新插件若把"命令"定义在数据层、把 ops 只当补丁、把渲染/烘焙/导入导出当作业，就能同时满足"一次一个操作"和"无头可用"；反过来照搬 228 op 的 op 制，会重复 dsh 的覆盖缺口。

---

## 7. 附录

### 附录 A · 78 类 ops 的后台 poll 通过率（对象模式，已备活动 mesh）

```
类别               通过/总数   通过率
fluid              14/14   100%
boid                8/8    100%
workspace           8/8    100%
surface             6/6    100%
cachefile           5/5    100%
dpaint              5/5    100%
script              3/3    100%
uilist              3/3    100%
camera              2/2    100%
export_scene        2/2    100%
import_scene        2/2    100%
cloth               1/1    100%
import_anim         1/1    100%
import_curve        1/1    100%
text_editor         1/1    100%
render             15/16    94%
wm                109/123   89%
extensions         31/36    86%
preferences        31/37    84%
scene              40/48    83%
constraint         14/18    78%
texture             3/4     75%
object            183/250   73%
sound               5/7     71%
cycles              2/3     67%
material            2/3     67%
collection          9/16    56%
screen             23/44    52%
world               1/2     50%
geometry            4/9     44%
transform           9/27    33%
buttons             2/6     33%
particle           12/37    32%
ed                  4/13    31%
rigidbody           4/13    31%
ptcache             2/7     29%
file               11/40    28%
sculpt_curves       1/4     25%
anim               13/68    19%
brush               2/11    18%
project             2/11    18%
image               8/49    16%
info                1/7     14%
palette             1/7     14%
ui                  5/41    12%
view3d              8/70    11%
paint               6/55    11%
mesh               18/171   11%
curve               5/51    10%
pose                5/51    10%
curves              3/31    10%
font                2/23     9%
text                3/43     7%
clip                6/92     7%
grease_pencil       7/124    6%
node                8/189    4%
uv                  2/55     4%
outliner            2/74     3%
nla                 1/39     3%
sculpt              1/39     3%
sequencer           1/116    1%
graph               0/67     0%
armature            0/49     0%
mask                0/40     0%
action              0/37     0%
asset               0/22     0%
console             0/21     0%
view2d              0/14     0%
marker              0/11     0%
poselib             0/9      0%
lattice             0/8      0%
mball               0/8      0%
paintcurve          0/8      0%
gpencil             0/7      0%
pointcloud          0/7      0%
spreadsheet         0/7      0%
gizmogroup          0/2      0%
export_anim         0/1      0%
```

### 附录 B · dsh-blender-plugin 的 34 family / 228 op（源码 catalog 表口径 35/251）

> 运行时 `blender_rt_plan(op="catalog")` 报 **34 family / 228 op**；源码 `runtime/catalog/data.ts` 的族表为 **35 family / 251 条**（含 help/selftest 与内部 contract 族，计数口径不同）。下表按源码表列出，供域映射。

| family | op 数 | ops |
| --- | --- | --- |
| sculpt | 8 | scan setup apply filter mask remesh selftest help |
| fix | 4 | repair decimate selftest help |
| geo | 15 | bevel boolean hole_cut slots_cut mirror linear_array join extrude inset loop_cut knife bridge move_verts scale_faces help |
| uv | 7 | stats smart_project unwrap project pack selftest help |
| print | 5 | walls overhang report selftest help |
| sweep | 4 | analyze build selftest help |
| audit | 14 | mesh scene duplicates connectivity gate drift measure snap_floaters overlap interference purge_orphans selftest gate_selftest help |
| qc | 16 | compare compare_basic compare_auto align_iou align_rotate mask_auto mask_sweep metrics profile profile_diff robustness_check self_check load crop mask help |
| qc_render | 3 | views catalog help |
| pipe | 7 | run put get list clear selftest help |
| shape | 12 | draft draft_check plan sections loft fit search regions panels revolve selftest help |
| vehicle | 10 | spec package sections loft panels regions fit base selftest help |
| clearance | 3 | check selftest help |
| human | 6 | base measure spec head selftest help |
| ext | 2 | gltf_validate ext_mesh_check |
| face | 4 | ratios compare selftest help |
| img | 11 | scan rectify crop annotate diff digest probe measure calib selftest help |
| assembly | 8 | scan manifest merge repair export gate selftest help |
| blockout | 7 | base batch export turntable refsheet selftest help |
| eval | 3 | run selftest help |
| calib | 3 | run selftest help |
| visualreport | 3 | report selftest help |
| shapesolve | 3 | solve selftest help |
| surface | 11 | loft sweep patch tessellate validate export blend offset fit selftest help |
| gate | 7 | plan run preflight checkpoint deliver selftest help |
| material | 6 | scan build apply bake selftest help |
| render_guard | 5 | render_state render_wait render_reset render_guard_install render_guard_selftest |
| render | 3 | lock status help |
| deliver | 3 | export verify help |
| motion | 10 | joints joint infer_axis measure export_urdf export_usda status reset selftest help |
| generator | 7 | save run list get diff selftest help |
| plan | 8 | load validate order build graph status diag help |
| contract | 19 | status help reset register_component register_connection register_envelope check_envelope check_interference check_interface destructive_guard evidence ledger report verify flip advance mate_check fit_help interference_report |
| gui | 12 | frame shading open sim_info click key drag type workspace editor panel help |
| montage | 2 | montage help |

补充：addon 原生另有 **38 个命令（22 常驻 + 16 集成门控）**，包括 `bpy_api_lookup`、`describe_node_type`、`execute_code`、`get_viewport_screenshot`、`export_scene`（glb/fbx/obj）、`set_texture`、PolyHaven/Sketchfab/Poly Pizza/Hyper3D/Hunyuan3D 资产集成、选中同步等——这些不在 228 op 里，但对"资产/截图/导出"域是实际覆盖。

### 附录 C · InfHeartOS 1.0.14 的 36 个 Blender 场景工具

> 36 个工具；8 个 `requires_window=True`；7 个受 skill 门控（`animation-keyframes` / `mesh-editing` / `node-graph-editing`）。所有写工具走"主线程 Runner + 审批 + 单 undo 步"。

| 模块 | 工具 | 需要窗口 | skill |
| --- | --- | --- | --- |
| action | preview_scene_changes |  |  |
| action | apply_scene_changes |  |  |
| animation | get_animation_summary |  | animation-keyframes |
| animation | get_keyframes |  | animation-keyframes |
| animation | edit_keyframes |  | animation-keyframes |
| animation | jump_to_frame |  | animation-keyframes |
| blendfile | get_blendfile_summary_datablocks |  |  |
| blendfile | get_blendfile_summary_missing_files |  |  |
| blendfile | get_blendfile_summary_of_linked_libraries |  |  |
| blendfile | get_blendfile_summary_path_info |  |  |
| blendfile | get_blendfile_summary_usage_guess |  |  |
| capture | get_screenshot_of_window_as_image | 是 |  |
| capture | get_screenshot_of_area_as_image | 是 |  |
| capture | get_clean_view3d_as_image | 是 |  |
| data | edit_scene_data |  |  |
| image_review | inspect_local_images |  |  |
| image_review | verify_image_crop |  |  |
| inspect | get_objects_summary |  |  |
| inspect | get_object_detail_summary |  |  |
| inspect | get_screenshot_of_window_as_json | 是 |  |
| mesh | edit_mesh_objects |  | mesh-editing |
| navigate | jump_to_tab_by_name | 是 |  |
| navigate | jump_to_tab_by_space_type | 是 |  |
| navigate | jump_to_view3d_object_by_name | 是 |  |
| navigate | jump_to_view3d_object_data_by_name | 是 |  |
| node | get_node_graph |  | node-graph-editing |
| node | edit_node_graph |  | node-graph-editing |
| refinement | create_scene_from_reference |  |  |
| refinement | inspect_scene_refinement_slots |  |  |
| render | render_thumbnail_to_path |  |  |
| render | render_viewport_to_path |  |  |
| scene_settings | get_scene_settings |  |  |
| scene_settings | edit_scene_settings |  |  |
| semantic | search_scene_entities |  |  |
| semantic | get_scene_entity_relations |  |  |
| verification | verify_scene_contract |  |  |

### 附录 D · 关键实测数字

| 数字 | 值 |
| --- | --- |
| Blender / Python | 5.3.0 / 3.13.13 |
| RNA 类 / data 域 | 4113 / 42 |
| bpy.ops 总数 / 类别 | 2560 / 78 |
| 后台 poll 通过 | 689（26.9%） |
| 修改器 / 约束 | 83（含 26 GP）/ 29 |
| 节点类（GN/Shader/Compositor/Texture/Function） | 292 / 108 / 92 / 38 / 57 |
| 对象类型 / 编辑模式 | 16 / 14 |
| VSE strip 类型 / 灯光类型 / 纹理类型 | 25 / 4 / 11 |
| 渲染引擎 | EEVEE / Workbench / Cycles（枚举只报 EEVEE） |
| 后台 undo | 不可用（poll 失败） |
| 后台 timer | 不触发（无事件循环） |
| EEVEE 256² / Workbench 64² / Cycles 64²1spp | 0.78 s / 0.05 s / 0.06 s |
| save / open（80 KB） | 0.67 s / 0.40 s |

### 附录 E · 复现命令

```bat
cd E:\file\blender-agent\probe
"E:\program\BLENDER\blender.exe" -b --factory-startup -noaudio --python p1_inventory.py
"E:\program\BLENDER\blender.exe" -b --factory-startup -noaudio --python p3_poll.py
"E:\program\BLENDER\blender.exe" -b --factory-startup -noaudio --python p4_modes.py
"E:\program\BLENDER\blender.exe" -b --factory-startup -noaudio --python p5_render_io.py
"E:\program\BLENDER\blender.exe" -b --factory-startup -noaudio --python p8_gaps.py
```

解析脚本：`probe/parse_catalog.js`（dsh 族表）、`probe/parse_tools.py`（InfHeartOS）、`probe/parse_specs.py`（ToolSpec 元数据）。

### 附录 F · 未验证 / 待复核

1. **GUI 会话的 undo 行为**未在本机 GUI 实测（避免打扰用户正在使用的 Blender）；结论基于后台 poll 文案 + API 语义 + 两套插件的实现（都依赖主线程队列/undo 步）。
2. **GUI-only ops 的实际成功率**未逐条执行，只做了 poll 普查；个别 op 可能 poll 失败但换 `temp_override` 能跑（GUI 下可能）。
3. **dsh 的 sculpt 无头声明**与本次探测不一致（`sculpt.brush_stroke` 后台 poll 失败）；需按其源码确认它用的是几何变形还是视口上下文。
4. **大场景耗时**只测了小场景（cube/80 KB），真实工程的渲染/保存/评估成本需按项目实测。
5. **多窗口/多显示器**的 `temp_override` 行为未测。
6. **dsh 34 vs 35 family** 的差异未追到具体过滤规则（运行时可能过滤了内部 contract 族或合并了别名）。

---

## 8. 域 × 覆盖状态 × 难度（总表）

> 覆盖标记：✅ 直接覆盖；◐ 部分覆盖/需绕路；✗ 无覆盖。难度：低 = 纯数据、无模式、<50 ms；中 = 需模式或节点图/结构化数据；高 = 依赖 GUI 上下文或长任务/不可回滚。
> "后台可跑"指 `-b` 无头进程内能否完成该域的核心命令（不含 GUI 专属交互）。

| 域 | bpy 主入口（实测） | dsh 228 | InfHeartOS 36 | 后台可跑 | 难度 | 主要难点 |
| --- | --- | --- | --- | --- | --- | --- |
| 场景与场景设置 | `scene.render/view_settings/unit_settings`（scene ops 40/48） | ◐ | ✅ | 高 | 低 | 引擎枚举不列 Cycles/Workbench；多场景引用失效 |
| 对象与集合 | `bpy.data.objects/collections`（object 183/250） | ◐ | ✅ | 高 | 低 | 活动对象/选择集；`CANCELLED` 静默失败 |
| 网格与编辑模式 | mesh + bmesh（mesh 145/171 编辑模式） | ✅ | ◐ | 高（需模式） | 中 | 模式门；拓扑不可逆 |
| 修改器 | `obj.modifiers` + `modifier_apply` | ✗ | ✅ | 高 | 低 | apply 需单用户/活动对象；改拓扑 |
| 约束 | `obj.constraints`（constraint 14/18） | ✗ | ✅ | 高 | 低 | 目标对象/依赖环 |
| 几何节点 | `node_groups` + interface + bake ops | ✗ | ✅ | 高（数据层） | 中 | socket 寻址；烘焙长任务 |
| 物理 | `rigidbody_world`/modifiers/field（fluid 14/14、rigidbody 4/13） | ✗ | ✗ | 中（bake 长） | 高 | 缓存文件；烘焙阻塞 |
| 粒子 | `particle_systems`（particle 12/37） | ✗ | ✗ | 中 | 高 | 缓存；求值成本 |
| 材质 | `materials` + node_tree + bake | ✅ | ◐ | 高 | 中 | 节点/socket；Cycles 烘焙 |
| 纹理 | `textures`/`images`（texture 3/4） | ✗ | ◐ | 高 | 低 | 大图 IO；色彩空间 |
| 世界 | `worlds` + node_tree（world 1/2） | ✗ | ◐ | 高 | 低 | 节点树；HDRI 加载 |
| 灯光 | `lights` + object（无独立 light op 类） | ✗ | ✅ | 高 | 低 | 数据/对象分离 |
| 相机 | `cameras` + scene.camera（camera 2/2） | ✗ | ✅ | 高 | 低 | 场景相机/DOF |
| 动画 | 分层 Action/NLA/driver（anim 13/68、graph 0/67） | ◐ | ✅ | 高（数据层） | 中 | 5.3 分层 Action 断代 |
| 绑定与骨骼 | armatures + pose（armature 42/49 编辑、pose 43/51） | ✗ | ✗ | 中（需模式） | 高 | 模式门；edit_bones 生命周期 |
| 雕刻 | bmesh/修改器（sculpt 1/39） | ✅ | ✗ | 低（笔触需视口） | 高 | 视口/笔刷语义 |
| UV | `uv_layers`（uv 40/55 编辑） | ✅ | ✗ | 中 | 中 | 编辑模式；unwrap 耗时 |
| 曲线/文字/元球/体积/点云/毛发 | curves/metaballs/volumes/pointclouds/hair_curves | ◐ | ◐ | 中 | 中 | 数据类型差异；字体/VDB |
| 蜡笔 GP v3 | `grease_pencils` + layers/frames（GP 7/124） | ✗ | ✗ | 低 | 高 | 绘制需视口 |
| 渲染 | `scene.render` + `render.render`（render 15/16） | ◐ | ◐ | 高（同步） | 中 | 同步阻塞；引擎枚举 |
| 合成 | `compositing_node_group`（5.3 新入口） | ✗ | ◐ | 高 | 中 | 5.3 入口变更；节点编辑 |
| VSE | `sequence_editor.strips`（sequencer 1/116） | ✗ | ✗ | 中（数据层） | 中高 | strip 输入链；预览 GUI |
| IO 与资产 | import/export ops + libraries.load（100%） | ◐ | ◐ | 高（阻塞） | 低 | 体量；路径基准 |
| 偏好/插件/扩展 | preferences + addon_enable（84%） | ✗ | ✗ | 高 | 中 | 重启才生效；写盘 |
| UI/工作区/窗口 | window/screen/area/workspaces（workspace 8/8、view3d 8/70） | ◐ | ✅ | 低（GUI-only） | 高 | area 上下文；截图/导航 |

