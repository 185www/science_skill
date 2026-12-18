# SUBMISSION · scientific-series-unify

## 好任务

面向“系列科研图的素材与风格统一”：工单给出一组方向/布局不同的可编辑 SVG 图稿、对象说明、定稿素材（可选，`assets_map.json` + 矢量/光栅素材文件）与参考样式（`style.json`，可选 `terms.csv`），要求把占位图形换成定稿素材、统一配色与字体、按术语表统一用词，同时保留每张图的科学内容、方向、对象数量、连边、箭头与文字，并交付可复用的映射/样式配置（`style_mapping.json`，可按契约路径另存）及符合 `output_contract` 的 `result.json`；新增或替换单图时用 `--reuse` 沿用已确认规则。不处理：光栅参考图的矢量描摹、凭空创造科学内容、图像超分/风格迁移。值得做：系列图的一致性应靠可复用规则而非临场重画——固定“角色→素材”映射与视觉样式后，换图、换目录组织、换交付路径都不走样；换标签走四级解析 + 显式别名/术语表，歧义绝不猜。

## 好作品

- **入口 `SKILL.md`**（100 行）：最短成功路径在最前（读工单/资源 → 一行命令 → 核对 `result.json`），其后是生图调用边界（只在确需新图标时调用、逐次留痕、离线诚实标注）、输入发现/组探测/四级标签解析、`--verify` 结构不变量、契约三形态与状态机、PNG 降级、退出码与已知限制。
- **`scripts/unify.py`**（1023 行，纯 Python 3 标准库）：图稿发现优先消费 `case.json`/`spec.json` 声明的路径列表（缺失项记 warning），否则按字典序递归扫描整棵输入树（排除 `assets/`、`icons/`、输出目录与素材文件）；自动探测 `class="stage"` → 或最内层「文字+简单几何」对象组（包装组绝不并成单一 stage），`spec.json` 的 `stage_selector`/`placeholder_selector` 支持字符串或字典两种写法；四级标签解析（精确 → 归一化 → 分词/子串包含 → 受控反向唯一匹配，`--strict-labels` 可关停并把未解析升级为拒收），多 `<tspan>` 标签按「空格拼接整句 + 各独立片段」双形态尝试；同组标签指向不同角色时拒绝猜第一个并记 `conflicting_labels`；`alias` 必须指向已有素材角色，否则按输入非法退出 2。
- **替换与样式**：占位图形替换为嵌套 `<svg class="asset-icon">`——矢量素材进 `<symbol>`（`viewBox` 原样、内部 id 加 `asset-…-` 前缀并同步 `href`/`url(#…)` 引用、同一角色跨图跨轮同一 symbol id），光栅素材进 `<image>`（`xlink:href` 与 `href` 同值且相对每张输出 SVG 所在目录）；`slots` 可按图/按组覆盖，缺省取占位图形外接框居中正方形；同图图标 id 唯一。样式按节整体替换属性并同步内联 `style`；`panel` 有 `stroke-width` 无 `stroke` 时补 `#334155` 并记 warning；单一拉丁 `font-family` + 图内 CJK 时升级为显式回退栈并记 `font_stacks`；平铺样式键自动拆节。连接路径（`edge*` 开头、带 marker、`class` 含 `edge/connector/arrow`）与 `<symbol>` 内部永不被样式改写，相关样式节只报 0 命中 warning。
- **术语与 `--verify`**：`terms.csv` 逐文本槽原地替换并留痕；整句命中只在单个非空槽替换，多 `<tspan>` 不折叠；`--verify` 重新解析输出 SVG，与输入（术语替换用独立金标准复算）逐项比对 `viewBox/尺寸`、组 id/class/transform/顺序、连线路径属性、文字内容与定位、`tspan` 数、图标数、`no_placeholder_left`（输出图形数 == 输入图形数 − 替换图标数）、逐图标角色对应、`icons_resolved` 与样式命中数。
- **契约与状态**：`output_contract` 三形态（字符串 / `{"type":"path","value":…}` / 列表）；图稿输出名按 `spec` 显式路径 → 契约同名或同文件名 stem → 剩余契约路径按序 → 输入文件名，重名不互覆盖；JSON 配置类键按契约路径写出并保留输出根 `style_mapping.json` 兼容 `--reuse`；`result.json` 终算状态（success / partial / failed），失败路径同样含 `problems` 与清洗过机器绝对路径的 `error`；输入不合法一律退出 2 且不写半成品图稿。
- **`scripts/preview.py`**（163 行，纯标准库，按序探测 rsvg-convert → inkscape → cairosvg → chromium/google-chrome → PyMuPDF）：接受前做像素校验（Pillow 可用时要求真实明暗跨度且非全白，全白/全黑/空栅格判 blank 并删除）；按 JSON 行解析结果，免疫渲染库向 stdout 打印的原生告警；无后端时按图列出 `failed_png` 与原因并 `partial`，不留空目录。
- **`selftest.py`**（791 行，纯标准库、只用 `tempfile`、不向 skill 目录写任何东西）：198 项检查，覆盖主路径/复用/纯样式/显式 spec/PNG（宿主分支 + 模拟无后端）/7 类退出 2 失败/5 类诚实 partial/复跑确定性/skill 目录零写入。
- **复用到新案例**：`--reuse style_mapping.json` 载入已确认的 `assets`/`alias`/`terms`/`style`，输入目录新给的 `assets_map.json`/`case.json`/`spec.json` 优先级更高可覆盖；素材副本从映射文件所在目录解析。

