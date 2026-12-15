---
name: texture-workflow
description: 贴图工作流：高模烘焙 AO/曲率/法线/粗糙度、图集、贴花、贴图内存优化、PBR 贴图集；匹配「贴图」「texture」「烘焙」「bake」「法线」「AO」「图集」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 贴图工作流（Texture Workflow）

把高模细节烘焙到高效贴图集，优化内存，输出能进引擎。

## 什么时候用

- 把雕刻细节烘焙到法线贴图
- 为模块化套件创建贴图图集
- 生成 PBR 贴图集
- 贴花放置与混合
- 贴图内存优化

## 流程

```text
高低模设置 → Cage 设置 → 烘焙贴图 → 合成
    → 图集打包 → 引擎格式导出 → 验证
```

bkit 动词：`texture.create {type, name}` / `texture.load_image {path, name}` / `texture.set` / `texture.pack` / `texture.unpack` / `texture.list` / `texture.remove`；贴图连接用 `shading.texture_link {material, image, socket}`；材质用 `material.create` / `shading.principled_set`。

## 标准 PBR 贴图集

| 贴图 | 格式 | 备注 |
| --- | --- | --- |
| Base Color | sRGB PNG | 不嵌入 AO |
| Normal | Linear PNG | 默认 OpenGL 约定，除非引擎指定 |
| Roughness | Linear PNG | 单通道 |
| Metallic | Linear PNG | 单通道 |
| AO | Linear PNG | 在着色器里乘，不烘进基础色 |
| Height | Linear PNG | 可选视差 |
| Emission | sRGB PNG | 基于遮罩 |
| ORM Packed | Linear PNG | R=AO, G=Roughness, B=Metallic（Unreal） |

命名：`T_[资产]_[贴图]`

## 烘焙设置

```text
1. 低模带 UV（激活）
2. 高模（雕刻或细节）——选中
3. Cage 挤出：0.01–0.05m（按资产比例调整）
4. 射线距离：匹配 cage
5. 烘焙边距：至少 16px
6. 抗锯齿：开启
```

## 要烘焙的贴图

| 贴图 | 来源 | 优先级 |
| --- | --- | --- |
| Normal | 高→低 | 必需 |
| AO | 高模或低模（空腔） | 必需 |
| Curvature | 高模雕刻 | 磨损遮罩 |
| Position | 高模 | 可选（混合） |
| Thickness | 次表面网格 | 角色 |

## 贴图图集策略

模块化套件共享一张图集：
```text
1. 所有模块 UV 到共享 0–1 或 UDIM 空间
2. 每个模块烘焙到图集区域
3. 重复细节用 trim sheet 区域
4. 单个材质引用图集
5. 把区域图写进文档交给美术
```

## 贴花

- 贴花网格投影到表面
- 独立 UV 通道或图集区域
- 用 alpha 遮罩混合
- 引擎里限制贴花 overdraw

## 内存优化

| 技术 | 节省 |
| --- | --- |
| ORM 打包 | 3 张贴图 → 1 张 |
| 共享图集 | N 个材质 → 1 张贴图 |
| 隐藏面降分辨率 | 50%+ 内存 |
| 引擎 BC 压缩 | 4:1 或 6:1 |
| Trim sheet | 跨资产复用细节 |

## 验收清单

- [ ] 法线方向正确（在引擎里测试）
- [ ] 烘焙后看不到 UV 接缝
- [ ] AO 没烘进基础色
- [ ] 最终贴图 texel 密度一致
- [ ] 贴图分辨率在预算内
- [ ] 文件按约定命名
- [ ] sRGB 与 Linear 分配正确

## 禁止

- 复杂形状不用 cage 就烘焙
- 把 AO 嵌进基础色（PBR 标准）
- 没有 LOD 理由就超贴图预算
- 法线贴图约定不一致
- 烘焙设置跳过边距

## 缺口与绕行

- 烘焙用 `texture.bake {object, type, margin, use_selected_to_active, cage_extrusion, max_ray_distance, pass_filter}`。
- cage/射线距离用 `texture.bake` 的 `cage_extrusion`、`max_ray_distance`、`use_selected_to_active`。
- 没有贴图图集打包动词；用 `uv.pack` 做 UV 打包，贴图合成需外部工具。
- 没有 ORM 打包动词；用外部工具或 `bkit_exec`。
