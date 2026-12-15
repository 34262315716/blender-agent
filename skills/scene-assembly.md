---
name: scene-assembly
description: 大场景装配：集合层级、链接、覆盖、流送友好组织、布景装配；匹配「场景装配」「scene assembly」「集合」「链接」「布局」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 场景装配（Scene Assembly）

可扩展的布局，清晰的集合，大场景用链接/覆盖。

## 什么时候用

- 关卡、立体模型、影视布景
- 把模块化套件装成空间
- 库链接 / 集合实例
- 团队场景的 Outliner 结构

## 流程

```text
逐件完成 → 模块装配 → 布景
  → 灯光体积 → 相机 → QA → 可见性优化
```

组装前每个模块应已单独完成并自检；不要拿粗模来组装。

bkit 动词：`collection.create {parent}` / `collection.assign {objects}` / `collection.move` / `collection.unlink` / `collection.set_visible` / `collection.list` / `collection.delete`；对象用 `object.create` / `object.duplicate {linked}` / `transform.set` / `object.parent`。

## 集合结构

```text
COL_Layout
COL_Modular_Geo
COL_SetDressing
COL_Lights
COL_Cameras
COL_FX
COL_Collision
COL_Trash / COL_Ref
```

## 链接策略

| 方法 | 什么时候用 |
| --- | --- |
| 集合实例 | 重复模块化部件 |
| 库链接 + 覆盖 | 跨场景共享主角资产 |
| 追加（Append） | 一次性所有权转移 |

重复套件优先用非破坏链接。

## 布局规则

1. 先确认每个模块已单独完成并自检（不是粗模）
2. 模块化套件对齐网格
3. 布景时隐藏重集合
4. 世界原点有意义（关卡零点）

## 性能卫生

- 重复网格用实例
- 剔除看不到的室内
- 游戏导向时分流送体积
- 不要每个副本都用唯一高材质

## 交接

- 布景 → `set-dressing`
- 情绪 → `lighting` + 风格卡
- 门禁 → `qa-review`

## 判据

- 集合层级符合模板
- 重复件用实例（`object.duplicate {linked:true}`）
- 相机和灯光组有命名
- `bkit_see` 出图检查布局

## 禁止

- 把所有东西丢进 Scene Collection
- 没有需要就随意应用库覆盖
- 重复主角网格而不是实例化

## 缺口与绕行

- 集合实例用 `object.instance {collection}`（对象须是 EMPTY）+ `object.instance_clear`。
- 没有库链接/覆盖专用动词；用 `bkit_exec` 或界面。
- 没有流送体积/关卡组织动词；用集合 + 命名约定。
