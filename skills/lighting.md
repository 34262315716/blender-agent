---
name: lighting
description: 灯光：三点布光、HDRI、恐怖氛围灯、体积光、轮廓光、色温与情绪；匹配「灯光」「lighting」「布光」「三点光」「HDRI」「体积光」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 灯光（Lighting）

用光引导注意力、支撑美术方向。

## 什么时候用

- 场景 look development
- 影视渲染与作品集镜头
- 恐怖氛围布置
- 游戏灯光白模（烘焙或动态）
- HDRI 环境设置

## 流程

```text
美术方向 → 主光 → 补光/轮廓光 → 点缀 → 环境
    → 体积光 → 调色前准备 → 验证渲染
```

bkit 动词：`light.create {type, energy, color, location}` / `light.set {energy, color, ...}` / `light.remove`；世界用 `world.create` / `world.set {color, strength}` / `world.activate`；相机用 `camera.create` / `camera.set`；出图用 `bkit_see`。

## 三点布光

| 灯 | 作用 | 典型设置 |
| --- | --- | --- |
| 主光 Key | 主照明 | 上方 45°、侧面 30° |
| 补光 Fill | 柔化阴影 | 主光对面，1/2–1/4 强度 |
| 轮廓光 Rim | 主体分离 | 主体后方，亮边缘 |

命名：`LGT_Key_Main`、`LGT_Fill_Soft`、`LGT_Rim_Back`

## 灯光类型

| 类型 | 用途 |
| --- | --- |
| Sun | 户外定向光 |
| Area | 柔光摄影棚、窗户 |
| Spot | 手电、舞台、恐怖 |
| Point | 灯泡、发光补光 |

## 色温

| 氛围 | 开尔文 | RGB 近似 |
| --- | --- | --- |
| 烛光/暖 | 1800K | 橙 |
| 钨丝灯 | 3200K | 暖白 |
| 日光 | 5500K | 中性白 |
| 阴天 | 6500K | 冷白 |
| 月光 | 8000K+ | 蓝 |

恐怖：室内暖钨丝 + 室外冷月光混用。

## HDRI 流程

```text
1. 选匹配情绪的 HDRI（恐怖用阴天，主角用晴天）
2. 旋转 HDRI，让最亮区域当主光
3. 调强度（典型 0.5–2.0）
4. 用面光补主体分离
5. 如果背景用纯色/雾，把 HDRI 隐藏在背景里
```

## 恐怖灯光

- 高对比、深阴影
- 单一光源动机（一个可见灯具）
- 强度加噪波修改器做闪烁
- 体积雾做光柱
- 避免平坦均匀照明

## 体积光

```text
世界着色器 → Volume Scatter
灯光 → 开启体积贡献
密度：0.01–0.1（轻微到浓雾）
各向异性：0.3–0.8 做可见光柱
```

## 游戏 vs 影视

| 方面 | 游戏 | 影视 |
| --- | --- | --- |
| 灯数量 | 尽量少（性能） | 不限 |
| 烘焙 | 常用光照图 | 路径追踪 |
| 动态 | 实时阴影 | 光线追踪 |
| 氛围 | 玩法可读性 | 艺术自由 |

## 判据

- 每盏灯都有动机（可见灯具或合理光源）
- 命名符合 `LGT_[角色]_[描述]`
- `bkit_see` 出图检查关键区域可读性
- 灯光集合与几何分开

## 禁止

- 没有方向的平坦环境光
- 恐怖场景过亮
- 忽略色温一致性
- 无目的地放灯
- 情绪场景不考虑体积光

## 缺口与绕行

- HDRI 用 `world.set {hdri: "绝对路径"}` 加载环境纹理并连到 Background；纯色环境用 `world.set {color, strength}`。
- 没有体积雾（Volume Scatter）专用动词；需 `bkit_exec` 或界面。
- 没有灯光闪烁噪波修改器；需 `bkit_exec` 或界面。
- 灯光集合用 `collection.create` / `collection.assign` 组织。
