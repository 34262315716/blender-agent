---
name: qa-review
description: 生产 QA 门：截图评审、验证清单、命名审计、交付/不交付判定；匹配「QA」「评审」「验收」「检查」「ship」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# QA 评审（QA Review）

有截图依据的评审，清单门禁，明确的交付/不交付判定。

## 什么时候用

- 导出或交接前
- 主要建模/lookdev 里程碑后
- 参考图匹配最终对比
- 定期场景健康检查

## 流程

```text
收集简报预算 → 截图关键角度 → 跑清单
  → 列缺陷（严重度）→ 修复或打回 → 复核 → 判定
```

bkit 动词：`bkit_see {object, camera, width, height, path}` / `bkit_query what=mesh_quality` / `what=uv_quality` / `what=geometry` / `bkit_verify` / `bkit_query target=scene what=list`。

## 必须的截图

1. 3/4 主角度
2. 比例关键时正交或侧视
3. 线框或面数概览（可选但有用）
4. 材质/灯光成品图
5. 参考图对比（参考任务）

## 清单（按需）

- 验证清单
- 视觉匹配清单（参考任务）
- 命名约定
- 面数预算

## 缺陷严重度

| 级别 | 含义 |
| --- | --- |
| 阻断 | 尺度错、法线坏、严重超预算 |
| 主要 | 剪影/可读性问题、轴心错 |
| 次要 | 命名、轻微着色、小缝隙 |
| 备注 | 可选打磨 |

## 判定模板

```markdown
## QA Verdict: [资产]

**Result:** SHIP / SHIP WITH NOTES / NO-SHIP
**Budgets:** [三角面/贴图] vs 目标
**Screenshots:** [列出]
**Blockers:** ...
**Majors:** ...
**Minors:** ...
**Next actions:** ...
```

## 判据

- 给出明确判定
- 视觉结论有截图依据
- 修复后复核再翻 SHIP

## 禁止

- 视觉任务没有截图就盖章
- 忽略预算超支没有批准

## 缺口与绕行

- bkit 没有视口截图动词（`bkit_see` 是相机渲染）；需要视口截图用 `ui.screenshot`（区域截图）或 `bkit_see` 出图。
- 没有自动命名审计动词；用 `bkit_query target=scene what=list` 人工核对。
- 没有面数预算对比动词；用 `bkit_query what=geometry` 读面数对比简报。

## 场景体检（移植自 InfHeartOS scene-health-check）

先审计、不改场景（除非用户明确要求修复）。范围：全场景 / 选中对象 / 集合。

检查项：

- 场景组织与命名
- 对象变换、原点、尺寸、可见性、重复数据
- 网格拓扑、法线、松散几何、非流形边、退化面
- 材质、缺失贴图、未用槽、节点复杂度
- 性能风险：面数、修改器密度、细分、超大贴图
- 相机、灯光、渲染设置、单位、帧范围、输出路径

证据与解释分开：报受影响对象名、观察值、为什么重要。工具：`bkit_query`（scene.list / object.get / mesh_quality / uv_quality / geometry）、`bkit_verify`、`bkit_see viewport=true`。
