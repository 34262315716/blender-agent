---
name: bkit-kit
description: bkit 插件（Blender 与 AI 的命令桥）的技能包，52 张流程/技术分卡覆盖固定线性建模流程/网格拓扑/修改器/曲线/角色/生物/白模/精度/材质/装配/综合练习/流程验收/硬表面/场景物件/贴图输出/雕刻/绑定/动画/几何节点/UV/灯光/渲染/导出/优化/LOD/碰撞/环境/载具/植被/建筑可视化/QA/布景/编排等，另有 55 张美术风格参考卡（配色/形状语言/材质关键词）。当用 bkit_* 工具在 Blender 里建模、按参考图还原、改网格、加修改器、做曲线、角色、生物、硬表面、道具环境、UV 灯光渲染导出、检查穿模浮空、验收、选美术风格、绑定动画、几何节点、雕刻、物理特效时使用；流程卡给的动词可直接执行，风格卡是美术方向参考。
---

# bkit 技能包

bkit 是 Blender 的命令桥。每次编辑指定一个对象和一个动词。需要一起撤销的操作可放入同一笔事务。
本包按主题拆成 52 张流程/技术分卡和 55 张风格参考卡，**先判断任务落哪张，再读那张**；不要一上来全读完。当前工具清单共 14 个。

## 工具面

| 工具 | 作用 |
|---|---|
| `bkit_catalog` | 查域 / 动词 / 参数 schema（别凭记忆猜参数） |
| `bkit_query` | 读取场景、对象、修改器、拓扑、顶点、网格质量、表面关系和世界空间边界 `bounds` |
| `bkit_edit` | 一个对象 × 一个动词；`workflow` 域（start/measure/plan/review/check/finish/done/state/reset）做阶段门禁；`ui.view` 设视口视角 |
| `bkit_txn` | 每批最多 32 步，默认预检，`dry_run=false` 才执行 |
| `bkit_verify` | 对象与修改器判据、尺寸/位置/材质、ground_gap / surface_overlap / surface_relation / mesh_quality |
| `bkit_see` | 相机渲染出图（宽度、高度、引擎、采样、保存路径、`object` 自动取景）；`viewport=true` 直接截当前 3D 视口（不渲染、即时，OBJECT/EDIT/SCULPT/VERTEX_PAINT/WEIGHT_PAINT/TEXTURE_PAINT 六种模式均返回 PNG）；返回图片走 MCP 原生 image block |
| `bkit_instances` / `bkit_use` | 多个 Blender 窗口时选目标 |
| `bkit_skill` / `bkit_content` | 读取分卡、命令集、角色或工作流 |
| `bkit_exec` | 运行 Python，默认关闭 |
| `bkit_result` | 按请求 ID 取回超时后仍在运行的长任务结果 |
| `bkit_launch` | 自动查找 blender.exe 并启动 Blender（启用 bkit），等待桥接就绪 |

在 Blender 3D 视图按 `N` 打开 `bkit` 页签，可看 bridge 监听状态、端口和最近 MCP 请求。监听状态表示服务已就绪；MCP 请求按次建立连接。

## 多物体场景默认策略

先列物体清单，**逐件完整制作**：每个物体单独做完（剪影→体块→细节→材质→自检）再放下一件，全部完成后再统一组装。不要先给整个场景搭粗模再回头细化（详见 `pipeline`）。

一次只做一个物体，每个物体要多次操作逐步细化（连门把手也要到位）；参考图先用 `scripts/crop_reference.py` 分块裁成局部图，边看边做；图不清晰时按现实逻辑和风格推断细节并标注。

每个物体按「看参考图 → 想工具搭配 → 做一系列动作 → 出图对比 → 继续修正」循环，直到对上参考图。

## 工作流门禁与逐步反馈（2026-12-16）

- 需要固定线性流程时用 `workflow` 域：`start` → `measure` → `plan` → `model`（逐件建模）→ `review`（每 `review_every` 次编辑强制回顾原图）→ `check`（当前件自检）→ `finish` → `done`。门禁在工具层（E_GATE）：非 model 阶段拒编辑；未 review 拒下一次编辑；焦点物体未 check 通过拒释放焦点；激活期间拒 `bkit_exec`。
- 每步编辑（`bkit_edit` / 正式 `bkit_txn`）返回 `state` 摘要：mode、focus、active、workflow 进度、所编辑网格 verts/edges/faces 总数与 selected 选中计数。
- 看见网格：`bkit_query what=selection` 只读当前模式与选中点/边/面；`ui.view` 设视口视角；`bkit_see viewport=true` 即时截视口（六种模式均可，MCP 原生 image block）。
- 点线面动词省略元素参数时默认作用于当前选区（无选区回退全部）。
- **缩放一律用 `mesh.scale`**（编辑模式缩放，改顶点、不动 obj.scale）；不要用 `transform.set {scale}` 做物体模式缩放。

## 开始写入前

多个窗口同时打开时，先用 `bkit_instances` 查看 PID 和路径，再用 `bkit_use` 指定目标。`latest` 会锁定当时的实例。切换文件或选择失败后重新选择，空目标会恢复自动路由。