## 好效果

以下全部为本地合成样例实测（**本地合成验证，不代表平台分数**；对照描述中的“朴素做法”指未加载本 Skill 时由模型逐图手改，本地未运行基础 Agent 对照，故不给增益倍数）：

- **自检**：`python -B selftest.py` 在 Windows + Python 3.13（宿主有 PyMuPDF 1.28.6 与 Pillow，无 rsvg-convert / inkscape / chromium）下 **198 项检查全部通过**（A 主路径 73、B 复用 15、C 纯样式 12、D 显式 spec 7、E PNG 19、F 输入错误 44、G 诚实 partial 26、收尾目录零写入 2），耗时约 13 秒；全部产物写在 `tempfile` 临时目录并在结束时删除。
- **主路径**（2 张合成图稿：横排 400×200 + 竖排 200×400；4 个素材角色 = 3 矢量 + 1 光栅；5 个占位图形）：一次 `--verify` 运行 `icons_replaced=5`（f1 3 个、f2 2 个），5 个标签分别经 `exact:alias`（催化→催化剂）、`exact:assets`（产物）、`contains:assets`（λ-探针（定稿））、`reverse_unique:assets`（探针 conf 0.5；版 反应器 conf 0.667）命中并写入 `label_resolutions`；`terms.csv` 3 处替换留痕，6 个 `<tspan>` 数量不变，两行整句“μ-reactor chamber”未被折叠；12 项 × 2 图 `verify` 全 true；`result.json` 回填 `unified_figures=["out/f1.svg","out/f2.svg"]`、`mapping_config="out/reuse_config.json"`、`missing_required_outputs=[]`、`status="success"`、退出码 0；输出 9 个文件共 13,191 字节；`result.json` 与 stderr 均无机器绝对路径。
- **复用**：对新增第 3 张无 `class="stage"` 的图 `--reuse style_mapping.json --verify` → 自动探测 2/2 替换、`exact:assets` 与 `exact:alias` 复用、`<symbol>` id 与首轮逐字符一致、样式节与术语沿用，退出码 0、4 个输出文件。
- **纯样式 / 显式 spec**：无 `assets_map.json` 时 `generation_mode=offline_style_unify`、0 替换、`panel` 默认描边 `#334155` 与 CJK 回退字体栈 `Arial, Noto Sans CJK SC, sans-serif` 落地并留 warning、平铺样式键正确拆节；显式 spec 中 `stage_selector="g.obj"`、`placeholder_selector="circle"`、顶层 `slots` 与对象形态契约值生效（输入 2 个图形替换 1 个，`no_placeholder_left=true`）。
- **PNG**：宿主有 PyMuPDF 时 `--png --verify` 退出 0、2 张预览均由 `pymupdf` 后端通过像素校验；用 `PYTHONPATH` 遮蔽 fitz/cairosvg/PIL 并把 `PATH` 指向空目录模拟“无任何后端”时，契约要求的 2 个 PNG 自动尝试后进入 `failed_png`（原因 `no available SVG->PNG backend (tried rsvg-convert, inkscape, cairosvg, chromium/google-chrome, PyMuPDF)`），`status=partial`、退出 3，未写出任何 PNG 或空目录，SVG 与 `verify` 仍完整；全白/全黑 PNG 与全白 SVG 渲染均被判 blank 并清理。
- **失败与诚实降级**：7 类输入错误（alias 指向未知角色、`<script>`、`on*` 事件属性、坏 SVG、坏 JSON、缺素材、`--strict-labels` 下仅第 4 级可命中的标签）均为退出 2、只写失败版 `result.json`（`problems=["failed"]`）、无 traceback；冲突标签 / 未知标签 / 零替换 / 模型调用 `ok:false` / 光栅源稿（含不同子目录同名图稿不互覆盖、契约键 `figures` 冲突转 `figure_details`）均为退出 3、`partial` 且原因如实；冲突组与未知组的占位图形原样保留，不静默套用首个角色素材。
- **确定性**：同一输入复跑到新目录与覆盖重跑，输出树（含 `result.json`、`style_mapping.json`、SVG、素材副本）逐字节一致（两次 SHA-256 均为 `b391896ba49392183c0c6bff6cee081f6153edcd8f65886dff1579134d47766e`）；全程 skill 目录零变化、无 `__pycache__`/`.pyc`。
- **仍未验证 / 限制**：没有可调用的在线生图模型，在线路径只验证了 `--model-log` 的记录透传与失败降级，未验证生图质量；宿主只有 PyMuPDF 后端，未实测 rsvg-convert / inkscape / cairosvg / chromium 路径；PyMuPDF 预览不渲染 CSS marker 且忽略外部 `<image>`，不能作为光栅素材或箭头保真的证据；光栅源稿不做矢量描摹；跨语言或歧义标签依赖显式 `alias`/`terms.csv`。

