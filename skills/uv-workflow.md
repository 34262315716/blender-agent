---
name: uv-workflow
description: UV 工作流：接缝、展开、texel 密度、打包、UDIM、光照图 UV、模块化图集；匹配「UV」「展UV」「接缝」「texel」「打包」「UDIM」「光照图」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# UV 工作流（UV Workflow）

接缝藏在看不到的地方，texel 密度一致，能进引擎。

## 什么时候用

- 拓扑锁定后、贴图之前
- 模块化套件图集规划
- 光照图 UV 通道设置
- 主角资产的 UDIM 流程

## 流程

```text
UV 规划 → 标接缝 → 展开 → 查 texel 密度 → 打包
    → 镜像/重叠决定 → 光照图 UV（需要才做）→ 验收
```

bkit 动词：`uv.mark_seam` / `uv.clear_seam` / `uv.unwrap {method, margin}` / `uv.pack {margin, rotate}` / `uv.transform {uv_scale, uv_offset, uv_rotate}` / `uv.project_from_view {axis}` / `uv.create` / `uv.set_active` / `uv.list`；质量检查用 `bkit_query what=uv_quality {uv_layer, resolution}`。

## 接缝位置

放：后脑勺、脊柱中线、手臂内侧、腿内侧、下巴底下、物体底部、硬表面结构缝、衣物遮挡处。
不放：正面脸、主要可见面、形变关节中心（挪到附近隐藏处）。

## Texel 密度

`Texel Density = 纹理分辨率 / UV 岛在 UV 空间的尺寸`。同一资产的可见面密度要一致：

| 档位 | 目标 px/m |
| --- | --- |
| 主角 | 512–1024 |
| 标准 | 256–512 |
| 背景 | 128–256 |

共享图集的模块化套件用同一密度。

## 展开方法

| 方法 | 什么时候用 |
| --- | --- |
| Smart UV Project | 只做白模快速 UV |
| Follow Active Quads | 条带 UV（道路、四肢） |
| Cube Project | 方盒硬表面 |
| Lightmap Pack | 光照图通道 |
| 手动接缝 + Unwrap | 生产默认 |

bkit 的 `uv.unwrap {method}` 支持 `smart_project`、`angle_based`、`cube_project`、`cylinder_project`、`sphere_project`、`lightmap_pack`。

## UV 打包

- 边距：0.002–0.01 UV 单位（按引擎）
- 旋转 UV 岛提高打包效率
- 按材质 ID 分组
- 相关 UV 岛在 UV 空间放近一点
- 生产可用 UVPackmaster 或原生打包

## 镜像 UV

- 对称角色镜像 UV（省贴图空间）
- 引擎需要唯一烘焙时，镜像 UV 稍微偏移
- 分开的左右网格用 `_L` / `_R` 命名

## UDIM 流程

单张 4K 不够的主角资产：
- Tile 1001：头部
- Tile 1002：躯干
- Tile 1003：四肢
- 在制作说明里记录 tile 分配

## 光照图 UV

第二 UV 通道要求：
- UV 岛不重叠
- texel 密度一致不是重点
- 边距更大（0.02+），防止漏光
- 与贴图 UV 分开打包

## 模块化 UV 图集

```text
1. 规划共享图集分辨率（2048/4096）
2. 按模块分配 UV 岛到图集区域
3. 重复细节用 trim sheet 区域
4. 顶点色变化区分模块
5. 把图集布局写进文档交给贴图
```

## 验收清单

- [ ] 没有意外重叠 UV（镜像除外）
- [ ] 可见面 texel 密度一致
- [ ] 接缝藏在看不到的地方
- [ ] UV 岛在 0–1 内（或已分配 UDIM）
- [ ] 需要时单独的光照图通道
- [ ] 打包效率 > 75%

## 禁止

- 把 Smart UV Project 当最终生产 UV
- 唯一表面细节重叠 UV（镜像除外）
- 同一资产档位 texel 密度不一致
- 接缝穿过脸或主要可见面
- 跳过打包边距

## 缺口与绕行

- bkit 没有 UDIM 专用动词；用 `uv.transform` 平移 UV，tile 分配需 `bkit_exec` 或界面。
- 没有打包效率查询；用 `bkit_query what=uv_quality` 看岛数、UV 面积与重叠，效率需人工估算。
- 没有 trim sheet 专用工具；用 `uv.project_from_view` / `uv.transform` 手工排。

## UV 与烘焙（移植自 InfHeartOS uv-and-texture-baking）

UV 替换与贴图输出是潜在破坏性操作：先检查现有数据，确认交付物。

- 交付物：目标对象、目标引擎、贴图类型、分辨率、位深、色彩空间、UV 集、tile/UDIM 策略、输出位置
- 高模到低模烘焙：源/目标对象、是否提供 cage
- 覆盖现有 UV 或图片文件前先问
- 检查前提：对象缩放、变换、拓扑、法线、修改器、材质槽、现有 UV 图、图片节点、共享网格数据
- 检测镜像/重叠 UV 是否有意；保留 lightmap、decal、导出专用 UV 集
- 接缝放在几何自然分离处、可见性低处、材质边界；减少扭曲但不过度碎片化