遇到 `E_TIMEOUT` 先读 `error.state`。`cancelled` 表示未开始，`running` 表示还在执行。后者要等操作结束并查询结果，再决定是否重试。`E_TXN` 表示已执行撤销，`E_ROLLBACK` 表示恢复失败，两种情况都先读回场景。

## 流程/技术分卡（52 张）

### 核心建模（14 张原创）

| 卡 | 什么时候读 |
|---|---|
| `mesh-editing` | 改网格拓扑：选择 / 挤出（区域·沿法线·各自·流形）/ 面内折线切割 / 沿边滑点 / 内插 / 倒角 / 环切 / 融并 / 断开 rip / 删面 / 填充 / 桥接 / 圆环化 / 衰减变换；查询顶点坐标与网格质量 |
| `modifiers` | 修改器栈：细分 / 实体化 / 倒角 / 布尔 / 阵列 / 晶格 / 置换 / 简易形变 / 蒙皮；栈顺序与应用方法 |
| `curve-modeling` | 曲线做管子、藤蔓、弯叶；父子级成树；蒙皮修改器长分叉 |
| `character-modeling` | 按参考图做角色：细分摆形、删半边、镜像、配件按头对称、曲线尾巴 |
| `blockout` | 单个物体的白模起步：只求比例与轮廓（不是整场景粗模） |
| `precision` | 白模之后按真实尺寸做细节：倒角、开孔、壁厚 |
| `material-authoring` | 材质与节点树：原理化 BSDF、粗糙度、贴图、PBR 数值、材质预算 |
| `assembly` | 多零件拼完后查穿插、浮空、错位 |
| `modeling-practice` | 五个小模型串成一套练习（蘑菇/树桩/花朵/树干/龟背竹），提炼五条造型套路 |
| `pipeline` | 从参考图到交付：逐件完整制作、参考图分析、相机匹配、三层几何、对照迭代、验收清单 |
| `workflow` | 固定线性建模流程：测量 → 计划冻结 → 逐件建模 → 强制回顾原图 → 自检 → 验收；workflow 域门禁、编辑模式看见网格、视口快照、状态摘要 |
| `hard-surface` | 硬表面：布尔规则、倒角参数、面板线、细节件、硬边管理、面数预算 |
| `scene-props` | 道具/环境/布景：现实尺度、模块化套件、地形植被、布景密度与叙事集群 |
| `surface-output` | UV 展开、灯光、渲染、导出：接缝/打包、三点布光、引擎采样、格式与导出检查 |

### 专业分工（38 张，来自 arjun988/blender-skills，已翻译成 bkit 动词）

| 卡 | 什么时候读 |
|---|---|
| `blender-director` | 任务编排：分析、选技能、写简报、按流水线执行、验证交付 |
| `blender-modeler` | 通用建模：编辑模式、修改器栈、集合、精度、吸附、实例、清理 |
| `sculpting` | 雕刻：细节顺序、笔刷选择、Dyntopo/Multires 取舍、损伤磨损 |
| `rigging` | 绑定：骨架、骨骼命名与层级、IK/FK、约束、权重、面部绑定 |
| `animation` | 动画：关键帧、走/跑/待机循环、机械动画、相机动画、NLA |
| `geometry-nodes` | 几何节点：散布、参数化建筑、管线、节点组规范 |
| `procedural-modeling` | 程序化建模：岩石、建筑、道路、管线、科幻面板 |
| `retopology` | 重拓扑：四边面、边循环、极点管理、减面与验证 |
| `uv-workflow` | UV：接缝、展开、texel 密度、打包、UDIM、光照图 |
| `texture-workflow` | 贴图：烘焙、PBR 贴图集、图集、贴花、内存优化 |
| `materials` | 材质库：主材质、PBR 数值、程序化磨损、顶点色、材质预算 |
| `lookdev` | Lookdev：材质+灯光+相机循环、截图对比、差距清单 |
| `lighting` | 灯光：三点布光、色温、HDRI、体积光、恐怖氛围 |
| `rendering` | 渲染：引擎、采样、通道、色彩管理、转台、参考匹配 |
| `camera-cinematography` | 相机：镜头、构图、运镜、景深、命名 |
| `compositing` | 合成：beauty stack、通道、调色、眩光、输出 |
| `export-pipeline` | 导出：FBX/GLTF/OBJ、缩放轴心、格式选择、交付文档 |
| `asset-optimization` | 资产优化：面数、拓扑清理、UV 效率、材质数量、LOD、导出前验证 |
| `lod-pipeline` | LOD：LOD0–N 生成、命名、屏幕尺寸、剪影验证 |
| `collision-proxy` | 碰撞代理：盒/胶囊/球/凸包、UCX 命名、碰撞集合、验证 |
| `character-artist` | 角色建模：比例、面部拓扑、边循环、服装、头发、动画就绪 |
| `creature-artist` | 生物建模：四足/飞行/水生/蛇形/昆虫、肌肉走向、骨骼规划 |
| `prop-artist` | 道具：家具、工具、容器、kitbash、档位与磨损 |
| `environment-artist` | 环境：模块化套件、建筑、地形、植被、构图与性能 |
| `vehicle-artist` | 载具：汽车、飞机、船、机甲、部件拆分、LOD |
| `vegetation-artist` | 植被：树、灌木、草、叶片卡片、树冠 LOD、风动 |
| `archviz` | 建筑可视化：室内外效果图、真实尺度、相机、灯光、交付 |
| `qa-review` | QA 门：截图评审、清单、命名审计、交付判定 |
| `scene-assembly` | 场景装配：集合层级、链接、覆盖、布局、性能卫生 |
| `set-dressing` | 布景：道具密度、叙事集群、可读性、恐怖稀疏风格 |
| `character-archetypes` | 角色原型：奇幻种族、恐怖生物、职业、体型方向参考 |
| `physics-sim` | 物理：刚体、软体、破坏、约束、碎片、缓存烘焙 |
| `cloth-sim` | 布料：服装白模、模拟、pin 组、烘焙形态键/缓存 |
| `vfx-fx` | 特效：烟、火、粒子、拖尾、几何节点特效 |
| `hair-groom` | 头发与毛发：曲线、粒子、发片、groom 原则 |
| `unity-export` | Unity 导出：缩放、轴向、材质、人形绑定、LOD、碰撞 |
| `unreal-export` | Unreal 导出：FBX 缩放、厘米单位、LOD、UCX、Socket |
| `godot-export` | Godot 导出：GLTF/GLB、缩放、材质、动画、碰撞 |

