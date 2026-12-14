---
name: surface-output
description: UV 展开、灯光、渲染与导出：接缝/打包/texel 密度、三点布光/色温/HDRI、引擎与采样/色彩管理/转台、导出格式与检查；匹配「UV」「展UV」「贴图」「灯光」「渲染」「出图」「导出」「FBX」「glTF」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 贴图与输出（UV / 灯光 / 渲染 / 导出）

## 什么时候用

拓扑锁定后要展 UV、要布光出图、要交付导出。材质本身见 `material-authoring`。

## 一、UV

### 流程

```text
规划 → 标接缝 → 展开 → 查 texel 密度 → 打包
    → 镜像/重叠决定 → 光照图 UV（需要才做）→ 验收
```

bkit 动词：`uv.mark_seam` / `uv.clear_seam` / `uv.unwrap {method, margin}` / `uv.pack {margin, rotate}` / `uv.transform` / `uv.project_from_view {axis}` / `uv.create` / `uv.set_active` / `uv.list`。

### 接缝位置

放：后脑勺、脊柱中线、手臂内侧、腿内侧、下巴底下、物体底部、硬表面结构缝、衣物遮挡处。
不放：正面脸、主要可见面、形变关节中心（挪到附近隐藏处）。

### Texel 密度

`Texel Density = 纹理分辨率 / UV 岛在 UV 空间的尺寸`。同一资产的可见面密度要一致：

| 档位 | 目标 px/m |
| --- | --- |
| 主角 | 512–1024 |
| 标准 | 256–512 |
| 背景 | 128–256 |

### 展开方法

| 方法 | 什么时候用 |
| --- | --- |
| Smart UV Project | 只适合快速白模 UV |
| Follow Active Quads | 条带（道路、四肢） |
| Cube Project | 方盒硬表面 |
| Lightmap Pack | 光照图通道 |
| 手动接缝 + Unwrap | 生产默认 |

### 打包与镜像

- 边距 0.002–0.01 UV 单位（引擎而定）
- 旋转岛提高利用率；按材质分组，相关岛靠近
- 对称角色可镜像省空间；引擎要求独立烘焙时稍微错开
- 打包利用率目标 > 75%

### 光照图 UV 与模块化图集

- 光照图通道：不重叠、边距更大（0.02+）、单独打包
- 模块化套件共享一张图集（2048/4096），按模块分配区域，装饰条做重复细节

### UV 验收

- 无意外重叠（镜像除外）
- 可见面密度一致
- 接缝藏在看不到的地方
- 岛在 0–1 内（或已分配 UDIM）
- **岛重叠率、texel 密度**：`bkit_query what=uv_quality {uv_layer, resolution}` 返回 `islands`、`texel_density`（min/max/mean）与 `overlaps`（重叠面对数、样例）。共边不算重叠；镜像等故意重叠要人工判断

## 二、灯光

### 流程

```text
定方向 → 主光 → 补光/轮廓光 → 点缀 → 环境 → 体积光 → 出图验收
```

bkit 动词：`light.create {type, energy, color, location}`、`light.set`、`light.remove`、`world.create` / `world.set`。

### 三点布光

| 灯 | 作用 | 位置 |
| --- | --- | --- |
| 主光 | 主要照明 | 上方 45°，侧 30° |
| 补光 | 提亮阴影 | 主光对面，1/2–1/4 强度 |
| 轮廓光 | 分离主体 | 主体后上方 |

### 灯类型与色温

| 类型 | 用途 |
| --- | --- |
| Sun | 室外方向光 |
| Area | 柔光箱、窗户 |
| Spot | 手电、舞台、恐怖 |
| Point | 灯泡、发光填充 |

色温参考：烛光 1800K 橙、钨丝 3200K 暖白、日光 5500K 中性、阴天 6500K 冷白、月光 8000K+ 蓝。

### HDRI 与体积光

