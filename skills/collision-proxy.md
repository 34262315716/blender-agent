---
name: collision-proxy
description: 碰撞代理：盒/胶囊/球/凸包/多凸包、UCX/UHX 命名、碰撞集合、碰撞验证；匹配「碰撞」「collision」「collider」「凸包」「UCX」「物理代理」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 碰撞代理（Collision Proxy）

简单、稳定的碰撞体。优先用基本体和凸包，而不是渲染网格。

## 什么时候用

- 游戏物理/阻挡体积
- Unreal UCX 导出
- Unity 网格或基本体碰撞
- 可交互物体的碰撞盒

## 流程

```text
识别碰撞需求 → 构建代理 → 正确命名
  → 测试重叠 → 与渲染网格一起导出
```

bkit 动词：`meshx.collision_proxy {mode:"HULL"|"DECIMATE", ratio, collection}`（生成 `<名字>_COL` 放进 `COL_Collision`）；基本体用 `meshx.primitives {shape}` / `object.create {shape}`；验证用 `bkit_verify` / `bkit_query what=bounds` / `bkit_see`。

## 碰撞体类型

| 类型 | 用途 |
| --- | --- |
| 盒 | 箱子、墙、简单道具 |
| 胶囊 | 角色、柱子 |
| 球 | 球、软近似 |
| 凸包 | 有机/不规则单体 |
| 多凸包（UCX） | 载具、复杂道具 |

## Unreal 命名

```text
UCX_SM_Asset_01
UCX_SM_Asset_02
```

- 必须匹配关联网格命名规则才能自动关联
- UCX 只能是凸包

## Unity 备注

- 尽量用引擎基本体
- 网格碰撞：动态刚体开 convex
- 代理集合保持可导出

## 制作规则

1. 比视觉网格略小，减少卡住（按项目）
2. 没有孔洞；凸包封闭
3. 应用缩放
4. 原点与渲染网格对齐
5. 集合：`COL_Collision_[资产]`

## 验证

- [ ] 玩家不会穿过预期阻挡物
- [ ] 没有超出网格的巨大隐形墙
- [ ] 轮子/角色胶囊朝向正确
- [ ] 按目标引擎命名

## 判据

- `meshx.collision_proxy` 返回 `proxy` 与 `collection`
- 代理在 `COL_Collision` 集合里
- `bkit_verify surface_overlap` 检查与渲染网格关系

## 禁止

- 默认用渲染 LOD0 当物理网格
- Unreal 自动凸包流程用非凸 UCX

## 缺口与绕行

- bkit 的 `meshx.collision_proxy` 只生成 `<名字>_COL`（HULL 或 DECIMATE）；UCX/UHX 命名需 `object.rename`。
- 没有盒/胶囊/球碰撞代理的专用动词；用 `meshx.primitives` + 缩放/命名。
- 没有多凸包拆分动词；用 `meshx.separate` 或手工。
- 没有引擎碰撞验证；需目标引擎测试。
