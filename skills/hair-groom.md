---
name: hair-groom
description: 头发与毛发：曲线、粒子毛发、几何节点、游戏发片工作流；匹配「头发」「毛发」「hair」「groom」「发片」「fur」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 头发与毛发（Hair Groom）

可信的发流，头皮覆盖，游戏用发片，影视用曲线/粒子。

## 什么时候用

- 角色头皮头发、胡须、眉毛
- 生物毛发/鬃毛/胡须
- 游戏发片生成与摆放
- 影视曲线/粒子 groom

## 路线选择

```text
目标 = 游戏/实时 → 发片（+ 可选代理曲线）
目标 = 影视     → 曲线或粒子毛发 + 材质
目标 = 两者     → 高模 groom → 烘焙发片/贴图
```

## 流程（游戏发片）

```text
头皮网格 → 引导曲线 → 沿发流摆发片条带
  → 图集 UV → Alpha/法线头发贴图 → LOD 发片 → 导出
```

bkit 动词：`hair_curves.create {strands, points_per_strand, points, radius}` / `hair_curves.set_points {data}` / `hair_curves.list`；`curve.create` / `curve.set_point` / `curve.bevel`；`mesh.extrude` / `meshx.subdivide` / `meshx.join`；`particles.create {type:"HAIR"}` / `particles.set`；`material.create` / `shading.principled_set`。

## 流程（影视）

```text
头皮 → 粒子/曲线 groom → 成簇/毛躁/噪波
  → 头发着色器（黑色素/粗糙度）→ 渲染测试 → 需要时缓存
```

## Groom 原则

1. **发流优先** — 先主方向，再飞散
2. **密度层级** — 发根密，发梢受控
3. **成簇** — 头发读成组，不是面条
4. **剪影** — 外轮廓比发丝数量重要
5. **头皮渗透** — 发际线不要露秃块

## 发片指引

| LOD | 发片数（参考） | 备注 |
| --- | --- | --- |
| 主角特写 | 80–200 | 分层壳 |
| 标准 | 30–80 | 主要体块 |
| 远景 | 8–20 | 帽 + 少量条带 |

- 命名：`SM_HairCard_[区域]`
- 图集：`T_Hair_[名字]_RGBA`（alpha 在 A）
- Eevee 预览优先透明度裁剪或哈希

## 命名

- 引导线：`CRV_HairGuide_[区域]`
- 发片：`SM_HairCard_[区域]`
- 集合：`COL_Hair_[角色]`

## 判据

- 发际线和分缝先定
- 发片 UV 匹配图集布局
- 游戏相机角度下剪影可读
- `bkit_see` 出图检查

## 禁止

- 发片宽度处处一样
- 发根附近跳过密度
- 主发块没做好就过度细节飞散

## 缺口与绕行

- bkit 没有粒子毛发 groom 工具（梳理/成簇/毛躁）；用 `hair_curves.set_points` 或 `bkit_exec`。
- 没有发片图集打包动词；用 `uv.pack` + 外部工具。
- 没有头发着色器（黑色素）专用动词；用 `shading.principled_set` 或 `bkit_exec`。
- 没有曲线毛发转网格的专用动词；用 `curve.convert_to_mesh`。