具体读法：入口同级 `members/<卡名>/SKILL.md`。

## 风格参考卡（55 张，美术方向）

来自外部包 arjun988/blender-skills（MIT），英文原文，已去掉 MCP 段落。**只作美术方向参考**（配色、形状语言、材质关键词、构图与禁忌），具体操作仍用 bkit 动词。按需读，不要全读：

- 核心风格：`realistic-style` `stylized-style` `lowpoly-style` `anime-style` `voxel-style` `isometric-style` `horror-style` `psx-horror-style`
- 扩展风格：`cartoon-style` `comic-book-style` `manga-style` `pixel-art-style` `hand-painted-style` `painterly-style` `stop-motion-craft-style` `chibi-style` `noir-style` `minimalist-style` `vector-style` `retro-8bit-style` `retro-16bit-style` `hd-2d-style` `frutiger-aero-style` `visual-console-eras`
- 恐怖：`cosmic-eldritch-horror` `body-horror-style` `analog-found-footage-horror` `liminal-space-style` `folk-horror-style` `mascot-puppet-horror` `dream-weirdcore-style` `indie-horror-aesthetics`
- 世界题材：`fantasy-worlds` `sci-fi-punk-worlds` `historical-worlds` `apocalypse-worlds` `biome-worlds`
- 氛围：`cozy-wholesome-mood` `dark-gritty-mood` `dream-surreal-mood` `neon-retrofuturism` `brutalist-mood`
- 玩法类型：`genre-action-combat` `genre-shooter` `genre-rpg` `genre-survival` `genre-stealth` `genre-puzzle-platformer` `genre-metroidvania-roguelike` `genre-soulslike` `genre-strategy-sim` `genre-racing-sports` `genre-narrative-vn` `genre-card-party-idle` `genre-open-world-sandbox`

## 来源与更新

- 流程/技术卡（52 张）：14 张本仓库原创；38 张翻译自 **arjun988/blender-skills**（MIT）：https://github.com/arjun988/blender-skills
- 风格参考卡（55 张）改写自 **arjun988/blender-skills**（MIT）：https://github.com/arjun988/blender-skills
- 上游更新时对照原仓库同步：`https://github.com/arjun988/blender-skills/tree/main/.claude/skills`
- 第三方卡 `meshy-3d` 未接入（需要第三方 API）。

## 五条纪律

1. **一个一个建，禁止批量生成**：每件物体单独建模、单独验收，做完这一件再动下一件。不要写一个脚本一口气生成一堆物体再统一调——那样出来的场景一眼就简陋。人建模是一只手做一件，这里也照此办。
2. **先查目录再动手**：动词与参数以 `bkit_catalog` 为准；索引（面/边/顶点）一律从 `bkit_query` 拿，不凭位置猜。
3. **改拓扑不可逆**：能靠修改器（非破坏）出效果的先试修改器，必须动顶点才用 mesh 动词。
4. **加了修改器先看效果，别急着 apply**：修改器是活的，参数和顺序都能再调；`modifier.apply` 一烧进网格就改不回来。默认「加 → 出图看 → 调 → 再看」，确认外形对了才烘焙。只是想让视图变快，关掉 `show_viewport` 就行，不用应用。
5. **改完要验收**：拿 `bkit_verify` 或 `bkit_see` 出图，别只看命令返回 ok。

## 更新方式

本包是 bkit 仓库 `skills/` 目录的镜像。改卡流程：改仓库里的 `skills/*.md` → 重新同步到
`D:\AItool\DSH-all\.dsh\skills\bkit-kit\members\`。不要在包里直接改，否则下次同步会被覆盖。
