---
name: scientific-series-unify
description: Unify style and assets across a series of scientific SVG figures. Reuse assets_map.json icons, apply style.json colors/fonts and terms.csv wording, keep labels, edges and text intact; write editable SVGs, PNG previews, reusable style_mapping.json and an output_contract-compliant result.json. Use when series figures need one style, icons need replacing, or --reuse extends confirmed rules.
---

# 系列科研图的素材与风格统一

## 1. 最短成功路径

1. 读 `/input/case.json` 与 `/input/task.md`：`output_contract` 规定必交文件名与字段；结果写 `/app/output/`，本地用参数传目录，不要写死路径。工单提到的文件未必存在，以实际清单为准。
2. 读运行环境 `environment/resources.yaml`，列出其中声明的生图工具、模型名与调用方式（命令、HTTP 端点或函数名）；以文件实际声明为准，不假设任何工具存在。
3. 一行命令（主路径只用 Python 3 标准库，输出目录自动创建）：

```bash
# 自动发现（推荐）：输入目录含 case.json / style.json / assets_map.json / terms.csv / 源图
python -B /skills/weekly-skill/scripts/unify.py --input /input --output /app/output --verify
# 显式规格：手写 spec.json（assets/alias/figures/slots/stage_selector 等，路径相对 --input）
python -B /skills/weekly-skill/scripts/unify.py --input /input --output /app/output --spec spec.json --png --verify
# 复用已确认规则处理新增/替换单图（style_mapping.json 来自上一轮输出根目录）
python -B /skills/weekly-skill/scripts/unify.py --input /input --output /app/output --reuse /app/output/style_mapping.json --verify
# 有真实在线生图调用时追加 --model-log calls.json
```

4. 核对 `result.json`：`status` 为 `success`（或工单约定的成功值）且退出码 0 才算完成；`partial`/`failed` 时按 `problems` 如实上报，不谎报成功。脚本不调用生图模型：素材是否够用由你判断，需要新图标的调用边界见第 2 节。

## 2. 生图模型调用边界（只在新图标确有需求时）

- 若给定素材已覆盖全部指定对象，直接复用，不调用模型，不凭空创造科学内容。工单明确要求新画图标时才调用 `resources.yaml` 声明的工具；每次真实调用按 `tool`/`purpose`/`input`/`output`/`ok` 原样记入 `calls.json`，生成结果先落盘为独立 SVG 文件再加入素材映射，随后用 `--model-log calls.json` 传入本脚本统一替换与核对。
- 可复用提示词模板（同一对象只生成一份定稿素材，跨图复用；不要在提示词里要求模型“统一整张图”）：

```
[对象]：<对象科学名称与角色>；形态：<几何形状/朝向>；关键部件：<数量与相对位置>
背景：纯白或透明；不要画布边框、阴影、水印
限制：画面中不出现文字、数字、箭头或图例；单一对象居中；线宽与其它素材一致
输出：矢量优先（SVG）
```

- `calls.json` 示意（合法 JSON，非真实结果）：

```json
[{"tool": "resources.yaml 中声明的工具", "purpose": "生成 λ探针 定稿素材", "input": "prompt: 三角探针，朝上，纯白背景，无文字", "output": "assets/probe_gen.svg", "ok": true}]
```

- 降级边界（如实记录）：模型只能输出光栅素材时，可由脚本以 `<image>` 嵌入占位槽位并在 `limitations` 留痕；无法保真矢量化时不要把光栅图冒充矢量素材。无在线工具走离线复用（`model_calls` 为 `[]`：有素材时 `generation_mode=offline_vector_reuse`，只有样式时 `offline_style_unify`）；传了 `--model-log` 后 `generation_mode=online_model_and_vector_reuse`，其中 `ok: false` 的调用计入 `failed_model_calls` 并使 `status=partial`。不得把离线合成冒充在线生图，不得虚构未发生的调用。

## 3. 输入发现、组探测与标签解析

