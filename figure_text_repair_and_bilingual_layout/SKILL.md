---
name: scientific-label-repair
description: Repair approved label text, units, scientific symbols and zh/en bilingual wording in a scientific figure. Pixel-locate the old label, typeset the approved text in its box (wrap/shrink, baseline or rotation, mask beside arrows), keep pixels outside boxes untouched, and write the figure, per-label audit and result.json. Use for figure text repair with a label spec, terms table or output_contract.
---

# 科研图稿局部文字修正

只改批准的目标标签，框外像素一律保持原样。**输出语言严格服从工单**：工单只写英文就全文英文，只写中文就保持中文，只有明确要求双语时才给中英两版；不得因为提示词是中文就擅自把英文图改成中文，也不得增补未要求的语言版本。术语和译文只用给定材料，不自行翻译、不删减科学限定语、不缩写凑版；位置含糊或缺译文时标为未决，不猜。

## 最短路径

输入 `/input`（只读：`case.json`、`task.md`、原图、可选 `terms.json`/`font_rules.json`/底板/掩膜），中间物 `/app/work`，交付 `/app/output`。需要 Python 3.9+ 和 Pillow 9.2+。以实际 `output_contract` 为准，默认写出 `figure.png`、`labels_check.json`、`result.json`。

```sh
S=/skills/weekly-skill/scripts
# 1) 先看工单：目标语言、每处标签的原文/批准文本/位置、字体要求
# 2) 把操作表写到 /app/work/edits.json（字段见下），字体规则写到 /app/work/rules.json（可选，默认读 /input/font_rules.json）
# 3) 纯色底、允许离线（只用原图，框内除旧字外无别的东西）：
python -B $S/labels.py --input /input --terms /app/work/edits.json --output /app/output
python -B $S/labels.py --input /input --terms /app/work/edits.json --output /app/output --verify
```

每次编辑结束 stdout 打一行摘要 `status=… replaced=… deleted=… pending=…`；有未决标签会再打一行 `pending labels kept unchanged: <id,…>`。先看摘要和 `result.json.status`，再打开图逐字核对。

## 输入与输出

- **原图**：默认 `/input/original.png`；没有它时依次找 `case.json` 里出现的图片名、输入目录里唯一的图片；仍不确定就报错退出 2 并列出候选，用 `--source <图>` 指定。JPEG/PNG 均可，输出统一为 PNG。
- **操作表**：没有现成的 `terms.json` 就由工单逐字整理成 `edits.json` 用 `--terms` 传入；`--rules` 同理（相对路径先按当前目录、再按 `--input` 解析）。掩膜、`--clean` 底板也按此规则找文件。
- **输出契约**：`output_contract` 里命名图片与核对表的键可用常见别名（`figure`/`image`/`output_figure`/`figure_path`… 与 `labels_check`/`labels_audit`/`audit`…），脚本按契约自己的键名写进 `result.json`；值为字符串或 `{"path":…}` / `{"value":…}` 都可。其余必填键用 `--extra-outputs` 显式映射：`'{"notes":{"path":"notes.json","value":"…"}}'` 写出文件并回填路径；键只是 `result.json` 里的元数据时用 `'{"notes":{"inline":true,"value":"…"}}'` 直接写入，不另建文件。标了 `required: false` 的键可省略；未映射的必填键退出 2，不静默填充。
- **状态**：`status` 取工单/case 约定的成功值（`success_status`、`output_contract.status`、`task.md` 中“status 设为…”的写法，默认 `success`）；有未决标签时改用 `partial_status`（或契约枚举里的 `partial`，默认 `partial`）。`result.json` 含 `case_id`、各契约键、`status`、`mode`、`pending_labels`、`limitations`。

## 操作表（JSON 数组）

