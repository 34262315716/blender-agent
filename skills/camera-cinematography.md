---
name: camera-cinematography
description: 影视相机：构图、镜头、焦距、运镜、景深、镜头语言；匹配「相机」「camera」「镜头」「焦距」「构图」「运镜」「景深」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 影视相机（Camera Cinematography）

有意图的构图，镜头语言，有动机的运镜，镜头就绪的相机。

## 什么时候用

- 有目的的影视静帧与转台
- 动画运镜（推拉、升降、环绕、手持）
- 匹配参考相机/镜头感
- lookdev 与作品集的镜头布局

## 流程

```text
镜头意图 → 相机 + 目标空物体 → 镜头/视场 → 构图
  → 对焦/景深 → 运镜（动画时）→ 视口检查 → 渲染/合成
```

bkit 动词：`camera.create {lens, location, rotation}` / `camera.set {lens, location, rotation_euler, active}` / `camera.remove`；动画用 `animation.keyframe {data_path, frame, value}`；出图用 `bkit_see {camera, width, height}`。

## 命名

- `CAM_[镜头]_[角度]`
- `EMPTY_CamTarget_[镜头]`
- 集合：`COL_Cameras`

## 镜头指引

| 感觉 | 焦距（全画幅等效） | 备注 |
| --- | --- | --- |
| 广角定场 | 18–28mm | 有畸变；注意边缘 |
| 叙事/产品 | 35–50mm | 自然 |
| 人像/主角 | 85–135mm | 压缩感 |
| 长焦戏剧 | 150mm+ | 空间扁平 |

传感器适配和分辨率影响视场——有意设置相机传感器。

## 构图清单

- [ ] 主体剪影可读
- [ ] 头顶/视线留白有意
- [ ] 地平线水平（除非有动机）
- [ ] 前景/中景/背景层次
- [ ] 避免边缘切线合并

## 运镜

| 运镜 | 用途 |
| --- | --- |
| 环绕 | 产品/角色展示 |
| 推近 | 揭示/紧张 |
| 升降 | 尺度/定场 |
| 手持噪波 | 纪录片/恐怖不安 |
| 固定机位 | 建筑可视化/产品纯净感 |

动画相机 + 目标空物体；优先慢速缓入缓出。

## 景深

- 对焦在主体空物体
- F 值按风格：主角浅景深，环境更深
- Eevee 预览；需要时 Cycles 最终

## 判据

- 相机和目标有命名
- 画幅比例匹配交付
- 运镜开始/中间/结束构图都检查
- `bkit_see` 出图检查

## 禁止

- 没有意图就每个镜头都用 50mm
- 没有动机就疯狂动画视场
- 关键剪影裁出画面

## 缺口与绕行

- 相机支持 `lens`、`sensor_width`、`sensor_fit`、`shift_x`、`shift_y`、`dof`、`focus_distance`、`aperture_fstop`。
- 没有相机目标约束（Track To）专用动词；用 `constraint.add` 或 `bkit_exec`。
- 传感器/画幅用 `camera.set {sensor_width, sensor_fit}`；移轴用 `shift_x`/`shift_y`。
- 没有手持噪波修改器动词；用 `bkit_exec` 或界面。
