---
name: godot-export
description: Godot 专用导出：GLTF/GLB 优先、缩放、材质、动画片段、碰撞形状；匹配「Godot」「godot 导出」「GLB」「GLTF」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# Godot 导出（Godot Export）

GLTF/GLB 优先，干净的节点，Godot 友好的材质与动画。

## 什么时候用

- 网格/动画交付到 Godot 4.x
- GLB 单文件道具与角色
- 简单碰撞伴随网格

## 导出前

1. `asset-optimization` 通过
2. 应用变换；Y-up 友好层级
3. 材质兼容 metallic-roughness

## 格式

| 情况 | 格式 |
| --- | --- |
| 默认 | GLB |
| 需要可编辑旁置贴图 | GLTF 分离 |

## 设置

```text
Format: GLB
+Y Up
Apply Modifiers: ON（定稿时）
Animation: 需要时包含
```

## 层级

- 根空物体或按场景根命名的对象
- 避免无用的深层空物体
- 碰撞网格清晰命名 `COL_` / `UCX_` 风格

## 材质

- Principled BSDF → GLTF PBR
- 打包图片或保持相对路径一致
- 只在需要处用自发光

## 动画

- NLA 或 Action 导出为 clip
- Action 命名 `AN_[Clip]`
- 用根运动时写文档

## 在 Godot 里验证

- [ ] 尺度
- [ ] 导入材质
- [ ] 动画库
- [ ] 碰撞形状

## 判据

- `io.export {format:"gltf", path}` 成功
- 导出前验证通过
- 目标引擎实际导入测试

## 禁止

- 依赖只在 Blender 里生效、不会导出的着色器节点

## 缺口与绕行

- bkit 的 `io.export {format:"gltf"}` 输出 glTF；GLB 二进制需 `bkit_exec` 或界面设置。
- 没有动画 clip 导出选项；用 `bkit_exec` 或界面。
- 没有 Godot 导入验证；需在 Godot 编辑器里测试。
