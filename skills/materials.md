---
name: materials
description: 材质库与 PBR 材质：主材质、实例变体、金属/塑料/布料/玻璃/木头/混凝土/皮肤数值、程序化磨损、顶点色遮罩、材质预算；匹配「材质」「material」「PBR」「着色器」「金属」「玻璃」「布料」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 材质（Materials）

生产级着色，复用主材质。PBR 准确或有意风格化，唯一材质尽量少。

## 什么时候用

- UV 完成后的 look development
- 程序化材质创建
- 主材质库搭建
- 从共享主材质派生变体
- 引擎导出前的材质准备

## 流程

```text
主材质 → 实例变体 → 对象指派 → 顶点色/遮罩 → 验证 → 导出准备
```

bkit 动词：`material.create {color, metallic, roughness, alpha}` / `material.assign {name}` / `material.clear` / `material.remove`；节点用 `node.add` / `node.link` / `node.set` / `node.remove` / `node.list`；着色器参数用 `shading.principled_set`；贴图用 `shading.texture_link`；槽位用 `shading.material_slots`。

## 主材质库

用 `MAT_` 前缀创建可复用主材质：

| 主材质 | 基础设置 |
| --- | --- |
| MAT_Metal_Base | Principled：Metallic 1，粗糙度可调 |
| MAT_Plastic_Base | Principled：Metallic 0，Specular 0.5 |
| MAT_Fabric_Base | Principled + Sheen |
| MAT_Glass_Base | Principled：Transmission 1，IOR 1.45 |
| MAT_Emissive_Base | Principled：Emission 强度可变 |
| MAT_Organic_Base | Subsurface scattering 开启 |

实例变体：复制主材质，只改参数。

## PBR 数值参考

| 材质 | Metallic | Roughness | 备注 |
| --- | --- | --- | --- |
| 抛光金属 | 1.0 | 0.1–0.3 | |
| 拉丝金属 | 1.0 | 0.4–0.6 | 有各向异性更好 |
| 喷漆金属 | 0.0 | 0.3–0.5 | 基础色 = 漆色 |
| 塑料 | 0.0 | 0.3–0.6 | |
| 橡胶 | 0.0 | 0.7–0.9 | |
| 混凝土 | 0.0 | 0.8–0.95 | |
| 原木 | 0.0 | 0.5–0.7 | |
| 玻璃 | 0.0 | 0.0 | Transmission 1 |
| 皮肤 | 0.0 | 0.4–0.6 | Subsurface 0.1–0.3 |
| 布料 | 0.0 | 0.7–0.9 | Sheen |

## 程序化材质模式

**磨损遮罩**：Noise → ColorRamp → 在干净/磨损间 Lerp
**边缘磨损**：Bevel 节点 → Pointiness 或 Ambient Occlusion
**积灰**：AO 反转 → 乘上灰尘色
**锈蚀**：金属上 Noise 遮罩 → 橙/棕覆盖

## 材质数量预算

| 资产类型 | 最多材质 |
| --- | --- |
| 主角道具 | 3–5 |
| 标准道具 | 1–2 |
| 模块化部件 | 1（图集） |
| 角色 | 3–8（身体、衣服、眼睛、头发） |
| 环境模块 | 1–2 |

## 顶点色用法

- RGB：变化遮罩（磨损、苔藓、颜色变化）
- R：磨损量，G：灰尘，B：湿度
- 在材质备注里记录通道用途

## 风格化材质

- 压平粗糙度范围
- 手绘基础色优先
- 用 Fresnel 混合做边缘光
- 项目需要时用 NPR 卡通着色器

## 判据

- 材质命名符合 `MAT_[表面]_[描述]`
- 材质数量在预算内
- `shading.material_slots` 检查槽位无空槽
- `bkit_see` 在目标灯光下检查材质

## 禁止

- 每个对象一个唯一材质（主角除外）
- 真实风格下 PBR 数值超出物理合理范围
- 不做顶点色遮罩变化
- 留默认材质名
- UV 没完成就定稿材质

## 缺口与绕行

- 材质复制用 `material.duplicate {new_name}`。
- 没有程序化节点（Noise/ColorRamp/Bevel/AO）的专用动词；用 `node.add` 加节点、`node.link` 连线、`node.set` 设参数。
- 顶点色用 `data.color_list` / `data.color_create` / `data.color_set` / `data.color_remove`。
- 没有材质库批量管理；用 `bkit_query` 查材质列表。
