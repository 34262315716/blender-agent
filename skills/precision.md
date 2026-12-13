---
name: precision
description: 白模摆好后按真实尺寸做细节；匹配「倒角」「开孔」「壁厚」「精确」「按尺寸」
tools: bkit_query bkit_edit bkit_verify bkit_see
---
# 精确建模（precision）

## 什么时候用

白模已经摆好，现在要按真实尺寸做细节：倒角、开洞、壁厚、装配间隙。

## 输入

- 明确的关键尺寸（用户给的数字优先，其次是从图里量出来的）
- 容差要求（没说的话默认 1mm）

## 步骤

1. **一次一个操作**：每个 `bkit_edit` 只改一个对象的一个动词。改完立刻 `bkit_query` 读回确认
2. **先改尺寸再加细节**：尺寸对了才加倒角/开洞，否则细节白做
3. **倒角用 modifier，不直接改网格**：`modifier.add` + `BEVEL` 是非破坏的，能改参数；`mesh.bevel` 是不可逆的
4. **开洞用布尔**：`modifier.add` + `BOOLEAN`，事后可以关掉检查原形
5. **每次改完 `bkit_see` 渲一帧**：光看数字看不出形状对不对

## 判据

- 关键尺寸用 `bkit_verify` 复测，差值在容差内
- 倒角/布尔之后 `bkit_query object.modifiers` 能读回，说明是非破坏的
- 用 `bkit_verify` 的 `surface_overlap` 检查零件对，`ground_gap` 检查水平基准面间隙。测 0.5 毫米时明确给出更小的容差，再用 `bkit_see` 检查破面

## 禁止

- **不要在精细阶段用 `mesh.*` 批量改**：bmesh 改完就回不去了，先用修改器
- **不要一次调多个参数**：一次一个属性，错了才知道是哪个
- **不要信目测**：工坊实测过，31 个物件目测「看着还行」，实际 47 处相交
