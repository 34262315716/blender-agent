---
name: bkit-kit
description: bkit 插件（Blender 与 AI 的命令桥）的建模技能包，13 张流程分卡覆盖网格拓扑/修改器/曲线/角色/白模/精度/材质/装配/综合练习/流程验收/硬表面/场景物件/贴图输出，另有 53 张美术风格参考卡（配色/形状语言/材质关键词）。当用 bkit_* 工具在 Blender 里建模、按参考图还原、改网格、加修改器、做曲线、角色、硬表面、道具环境、UV 灯光渲染导出、检查穿模浮空、验收、或要选美术风格时使用；流程卡给的动词可直接执行，风格卡是美术方向参考。
---

# bkit 技能包

bkit 是 Blender 的命令桥。每次编辑指定一个对象和一个动词。需要一起撤销的操作可放入同一笔事务。
本包按主题拆成 13 张分卡，**先判断任务落哪张，再读那张**；不要一上来把十三张全读完。当前工具清单共 12 个。

## 工具面

| 工具 | 作用 |
|---|---|
| `bkit_catalog` | 查域 / 动词 / 参数 schema（别凭记忆猜参数） |
| `bkit_query` | 读取场景、对象、修改器、拓扑、顶点、网格质量、表面关系和世界空间边界 `bounds` |
| `bkit_edit` | 一个对象 × 一个动词 |
| `bkit_txn` | 每批最多 32 步，默认预检，`dry_run=false` 才执行 |
| `bkit_verify` | 对象与修改器判据、尺寸/位置/材质、ground_gap / surface_overlap / surface_relation / mesh_quality |
| `bkit_see` | 相机渲染出图（宽度、高度、引擎、采样、保存路径） |
| `bkit_instances` / `bkit_use` | 多个 Blender 窗口时选目标 |
| `bkit_skill` / `bkit_content` | 读取分卡、命令集、角色或工作流 |
| `bkit_exec` | 运行 Python，默认关闭 |
| `bkit_result` | 按请求 ID 取回超时后仍在运行的长任务结果 |

在 Blender 3D 视图按 `N` 打开 `bkit` 页签，可看 bridge 监听状态、端口和最近 MCP 请求。监听状态表示服务已就绪；MCP 请求按次建立连接。

## 开始写入前

多个窗口同时打开时，先用 `bkit_instances` 查看 PID 和路径，再用 `bkit_use` 指定目标。`latest` 会锁定当时的实例。切换文件或选择失败后重新选择，空目标会恢复自动路由。

遇到 `E_TIMEOUT` 先读 `error.state`。`cancelled` 表示未开始，`running` 表示还在执行。后者要等操作结束并查询结果，再决定是否重试。`E_TXN` 表示已执行撤销，`E_ROLLBACK` 表示恢复失败，两种情况都先读回场景。

## 13 张分卡

| 卡 | 什么时候读 |
|---|---|
| `mesh-editing` | 改网格拓扑：选择 / 挤出（区域·沿法线·各自·流形）/ 面内折线切割 / 沿边滑点 / 内插 / 倒角 / 环切 / 融并 / 断开 rip / 删面 / 填充 / 桥接 / 圆环化 / 衰减变换；查询顶点坐标与网格质量 |
| `modifiers` | 修改器栈：细分 / 实体化 / 倒角 / 布尔 / 阵列 / 晶格 / 置换 / 简易形变 / 蒙皮；栈顺序与应用方法 |
| `curve-modeling` | 曲线做管子、藤蔓、弯叶；父子级成树；蒙皮修改器长分叉 |
| `character-modeling` | 按参考图做角色：细分摆形、删半边、镜像、配件按头对称、曲线尾巴 |
| `blockout` | 先搭白模：只求比例与轮廓 |
| `precision` | 白模之后按真实尺寸做细节：倒角、开孔、壁厚 |
| `material-authoring` | 材质与节点树：原理化 BSDF、粗糙度、贴图、PBR 数值、材质预算 |
| `assembly` | 多零件拼完后查穿插、浮空、错位 |
| `modeling-practice` | 五个小模型串成一套练习（蘑菇/树桩/花朵/树干/龟背竹），提炼五条造型套路 |
| `pipeline` | 从参考图到交付：参考图分析、相机匹配、三层几何、对照迭代、验收清单 |
| `hard-surface` | 硬表面：布尔规则、倒角参数、面板线、细节件、硬边管理、面数预算 |
| `scene-props` | 道具/环境/布景：现实尺度、模块化套件、地形植被、布景密度与叙事集群 |
| `surface-output` | UV 展开、灯光、渲染、导出：接缝/打包、三点布光、引擎采样、格式与导出检查 |

