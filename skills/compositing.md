---
name: compositing
description: 合成：beauty stack、渲染通道、调色、眩光、暗角、交付输出；匹配「合成」「compositing」「调色」「后期」「beauty」「glare」
tools: bkit_query bkit_edit bkit_verify bkit_see
---

# 合成（Compositing）

感知通道的 beauty stack，克制的调色，可交付的输出。

## 什么时候用

- Cycles/Eevee 最终 beauty 合成
- 调色、眩光、暗角、轻微色散
- 通道重组（diffuse、glossy、volume、cryptomatte）
- 镜头交付底片

## 流程

```text
启用通道 → 渲染多层 EXR（或需要的通道）
  → 合成器图 → 调色 → 特效（眩光/雾光）
  → 输出 viewer + File Output → 验证曝光
```

bkit 动词：`compositing.enable {enabled}` / `compositing.create {name, replace}` / `compositing.node_add {type, name, location}` / `compositing.node_link {from_node, from_socket, to_node, to_socket}` / `compositing.node_set {name, node_type, ...}` / `compositing.node_remove` / `compositing.node_list` / `compositing.preview {path, frame}`。

## 推荐通道

| 通道 | 用途 |
| --- | --- |
| Beauty / Combined | 基础 |
| DiffCol / DiffDir / DiffInd | 重新打光灵活性 |
| GlossDir / GlossCol | 高光控制 |
| Volume | 烟/火隔离 |
| Cryptomatte Object/Material | 隔离遮罩 |
| Mist | 深度调色/雾 |

## Beauty Stack（默认）

```text
Combined
  → Exposure / Color Balance（感知 AgX）
  → Glare（雾光/条纹，克制）
  → Lens distortion（轻微）
  → Vignette（轻微）
  → Output
```

## 调色规则

1. 先修曝光，再做创意调色
2. 优先 lift/gamma/gain 或 color balance，不要压死曲线
3. 皮肤/产品色相保持可信
4. 与参考静帧并排对比

## 输出

- `OUT_Beauty_[镜头]`
- 可选：`OUT_Alpha`、`OUT_CryptoID`
- 归档优先 EXR；审阅用 PNG/JPEG

## 判据

- 感知视图变换（AgX）下调色
- 创意特效在节点图里可逆
- 记录曝光/look 设置
- `compositing.preview` 或 `bkit_see` 出图检查

## 禁止

- 压黑隐藏灯光问题
- 每个亮像素都过度眩光
- 把多层压成 JPEG 当唯一归档

## 缺口与绕行

- 渲染通道用 `render.set {passes: [...]}` 开启。
- 没有多层 EXR 输出动词；用 `bkit_exec` 或界面。
- 没有调色/眩光节点参数的完整 schema；用 `compositing.node_set` 的 `*` 传属性。
- 没有 viewer 输出动词；用 `compositing.preview` 或 `bkit_see`。
