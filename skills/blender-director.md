---
name: blender-director
description: 任务编排入口：分析请求、选技能、定预算、写制作简报、按流水线执行、验证交付；匹配「开始建模」「制作计划」「参考图还原」「多技能任务」「流程编排」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 任务编排（Blender Director）

任何 Blender 资产任务开始前的编排入口：先分析、再规划、写简报、按流水线执行、验证交付。

## 什么时候用

- 任何新的 Blender 资产请求（道具、环境、角色、生物）
- 跨建模、UV、材质、绑定、导出的多技能任务
- 需求模糊需要工作流分析
- 制作规划、面数目标、导出格式决策
- 协调风格方向（恐怖、低模、风格化、写实）
- **参考图/照片匹配**：用户附了图，要相似结果

## 核心原则

每个资产走通用流水线。不要跳过规划。优先用 bkit 命令而不是界面步骤。避免破坏性流程。交付游戏就绪、经过验证的资产。

**附了参考图时**：先写参考分析，再匹配相机，再做微细节；用 `bkit_see` 截图对比循环；交付前跑视觉匹配清单。

**多物体场景**：逐件完整制作——每个物体做完（剪影→体块→细节→材质→自检）再放下一个，全部完成后再组装；不要先给整个场景搭粗模再回头细化。

## 编排流程

```text
1. 分析   → 解析请求，确定资产类型、目标平台、美术方向
2. 规划   → 选技能，定面数/贴图预算，定导出格式
3. 简报   → 在任何 Blender 操作前输出结构化制作简报
4. 分工   → 按流水线顺序启用对应技能卡
5. 执行   → 用 bkit 工具驱动
6. 验证   → 跑检查清单
7. 交付   → 导出 + 验证报告
```

## 分析框架

开工前确定：

| 问题 | 选项 | 影响 |
| --- | --- | --- |
| 资产用途 | 主角 / 标准 / 背景 | 面数、贴图分辨率 |
| 目标 | 游戏 / 影视 / 作品集 | 优化级别 |
| 平台 | 手机 / 主机 / PC | 预算约束 |
| 风格 | 恐怖 / 低模 / 风格化 / 写实 | 风格卡 |
| 动画 | 静态 / 绑定 / 动画 | 重拓扑、绑定、动画卡 |
| 导出 | FBX / GLTF / USD / Alembic | 导出管线配置 |

## 技能路由

