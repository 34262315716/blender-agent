---
name: unreal-export
description: Unreal 专用导出：FBX 缩放、厘米单位、LOD、UCX 碰撞、Socket、材质与骨骼网格；匹配「Unreal」「UE5」「UE4」「unreal 导出」「UCX」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# Unreal 导出（Unreal Export）

UE 就绪的 FBX，正确的厘米尺度意识，UCX 碰撞，LOD 与 Socket 命名。

## 什么时候用

- 静态网格或骨骼网格导出到 Unreal
- UCX/UCLX 碰撞导出
- LOD 链导入
- 玩法用 Socket / 轴心设置

## 导出前

1. `asset-optimization` 通过
2. 需要 LOD0–N 时跑 `lod-pipeline`
3. 需要 UCX 网格时跑 `collision-proxy`
4. 应用缩放；轴心放在预期 UE 原点

## 缩放备注

Unreal 以厘米为单位。常见做法：
- Blender 里按米建模，导出 FBX 时按项目管线做单位换算 / 0.01 意识
- 或按项目文档的尺度工作，用 100cm 参考验证

**导入后始终量一条已知边。**

## FBX 默认（静态）

```text
Selected Objects
Apply Scalings: FBX All
Forward: -Z Forward
Up: Y Up
Mesh: ON
Smoothing: Face
```

## UE 命名

| 类型 | 模式 |
| --- | --- |
| 静态网格 | `SM_Name` |
| 骨骼网格 | `SK_Name` |
| 骨架 | `SKEL_Name` |
| LOD | `SM_Name_LOD0` … |
| 碰撞 | `UCX_SM_Name_01` |
| Socket 空物体 | `SOCKET_Name` |

## 碰撞

- 优先凸包 UCX 部件，而不是复杂网格碰撞
- 支持多个 UCX 网格
- 见 `collision-proxy`

## 骨骼

- 需要时按 UE Mannequin 比例
- 根骨骼；不要留 Blender 的形变残留
- 需要时导出 Morph Target（形态键）

## 在 Unreal 里验证

- [ ] 尺度（门约 200cm，角色约 180cm）
- [ ] 碰撞线框
- [ ] LOD 自动识别
- [ ] 材质/贴图采样
- [ ] Socket 变换

## 判据

- `io.export {format:"fbx", path}` 成功
- 导出前验证通过
- 碰撞前缀 `UCX_`
- 目标引擎实际导入测试

## 禁止

- 物理 Actor 没有碰撞计划就导出
- 混用单位系统不记录

## 缺口与绕行

- bkit 的 `io.export` 没有 UE 专用 FBX 选项（Apply Scalings、Forward/Up 等）；用 `bkit_exec` 或界面设置。
- 没有 UCX/UCLX 命名动词；用 `object.rename`。
- 没有 UE 导入验证；需在 Unreal 编辑器里测试。
- 没有 Socket 空物体专用动词；用 `object.create {type:"EMPTY"}` + 命名。
