---
name: asset-optimization
description: 资产优化：面数预算、拓扑清理、UV 效率、材质数量、命名、集合、LOD 生成与导出前验证；匹配「优化」「asset optimization」「面数」「LOD」「清理」「性能」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 资产优化（Asset Optimization）

守住预算，清理几何，导出前的游戏就绪验证门。

## 什么时候用

- 每次导出前
- 建模完成后
- LOD 生成
- 全场景性能审计
- 交付前验证

## 流程

```text
审计 → 找出问题 → 修复 → 再审计 → LOD 生成 → 验证报告
```

bkit 动词：`bkit_query what=mesh_quality` / `what=uv_quality` / `what=geometry` / `what=modifiers`；清理用 `meshx.weld` / `meshx.merge_by_distance` / `meshx.recalc_normals` / `meshx.shade` / `meshx.lod` / `meshx.collision_proxy`；验证用 `bkit_verify`。

## 审计清单

### 几何

- [ ] 三角面数对比预算
- [ ] 重复顶点已合并
- [ ] 松散几何已删除
- [ ] 非流形已修复
- [ ] 内部面已删除
- [ ] 变换已应用（scale 1,1,1）

### UV

- [ ] 打包效率 > 75%
- [ ] texel 密度一致
- [ ] 没有意外重叠

### 材质

- [ ] 数量在预算内
- [ ] 没有未使用的槽位
- [ ] 命名符合 `MAT_` 约定

### 组织

- [ ] 所有对象命名 `SM_` 前缀
- [ ] 集合按约定组织
- [ ] 碰撞网格在 `COL_Collision`

## 优化技巧

| 问题 | 修复 |
| --- | --- |
| 超预算 | 删除看不到的几何、减面、烘焙细节 |
| 平面三角面太多 | 降低细分/倒角段数 |
| 绘制调用多 | 合并材质；图集贴图 |
| 重复几何 | 转成实例 |
| 修改器太重 | 有策略地应用并合并 |

## LOD 生成

```text
LOD0：完整细节（主角）
LOD1：50% 三角面 — 去掉微倒角、小细节件
LOD2：25% 三角面 — Decimate 修改器；保剪影
LOD3：10% 三角面 — impostor/卡片或简单代理
```

命名：`SM_Asset_LOD0`、`SM_Asset_LOD1` 等。

Decimate 修改器：
- 硬表面用 Planar 模式
- 有机用 Collapse 模式
- 减面后一定检查剪影

bkit 用 `meshx.lod {levels, ratios}` 生成 `<名字>_LOD1..n`。

## 修改器清理

导出前：
1. 应用栈 OR 按引擎支持带修改器导出
2. 删除未使用修改器
3. 不需要实例时合并镜像/阵列
4. 记录哪些修改器保持活动

## 场景审计报告模板

```markdown
## Optimization Report: [资产/场景]

**Total Triangles:** [数量] (budget: [目标])
**Draw Calls (materials):** [数量]
**Objects:** [数量]
**Issues Fixed:** [列表]

### Per-Object Breakdown
| Object | Tris | Materials | Status |
|--------|------|-----------|--------|
| SM_... | ... | ... | PASS/FAIL |
```

## 判据

- `bkit_query what=mesh_quality` 无非流形/孤立点
- `bkit_query what=uv_quality` 无意外重叠
- `meshx.lod` 生成 LOD 且原对象不变
- `bkit_verify` 通过

## 禁止

- 没做预算检查就导出
- 不测试就减面形变网格
- 删除碰撞代理
- 跳过命名约定验证
- 把主角脸/手优化到低于动画需要

## 缺口与绕行

- 没有三角面数预算查询的专用动词；用 `bkit_query what=geometry` 读面数。
- 没有打包效率、texel 密度一致性报告；用 `bkit_query what=uv_quality` 读岛数/密度/重叠。
- 没有命名约定检查动词；用 `bkit_query target=scene what=list` 人工核对。
- 没有 LOD 自动命名规则；`meshx.lod` 生成 `<名字>_LOD1..n`。
