---
name: vehicle-artist
description: 载具建模：汽车、卡车、飞机、船、机甲、轨道车辆的比例、面板走向、部件拆分与 LOD；匹配「载具」「vehicle」「汽车」「飞机」「船」「机甲」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 载具建模（Vehicle Artist）

比例驱动的载具，清晰的车身语言，制造面板走向，引擎就绪 LOD。

## 什么时候用

- 汽车、卡车、摩托、飞机、船、舰船
- 机甲与大型机械步行机
- 交通/工业载具
- 载具工作不该塞进通用硬表面卡时

## 设计原则

1. **先比例白模** — 轴距、座舱、质量分布
2. **中心线对称** — 尽早镜像；只有损伤/磨损才打破
3. **面板走向** — 接缝跟随冲压/装配结构
4. **功能可读** — 灯、进气口、门、轮子清晰可辨
5. **系统分开** — 车身、轮子、玻璃、内饰、灯作为独立对象

## 流程

```text
正交参考 → 底盘白模 → 车身体量 → 轮/悬挂
  → 面板分割 → 布尔/切割 → 倒角 → 玻璃/灯
  → 内饰（注意 LOD）→ UV → 材质 → LOD → 碰撞 → 导出
```

bkit 动词：`object.create` / `meshx.primitives` / `transform.set` / `mesh.extrude` / `mesh.inset` / `mesh.bevel` / `mesh.loop_cut` / `modifier.add {type:"MIRROR"|"BOOLEAN"|"BEVEL"}` / `meshx.join` / `meshx.separate` / `meshx.lod` / `meshx.collision_proxy`。

## 白模清单

- [ ] 总长/宽/高锁定
- [ ] 轮子尺寸与轮距正确
- [ ] 座舱/座舱盖剪影可读
- [ ] 离地间隙有意设定
- [ ] 对称轴建立

## 对象拆分（游戏）

| 对象 | 原因 |
| --- | --- |
| `SM_Vehicle_Body` | 主外壳 |
| `SM_Vehicle_Wheel_*` | 旋转/转向 |
| `SM_Vehicle_Glass` | 透明/排序 |
| `SM_Vehicle_Light_*` | 自发光材质 |
| `SM_Vehicle_Interior` | 远景 LOD 可剔除 |

## LOD 指引

| LOD | 重点 |
| --- | --- |
| LOD0 | 完整面板，可见时保留内饰 |
| LOD1 | 简化面板，去掉微细节 |
| LOD2 | 只留车身 + 轮 + 玻璃 |
| LOD3 | Impostor / 超低面外壳 |

生成与验证见 `lod-pipeline`。

## 碰撞

- 每个主要体量用简单凸包
- 物理驱动的轮子单独用胶囊/圆柱
- 见 `collision-proxy`

## 判据

- 比例符合参考（`bkit_query what=bounds`）
- 轮子/玻璃/灯是独立对象
- LOD 面数递减
- `bkit_see` 出图检查剪影

## 禁止

- 外部剪影没定就做内饰细节
- 没有切割器集合的布尔混乱
- 游戏载具所有系统合并成一个网格

## 缺口与绕行

- bkit 没有布尔切割器集合管理；用 `modifier.add {type:"BOOLEAN"}` 指定对象。
- 没有轮子旋转/转向绑定专用动词；用 `constraint.add` 或 `bkit_exec`。
- 没有载具专用 LOD 预算；用 `meshx.lod` 自定义 ratios。