- 两类真实输入：含外部素材（`assets_map.json` + 素材文件）时执行占位替换 + 风格统一；只有 `style.json` 与可选 `terms.csv` 时进入纯风格统一，绝不因此报错。
- 图稿发现优先消费 `case.json`/`spec.json` 声明的 `figures`/`figure`/`figure_paths`/`files`/`inputs` 路径列表（缺失项记 warning）；未声明时按字典序递归扫描 `--input` 整树（排除 `assets/`、`icons/`、输出目录与已声明为素材的文件），`figures/`、`svg/`、`diagrams/` 等任意子目录均可发现。`case.json`、`style.json`、`assets_map.json`、`terms.csv` 同样在输入树内按固定顺序定位（跳过输出目录）。
- 素材角色表 `assets_map.json` 支持 `{"角色": "相对路径"}`、`{"角色": {"file"|"path"|"svg"|"asset": ...}}` 与列表值（列表第 2 项起记作 `角色-2` 等）。`alias`（标签→角色）可写在 `case.json`、`spec.json` 或复用映射里；提供了素材时每个 alias 必须指向已存在的素材角色，否则按输入非法拒收（退出 2）。
- 组与占位探测：优先 `<g class="stage">`；否则自动探测含 `<text>` 与简单几何（circle/ellipse/rect/polygon，不要求 id 前缀）的分组，并只取最内层对象组——外层包装组（如 `<g id="row">` 包住多个对象子组）绝不并成单一 stage，防止多对象共用首个标签的素材。`spec.json` 可用 `stage_selector`（字符串选择器如 `"g.obj"` 或 `{"class": ...}`）与 `placeholder_selector`（字符串选择器如 `"circle"` 或 `{"class"/"id_prefix": ...}`）显式覆盖。
- 图标槽位缺省取占位图形外接框的居中正方形；`slots` 可按组覆盖（`{"组id": {"x","y","size"}}`，也可用 `cx/cy/width`），写在 `spec.json` 顶层（对所有图生效）或 `figures.<key>.slots`。图稿缺 `id` 时内部按 `g<序号>` 识别，生成的图标 id 为 `icon-<图key>-<组标识>-<序号>`，同图内不重复；同一图稿只替换 `placeholder_selector` 选中的图形，未选中的图形原样保留。
- 一个组内多个标签解析到不同角色时绝不取第一个：冲突组记入 `unresolved_labels`（含 `conflicting_labels` 与 `reason`）并降级 `partial`，该组占位图形与文字原样保留。
- 标签解析四级匹配（自动，无需逐串手写别名）：精确（alias → assets → terms）→ 归一化（NFKC、去空白、大小写/全半角）→ 分词/子串包含 → 受控反向唯一匹配（默认开启；缩略标签如“探针”只命中唯一角色时按 `reverse_unique` 命中，`label_resolutions` 记录 `match_mode` 与 `confidence`）。多 `<tspan>` 标签按「空格拼接整句 + 各独立 tspan 片段」双形态尝试（整句先按精确/归一化级，再进模糊级）。
- 无映射或歧义的标签绝不乱猜：记入 `unresolved_labels`（尽量附 `suggestions`）并 `partial`；`--strict-labels` 关闭第 4 级并把任何未解析标签升级为输入非法（退出 2、不写图稿）。跨语言或歧义缩写请在 `case.json` 的 `alias` 或 `terms.csv` 中显式映射。
- `--reuse`：映射里的 `assets`/`alias`/`terms`/`style` 作为已确认规则载入，输入目录新给的 `assets_map.json`、`case.json`、`spec.json` 优先级更高（可覆盖旧规则）；映射中的素材副本按映射文件所在目录解析。同一角色生成的 `<symbol>` id 只由角色名决定，跨轮次一致。

## 4. 结构不变量与 `--verify`

`--verify` 会重新解析输出 SVG 并与输入逐项比对，结果写在 `result.json` 的 `verify.<图key>`；任一项失败即 `problems` 含 `verify`、`status=partial`、退出 3。

