---
name: assembly
description: 多零件拼完后查穿插、浮空、错位；匹配「装配」「拼起来」「检查一下」「有没有穿模」
tools: bkit_query bkit_edit bkit_verify bkit_see
---
# 装配检查（assembly）

## 什么时候用

多个零件拼在一起之后，检查有没有穿插、浮空、错位。

## 步骤

1. 用 `bkit_query` 的 `scene.list` 清点对象，按装配关系列出要检查的零件对。
2. 对网格用 `bkit_query {target:"object",what:"bounds",name:"Foot"}`，读取世界空间 `min`、`max`、`size`。最低点为 `min[2]`，原点可能在零件中心。
3. 对水平支撑面，用 `bkit_verify` 检查 `ground_gap`。下面假定一个单位等于一米，底脚应高出台面 0.5 毫米。
4. 用 `surface_relation` 查询表面距离、相交、包含和指定方向上的支撑估计；开网格的包含结果可能是 `null`。支撑估计不代表物体稳定。需要定位相交面时再用 `surface_overlap` 的样本和 `bkit_see` 确认；求值网格的面索引不能直接套用到原网格。
5. 保存后在独立进程重开文件，复查相同的零件对和间隙。

```json
{"checks":[
  {"kind":"ground_gap","target":"Foot","plane_z":0.75,"expected":0.0005,"tolerance":0.00005},
  {"kind":"surface_relation","target":"Foot","other":"TableTop",
   "direction":[0,0,-1],"support_tolerance":0.001,
   "expected":{"surface_distance":0.0005,"supported":true}}
]}
```

## 判据

- 所有对象 `dimensions` 与计划一致
- `ground_gap` 的 `actual` 为最低点减基准面高度，`delta` 的绝对值应落在指定容差内
- 要求分离的零件对 `surface_relation` 返回 `intersects=false`；距离、包含和支撑估计也要符合装配目标

## 禁止

- **不要只从一个角度看**：工坊教训，正面看着没问题，侧面可能插进去 5cm
- **不要用 AABB 重叠判断穿插**。`surface_relation` 会检查包含，但开网格无法判定包含；水平高度检查无法确认支撑范围。斜面、空腔和 `E_LIMIT` 需另行核对。
