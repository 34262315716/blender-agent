---
name: vfx-fx
description: 影视与游戏特效：烟、火、粒子、拖尾、几何节点特效；匹配「特效」「VFX」「FX」「烟」「火」「粒子」「爆炸」「拖尾」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 特效（VFX / FX）

可读的特效，受控的模拟域，游戏精灵 vs 影视体积。

## 什么时候用

- 烟、火、尘、火花、碎片
- 魔法/科幻能量特效
- 枪口火焰、拖尾、撞击
- 几何节点驱动的粒子系统

## 路线选择

```text
游戏实时 → 网格/卡片/条带 + 自发光材质（+ GN）
影视     → Mantaflow / 粒子 / GN → 渲染 → 合成
混合     → Blender 模拟 → 烘焙 flipbook/网格给引擎
```

## 流程

```text
简报（剪影 + 时间）→ 代理发射器 → 模拟/GN 原型
  → 艺术指导运动 → 材质/灯光 → 缓存 → 渲染/合成或导出
```

bkit 动词：`particles.create {object, name, type, count, seed}` / `particles.set` / `particles.list` / `particles.remove` / `particles.bake` / `particles.bake_clear`；`physics.fluid {object, type, settings}` / `physics.force_field` / `physics.bake`；`geometry_nodes.*`；`curve.create` / `curve.bevel`；`material.create` / `shading.principled_set`。

## 特效类型

| 类型 | Blender 方法 |
| --- | --- |
| 烟/火 | Mantaflow domain + flow；域尽量紧 |
| 火花 | 粒子 Newtonian + 碰撞 + 拖尾 |
| 碎片 | 刚体碎片（`physics-sim`） |
| 魔法条带 | 曲线/GN 挤出 + 自发光 |
| 尘土撞击 | 短粒子爆发 + 软精灵 |

## 域规则（体积）

- 域只做需要的大小
- 运动批准后再从低分辨率升到高分辨率
- 有意开放边界；避免浪费空体素
- 集合：`COL_FX_[镜头]`

## 命名

- 发射器：`FX_Emit_[名字]`
- 域：`FX_Domain_[名字]`
- 缓存：在简报里记录帧范围

## 游戏导出备注

- 优先网格卡片/GN 实例，而不是体积导出
- 烘焙火/烟给引擎时用图集 flipbook
- 轴心放在合理生成点

## 判据

- 低分辨率批准运动后再高分辨率模拟
- 特效有意图地打光（自发光 + 主光）
- 最终渲染前缓存
- `bkit_see` 抽帧检查

## 禁止

- 巨大的空域
- 无限制粒子数
- 跳过时间简报（开始/峰值/结束帧）

## 缺口与绕行

- bkit 没有 Mantaflow 域/flow 专用动词；用 `physics.fluid` 或 `bkit_exec`。
- 没有粒子拖尾/Newtonian 物理专用参数；用 `particles.set` 传属性或 `bkit_exec`。
- 没有 flipbook 烘焙动词；用 `bkit_exec` 或外部工具。
- 没有体素分辨率设置专用动词；用 `physics.fluid {settings}` 或 `bkit_exec`。
