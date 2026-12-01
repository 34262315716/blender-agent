---
name: assembly
description: 多零件拼完后查穿插、浮空、错位；匹配「装配」「拼起来」「检查一下」「有没有穿模」
tools: bkit_query bkit_edit bkit_verify bkit_see
---
# 装配检查（assembly）

## 什么时候用

多个零件拼在一起之后，检查有没有穿插、浮空、错位。

## 步骤

1. `bkit_query scene.list` 列出全部对象，确认没有遗漏
2. `bkit_verify` 查每个对象的 location 和 dimension，和计划比对
3. `bkit_see` 多角度看（改相机位置再渲）：正面、侧面、顶面
4. 发现穿插：`transform.set` 移开，或者改尺寸
5. 发现浮空：`bkit_verify` 查 z 值，应该等于支撑面的高度

## 判据

- 所有对象 `dimensions` 与计划一致
- 所有对象 `location.z` 与支撑面一致（浮空/沉底都算错）
- 多角度渲图里看不出穿插

## 禁止

- **不要只从一个角度看**：工坊教训，正面看着没问题，侧面可能插进去 5cm
- **不要用 AABB 重叠判断穿插**：包围盒重叠不代表真穿插，要用截图确认