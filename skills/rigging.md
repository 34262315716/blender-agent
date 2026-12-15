---
name: rigging
description: 绑定：骨架、骨骼命名与层级、IK/FK、约束、权重、机械绑定、面部绑定；匹配「绑定」「rig」「armature」「骨骼」「IK」「FK」「权重」「约束」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 绑定（Rigging）

让绑定支持预期动作，形变干净，骨骼层级能进引擎。

## 什么时候用

- 角色/生物形变绑定
- 机械约束绑定
- 面部表情绑定
- 道具绑定（门、载具、武器）
- 任何动画之前

## 流程

```text
骨架设计 → 骨骼放置 → 层级 → 约束/IK → 权重 → 形变测试 → 导出准备
```

bkit 动词：`armature.create` / `armature.add_bone` / `armature.set_bone` / `armature.remove_bone` / `armature.list_bones` / `armature.pose_bone` / `armature.bind` / `armature.parent_to_bone`；约束用 `constraint.add` / `constraint.set` / `constraint.remove`；顶点组用 `data.vgroup_list` / `data.vgroup_add` / `data.vgroup_assign` / `data.vgroup_remove`；形态键用 `data.shapekey_list` / `data.shapekey_add` / `data.shapekey_set`。

## 骨架命名

前缀：`ARM_[资产名]`
骨骼：`[侧]_[区域]_[名称]`，例如 `L_arm_upper`、`spine_01`、`jaw`

## 骨骼层级

```text
ARM_Character
├── root
├── spine_01 → spine_02 → spine_03
│   ├── L_clavicle → L_arm_upper → L_arm_lower → L_hand
│   └── R_clavicle → R_arm_upper → R_arm_lower → R_hand
├── L_leg_upper → L_leg_lower → L_foot → L_toe
└── R_leg_upper → R_leg_lower → R_foot → R_toe
```

## IK vs FK

| 用 IK | 用 FK |
| --- | --- |
| 腿（地面接触） | 脊柱（柔性弧线） |
| 手臂（手部定位） | 肩部重叠 |
| 脚部固定 | 手指细节 |
| 机械伸展 | 甩尾/尾巴动作 |

标准：腿用 IK、脊柱用 FK；游戏角色手臂可切换。

## 约束

| 约束 | 用途 |
| --- | --- |
| IK | 肢体定位 |
| Copy Rotation | 机械同步 |
| Limit Rotation | 关节范围 |
| Stretch To | 触手、活塞 |
| Child Of | 武器挂接/脱离 |
| Shrinkwrap | 地面贴合（谨慎） |

## 权重

```text
1. 自动权重只做起点
2. 清理权重：每顶点归一化（最多 4 个影响）
3. 平滑问题区域（肩、髋）
4. 测试极限姿势：T-pose、举臂、下蹲、张嘴
5. 关节处权重渐变——弯曲中心不要硬 1.0/0.0
```

## 机械绑定

- 用空物体做控制柄
- 用约束代替权重
- 铰链限位匹配真实关节范围
- 父子层级对应机械装配

## 面部绑定

| 方法 | 用途 |
| --- | --- |
| 骨骼 | 游戏角色 |
| 形态键 | 影视、对话 |
| 混合 | 主角游戏角色 |

游戏面部最低要求：张嘴、左右眨眼、眉毛上下。

## 驱动

- 齿轮旋转同步
- 自动眨眼
- 武器换弹机构
- 程序化天线/线缆运动

## 形变测试姿势

- T-pose / A-pose（绑定姿势）
- 手臂完全举起
- 深蹲
- 颈部旋转极限
- 嘴巴大张（角色）

## 判据

- `armature.list_bones` 的层级与命名符合设计
- 极限姿势下没有明显撕裂/塌陷
- 每顶点影响数 ≤4（游戏引擎）
- 用 `bkit_see` 出图检查形变

## 禁止

- 重拓扑没完成就绑定
- 自动权重不清理（主角资产）
- 绑定姿势下缩放骨骼
- 肢体没有 IK pole target
- 多个根骨骼没有文档说明

## 缺口与绕行

- 权重用 `armature.bind {type:"AUTO"}` 自动权重，再用 `data.weight_brush {name, center, radius, weight, strength, falloff}` 刷权重，`data.weight_smooth` / `weight_normalize` / `weight_clean` / `weight_limit_total` 清理。
- 没有 IK/FK 切换和 pole target 专用动词；用 `constraint.add {type:"IK",...}` 加约束，属性通过 `*` 传入。
- 驱动用 `animation.driver_add` / `driver_remove` / `driver_list`。
- 没有形变测试的专用姿势库；用 `armature.pose_bone` 摆姿势后 `bkit_see` 出图。
