---
name: retopology
description: 重拓扑：动画就绪的低模、四边面为主、边循环、极点管理、减面与验证；匹配「重拓扑」「retopo」「低模」「四边面」「边循环」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 重拓扑（Retopology）

干净、有目的的拓扑，支持形变、UV 和性能。四边面为主，动画就绪。

## 什么时候用

- 雕刻高模角色/生物之后
- 任何形变网格绑定之前
- 保剪影的减面
- 修复布尔或扫描清理后的拓扑

## 流程

```text
高模参考 → 引导设置 → 块面重拓扑 → 循环精修
    → 极点放置 → 三角面清理 → 验证 → UV 交接
```

bkit 动词：`mesh.extrude` / `mesh.inset` / `mesh.loop_cut` / `meshx.loop_cut` / `meshx.subdivide` / `meshx.merge_by_distance` / `meshx.weld` / `meshx.recalc_normals` / `meshx.shade` / `modifier.add {type:"REMESH"|"DECIMATE"|"SHRINKWRAP"|"SUBSURF"}` / `modifier.apply`。

## 重拓扑方法

| 方法 | 最适合 | 速度 |
| --- | --- | --- |
| 手工（Poly Build） | 主角角色 | 慢，质量最好 |
| Shrinkwrap 重拓扑 | 生物、有机 | 中 |
| Quad Remesh（体素） | 快速块面重拓扑 | 快，需清理 |
| Instant Meshes（外部） | 背景资产 | 快 |
| 对称重拓扑 | 双侧角色 | 中 |

**生产默认**：主角手工 + shrinkwrap；背景 Quad Remesh + 清理。

## 边循环规则

- 循环跟随肌肉/形变方向
- 每个主要形体变化一条循环
- 形变区边长均匀
- 在极点处重定向循环（最少 3 条边交汇）
- 极点藏在后脑勺、腋下、腹股沟

## 极点管理

| 位置 | 可接受 | 避免 |
| --- | --- | --- |
| 头顶 | 3–5 极点 | — |
| 内眼角 | 重定向极点 | 极点直接在眼角 |
| 肩 | 3 边极点藏起来 | 三角肌星形图案 |
| 膝后 | 褶皱处极点 | 膝盖正面极点 |

## 三角面策略

- 非形变静态网格可以有三角面
- 脸、关节、手指三角面转四边面
- 形变表面不要 n-gon
- 三角面放隐藏区（头发下的头皮、口腔内部）

## Shrinkwrap 重拓扑设置

```text
1. 复制高模到参考集合（渲染隐藏）
2. 用 Poly Build / 手工挤出创建重拓扑网格
3. Shrinkwrap 修改器 → 目标：高模
4. 吸附到面，投影个别元素
5. 验证 shrinkwrap 距离（无穿插）
```

## 验证清单

- [ ] 所有形变区域四边面为主
- [ ] 边循环支持计划中的绑定关节
- [ ] 没有非流形几何
- [ ] 剪影匹配高模参考
- [ ] 面数在预算内
- [ ] 极点位置可接受
- [ ] 网格流形且封闭（需要时）

## 判据

- `bkit_query what=mesh_quality` 无缺陷
- `bkit_query what=geometry` 面数在预算内
- `bkit_see` 对比高模剪影

## 禁止

- 主角资产自动重拓扑不清理
- 形变表面留 n-gon
- 跳过与参考的验证
- 不知道绑定需求就重拓扑
- 均匀密度（脸/手密度更高）

## 缺口与绕行

- bkit 没有交互式重拓扑笔刷；用 `modifier.add {type:"REMESH"}` / `DECIMATE` 或 `bkit_exec`。
- 没有 shrinkwrap 吸附/投影设置动词；用 `modifier.add {type:"SHRINKWRAP"}` 传属性或 `bkit_exec`。
- 没有四边面转换专用动词；用 `mesh.triangulate` 反向或 `bkit_exec`。
- 没有 Instant Meshes 集成；需外部工具。
