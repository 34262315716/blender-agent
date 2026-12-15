---
name: export-pipeline
description: 导出管线：FBX/GLTF/OBJ/USD/Alembic、缩放、轴心、法线、材质、动画、碰撞验证、批量导出与交付文档；匹配「导出」「export」「FBX」「GLTF」「USD」「交付」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 导出管线（Export Pipeline）

导出前验证通过，缩放、轴心、轴向、数据都正确。

## 什么时候用

- 最终资产交付
- 引擎导入准备
- 动画/绑定导出
- 模块化套件批量导出

## 流程

```text
验证通过 → 导出设置 → 测试导出 → 引擎验证
    → 修复问题 → 最终导出 → 交付文档
```

bkit 动词：`io.export {format, path}` / `io.import {format, path, axis_forward, axis_up, apply_rotation}`；格式支持 `fbx`、`gltf`、`obj`、`stl`；导出前用 `bkit_verify` 检查。

## 导出前检查

**必须**：资产优化验证通过才能导出。

## 格式选择

| 格式 | 适合 |
| --- | --- |
| FBX | Unreal、Unity（旧版）、动画 |
| GLTF/GLB | Web、Godot、现代 Unity |
| OBJ | 静态网格交换（无绑定） |
| USD | 管线、VFX、多资产 |
| Alembic | VFX 缓存、雕刻动画 |

## FBX 设置（游戏默认）

```text
Scale: 1.0
Apply Scalings: FBX All
Forward: -Z Forward
Up: Y Up
Apply Unit: ON
Mesh: ON
Armature: ON (if rigged)
```

## 导出后检查

| 检查 | 方法 |
| --- | --- |
| 缩放 | 在引擎里量已知尺寸 |
| 轴心 | 检查落地/握持点 |
| 前向轴 | 对比引擎约定 |
| 法线 | 在引擎里看着色 |
| 材质 | 检查槽位数量与贴图 |
| 动画 | 在引擎里播动作 |
| 碰撞 | 单独导入 COL_ 网格 |

## 引擎备注

### Unreal Engine
- 1.0 = 1cm（确认项目；可能需要 0.01 导出缩放）
- 导入法线和切线
- 碰撞网格单独导入
- 自动 LOD 命名：`SM_Asset_LOD0`

### Unity
- 1.0 通常正确
- 现代管线优先 GLTF
- 角色用 Humanoid rig 映射

### Godot
- 优先 GLTF/GLB
- 默认 +Y 向上

## 碰撞导出

```text
1. 渲染网格与碰撞分开导出
2. 碰撞：简单凸包或盒子
3. 命名：SM_Asset_COL
4. 碰撞网格不带材质
5. 导出前应用变换
```

## 动画导出

- 每个导出文件一个 Action（或记录动作列表）
- 采样率默认 30fps
- 导出前烘焙约束
- 骨架 + 蒙皮网格放同一文件
- 绑定不要有未应用缩放

## 批量导出（模块化套件）

```text
1. 选择 COL_Export 集合
2. 按模块导出或按项目规格合并图集
3. 每类模块保持一致的轴心
4. 把网格吸附点写进 README
```

## 交付文档模板

```markdown
## Export Package: [资产名]

**Format:** FBX / GLTF
**Scale:** 1 Blender unit = 1 meter
**Forward:** -Y / +X（记录实际值）
**Files:**
- SM_Asset.fbx
- T_Asset_BC.png, T_Asset_N.png, ...

**Import Notes:**
- [引擎特定步骤]

**Validation:** PASS — [日期]
```

## 判据

- `io.export` 返回成功且文件存在
- 导出前 `bkit_verify` 通过
- 缩放/轴心/轴向符合目标引擎约定
- 交付文档记录格式、缩放、轴向

## 禁止

- 带未应用缩放导出
- 没验证就导出
- 碰撞和渲染网格混在一起且无文档
- 假设默认 FBX 设置对所有引擎都对
- 不测试引擎结果就导出全部修改器

## 缺口与绕行

- `io.export` 支持 `obj`、`fbx`、`gltf`、`stl`、`usd`、`alembic`；`options` 透传导出器参数，`objects` 只导出指定对象。
- FBX 选项用 `io.export {options: {...}}` 透传（如 `apply_scale_options`、`axis_forward`、`axis_up`）。
- 没有引擎导入验证；需要目标引擎实际导入。
- 没有批量导出集合的专用动词；用 `collection.assign` 组织后逐个导出。
