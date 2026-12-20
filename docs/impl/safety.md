# 事务、验收与权限（当前实现）

> 2026-12-15 更新。本文写当前实现；设计稿见 [04-safety.md](../history/design/04-safety.md)。

## 事务（bkit_txn）

- 最多 32 步（`MAX_STEPS=32`）；默认 dry-run 预检，`dry_run=false` 才执行。
- 首错即停，错误消息点名 `steps[k]`；成功后可一次撤销。
- 不允许进事务的域/动词：`file`、`io`、`preferences`、`ui`、`render`、`operator`、`workflow`、`bake`/`bake_clear`、`text.run`、`compositing.preview`、`texture.unpack`。这些操作需单独 `bkit_edit`。
- 事务执行前保留场景状态，运行失败时尝试恢复；恢复失败返回 `E_ROLLBACK`。
- 需要对象模式、全局撤销和至少两步撤销历史容量。

## 验收（bkit_verify）

- 判据 10 种：`exists`、`modifier`、`dimension`、`location`、`count`、`material`、`ground_gap`、`surface_overlap`、`surface_relation`、`mesh_quality`。
- 结果状态 `pass` / `fail` / `skipped`；`passed` 为全部 pass。
- 装配测量：`ground_gap` 有符号间隙（高度）；`surface_overlap` 世界空间 BVH 相交面；`surface_relation` 距离/包含/方向性支撑；单次请求上限 50 万顶点、50 万三角形，`E_LIMIT` 表示没有结论。
- 视觉项由 `bkit_see` 出图，人工/模型复核，不自动通过。

## 修改器观看门禁

- `modifier.add` / `set` / `remove` / `move` 成功后有栈变更版本。
- 其他会加修改器的动词：`physics.collision`、`physics.fluid`、`particles.create`、`sculpt.displace`、`geometry_nodes.assign`。
- 栈变更后未查看时 `modifier.apply` 返回 `E_CONFLICT`，提示 `bkit_see object=<名字>`。
- `bkit_see` 传 `object` 按求值后的世界包围盒自动取景（临时相机，渲染后删除，不需要场景相机，不能与 `camera` 同用）；渲染成功后标记已看；再改栈需再看。
- 状态只在当前 Blender 会话内有效，加载文件清空。

## 权限与保护

- `bkit_exec` 默认关闭（`allow_exec=False`），需在偏好里开启。
- `operator.call` 黑名单：`wm.quit_blender`、`wm.window_close`、`wm.recover_last_session`、`wm.read_factory_settings`、`wm.read_homefile`。
- `file.save` 只能回写当前文件；`file.save_as` 覆盖已存在文件需 `overwrite=true`。
- `file.new` / `file.quit` 丢弃未保存内容需 `discard_unsaved=true`；先 `file.save` / `file.save_as` 再关闭。
- `file.quit` 在回执发出后 0.15 s 关闭 Blender。
- 默认只绑 `127.0.0.1`；可选 token。
- 未实现的设计稿项：`confirm_token`、三级权限 read/write/dangerous、full 模式拒绝、文件快照 T3。