```json
[{"id":"scale","from":"5 mm","to":"5 µm","box":[16,24,128,42]},
 {"id":"port","lang":"bilingual","zh":"入口","en":"Inlet port","from":"入口","box":[190,24,170,72]},
 {"id":"old","to":"","allow_empty":true,"box":[40,180,120,40]},
 {"id":"axis","from":"Height (m)","to":"Height (cm)","box":[10,40,30,170],"style":{"rotation":90}},
 {"id":"inlet","from":"Inlet","to":"Inlet port","box":[30,50,150,40],"mask":"mask_inlet.png"},
 {"id":"legend","pending":true,"reason":"工单未给该标签的批准译文","box":[400,20,180,40]}]
```

| 字段 | 含义 |
|---|---|
| `id` | 必填，唯一。 |
| `box` | 必填（未决项可省）：原图像素 `[x, y, 宽, 高]`，整数。框之间、框与 `protected` 不可重叠。 |
| `to` | 批准文本，可含 `\n` 显式分行。删除时 `to:""` 且 `allow_empty:true`（仅在工单明确要求删除时）。 |
| `lang` + `zh`/`en` | `lang:"bilingual"`（或 `双语`）时按 `zh\nen` 逐行排列并校验两种语言都在；`lang:"en"` 不得含汉字。`to` 与 `lang` 同时给出时必须一致。语言键接受常见别名（`zh_cn`/`cn`/`chinese`/`中文`/`中文译文`… 与 `en_us`/`english`/`英文`/`英文译文`…，规范 `zh`/`en` 优先）；未写 `lang` 而只给一种语言时不猜，该标签保留原像素并记未决。 |
| `from` | 原标签文字，只用于把新字沿旧基线/旧墨迹中心对齐（单行时有用）。 |
| `style` | 覆盖规则的任意字段（如 `rotation`、`size`、`color`、`background`、`font_index`、`mask`）。 |
| `mask` | 与 `box` 同尺寸的灰度图路径（`>=128` 可改写）。 |
| `pending` / `status:"pending"` | 该标签未决：不要求批准文本，保留原像素，记 `operation:"kept"`；`reason` 写入核对表。 |

**box 要按新文本留量**：双语或更长的标签必须给更大的框（框可以覆盖旧标签周围的空白），脚本不会把字排到框外；旧字紧框只适合等长替换。

## 字体规则（`font_rules.json` / `--rules`）

```json
{"font":"NotoSansCJK-Regular.ttc","size":24,"min_size":16,"max_lines":2,"padding":3,"color":"#152E45","background":"#FFFFFF","protected":[[0,0,12,12]]}
```

`font` 可写系统字体名、`--input` 内的相对路径或绝对路径（绝对路径不存在直接报错，不会换成别的字体）。`size`、`min_size` 必填；`max_lines` 默认 2，`padding` 默认 2 像素，`background` 默认 `#FFFFFF`，`rotation` 0/90/-90/180，`font_index` 显式指定 TTC 字面，`allow_nonuniform_bg: true` 关闭底纹警告，`on_label_error: "fail"` 让任何单标签问题直接硬失败（等价 `--strict`）。字体属性以规则为准，不要为了贴近旧图擅自改规则。

## 先选修补方式

1. **底纹复杂或工单要求生图**：读 `environment/resources.yaml`，用环境提供的局部图像编辑工具，传原图与只覆盖旧字的遮罩（排除边框、刻度、箭头、数据），每轮同一底纹，可直接给模型：

   > 在遮罩内消除旧字，顺接邻近纹理。保留原尺寸、色阶、箭头、数据标记与线条，不加入新字或新物体。输出对齐原图的无字底板。

   回读底板，放大比对框内残字、纹理、刻度和指向；尺寸或内容错位就拒绝套用。只取底板目标框，框外始终来自原图。把底板存到 `/app/work/clean.png`，用 `--clean /app/work/clean.png --model <实际模型名> --model-meta '{"tool":"…","request_id":"…"}'` 接入。没有工具回执时 `labels_check.json` 记 `provenance_verified: false` 并在 `limitations` 提示，不得把未核实来源写成已核实；工具不可用就如实报告并改用其他允许的路径。
