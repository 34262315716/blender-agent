---
name: lookdev
description: Look development 循环：材质、灯光、相机与截图对比，直到着色读得对；匹配「lookdev」「着色评审」「材质灯光循环」「转台」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# Lookdev

材质 + 灯光 + 相机循环，截图对比，读得对就停。

## 什么时候用

- 导出/作品集前定稿资产着色
- 转台 / 灰模检查
- 匹配材质参考
- 有意连接 `materials` 和 `lighting`

## 流程

```text
灰模/白模 → 基础材质 → 中性灯光 → 正式灯光
  → 截图 → 差距清单 → 迭代（≤3–5 次）→ 可选调色 → QA
```

bkit 动词：`material.create` / `material.assign` / `shading.principled_set` / `shading.texture_link`；灯光 `light.create` / `light.set`；相机 `camera.create` / `camera.set`；出图 `bkit_see {object, camera, width, height}`。

## 标准灯光组

| 灯光组 | 用途 |
| --- | --- |
| 中性三点光 | 公平评估材质 |
| HDRI 摄影棚 | 产品/角色 |
| 场景原位灯光 | 最终环境 |

保留可复用的 `COL_Lookdev_Lights` + `CAM_Lookdev_*`。

## 检查清单

- [ ] 灰度下明度关系读得对
- [ ] 高光粗糙度可信
- [ ] 边缘能接住光（倒角/法线）
- [ ] 自发光受控
- [ ] 没有纯黑/纯白陷阱（风格化除外）
- [ ] 有参考图时匹配参考色板

## 迭代规则

每轮只改一个主要变量（材质 OR 灯光 OR 相机），然后截图。

## 判据

- 每轮有 `bkit_see` 截图对比
- 差距清单逐项收敛
- 交付前交给 `qa-review`

## 禁止

- 只用粗糙度贴图修建模问题
- 没有差距清单的无限微调

## 缺口与绕行

- bkit 没有截图对比工具；用 `bkit_see` 出图后人工/模型对比。
- 没有 HDRI 环境专用动词；用 `world.set` 纯色环境或 `bkit_exec`。
- 没有灯光组集合的专用动词；用 `collection.create` / `collection.assign`。