1. `viewBox/width/height`、每个 `<g>` 的 `id/class/transform`/顺序/数量原样保留（含反向/竖排布局）。
2. 对象数不可变：一个占位图形换一个图标（嵌套 `<svg class="asset-icon">` + `<use>`/`<image>`），不增删组；`icon_count` 校验图标数，`no_placeholder_left` 校验「输出图形数 == 输入图形数 − 替换图标数」（`defs`/`symbol` 内不计），`assets_match_label` 按替换顺序核对每个图标对应的角色。
3. 连接 `<path>` 与箭头原样保全：受保护的是 `id` 以 `edge` 开头、含 `marker-start/mid/end` 或 `class` 含 `edge/connector/arrow` 的路径；它们永不被样式规则改写（即使 `style.json` 里写了名为 `edge` 的节，该节也只会命中 0 个元素，并在 `warnings` 与 `style_sections_no_match` 如实报告）。普通内容 `<path>` 与其他元素可正常应用样式规则。
4. 文字内容与定位（`x/y/dx/dy/text-anchor/transform/dominant-baseline/rotate`）原样保留；存在 `terms.csv`（表头 `raw/canonical`、`alias/term`、`source/target` 或直接前两列）时按术语表逐文本槽（`text` 与各 `tspan` 的 `text`/`tail`）原地替换并留痕 `term_replacements`；多 `<tspan>` 结构不展平，整句命中术语时仅在单个非空文本槽内原地替换，两行以上的整句不会被折叠进第一行。
5. 素材为定稿：原样嵌入 `<symbol>`（`viewBox` 不变、内部 `id` 加 `asset-…-` 前缀，`href="#…"` 与 `url(#…)` 引用同步改名），同物同形——同一角色引用同一 `<symbol>`，id 由角色名确定性生成、跨图与跨轮一致。光栅素材（`.png/.jpg/.jpeg`）以 `<image>` 嵌入，`xlink:href` 与 `href` 同值且按相对每张输出 SVG 所在目录计算（图稿写入子目录时引用 `../assets/<name>`），素材副本统一放输出根 `assets/`。
6. 防空真假成功：提供了外部素材且存在可解析标签而替换图标数为 0 时，如实失败（`status=partial`、`problems` 含 `semantic_error`、不写图稿）；含 `<script>`/`on*` 主动内容、坏 JSON/SVG、缺素材文件、非法 alias 时原子拒收（退出 2、不写半成品图稿，只落失败版 `result.json`，其中含 `problems: ["failed"]` 与已清洗机器路径的 `error`）。
7. 样式统一按节整体替换属性并同步内联 `style` 防遮蔽；某节命中 0 元素时记入 `warnings` 与 `style_sections_no_match`（只警示、不改状态）；素材 `<symbol>` 内部与连接路径永不被改写。`panel` 节给了 `stroke-width` 而未给 `stroke` 时自动补默认可见描边色 `#334155`（记 warning）；任一图含 CJK 字符且 `text` 节的 `font-family` 是单一拉丁字体时，自动升级为显式回退栈（如 `Arial, Noto Sans CJK SC, sans-serif`）并在映射的 `font_stacks` 记录完整链条；平铺形态（`font_family`/`text_color`/`palette`/`stroke_width` 等顶层键）自动拆成 `text`/`panel` 两节。

## 5. `output_contract` 三形态与 `result.json`