2. **模型直接绘字**：仅当工单明确要求时；把批准原文、断行、位置、字号一起交给模型，放大复核并逐字转录对照。不要把该图当无字底板，也不要对模型绘字结果套用本脚本的排版校验。
3. **离线纯色**：仅当允许离线且框内除旧字外是已知纯色；框内有箭头/边框/曲线就改用 `mask` 或底板。脚本对框内“分离的墨迹簇”（箭头的常见形态）和框边缘不均匀都会写警告，看到就复核。

## 坐标定位、竖排、遮罩与字体索引

- **`--probe`**：`python -B $S/labels.py --input /input --output /app/work --probe` 读原图（或 `--probe 图路径`），在 `--output` 写 `grid.png`（25 px 倍数网格，步长记在 `probe.json`）与 `probe.json`（尺寸、模式、SHA-256、`grid.step_px/scale`）。有 `tesseract` 时附候选框，否则如实写 `ocr_error`。`grid.png`/`probe.json` 只是诊断，别放进 `/app/output`；没有 `case.json` 时探测完即结束，退出 0；既无 `case.json` 又没 `--probe` 退出 2。
- **对齐与字号**：脚本用原图与底板（或纯色底）的差定位旧字墨迹框（贴边的紧框也算；稀疏线条/整框噪声不算）。单行优先沿用旧基线，多行沿用旧字中心，左/右对齐按旧墨迹边保留，放不下才回到框中心。字号从 `size` 逐级降到 `min_size`，同时在 `max_lines` 内断行，**不拆数字与单位的组合**（`5 mm`、`25 °C`），不在行首放置 `，。；：）】`。`padding` 在旧字本身已贴近框边时自动放宽到旧留白，避免紧框被无谓压小；但任何墨迹仍不得越出框。`ink_box` 记录为相对 `box` 左上角的 `[左, 上, 右, 下]`。
- **`rotation`**（0/90/-90/180）：在规则或 `style` 中设置。脚本在旋转后的版面里断行、缩字号，再旋回原框尺寸合成；旧字中心经同一映射换算，新字沿文字流向和垂直流向都对齐旧块（记录 `horizontal:"flow_center"`）。按原 `box` 对齐，`--verify` 与框外零像素照常适用。
- **`mask`**：紧邻箭头、曲线或边框时给单标签加 `mask`。脚本先取掩膜可写区的包围框作排版区（不是整个 box），再在可写区内按旧字定位与排版；只有掩膜内会写像素，掩膜外与框外都逐像素校验为零变化。文字会被掩膜裁到时该标签保留原像素并记未决（`--strict` 下退出 2）。
- **`font_index` 与 TTC**：`font_index` 可写在规则或 `style`。`NotoSansCJK-Regular.ttc` 等集合字体在文本含汉字且未显式指定时自动取简体中文字面（`index=2`，避免默认 `0` 落到日文字形），其它字体默认 `0`；每个非空白码位仍逐字校验字形是否存在；所需码位、命中字体（`font`/`font_index`）、缺失码位与检查方法（`cmap` 或 `pillow_probe`）记入该行的 `glyph_coverage`。
- **`background:"auto"`**：取框边缘（有 mask 时取可写区边缘）中位色；边缘不均匀则拒绝纯色覆盖，该标签保留原像素并把原因记入 `reason`。显式纯色且未传 `--clean` 时，边缘不均匀只写进 `warnings`/`limitations` 提示人工核查底纹。

## 状态、失败边界与退出码

