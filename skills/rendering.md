---
name: rendering
description: 渲染：引擎选择、相机设置、采样、渲染通道、色彩管理、转台与参考图匹配；匹配「渲染」「render」「引擎」「采样」「转台」「色彩管理」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 渲染（Rendering）

引擎匹配项目风格，色彩管理先设，参考图要对比。

## 什么时候用

- 出最终图或作品集镜头
- 转台验证
- 参考图匹配
- 多通道合成前

## 流程

```text
引擎选择 → 相机 → 采样/降噪 → 色彩管理 → 测试渲染 → 最终渲染 → 对比参考
```

bkit 动词：`scene.set {engine, resolution_x, resolution_y, resolution_percentage, samples, filepath}`；相机 `camera.create` / `camera.set`；出图 `bkit_see {width, height, camera, engine, samples, path, object}`；渲染队列 `render.set` / `render.still` / `render.animation` / `render.status` / `render.cancel`。

## 渲染通道

| 通道 | 用途 |
| --- | --- |
| Combined | 最终合成 |
| Diffuse Direct/Indirect | 重新打光 |
| Glossy | 反射控制 |
| Normal | 合成特效 |
| AO | 接触阴影增强 |
| Z (Depth) | 景深、雾 |
| Cryptomatte | 对象遮罩 |
| Emission | 屏幕发光 |

## 色彩管理

```text
View Transform: AgX（Blender 4+）或 Filmic
Look: Medium Contrast（默认）或 High Contrast（戏剧化）
Exposure: 在合成里调，不要靠爆灯
```

## 渲染优化

- 用渲染区域做测试裁切
- Cycles 自适应采样
- 渲染层里关闭看不到的对象
- 有 GPU 时默认 GPU 渲染
- 动画序列用持久化数据

## 转台模板

```text
1. CAM_Turntable 在 3/4 高度、45° 角
2. 空物体在资产原点 → 旋转动画 0–360°（120 帧）
3. 三点布光
4. 渲染 1280×1280 或项目指定分辨率
5. 输出 PNG 序列或 MP4
```

## 参考图匹配

| 设置 | 参考匹配 |
| --- | --- |
| 主相机 | 调色前先匹配参考角度 |
| AgX Look | 默认 Base Contrast；参考图对比强用 High Contrast |
| Exposure | 典型 0.15–0.45；外壳要能读出，不要过曝 |
| 预览 | EEVEE，关运动模糊，`taa_samples` 1–8 |
| 最终静帧 | 用主相机 `CAM_*` 渲染，与参考对比 |

## 判据

- `bkit_see` 出图与参考图对比
- 分辨率、采样、引擎符合项目要求
- 色彩管理已设置（sRGB vs Linear）
- 相机在集合里组织好

## 禁止

- 没做采样测试就最终渲染
- 忽略色彩管理
- 无目的地渲染超高分辨率
- 计划合成却跳过渲染通道
- 实时游戏预览用 Cycles

## 缺口与绕行

- 渲染通道用 `render.set {passes: [diffuse, glossy, normal, z, ao]}`（也支持 volume 等）。
- 色彩管理用 `scene.set {view_transform, look, exposure, gamma}`；文件格式用 `render.set {file_format}`。
- 降噪用 `render.set {denoising: true}`（Cycles）。
- 没有转台动画的专用动词；用 `animation.keyframe` + `render.animation`。

## 渲染排障（移植自 InfHeartOS render-troubleshooting）

先诊断再调参，一次只改一个原因类别，保留用户想要的观感。

- 记录症状：引擎、Blender 版本、帧、相机、分辨率、设备、输出格式、错误原文；区分渲染失败 / 图像错误 / 耗时过长 / 内存过大
- 检查状态：active camera、scene/view layer、对象与集合 render visibility、灯光、world、compositor、sequencer、render border、输出路径、色彩管理
- 降成本不降含义：低分辨率/低采样复现，保持同一引擎、相机、view layer、材质路径与相关效果；不要为了消症状换引擎或重建材质
- 一次一个假设，验证后记录

工具：`bkit_query`（scene.list / object.get）、`bkit_see`、`render.status`、`scene.set`。
