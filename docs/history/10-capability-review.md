# 从建模任务核对能力缺口 · 2026-12-13

基线为 `main` 的 `f22338b`。在 Blender 5.3.0 加载 `domains.DOMAINS` 和 `commands.CHECKS`，得到 41 个域、244 组域与动词、6 类验收判据。对照了 `skills/`、场景装配命令集、质量评审角色和白模流程。下表按 Agent 实际完成任务时遇到的障碍排序，范围限于本仓库的结构化命令。

## 第一批优先补装配验收（已完成 2026-12-13）

| 基线中的问题 | 需要的能力 | 可验证的结果 | 状态 |
| --- | --- | --- | --- |
| `object.get` 返回对象位置和尺寸。原点偏移、父级缩放或旋转后，无法直接确定最低点 | 读取求值网格的世界空间边界 | 用同一网格加父级和阵列，返回的最小值、最大值和中心包含所有可见副本的几何 | ✅ `bkit_query target=object what=bounds` |
| 装配卡用原点 Z 判断落地。一个高 2 单位的居中方块在地面上时，原点 Z 应为 1 | 计算网格最低点到水平基准面的有符号间隙 | 分辨浮空、沉底和给定公差内的目标间隙 | ✅ `bkit_verify kind=ground_gap` |
| `bkit_see` 难以发现被遮挡的穿插，两个包围盒重叠也无法说明表面相交 | 对指定网格对做世界空间 BVH 检测 | 返回相交面索引对数和样例。对包围盒重叠但表面分离的物体返回零 | ✅ `bkit_verify kind=surface_overlap` |

这三项共用一次请求内的求值几何。先支持指定对象对，便于区分需要检查的零件和设计上允许相交的部分。实现与真机回归见 [装配测量](../tools/07-tools.md#装配测量) 和 `tests/blender_assembly_check.py`。

## 后续缺口

| 优先级 | 任务与证据 | 建议的验收方式 | 状态 |
| --- | --- | --- | --- |
| 高 | **按位置选顶点**。角色卡要求按 X 删除半边；查询必须区分编辑索引与修改器求值后的索引 | 原网格与求值结果分别标记坐标空间、来源和可编辑性；筛选分页无重漏 | ✅ `bkit_query what=vertices` |
| 高 | **检查网格质量**。焊接和重算法线之后还需要统一的缺陷查询 | 封闭面、开口面、非流形边、松散边、孤立点和零面积面返回计数与样例 | ✅ `bkit_query what=mesh_quality` / `bkit_verify kind=mesh_quality` |
| 高 | **测量任意表面间隙与包含关系**。斜面、凹面和空腔不能用整体最高点代表支撑面 | 对斜坡、带孔桌板、相交表面和包裹体区分距离、相交、包含与方向性支撑估计 | ✅ `surface_relation`；支撑是几何估计，不判定刚体稳定性 |
| 中 | **沿边滑动、贴面并对齐朝向** | 测试沿边比例、非均匀缩放父级下的表面法线和指定对齐轴 | ✅ `mesh.slide` / `transform.snap align_axis` |
| 中 | **长任务结果查询**。客户端超时后不能安全重放写请求 | 超时后按 ID 读回完成/失败结果，重复查询不重执行 | ✅ `bkit_result` / `sys.result` |
| 低 | **自由折线切割和流形挤出**。平面切分无法表达面内折线 | 用明确折点验证切线；挤出后检查连通面区边的流形邻接数 | ✅ `mesh.free_cut` / `mesh.extrude mode=MANIFOLD` |

实现与验收限制见 [工具说明](../tools/07-tools.md) 及 `tests/blender_capability_gaps_check.py`、`tests/blender_polyline_check.py`、`tests/blender_result_check.py`。

## 后续补齐（2026-12-14）

| 能力 | 命令 | 验证 |
| --- | --- | --- |
| UV 岛与重叠检查、texel density | ✅ `bkit_query what=uv_quality` | `tests/test_uv_lod_proxy.py`、`tests/blender_uv_lod_proxy_check.py` |
| LOD 生成 | ✅ `meshx.lod {levels, ratios}` | 同上 |
| 碰撞代理（凸包 / 简化） | ✅ `meshx.collision_proxy {mode, ratio, collection}` | 同上 |

## 清理失效条目

已核对 `object.empty_image`、`object.set_visible`、`mesh.circle`、`mesh.rip`、`mesh.spin`、`scene.cursor`、`transform.snap`、关联复制和衰减编辑。旧清单中这些项已具备对应命令。`meshx.subdivide` 的 `cuts` 范围为 0 至 10。历史批次见 [09 建模能力记录](09-todo-gaps.md)。
