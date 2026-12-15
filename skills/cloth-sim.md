---
name: cloth-sim
description: 布料模拟：服装白模、布料模拟、pin 顶点组、烘焙到形态键或缓存；匹配「布料」「cloth」「服装」「披风」「模拟」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 布料模拟（Cloth Sim）

服装白模 → 模拟 → 艺术指导 → 烘焙。稳定的 pin，引擎友好的缓存/形态键。

## 什么时候用

- 裙子、披风、外套、旗帜、横幅
- 需要垂坠感的角色服装
- 烘焙模拟到形态键或 Alembic/USD 缓存
- 动画导出前的预沉降

## 流程

```text
服装网格（四边面友好）→ 顶点组（pin/collide）
  → 布料修改器设置 → 碰撞对象
  → 预沉降 → 模拟 → 艺术指导修正
  → 烘焙形态键/缓存 → 清理 → 导出
```

bkit 动词：`mesh.extrude` / `mesh.inset` / `meshx.subdivide` / `meshx.loop_cut` / `modifier.add {type:"CLOTH"|"COLLISION"|"SOLIDIFY"}` / `data.vgroup_add` / `data.vgroup_assign` / `data.shapekey_add` / `data.shapekey_set` / `physics.bake {scope:"cloth"}`。

## 网格准备

- 优先四边面；形变区域密度均匀
- 褶皱处避免细长三角面
- 模拟前应用缩放
- 服装与身体碰撞体分开

## 顶点组

| 组 | 用途 |
| --- | --- |
| `PIN_Cloth` | 锚点（腰、肩、领口） |
| `COL_Ignore` | 可选不碰撞区域 |
| `STIFF_High` | 腰带、接缝等抗拉伸处 |

## 参数起点

| 外观 | Quality | Speed | Bending |
| --- | --- | --- | --- |
| 软裙 | 8–12 | 1.0 | 低 |
| 硬外套 | 5–8 | 1.0 | 更高 |
| 旗帜/披风 | 8–10 | 1.0–1.5 | 低–中 |

按尺度调质量和空气粘度。始终先跑预沉降。

## 烘焙目标

| 目标 | 用途 |
| --- | --- |
| 形态键 | 游戏姿势/少量帧 |
| Alembic/USD | 影视缓存 |
| 骨架权重 | 转成纯形变时 |

## 判据

- 缩放已应用；pin 组已定义
- 碰撞体是简化胶囊/网格
- 模拟后做艺术指导修正（雕刻/修正形态键）
- `bkit_see` 抽帧检查

## 禁止

- 在超高密度雕刻网格上模拟主角布料
- 跳过预沉降（会从半空开始/爆炸）
- 导出不稳定的原始缓存

## 缺口与绕行

- bkit 没有布料模拟参数设置专用动词（除 `modifier.add {type:"CLOTH"}` 的 `*` 属性）；用 `modifier.set` 传属性或 `bkit_exec`。
- 没有预沉降专用动词；用 `physics.bake {scope:"cloth"}` 或 `bkit_exec`。
- 没有形态键烘焙动词；用 `data.shapekey_add/set` 或 `bkit_exec`。
- 没有 Alembic/USD 导出动词；用 `bkit_exec` 或界面。
