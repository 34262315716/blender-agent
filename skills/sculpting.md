---
name: sculpting
description: 雕刻与表面细节：高模细节、褶皱、磨损、损伤、Dyntopo/Multires 取舍、笔刷选择与细节顺序；匹配「雕刻」「sculpt」「细节」「褶皱」「磨损」「Dyntopo」「Multires」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 雕刻（Sculpting）

高频表面细节阶段。先想清楚什么时候该雕、什么时候该建、什么时候该烘焙。

## 什么时候用

| 适合雕 | 不适合雕 |
| --- | --- |
| 有机褶皱、毛孔 | 硬表面面板线 |
| 生物皮肤细节 | 模块化套件 |
| 损伤、磨损、凹痕 | 需要干净 UV 的资产 |
| 角色相似度微调 | 低多边形风格资产 |
| 主角资产微细节 | 背景道具 |

## 流程

```text
基础网格 → Multires 或 Dyntopo → 大形 → 次级细节 → 三级/微细节 → 烘焙贴图 → 重拓扑（游戏资产）
```

bkit 动词：`sculpt.inflate` / `sculpt.smooth` / `sculpt.flatten` / `sculpt.grab` / `sculpt.displace` / `sculpt.list_brushes`；细分用 `modifier.add {type:"SUBSURF"}` 或 `meshx.subdivide`；体素重网格用 `modifier.add {type:"REMESH"}`。

## Dyntopo vs Multiresolution

| 方法 | 什么时候用 | 避免 |
| --- | --- | --- |
| Multires | 可控细节级别、烘焙流程 | 需要完全保留基础拓扑时 |
| Dyntopo | 自由探索、损伤处理 | 需要可预测面数时 |
| Voxel Remesh | 雕刻中途重置拓扑 | 细细节已经建立后 |

默认：生产用 Multires，Dyntopo 只做探索。

## 笔刷选择

| 笔刷 | 用途 | bkit 对应 |
| --- | --- | --- |
| Draw | 一般堆叠 | `sculpt.inflate` |
| Clay Strips | 肌肉/形体 | `sculpt.inflate` / `sculpt.flatten` |
| Crease | 褶皱、折痕 | `sculpt.grab` / `sculpt.displace` |
| Grab | 大形调整 | `sculpt.grab` |
| Inflate/Deflate | 体积控制 | `sculpt.inflate`（负 strength 收缩） |
| Scrape | 平面化（硬表面雕刻） | `sculpt.flatten` |
| Dam Standard | 锐利损伤、划痕 | `sculpt.displace` / `sculpt.grab` |
| Layer | 非破坏细节 | 用 DISPLACE 修改器 |

## 细节顺序

1. **一级** — 大形修正（Grab、Clay）
2. **二级** — 肌肉、褶皱（Clay Strips、Crease）
3. **三级** — 皮肤纹理、鳞片（Draw、Alpha）
4. **四级** — 毛孔、细划痕（Alpha、Dam Standard）

## Alpha 流程

- 皮肤、皮革、岩石用可平铺 alpha
- 统一比例盖章，保持 texel 一致
- 不同笔刷强度叠加 alpha
- 游戏资产把 alpha 细节烘焙到法线贴图

## 硬表面雕刻

- Scrape 做平面
- Crease 柔化面板线
- Dam Standard 做冲击损伤
- 硬表面雕刻后一定要重拓扑或重新烘焙

## 损伤与磨损

| 损伤类型 | 技法 |
| --- | --- |
| 划痕 | Dam Standard，轻笔触 |
| 凹痕 | 负 Inflate + Smooth |
| 崩边 | Scrape + Crease |
| 锈蚀鼓包 | 小 Draw 堆积 |
| 布料磨损 | 沿受力点 Crease |

## 性能

- 雕刻时隐藏无关对象
- 用 matcap 快速反馈
- 只细分活动区域（脸、手）
- 烘焙并降低 multires 级别，保持视口流畅

## 交接给重拓扑

- 最高 multires 级别的最终雕刻
- 减面后的重拓扑参考
- 需要干净边循环的形变区域清单
- 如果先烘焙后重拓扑，附上烘焙贴图

## 判据

- 细节方向与参考图一致
- 面数在预算内；雕刻网格与游戏网格分开
- 游戏资产细节已烘焙到法线贴图
- 用 `bkit_see` 出图检查轮廓与细节

## 禁止

- 雕刻低多边形风格资产
- 动画游戏角色跳过重拓扑
- 整网格均匀细分到 6 级以上
- 把 Dyntopo 网格当最终游戏资产
- 没有参考图就雕刻

## 缺口与绕行

- bkit 的 `sculpt.*` 是程序化笔刷（按中心和半径）；命名笔刷用 `sculpt.brush {brush, center, radius, strength}`，沿路径用 `sculpt.stroke {brush, points, radius, strength}`（Draw/Clay Strips/Crease/Grab/Inflate/Deflate/Scrape/Dam Standard/Layer/Smooth）。
- 没有 Dyntopo/Multires 开关动词；用 `modifier.add {type:"SUBSURF"}` / `modifier.add {type:"REMESH"}` 替代。
- 没有 alpha 贴图雕刻；用 `sculpt.displace` 或 DISPLACE 修改器 + 纹理。
- 权重绘制/拓扑笔刷没有交互式入口。
