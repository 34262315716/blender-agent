---
name: physics-sim
description: 物理模拟：刚体、软体、破坏、约束、碎片、缓存烘焙；匹配「物理」「physics」「刚体」「软体」「破坏」「碎片」「模拟」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 物理模拟（Physics Sim）

稳定的刚体/软体设置，有动机的破坏，烘焙缓存。

## 什么时候用

- 刚体交互与坍塌
- 软体抖动/橡胶/简单软道具
- 破坏与碎片（cell fracture / 预切碎片）
- VFX 打磨前的预演物理

## 流程

```text
简化碰撞网格 → 指定刚体/软体
  → 约束 → 被动设置 → 烘焙 → 艺术指导 → 导出缓存
```

bkit 动词：`physics.rigidbody_world {enabled, gravity, substeps, time_scale}` / `physics.rigidbody {object, type, mass, friction, restitution, collision_shape, kinematic}` / `physics.rigidbody_remove` / `physics.collision {object, enabled, damping, thickness, inner_thickness, friction}` / `physics.force_field {object, type, strength, falloff, shape, size}` / `physics.fluid {object, type, settings}` / `physics.bake {scope, object, frame_start, frame_end}` / `physics.bake_clear` / `physics.list`。

## 刚体快速规则

| 角色 | 设置备注 |
| --- | --- |
| 主动（ACTIVE） | 移动的碎片/道具 |
| 被动（PASSIVE） | 地板、墙、重锚点 |
| 凸包 | 快、近似 |
| 网格 | 精确、更重 |

- 模拟前应用缩放
- 边距按尺度调整
- 集合：`COL_Physics_[镜头]`

## 约束

- 铰链/固定/马达用于机械连接
- 可断裂约束用于破坏节拍
- 命名：`RBCON_[对象]_[类型]`

## 破坏方案

```text
1. 预切碎片（cell fracture 或手工）
2. 孤岛网格作为主动刚体
3. 被动外壳保持到触发帧
4. 动画触发（力/关键帧激活）
5. 烘焙 → 清理穿插
```

## 软体

- 简单软道具优先；服装用 `cloth-sim`
- Goal 权重保持形状
- 需要软体 + 碰撞对象

## 烘焙/导出

- 最终渲染前烘焙到缓存
- 影视碎片用 Alembic/USD
- 游戏：烘焙关键姿势或 flipbook；很少用 Blender 实时物理

## 判据

- `physics.list` 能读到刚体/碰撞设置
- 模拟前缩放已应用
- 最终交付前已烘焙
- `bkit_see` 抽帧检查

## 禁止

- 高模雕刻网格当主动碰撞体
- 无限制碎片数量
- 最终渲染前不烘焙模拟

## 缺口与绕行

- bkit 没有软体（soft body）专用动词；用 `bkit_exec` 或界面。
- 没有 cell fracture 专用动词；用 `bkit_exec` 或手工预切。
- 没有刚体约束（RBCON）专用动词；用 `bkit_exec` 或界面。
- 没有 Alembic/USD 缓存导出动词；用 `bkit_exec` 或界面。
- `physics.bake` 支持 `cloth`、`fluid`、`rigidbody` 三种 scope。
