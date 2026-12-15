---
name: set-dressing
description: 布景与叙事摆放：道具密度、叙事集群、可读性规则、室内外布景；匹配「布景」「set dressing」「摆放」「道具密度」「叙事」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 布景（Set Dressing）

用摆放讲故事，受控的杂乱，可读的集群。

## 什么时候用

- 室内/室外布景阶段
- 叙事道具集群
- 避免空荡或过度堆满的空间
- 模块化布局锁定后

## 流程

```text
布局锁定 → 主角叙事道具 → 次级集群
  → 背景填充 → 贴花/磨损 → 灯光检查 → QA
```

bkit 动词：`object.create` / `object.duplicate {linked}` / `transform.set` / `transform.snap` / `collection.assign` / `object.parent` / `bkit_see`。

## 密度规则

| 区域 | 密度 |
| --- | --- |
| 主角交互区 | 高意图、低噪音 |
| 中景 | 支撑故事的集群 |
| 背景 | 稀疏；只要剪影 |
| 通行路径 | 给玩家/相机留净空 |

## 集群方法

1. 选一个故事节拍（吃了一半的饭、用过的工作台、匆忙逃跑）
2. 放 3–7 个道具讲这个节拍
3. 加 1–2 个磨损/贴花线索
4. 停——不要填满每个表面

## 道具来源

- 独特件用 `prop-artist`
- 填充用 kitbash / 模块化库
- 重复件用实例；轻微变化旋转/缩放

## 恐怖/稀疏风格

- 更少道具，更多含义
- 负空间有意保留
- 配合 `horror-style` / `psx-horror-style`

## 判据

- 灰模导航可用后再布景
- 玩家/相机路径保持畅通
- 重复网格用实例
- `bkit_see` 出图检查密度与叙事

## 禁止

- 均匀的杂乱墙纸
- 没有故事理由就堵住门窗

## 缺口与绕行

- bkit 没有贴花专用动词；用 `object.create` 平面 + 材质或 `bkit_exec`。
- 没有随机摆放/散布动词；用 `geometry_nodes.*` 或手工。
- 没有密度图工具；用集合/命名约定。