- HDRI 选对氛围，旋转把最亮处当主光，强度 0.5–2.0，再用面光补主体分离
- 体积光：世界 Volume Scatter，密度 0.01–0.1，各向异性 0.3–0.8 出光柱
- 恐怖：高对比、深阴影、单一光源、闪烁、体积雾，别平光

## 三、渲染

bkit 动词：`render.set`（引擎/分辨率/采样/输出路径）、`render.still` / `render.animation` / `render.status` / `render.cancel`；`bkit_see` 是相机渲染出图（width/height/engine/samples/path/camera）。

### 引擎与采样

| 引擎 | 什么时候用 |
| --- | --- |
| Cycles | 最终品质、写实、作品集 |
| Eevee | 实时预览、风格化、游戏 look dev |

| 设置 | 预览 | 成品 |
| --- | --- | --- |
| 采样 | 64–128 | 512–2048 |
| 降噪 | OpenImageDenoise | OpenImageDenoise |
| 最大反弹 | 8 | 12 |

### 相机与转台

- 焦距：35mm 环境、85mm 特写、24mm 广角恐怖
- 构图：三分法、引导线；景深对焦主体
- 转台：相机 3/4 高度 45°，空物体在原点转 360°（120 帧），三点布光，1280×1280

### 色彩管理

AgX（Blender 4+），Look 选 Medium Contrast 或 High Contrast；曝光在合成里调，别把灯打爆。

### 参考图验证

先对相机角度，再对明度；对比用 `bkit_see` 或 `ui.screenshot`。预览卡顿：EEVEE + 低采样 + 关运动模糊。

## 四、导出

bkit 动词：`io.export {format, path}`、`io.import {format, path, axis_forward, axis_up, apply_rotation}`。

### 导出前门禁

- 网格质量查过：`bkit_query what=mesh_quality`
- 尺度/原点/应用缩放：`transform.apply scale`
- 材质槽无空槽、命名规范
- 装配关系查过：`bkit_verify ground_gap / surface_overlap / surface_relation`

### 格式选择

| 格式 | 适合 |
| --- | --- |
| FBX | Unreal、Unity（旧）、带动画 |
| GLTF/GLB | Web、Godot、现代 Unity |
| OBJ | 静态网格交换 |
| STL | 3D 打印 |

**bkit 的 io.export 只支持 obj / fbx / gltf / stl 四种，参数只有 format 和 path**（没有轴向/缩放/动画开关）。需要特定 FBX 轴向、嵌入贴图、动画导出时，用 `operator.call` 调 Blender 导出操作或脚本——先查 `bkit_catalog io export`。

### 导出后验证

| 检查 | 方法 |
| --- | --- |
| 尺度 | 在目标程序里量已知尺寸 |
| 原点 | 落地/握点是否对 |
| 朝向 | 对照目标引擎坐标系 |
| 法线 | 目标程序里看着色 |
| 材质 | 槽数和贴图路径 |
| 动画 | 目标程序里播一遍 |
| 碰撞 | 单独导入 COL_ 网格 |

UE 注意：1 Blender 单位导出后可能变 1cm 的 100 倍，按项目确认缩放；Unity 常用 GLTF；Godot 默认 +Y 向上。

## 判据

- UV 列表有目标层，`bkit_query` 能读
- 渲染图：`bkit_see` 出图对照参考
- 导出：`io.export` 返回 bytes > 0，目标程序能打开
- LOD：`meshx.lod {levels:3}` 生成 `<名字>_LOD1..n`（ratio 默认 0.5/0.25/0.125，可用 `ratios` 覆盖）
- 碰撞代理：`meshx.collision_proxy {mode:"HULL"|"DECIMATE", ratio:0.2}` 生成 `<名字>_COL`，放进 `COL_Collision`
- 不能查的（引擎导入等）标明「需脚本/人工/目标引擎」

## 禁止

- 拿 Smart UV Project 当最终 UV
- 接缝划在正面可见面
- 平光打亮所有阴影
- 曝光靠打爆灯光
- 没验证就宣布导出成功
