---
name: unity-export
description: Unity 专用导出：缩放、轴向、材质、人形/通用绑定、LOD 与碰撞导入；匹配「Unity」「unity 导出」「humanoid」「Unity FBX」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# Unity 导出（Unity Export）

Unity 就绪的变换、材质、LOD 和碰撞。现代管线优先 GLB/GLTF；旧版/动画用 FBX。

## 什么时候用

- 交付资产到 Unity
- 人形角色导出
- 面向 Prefab 的网格拆分与 LOD

## 导出前

1. `asset-optimization` 通过
2. 需要 LOD 时跑 `lod-pipeline`
3. 需要物理时跑 `collision-proxy`
4. 应用变换；修正轴心

## 推荐格式

| 情况 | 格式 |
| --- | --- |
| 现代静态网格 | GLB |
| 动画/人形 | FBX |
| 简单道具 | GLB 或 FBX |

## 变换默认

```text
Unit: Meters（Unity 1 unit = 1m）
Forward: -Z（Blender）→ 在 Unity 里验证
Scale Factor: 1.0（模型过小/过大时修正）
```

## 材质

- 优先单材质槽匹配 Unity 工作流
- GLTF 用 Metallic-Roughness
- 嵌入贴图或把贴图放 FBX 旁边
- 材质命名统一 `MAT_`

## 角色

- T-pose 或 A-pose 按项目
- 根骨骼在原点；髋部位置正确
- 人形：骨骼命名清晰；测试 Avatar 映射
- 需要时把动画导出为独立 clip

## LOD 与碰撞

- LOD Group 命名：`SM_Name_LOD0..N` 或 Unity LOD Group 网格
- 碰撞：凸包网格或从代理来的 Unity 基本体碰撞
- 用 FBX 约定时见 `collision-proxy` 的 UCX 命名

## 在 Unity 里验证

- [ ] 对比参考立方体量尺度
- [ ] 轴心/Prefab 摆放
- [ ] 法线/切线
- [ ] 材质已指派
- [ ] LOD 切换
- [ ] Animator clip（如有）

## 判据

- `io.export {format:"gltf"|"fbx", path}` 成功
- 导出前验证通过
- 记录缩放因子
- 目标引擎实际导入测试

## 禁止

- 不按项目约定就假设 FBX 设置
- Prefab 里留未使用的高模 LOD

## 缺口与绕行

- bkit 的 `io.export` 只有 `fbx`、`gltf`、`obj`、`stl`，没有 Unity 专用导出选项；用 `bkit_exec` 或界面设置 FBX 参数。
- 没有 Unity 导入验证；需在 Unity 编辑器里测试。
- 没有 Avatar 映射/LOD Group 动词；需 Unity 侧配置。