具体读法：入口同级 `members/<卡名>/SKILL.md`。

## 风格参考卡（53 张，美术方向）

来自外部包 arjun988/blender-skills（MIT），英文原文，已去掉 MCP 段落。**只作美术方向参考**（配色、形状语言、材质关键词、构图与禁忌），具体操作仍用 bkit 动词。按需读，不要全读：

- 核心风格：`realistic-style` `stylized-style` `lowpoly-style` `anime-style` `voxel-style` `isometric-style` `horror-style` `psx-horror-style`
- 扩展风格：`cartoon-style` `comic-book-style` `manga-style` `pixel-art-style` `hand-painted-style` `painterly-style` `stop-motion-craft-style` `chibi-style` `noir-style` `minimalist-style` `vector-style` `retro-8bit-style` `retro-16bit-style` `hd-2d-style` `frutiger-aero-style`
- 恐怖：`cosmic-eldritch-horror` `body-horror-style` `analog-found-footage-horror` `liminal-space-style` `folk-horror-style` `mascot-puppet-horror` `dream-weirdcore-style` `indie-horror-aesthetics`
- 世界题材：`fantasy-worlds` `sci-fi-punk-worlds` `historical-worlds` `apocalypse-worlds` `biome-worlds`
- 氛围：`cozy-wholesome-mood` `dark-gritty-mood` `dream-surreal-mood` `neon-retrofuturism` `brutalist-mood`
- 玩法类型：`genre-action-combat` `genre-shooter` `genre-rpg` `genre-survival` `genre-stealth` `genre-puzzle-platformer` `genre-metroidvania-roguelike` `genre-soulslike` `genre-strategy-sim` `genre-racing-sports` `genre-narrative-vn` `genre-card-party-idle` `genre-open-world-sandbox`

## 来源与更新

- 流程/技术卡（13 张）：本仓库 `skills/` 原创，改卡流程见下。
- 风格参考卡（53 张）改写自 **arjun988/blender-skills**（MIT）：https://github.com/arjun988/blender-skills
- 上游更新时对照原仓库同步：`https://github.com/arjun988/blender-skills/tree/main/.claude/skills`

## 五条纪律

1. **一个一个建，禁止批量生成**：每件物体单独建模、单独验收，做完这一件再动下一件。不要写一个脚本一口气生成一堆物体再统一调——那样出来的场景一眼就简陋。人建模是一只手做一件，这里也照此办。
2. **先查目录再动手**：动词与参数以 `bkit_catalog` 为准；索引（面/边/顶点）一律从 `bkit_query` 拿，不凭位置猜。
3. **改拓扑不可逆**：能靠修改器（非破坏）出效果的先试修改器，必须动顶点才用 mesh 动词。
4. **加了修改器先看效果，别急着 apply**：修改器是活的，参数和顺序都能再调；`modifier.apply` 一烧进网格就改不回来。默认「加 → 出图看 → 调 → 再看」，确认外形对了才烘焙。只是想让视图变快，关掉 `show_viewport` 就行，不用应用。
5. **改完要验收**：拿 `bkit_verify` 或 `bkit_see` 出图，别只看命令返回 ok。

## 更新方式

本包是 bkit 仓库 `skills/` 目录的镜像。改卡流程：改仓库里的 `skills/*.md` → 重新同步到
`D:\AItool\DSH-all\.dsh\skills\bkit-kit\members\`。不要在包里直接改，否则下次同步会被覆盖。
