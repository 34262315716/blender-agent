---
name: animation
description: 动画：关键帧、循环（走/跑/待机）、战斗、机械动画、相机动画、Graph Editor 与 NLA 工作流；匹配「动画」「animation」「关键帧」「keyframe」「循环」「走路」「跑步」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 动画（Animation）

干净关键帧的游戏就绪动作，运动中有可读的剪影，能进引擎导出。

## 什么时候用

- 角色移动（走、跑、待机）
- 战斗动画
- 机械/道具动画
- 相机动画
- 带约束的物体动画

## 流程

```text
参考 → 打关键姿势 → 分解 → 曲线平滑 → 打磨 → 循环验证 → NLA → 导出
```

bkit 动词：`animation.keyframe {data_path, frame, value}` / `animation.list {data_path}` / `animation.delete {data_path, frame}` / `animation.clear`；帧范围用 `stage.frame {start, end, current}`；约束用 `constraint.add` / `constraint.set`。

## 移动循环

| 循环 | 关键姿势 | 帧数（30fps） |
| --- | --- | --- |
| 走 | Contact、Down、Pass、Up × 2 | 24–32 |
| 跑 | Contact、Drive、Flight、Recovery | 16–24 |
| 待机 | 呼吸、重心转移、眨眼 | 60–120 循环 |

命名：`AN_[角色]_[动作]_[变体]`

## 动画原则（落地）

1. **时间** — 用间距表达重量
2. **弧线** — 自然的肢体路径
3. **重叠** — 次级运动错开
4. **预备** — 动作前蓄力
5. **夸张** — 按风格决定（见风格卡）

## 机械动画

- 优先用约束而不是骨骼形变
- 铰链：Limit Rotation 约束
- 活塞：Stretch To 或 Copy Location
- 齿轮：驱动（driver）同步旋转
- 门：空物体轴心 + 旋转关键帧

## Graph Editor 工作流

```text
1. 打阶梯关键帧（Constant 插值）
2. 平滑：Bezier 自动手柄
3. 缓动：加权手柄做加速
4. 循环：复制首尾帧，检查接缝
5. 清理：删除多余关键帧
```

## NLA（游戏导出）

```text
1. Action 按约定命名
2. 下推到 NLA strip
3. 循环动作 strip 设为 Repeat
4. 导出时只激活单条 strip
5. 缩放 1.0；除非有意，不做 NLA 时间重映射
```

## 相机动画

- 始终用平滑 Bezier 插值
- 避免突然转向
- 焦距匹配主体比例
- 相机抖动：位置加噪波修改器（轻微）

## 游戏就绪检查

- [ ] 根运动决策有记录（原地 vs 根运动）
- [ ] 循环接缝看不出来（走/待机/跑）
- [ ] 没有骨骼缩放关键帧（引擎问题）
- [ ] 动画长度匹配引擎状态机
- [ ] 面部动画在独立动作层（需要时）
- [ ] 帧率：默认 30fps（按项目规格确认）

## 判据

- `animation.list {data_path}` 能读到关键帧
- 循环首尾帧一致
- `bkit_see` 抽帧检查姿势与剪影

## 禁止

- 有机运动用线性插值
- 给绑定骨骼打缩放关键帧
- 待机动画过度表演（细微更好）
- 没有把 Action 分配到 NLA 就导出
- 跳过根运动文档

## 缺口与绕行

- 关键帧插值用 `animation.keyframe {interpolation}`；NLA 下推/手柄仍需 `bkit_exec` 或界面。
- Action 用 `animation.action_create` / `action_assign` / `action_list`。
- 驱动用 `animation.driver_add` / `driver_remove` / `driver_list`。
- 循环检测用 `animation.loop_check {data_path}`。