## 版本变更

- `SKILL.md`：`description` 改为 390 字符英文字符串（做什么 + 何时触发，保留 series figures / style / assets_map.json / style.json / terms.csv / SVG / output_contract / result.json 等触发词），去掉逐项功能罗列；正文重排为“最短成功路径 → 模型调用边界 → 输入/组/标签 → 不变量与校验 → 契约与状态 → PNG 降级 → 退出码与限制”，逐条对齐修复后的脚本行为。
- 修复：同图多个无 `id` 的 stage 组生成重复图标 id（`icon-<图key>-g-0` 重复）→ `make_icon` 改用内部组标识 `g<序号>`，同图图标 id 唯一。
- 修复：`--verify` 的 `no_placeholder_left` 只统计带 `id` 且在 `labels` 中的组，无 `id` 组恒不被检查（可假阳性）→ 改为与组 id 无关的图形数不变量「输出图形数 == 输入图形数 − 替换图标数」。
- 修复：`style.json` 中名为 `edge` 的节会改写受保护的连接路径，随后 `--verify` 的 `edges` 必失败导致自相矛盾的 `partial` → 样式候选一律跳过受保护连接路径，`edge` 节按 0 命中记 warning；文档同步。
- 修复：`preview.py` 像素校验 `extrema[0] < 250 or extrema[1] > 5` 对全白、全黑和空栅格都返回“非空白”，空白渲染会被当作有效 PNG → 改为要求明暗跨度 ≥ 8 且非全白（`min < 250`），并清理被判 blank 的文件与本次新建的空目录。
- 修复：渲染库（实测 PyMuPDF）向 stdout 打印 `svg: ignoring external image ...` 等原生告警，`render_pngs` 用 `json.loads(整个 stdout)` 失败，含光栅 `<image>` 的图被误报 `failed_png` → 改为按行提取 JSON 对象，无结果时给出明确错误。
- 修复：`alias` 指向不存在的素材角色时 `KeyError` 裸 traceback、退出码 1 且未写 `result.json` → `build_context` 校验 alias（空值/非字符串/未知角色），按输入非法退出 2 并写失败版 `result.json`。
- 修复：`--reuse` 时旧映射的 `assets`/`alias`/`terms` 反而覆盖输入目录新给的 `assets_map.json`/`case.json`/`spec.json`（优先级反了）→ 映射先载入、输入与 spec 后载入可覆盖。
- 修复：`output_contract`/spec 指定的 PNG 输出路径被计算但未传入 `meta`，`--png` 永远只写 SVG 同目录 `<stem>.png` → `meta` 携带 `png`，按契约/spec 路径渲染；`missing_required_outputs` 同名键去重。
- 修复：不同输入子目录的同名图稿默认输出名相同、后者覆盖前者（`--verify` 随后报 `verify` 失败）→ 默认输出名冲突时以 `<图key><扩展名>` 命名；契约图稿匹配补充“同文件名 stem”规则。
- 修复：`spec.json` 顶层 `slots`/`stages` 与字符串形态 `stage_selector`/`placeholder_selector` 被静默忽略 → 支持字符串选择器，顶层 `slots`/`stages` 作为各图 `spec` 的默认值。
- 修复：`locate()` 的 `os.walk` 未排序（多候选文件时不确定）；错误信息只清洗 `in_dir` 前缀（`--spec`/`--reuse` 等绝对路径会进入 `result.json` 的 `error` 或 stderr）→ 排序遍历，并用正则把剩余机器绝对路径归一为文件名，失败提示同步清洗。
- 新增 `selftest.py`（纯标准库、仅 `tempfile`、198 项检查）与 `VALIDATION.md`（命令、实测数字、未验证限制）；更新本文件“好作品/好效果/版本变更”。