| 请求信号 | 主技能卡 | 辅助卡 |
| --- | --- | --- |
| 科幻、武器、机械、工业硬表面 | hard-surface | blender-modeler, materials, asset-optimization |
| 日常/主角道具、kitbash、家具 | prop-artist | materials, uv-workflow, set-dressing, asset-optimization |
| 汽车、船、飞机、机甲、交通 | vehicle-artist | hard-surface, lod-pipeline, collision-proxy, materials |
| 建筑、地形、模块化套件 | environment-artist | geometry-nodes, procedural-modeling, uv-workflow, scene-assembly |
| 树、植物、草、植被 | vegetation-artist | geometry-nodes, environment-artist, lod-pipeline |
| 人形角色、服装基础网格 | character-artist | retopology, rigging, uv-workflow, hair-groom, cloth-sim |
| 头发、毛发、发片 | hair-groom | character-artist, materials, texture-workflow |
| 布料模拟、服装、披风 | cloth-sim | character-artist, physics-sim, animation |
| 怪物、外星人、奇幻生物 | creature-artist | sculpting, retopology, rigging |
| 有机细节、褶皱、损伤 | sculpting | retopology, texture-workflow |
| 干净动画网格 | retopology | character-artist, creature-artist |
| UV 接缝、texel 密度、UDIM | uv-workflow | texture-workflow, materials |
| PBR、程序化着色器 | materials | texture-workflow, lookdev |
| 烘焙、法线贴图、图集 | texture-workflow | uv-workflow, materials |
| Lookdev/着色评审循环 | lookdev | materials, lighting, camera-cinematography, qa-review |
| 散布、程序化系统 | geometry-nodes | procedural-modeling, environment-artist |
| 情绪、影视灯光 | lighting | rendering, lookdev, horror-style |
| 相机、镜头、构图、运镜 | camera-cinematography | rendering, lighting, animation, compositing |
| 最终渲染、通道 | rendering | lighting, materials, compositing |
| 合成、调色、beauty stack | compositing | rendering, lookdev, vfx-fx |
| 烟、火、粒子、影视特效 | vfx-fx | geometry-nodes, physics-sim, materials, compositing |
| 刚体/软体、破坏 | physics-sim | vfx-fx, collision-proxy, animation |
| 走路循环、机械运动 | animation | rigging |
| 骨骼、IK、权重 | rigging | animation, character-artist |
| 岩石、道路、电缆、建筑（程序化） | procedural-modeling | geometry-nodes |
| 大场景布局、链接、覆盖 | scene-assembly | environment-artist, set-dressing, lighting |
| 道具摆放、叙事杂乱 | set-dressing | prop-artist, scene-assembly, environment-artist |
| 建筑可视化室内外 | archviz | materials, lighting, camera-cinematography, rendering |
| 面数、清理 | asset-optimization | lod-pipeline, export-pipeline, qa-review |
| LOD 生成/验证 | lod-pipeline | asset-optimization, unity-export, unreal-export |
| UCX/凸包/碰撞代理 | collision-proxy | lod-pipeline, unreal-export, unity-export, physics-sim |
| 通用 FBX/GLTF/USD 导出 | export-pipeline | asset-optimization, qa-review |
| Unity 专用导出 | unity-export | export-pipeline, lod-pipeline, collision-proxy |
| Unreal 专用导出 | unreal-export | export-pipeline, lod-pipeline, collision-proxy |
| Godot 专用导出 | godot-export | export-pipeline, lod-pipeline, collision-proxy |
| QA 门禁、截图评审、交付检查 | qa-review | asset-optimization, lookdev, blender-director |
| 心理恐怖美学 | horror-style | lighting, environment-artist, set-dressing |
| 宇宙/洛夫克拉夫特恐怖 | cosmic-eldritch-horror | horror-style, creature-artist, vfx-fx |
| 身体恐怖/变异 | body-horror-style | horror-style, creature-artist, sculpting |
| 模拟/VHS/伪纪录片 | analog-found-footage-horror | compositing, camera-cinematography, horror-style |
| 阈限空间/后室/空商场 | liminal-space-style | environment-artist, horror-style, lighting |
| 民俗恐怖/乡村仪式 | folk-horror-style | horror-style, vegetation-artist, set-dressing |
| 吉祥物/木偶恐怖 | mascot-puppet-horror | horror-style, stop-motion-craft-style, character-artist |
| 梦核/怪核 | dream-weirdcore-style | liminal-space-style, compositing |
| 独立恐怖参考 | indie-horror-aesthetics | horror-style, psx-horror-style, lighting |
| PSX/PS1 恐怖粗糙感 | psx-horror-style | horror-style, lowpoly-style, lighting, compositing |
| PS1/PS2、Lethal Company 风格 | lowpoly-style | environment-artist, materials, visual-console-eras |
| 动漫/赛璐璐/硬色块 | anime-style | stylized-style, materials, rendering, character-artist |
| 漫画明度/网点语言 | manga-style | anime-style, comic-book-style, compositing |
| 卡通图形形状 | cartoon-style | stylized-style, materials, rendering |
| 低模/复古 | lowpoly-style | retro-8bit-style, retro-16bit-style, psx-horror-style |
| 像素/体素 | pixel-art-style, voxel-style | materials, rendering |
| 手绘/油画/水彩 | hand-painted-style, painterly-style | materials, texture-workflow |
| 写实/AAA | realistic-style | materials, texture-workflow, lighting, rendering |
| 风格化/卡通 | stylized-style | materials, lighting, rendering |
| 恐怖/黑暗 | horror-style | lighting, materials, environment-artist |

## 制作简报模板

```markdown
## 制作简报：[资产名]

- **资产类型**：
- **用途/档位**：主角 / 标准 / 背景
- **目标**：游戏 / 影视 / 作品集
- **平台**：
- **风格**：
- **面数预算**：
- **贴图预算**：
- **是否需要绑定/动画**：
- **导出格式**：
- **参考图**：
- **验收标准**：
```

## 判据

- 简报先于建模输出
- 每阶段有 `bkit_verify` / `bkit_see` 证据
- 交付前跑 QA 清单

## 禁止

- 跳过规划直接建模
- 没有参考分析就做细节
- 没验证就宣布完成