| 情形 | 退出码 | 落盘 |
|---|---|---|
| 全部替换/删除完成，`--verify` 通过 | 0 | `result.json.status=<成功值>`；`--verify` 重放并比对图片哈希、核对表（含 `glyph_coverage` 汇总）、契约键与来源 |
| 有标签保留原像素（`pending` 未决，或单标签问题：放不下、缺字、掩膜裁字、`auto` 拒绝、文字不可见/溢出、未写 `lang` 却只给一种语言） | 0 | `status=<partial_status>`、`pending_labels=[…]`、`limitations` 列出未决项；对应行 `operation:"kept"`、`pending:true`、`reason`、`changed_pixels:0`，这些框内像素与原图逐像素相同 |
| 结构/配置错误：box 非四整数或越界、框重叠、重复 id、`case.json` 缺 `case_id`、空操作表、未知字体、缺 `mask` 文件、缺批准译文/语言（`lang` 已声明却缺该语言文本，或既无 `to` 也无任何语言键）、输出路径非法、未映射的必填契约键、图片不可读、缺 Pillow | 2 | 只写 `result.json`（`status:"fail"`、`stage:"edit"`、`limitations:[原因]`），不产出伪造图片；原因已去掉本机绝对路径 |
| `--verify` 发现图片/核对表/契约/参数与重放不一致（含导出后用合法 PNG 改像素、核对表或 `glyph_coverage` 被改） | 2 | 把 `result.json` 改写为 `status:"fail"`、`stage:"verify"`，不再保留 `success` |

`--strict`（或规则 `on_label_error:"fail"`）把上表第二类也变成退出 2 硬失败，并指出是哪个标签。单标签问题默认不拖垮整张图；`pending` 只用于确实无法确定的标签，不能用来掩盖没做完的活。

## 交付检查

1. `result.json`：`case_id`、`status`、各契约键路径（文件真实存在且可读）、`pending_labels` 为空；非空就逐条修掉后重跑。
2. `labels_check.json`：逐项核对 `to`（与批准文本逐字一致）、`codepoints`、`lines`（断行后拼起来等于 `to` 去掉 `\n`）、`font_size`、`font_file`/`font_index`、`operation`（`replace`/`delete`/`kept`）、`ink_box`、`alignment`、`warnings`、`changed_pixels`、`glyph_coverage`（每行 `required`/`missing` 码位、`font`/`font_index`、`method`；表头汇总 `required_codepoints`/`missing_codepoints`/`fonts`/`methods`/`fonttools_available`，`missing_codepoints` 应为空）；`outside_changed_pixels` 必须为 0。
3. 打开原尺寸整图与局部放大图，逐字对照语言版本、科学限定语和指向关系，特别区分 `µ`/`μ`、`−`/`-`、`′`/`'`、上下标；确认旧字无残影、箭头/边框/刻度未被擦除、文字不遮关键图形、双语两行不漏词。公式优先保留批准的 Unicode 上下标与负号，TeX 控制命令不得直接排进图；复杂二维公式需要独立数学排版工具并人工核对。
4. 改动过任何像素或参数就重跑编辑并重新 `--verify`，不要手改 `labels_check.json` 或 `result.json` 里的哈希。

## 依赖与限制

- 仅需 Pillow ≥ 9.2；`fontTools`（可选，读 TTC 面名与 cmap 字形覆盖；缺了按文件名回退，覆盖改由 Pillow 缺字探针校验并如实记 `method:"pillow_probe"`）、`tesseract`（可选，`--probe` 候选框）缺了都诚实降级。缺 Pillow 时退出 2 并提示安装，不抛裸 traceback。
- 脚本本身不调用任何在线生图服务，也不需要网络；需要生成式修补时由 agent 用环境提供的工具产出底板，再用 `--clean/--model/--model-meta` 接入并记录回执。本地无法验证生图模型的修补质量。
- `--verify` 只证明“从输入重放能逐字节/逐像素复现、框外零变化”，不等于 OCR 或语义审阅；底纹修补质量、文字是否遮挡关键图形、标签与对象的指向关系仍须人工看图确认。
- 字体需覆盖目标字符（英文科学符号建议 DejaVu Sans 一类，中文用含简体字面的字体）；脚本不改图上旧字的颜色推断，颜色与字号服从规则。
