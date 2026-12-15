---
name: archviz
description: 建筑可视化：室内外效果图、真实尺度、相机构图、PBR 材质、静帧/动画交付；匹配「建筑可视化」「archviz」「效果图」「室内」「室外」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 建筑可视化（Archviz）

真实尺度的建筑，干净的相机，可信的材质，交付静帧。

## 什么时候用

- 室内/室外建筑表现
- 房产风格静帧与简单漫游
- 空间的材质/灯光 lookdev

## 流程

```text
CAD/尺度检查 → 灰模 → 最终建模 → 材质
  → 相机 → 灯光（HDRI + 实用灯）→ 渲染 → 合成
```

bkit 动词：`object.create` / `meshx.primitives` / `transform.set` / `mesh.extrude` / `mesh.inset` / `mesh.bevel` / `material.create` / `shading.principled_set` / `light.create` / `camera.create` / `camera.set` / `scene.set` / `bkit_see`。

## 尺度与建模

- 有规格时精确到毫米–米
- 竖线保持垂直；可见边缘做受控倒角
- 玻璃、框、家具集合分开

## 相机

- 室外需要时用移轴（shift）校正竖线
- 室内常用 24–35mm；避免极端广角（除非有意）
- 见 `camera-cinematography`

## 灯光

- 室外用 HDRI / 窗光
- 实用灯用网格灯
- 柔和全局光；除非风格化，避免游戏式单一硬主光

## 交付

- 高分辨率静帧；可选深度/雾通道用于合成
- 用 `compositing` 做曝光打磨
- 保留分层 EXR 便于修改

## 判据

- 尺度符合真实尺寸（`bkit_query what=bounds`）
- 相机锁定后再做重调色
- 玻璃/IOR 合理
- `bkit_see` 出图检查

## 禁止

- 主角建筑效果图用游戏低模捷径
- 材质过饱和

## 缺口与绕行

- bkit 没有 HDRI 环境纹理动词；用 `world.set` 纯色环境或 `bkit_exec`。
- 没有网格灯（mesh light）专用动词；用 `material.create` 加自发光或 `bkit_exec`。
- 没有分层 EXR 输出动词；用 `bkit_exec` 或界面。
- 没有移轴（shift）相机参数动词；用 `camera.set` 的 `*` 属性或 `bkit_exec`。
