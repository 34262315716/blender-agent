# 当前进度与能力清单

> 2026-12-16 更新。本文写当前状态；设计稿见 [05-roadmap.md](../history/design/05-roadmap.md)。

## 规模

- 42 个域、287 个动词、13 个 MCP 工具。
- 技能卡 106 张：51 张流程/技术卡 + 55 张风格卡（来自 arjun988/blender-skills，MIT）。
- 796 项单元测试通过；42 个 `tests/blender_*.py` 真机脚本在 Blender 5.3.0 通过。
- 目标宿主：Blender 5.3.0（`E:\program\BLENDER\blender.exe`）。

## 域清单

| 域 | 动词数 | 动词 |
| --- | --- | --- |
| `transform` | 3 | set, apply, snap |
| `modifier` | 5 | add, set, remove, move, apply |
| `object` | 9 | create, rename, delete, duplicate, empty_image, parent, parent_clear, set_visible, set_display |
| `mesh` | 18 | extrude, bevel, inset, triangulate, select, delete, fill, grid_fill, bridge, bisect, free_cut, slide, circle, transform, merge, set_skin_vertex, rip, spin |
| `material` | 4 | create, assign, clear, remove |
| `constraint` | 3 | add, set, remove |
| `io` | 2 | export, import |
| `animation` | 4 | keyframe, list, delete, clear |
| `node` | 5 | add, link, set, remove, list |
| `light` | 3 | create, set, remove |
| `camera` | 3 | create, set, remove |
| `world` | 4 | create, set, activate, remove |
| `scene` | 5 | set, cursor, create, list, delete |
| `collection` | 7 | create, assign, unlink, move, set_visible, list, delete |
| `file` | 4 | save, save_as, new, quit |
| `vse` | 11 | create_editor, add_movie, add_image, add_sound, add_effect, set, trim, split, remove, list, set_render |
| `grease_pencil` | 6 | create, add_layer, add_frame, set_stroke, list, to_mesh |
| `ui` | 7 | screenshot, area_type, workspace, jump_to_object, shading, list_areas, view |
| `preferences` | 6 | addon_enable, addon_disable, get, set, list_addons, theme |
| `text` | 5 | create, write, run, list, remove |
| `operator` | 1 | call |
| `data` | 10 | props_list, props_set, props_remove, vgroup_list, vgroup_add, vgroup_assign, vgroup_remove, shapekey_list, shapekey_add, shapekey_set |
| `armature` | 8 | create, add_bone, set_bone, remove_bone, list_bones, pose_bone, bind, parent_to_bone |
| `physics` | 9 | rigidbody_world, rigidbody, rigidbody_remove, collision, force_field, fluid, bake, bake_clear, list |
| `particles` | 6 | create, set, list, remove, bake, bake_clear |
| `render` | 5 | set, still, animation, status, cancel |
| `compositing` | 8 | enable, create, node_add, node_link, node_set, node_remove, node_list, preview |
| `stage` | 5 | units, gravity, activate, list, frame |
| `uv` | 9 | list, create, set_active, unwrap, mark_seam, clear_seam, pack, transform, project_from_view |
| `texture` | 7 | create, load_image, set, pack, unpack, list, remove |
| `shading` | 4 | principled_set, texture_link, auto_uv, material_slots |
| `geometry_nodes` | 10 | create_group, add_interface, add_node, link, set_node, remove_node, list, assign, apply, delete_group |
| `sculpt` | 6 | inflate, smooth, flatten, grab, displace, list_brushes |
| `meshx` | 13 | mode, subdivide, weld, merge_by_distance, recalc_normals, shade, loop_cut, set_origin, join, separate, lod, collision_proxy, primitives |
| `curve` | 9 | create, add_point, remove_point, set_point, bevel, extrude, cyclic, convert_to_mesh, list |
| `text_object` | 6 | create, set_body, set_font, set, convert_to_mesh, list |
| `metaball` | 5 | create, add_element, set_element, convert_to_mesh, list |
| `volume` | 4 | create, load_vdb, set, list |
| `pointcloud` | 3 | create, add_points, list |
| `hair_curves` | 3 | create, set_points, list |
| `lattice` | 5 | create, set, set_point, list, info |
| `workflow` | 9 | start, measure, plan, review, check, finish, done, state, reset |

## 验证命令

```bash
# 一键回归：单元测试 + 全部 tests/blender_*.py
python scripts/run_all_checks.py

# 单独跑
python -m unittest discover -s tests -p 'test_*.py' -q
blender -b --factory-startup --python-exit-code 7 --python tests/blender_xxx.py
```

`run_all_checks.py` 支持 `--only-unittest`、`--only-blender`、`--blender`、`--pattern`、`--timeout`；失败时打印日志尾部并写到临时目录，全部通过退出码 0。

## 性能基准（2026-12-15，99856 面网格）

脚本 `tests/blender_perf_bench.py`：

| 操作 | 耗时 |
| --- | --- |
| `uv_quality` | 4.2 s（优化前 37.2 s） |
| `meshx.lod`（levels=2） | 1.7 s |
| `collision_proxy` DECIMATE ratio 0.2 | 0.9 s |
| `collision_proxy` HULL | 0.1 s |

`uv_quality` 的优化：UV 用 `foreach_get` 批量提取，重叠检测从固定 0.125 网格改为按平均三角形尺寸自适应网格。

## 待办（未排期）

1. UE 两个参考技能包适配（kevinpbuckley 84 张、quodsoler 31 张），已挪到 `E:/file/UE/参考技能包/`，暂缓。
2. `blender-game-skills`、`cc-blender-skill` 尚未逐项评估。
3. 7 个域补写技能卡暂缓。
4. 风格卡为英文原文（用户明确不在意语言）。
