---
name: material-authoring
description: 创建和编辑材质与节点树：材质建/赋/删、原理化参数、程序化节点、PBR 数值参考、材质预算；匹配「材质」「上色」「节点」「原理化」「粗糙度」「贴图」
tools: bkit_query bkit_edit bkit_see
---

# 材质制作

## 工具

| 域 | 动词 | 说明 |
| --- | --- | --- |
| `material` | `create`（color/roughness/metallic/alpha）/ `assign` / `clear` / `remove` | 建材质、赋给对象 |
| `shading` | `principled_set` / `texture_link` / `material_slots` / `auto_uv` | 改原理化参数、贴图接 socket |
| `node` | `add` / `link` / `set` / `remove` / `list` | 材质节点树编辑 |
| `texture` | `create` / `load_image` / `set` / `pack` / `list` / `remove` | 程序纹理与图片纹理 |
| `uv` | `unwrap` / `mark_seam` / `pack` / `transform` | 贴图前先把 UV 弄对 |

## 流程

1. `material.create`（target 就是材质名，如 `MAT_Metal_Base`）建一个带颜色的原理化材质
2. `material.assign`（target 是对象名，props.name 是材质名）赋给目标对象，`bkit_query object.get` 确认 slots
3. 要加纹理：`node.add`（如 `ShaderNodeTexNoise`）→ `node.link`（注意：中文界面节点名是「原理化 BSDF」，用 `to_node_type: "BSDF_PRINCIPLED"` 定位）
4. `node.set` 改输入值（Scale、Roughness 这些是 socket，不是节点属性）
5. `bkit_see` 渲一帧看效果

## PBR 数值参考

以下是设计参考，不是硬规则；按项目的美术方向调。

| 材质 | Metallic | Roughness | 备注 |
| --- | --- | --- | --- |
| 抛光金属 | 1.0 | 0.1–0.3 | |
| 拉丝金属 | 1.0 | 0.4–0.6 | 有各向异性更好 |
| 喷漆金属 | 0.0 | 0.3–0.5 | 基础色 = 漆色 |
| 塑料 | 0.0 | 0.3–0.6 | |
| 橡胶 | 0.0 | 0.7–0.9 | |
| 混凝土 | 0.0 | 0.8–0.95 | |
| 原木 | 0.0 | 0.5–0.7 | |
| 玻璃 | 0.0 | 0.0 | 透射 1 |
| 皮肤 | 0.0 | 0.4–0.6 | 次表面 0.1–0.3 |
| 布料 | 0.0 | 0.7–0.9 | Sheen |

## 材质数量预算（游戏资产参考）

| 资产类型 | 材质上限 |
| --- | --- |
| 主角道具 | 3–5 |
| 标准道具 | 1–2 |
| 模块化件 | 1（图集） |
| 角色 | 3–8（身体、衣服、眼睛、头发） |
| 环境模块 | 1–2 |

学校作业或单张渲染不必卡这个，项目有约定听项目。

## 程序化材质思路

- **磨损遮罩**：Noise → ColorRamp → 在干净/磨损色之间混合
- **边缘磨损**：Bevel 节点 → Pointiness 或 AO
- **积灰**：AO 取反 → 乘积灰颜色
- **锈蚀**：Noise 遮罩 → 橙色/棕色覆盖金属

用 bkit 的 `node.add` / `node.link` / `node.set` 搭建，不要用 `bkit_exec`。

## 判据

- `bkit_query object.get` 的 material_slots 里有目标材质
- `node.list` 能看到新加的节点
- 渲染图里颜色/质感符合预期

## 禁止

- 不要用 `bkit_exec` 写节点树：`node.*` 已经覆盖增删连改
- 不要一次改多个 socket：一次一个，改完看渲染

## 材质诊断（移植自 InfHeartOS material-authoring）

- 先确认目标：哪些对象、编辑/复制/替换、渲染引擎、是否需要导出后仍成立
- 从参考图分离观察：基础色、微表面、反射、透射、凹凸、尺度
- 编辑前先读：材质槽、节点图、图片路径、UV、对象缩放、色彩空间、渲染设置
- 中性光下检查材质（不是从当前艺术光下诊断）
- Principled BSDF 优先；只有无法表达的现象才加专用节点
- 基础色是颜色数据；粗糙度/金属度/法线/高度/不透明度/遮罩/打包通道是非颜色数据
- 映射按真实或预期尺度
