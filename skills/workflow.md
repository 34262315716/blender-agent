---
name: workflow
description: 固定线性建模流程：测量 → 计划冻结 → 逐件建模 → 强制回顾原图 → 自检 → 验收；workflow 域门禁、编辑模式看见网格、视口快照、状态摘要；匹配「建模流程」「workflow」「测量」「计划」「回顾」「门禁」「线性」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 固定线性建模流程（Workflow）

AI 建模质量不稳的根子是「一次看太多、一次改太多」。本卡把流程钉成固定线性节奏：外层节奏固定，每件的做法写在计划里（可不同）。

## 什么时候用

- 按参考图复原模型、按图建模、需要精细雕琢单个细节
- 用户要求「先测量再计划」「一件一件做」「每做几步回顾原图」
- 想把流程做成工具层门禁（不是靠自觉）

## 七步固定流程

1. 看图 → 裁局部：`scripts/crop_reference.py <大图> --grid 3x3 --out <目录>` 或 `--box ...`；先整体后局部
2. 测量（workflow.measure）：量尺寸/比例/位置，写测量表
3. 计划（workflow.plan）：部件清单 + 每件 approach/acceptance + review_every；冻结
4. 逐件建模（model 阶段）：一次一件（bkit_focus 单物体锁），编辑模式里用点线面指令改
5. 强制回顾（workflow.review）：每 review_every 次编辑必须回顾原图（看局部裁切 + 当前视口快照 + 列差距）
6. 自检（workflow.check）：bkit_verify + bkit_see 截图通过，才 bkit_focus finish 进入下一件
7. 验收（workflow.finish → workflow.done）

## 命令顺序

```text
workflow.start {reference: "参考图路径"}
workflow.measure {data: {部件: 尺寸/比例/位置}}
workflow.plan {parts: [{name, approach, acceptance}], review_every: 5}
# model 阶段：object.create（自动聚焦）→ mesh.select → mesh.transform/extrude/...
workflow.review {gaps: ["差距1", "差距2"], reference: "局部裁切图"}
workflow.check {passed: true, evidence: {dimensions: [...], mesh_quality: ...}}
bkit_focus {finish: true}
workflow.finish
workflow.done
```

## 门禁（E_GATE）

- 非 model 阶段拒绝一切编辑（先 measure → plan）
- 每 review_every 次编辑未 review → 拒绝下一次编辑
- 焦点物体未 check passed=true → 拒绝释放/切换焦点
- 激活期间 bkit_exec 被拒（不写脚本盲改）

## 编辑模式「看见」与直观修改

- 查选区：`bkit_query {target: "object", what: "selection", name: "<物体>"}` → 当前模式 + 选中点/边/面索引与计数
- 先选再操作：`mesh.select` → 点线面动词省略元素参数时默认作用于当前选区（transform/extrude/inset/bevel/triangulate/spin/set_skin_vertex；编辑模式 delete/fill/rip；meshx.separate SELECTED）
- 设视角：`ui.view {direction: "front"|"iso"|..., object: "<物体>", distance, perspective: "PERSP"|"ORTHO"}`；yaw/pitch 轨道
- 视口快照：`bkit_see {viewport: true}`（不渲染、即时、六种模式都返回 PNG、MCP 原生 image block）；`ui.shading {type: "SOLID"}` 去材质/灯光干扰
- 每步编辑返回 `state` 摘要：mode、focus、active、workflow 进度、网格 verts/edges/faces 与 selected 计数
- 不写脚本盲改：bkit_exec 默认关闭，workflow 激活时被拒

## 测量与计划（移植自 InfHeartOS planning）

- inspect-brief：读需求/参考图/场景，分清已确认要求、假设、约束、缺失决策
- define-goal：一句话目标 + 范围 + 交付物 + 视觉目标 + 技术约束 + 明确排除项
- write-acceptance：写可观测的验收判据（构图、可编辑性、资产完整、视觉质量、性能、交付）
- plan-stages：有序阶段计划（阶段目标、输入、输出、评审门、恢复点）→ 写进 workflow.plan

## 参考图拆分（移植自 InfHeartOS scene-replication）

- 先锁二维视觉目标：把参考图拆成元素目录（主体、结构、道具、植被、背景锚点）
- 每个元素一个局部裁切（crop_reference.py），记录来源、区域、意图尺度、深度层、优先级
- 按参考相机先对构图，再对尺度/朝向/遮挡/接触/轮廓；用当前视口快照或 bkit_see 对比
- 参考图不清楚时按现实逻辑推断，并在交付说明标注推断项

## 禁止

- 没测量/没计划就开始建
- 一次批量建完整场景（先粗模后细化）
- 不回顾原图连续改很多步
- 当前件没自检就 finish 焦点
- 用 bkit_exec / 脚本盲改几何
- 用 `transform.set {scale}` 做物体模式缩放（一律用 `mesh.scale` 编辑模式缩放）
