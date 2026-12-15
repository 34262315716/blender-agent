---
name: lod-pipeline
description: LOD 管线：LOD0–N 生成、命名、屏幕尺寸目标、剪影验证与减面检查；匹配「LOD」「lod」「细节层次」「减面」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# LOD 管线（LOD Pipeline）

有意图的 LOD 链，保住剪影，验证减面结果。

## 什么时候用

- 需要 LOD0–N 的游戏资产
- 模块化套件批量 LOD
- Unity/Unreal/Godot 导出前

## 流程

```text
确认 LOD0 → 生成 LOD1..N → 修剪影破损
  → 命名 → 屏幕尺寸表 → 导出验证
```

bkit 动词：`meshx.lod {levels, ratios}`（生成 `<名字>_LOD1..n`，原对象不变）；减面也可用 `modifier.add {type:"DECIMATE"}` + `modifier.apply`；验证用 `bkit_query what=geometry` / `what=mesh_quality` / `bkit_see`。

## 典型预算（参考）

| LOD | 相对 LOD0 三角面 | 保留 |
| --- | --- | --- |
| LOD0 | 100% | 完整细节 |
| LOD1 | 40–60% | 主要形体 |
| LOD2 | 15–30% | 剪影 |
| LOD3 | 5–10% | 团块/impostor 候选 |

按资产重要度和相机距离调整。

## 生成方法

1. **Decimate（Planar/Collapse）** — 快速道具
2. **手工重拓扑低模** — 主角角色/载具
3. **删除内部/小部件** — 载具、建筑
4. **从 LOD0 烘焙法线到低模** — 细节要移到贴图时

## 命名

```text
SM_Asset_LOD0
SM_Asset_LOD1
SM_Asset_LOD2
```

集合：`COL_LODs_[资产]`

## 验证清单

- [ ] 目标距离下剪影一致
- [ ] 没有大洞/翻转法线
- [ ] UV 仍然有效（或已重烘焙）
- [ ] 各 LOD 材质槽一致
- [ ] 着色器需要的顶点色/UV 保留
- [ ] LOD 切换已规划（屏幕尺寸 %）

## 屏幕尺寸起点

| LOD | 屏幕尺寸（UE 类参考） |
| --- | --- |
| LOD0 | 1.0 – 0.5 |
| LOD1 | 0.5 – 0.25 |
| LOD2 | 0.25 – 0.1 |
| LOD3 | 0.1 – 0.0 |

## 判据

- `meshx.lod` 返回的 LOD 面数递减
- `bkit_query what=mesh_quality` 无大洞/非流形
- `bkit_see` 对比各 LOD 剪影

## 禁止

- 盲目减面到认不出来
- 各 LOD 材质槽数量无故不同

## 缺口与绕行

- bkit 的 `meshx.lod` 默认命名 `<名字>_LOD1..n`，没有 `SM_Asset_LOD0` 命名约定；用 `object.rename` 改名。
- 没有屏幕尺寸切换/LOD 组动词；需目标引擎或 `bkit_exec`。
- 没有 Planar/Collapse 模式选择参数；用 `modifier.add {type:"DECIMATE"}` 传属性。
- 没有 LOD 切换验证；用 `bkit_see` 出图人工对比。
