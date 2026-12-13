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
4. 在同一请求中加入 `surface_overlap`。若有相交，结合 `samples` 和 `bkit_see` 确认位置，调整后重新测量。面索引来自求值网格，不能直接套用到原网格。
5. 保存后在独立进程重开文件，复查相同的零件对和间隙。

```json
{"checks":[
  {"kind":"ground_gap","target":"Foot","plane_z":0.75,"expected":0.0005,"tolerance":0.00005},
  {"kind":"surface_overlap","target":"Foot","other":"TableTop"}
]}
```

## 判据

- 所有对象 `dimensions` 与计划一致
- `ground_gap` 的 `actual` 为最低点减基准面高度，`delta` 的绝对值应落在指定容差内
- 要求分离的零件对 `surface_overlap` 返回 `actual=false`，并核对没有整体包裹或悬空的情况

## 禁止

- **不要只从一个角度看**：工坊教训，正面看着没问题，侧面可能插进去 5cm
- **不要用 AABB 重叠判断穿插**。表面检查也无法排除完全包含，水平高度检查无法确认支撑范围。斜面、空腔和 `E_LIMIT` 需另行核对。