- 契约值支持路径字符串、`{"type": "path", "value": ...}` 对象与列表；列表中的图稿路径按「图稿 key 或同文件名 stem」优先匹配，其余按声明顺序映射到输入图稿，纳入缺失追踪，并在 `result.json` 顶层以真实输出路径列表回填该契约键（与内部同名字段如 `figures` 冲突时，内部明细移至 `figure_details`）。
- 图稿输出名：`spec.json` 中 `figures.<key>.output` 优先；否则取 `output_contract` 中与图稿 key 同名或同文件名（stem）的 `.svg`（矢量图稿）或光栅路径，再按序取剩余契约路径；都没写时用输入文件名。不同子目录的同名输入图稿不会互相覆盖，冲突时后者按 `<图key><扩展名>` 命名（如 `same-2.svg`）。
- JSON 配置类交付键（`mapping_config`、`style_mapping`、`mapping`、`config`、`reuse_config` 或任意 `.json` 路径值）：映射/样式配置按契约相对路径写出（含子目录，如 `outputs/reuse_config.json`），同时保留输出根 `style_mapping.json` 副本兼容 `--reuse`，`result.json` 顶层以契约原键名回填实际相对路径并在 `mapping_outputs` 留痕。
- `result.json` 在全部产物写出后终算：契约里指向本脚本自身产物的路径在写出后复核文件确实存在，不误报 `missing_required_outputs`；其余必交文件缺失如实列入（同名键去重）。
- `status`：全部完成取工单约定的成功值（默认 `success`），否则 `partial`，原因见 `problems` 及 `missing_required_outputs` / `failed_png` / `failed_model_calls` / `unresolved_labels` / `semantic_error` / `verify` / `raster_source_figures`；失败路径 `status=failed` 且 `problems` 为 `["failed"]`。示意片段（合法 JSON，非真实结果）：

```json
{"case_id": "示例", "status": "success", "generation_mode": "offline_vector_reuse", "model_calls": [], "icons_replaced": 6, "missing_required_outputs": [], "failed_png": [], "failed_model_calls": [], "problems": []}
```

## 6. PNG 预览与诚实降级

传 `--png` 时对每张输出 SVG 派生 PNG：默认同目录 `<stem>.png`，契约或 `spec` 指定了 `.png` 路径时按指定路径写出（目录自动创建）；契约含 `.png` 而未传 `--png` 时自动尝试渲染并在 `warnings` 留痕。后端按序探测：`rsvg-convert` → `inkscape` → `cairosvg` → `chromium`/`google-chrome`（headless）→ PyMuPDF；任一后端成功、（装有 Pillow 时）像素有真实明暗跨度且非全白才接受，全白/全黑/空栅格会被判为 blank 并删除该文件。沙箱无任何可用后端时诚实降级：`failed_png` 列出每张图的 `png` 与原因、`status=partial`（退出 3），绝不伪造空白或假 PNG，也不留下空目录。渲染库可能向 stdout 打印额外告警行，脚本按 JSON 行解析预览结果，不因此误判失败。

## 7. 退出码与已知限制

| 退出码 | 含义 |
|---|---|
| 0 | 成功（`status` 为工单约定的成功值） |
| 2 | 输入不合法（`--input` 不存在、坏 JSON/SVG、含主动内容、缺素材文件、非法 alias、`--strict-labels` 下未解析标签、找不到图稿）；只写出失败版 `result.json`（`--input` 不存在时不写） |
| 3 | 诚实降级或核对失败（`status=partial`：契约缺失、PNG 失败、模型调用失败、未解析/冲突标签、零替换等） |

已知限制：

- 光栅源稿（PNG/JPG）不做矢量描摹，按契约或默认名原样复制交付（如实记 `raster_source_figures` 与 `limitations`，状态 `partial`）；不做图像超分/风格迁移。
- PyMuPDF 后端不渲染 CSS marker，也忽略指向外部文件的 `<image>`（如 `../assets/*.png`），因此其预览图只证明版面非空，不保证箭头/光栅图标保真；有 `rsvg-convert`/`inkscape`/`cairosvg`/浏览器时优先用它们。
- 跨语言或歧义缩写标签不自动猜测，请在 `alias` 或 `terms.csv` 显式映射；样式节若命中被保护元素（连接路径、`<symbol>` 内部）则不会生效并记 warning。
- 不调用在线模型：`--model-log` 只透传你真实发生的调用记录；离线模式只复用已给素材。
- 运行不向 skill 目录写入任何文件（脚本已禁写字节码；请用 `python -B` 或 `PYTHONDONTWRITEBYTECODE=1`，勿以 import 方式加载脚本）。本地自检（只写系统临时目录）：`python -B /skills/weekly-skill/selftest.py`。
