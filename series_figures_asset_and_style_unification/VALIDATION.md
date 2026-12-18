# VALIDATION · scientific-series-unify（G01）

本文件记录**本地合成样例**的真实运行结果，用于复核 `scripts/unify.py`、`scripts/preview.py` 的行为与 `SKILL.md`/`SUBMISSION.md` 的声明是否一致。所有数字来自本机实际运行（Windows 11 + Git Bash，Python 3.13.14，`PYTHONDONTWRITEBYTECODE=1`）。**本地合成验证，不代表平台分数，也不包含任何正式测试或判分答案。**

## 1. 环境事实

| 项目 | 实测值 |
|---|---|
| Python | 3.13.14（`python --version`） |
| PNG 后端探测 | `rsvg-convert` / `inkscape` / `chromium` / `google-chrome` 均不在 PATH；`cairosvg` 未安装；`PyMuPDF 1.28.6`（`import fitz`）可用，`Pillow` 可用 |
| 在线生图模型 | 无任何可调用工具；未发生在线生图调用 |
| 网络 | 未使用 |
| 测试输入/输出位置 | 全部在 `tempfile.mkdtemp()` 的系统临时目录，跑完删除；skill 目录零写入 |

复跑命令（在 skill 目录下）：

```bash
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py            # 约 13 秒，198 项检查
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py --keep     # 保留临时样例目录供人工查看
```

最近一次运行输出（原样摘录，去掉宿主库的 FutureWarning 行）：

```
skill dir : ...\science_skill/series_figures_asset_and_style_unification
[A] main path: assets + style + terms + --verify
[B] reuse: --reuse style_mapping.json on a new figure
[C] style-only mode (no assets_map) + flat style form
[D] explicit --spec: selector strings, top-level slots, object-form contract value
[E] PNG preview: host branch + simulated no-backend branch
  note  host PNG backend probe: ok=True backend=pymupdf
[F] input errors -> exit 2, atomic refusal, failed result.json
[G] honest partial paths: conflict/unknown labels, zero icons, model log, raster source, contract collision
checks: 198 passed, 0 failed
RESULT: PASS
```

退出码 0。198 项分布：A 73、B 15、C 12、D 7、E 19、F 44、G 26、收尾目录零写入 2（检查数不随宿主有无 PNG 后端变化：E 场景同一契约 PNG 用例在两种宿主上各断言 3 项）。

## 2. 合成样例

由 `selftest.py` 内的纯标准库代码生成（不向仓库写入任何二进制；光栅样例用 `zlib`+`struct` 现场合成 8×8 / 64×48 PNG）：

- `case_A`（主路径）：`case.json`（契约 `unified_figures` 列表 + `mapping_config` JSON 键 + `result_file`，`alias: {"催化": "催化剂"}`）、`style.json`（`text`/`panel`/`edge` 三节，其中 `edge` 节故意指向受保护连接路径）、`terms.csv`（`raw,canonical` 两行）、`assets_map.json`（4 个角色：`λ-探针`→`assets/probe.svg`、`催化剂`→`assets/catalyst.svg`、`反应器 定稿 版`→`assets/reactor.svg`、`产物`→`assets/product.png`）、`figures/f1.svg`（400×200 横排，3 个 `class="stage"` 组，其中 2 个无 `id`，含连接 `<path id="edge-1" marker-end>`、多 `<tspan>` 注释）、`figures/f2.svg`（200×400 竖排，无 `class="stage"`，`<g id="row">` 包住 `a1`/`a2` 两个对象子组，含带 `marker-end` 的内容 `<path>`）。
- `case_B`（纯样式）：无 `assets_map.json`，只有 `style.json`（`panel` 只给 `stroke-width`）、`terms.csv`、`fig.svg`；另有平铺样式键变体（`font_family`/`palette`/`text_color`/`stroke_width`）。
- `case_C`（复用）：仅 `case.json`（`figure: figures/f3.svg`，契约 `unified`）+ `figures/f3.svg`（`<g id="wrap">` 包住 `n1`/`n2`，无 `class="stage"`），通过 `--reuse <A输出>/style_mapping.json` 复用 A 的规则。
- `case_D`（显式 spec）：`spec.json`（`stage_selector: "g.obj"` 字符串、`placeholder_selector: "circle"` 字符串、顶层 `slots`、`figures.fig.output: sub/fig.svg`）、`case.json` 契约值用 `{"type": "path", "value": "sub/fig.svg"}`。
- 负例：`alias` 指向未知角色、`<script>`、`on*` 属性、坏 SVG、坏 `style.json`、缺素材文件、`--strict-labels`+仅第 4 级可命中；冲突标签、未知标签、零占位图形（0 图标）、`--model-log` 含 `ok:false`、光栅源稿+不同子目录同名图稿+契约键 `figures` 冲突。
- PNG 模拟无后端：用临时 `PYTHONPATH` 遮蔽 `fitz`/`pymupdf`/`cairosvg`/`PIL`（模块抛 `ImportError`）并把 `PATH` 指向空目录，再以带 `.png` 契约键的 case A 运行 `--verify`（不传 `--png`，触发自动尝试）。

## 3. 实测结果（按场景）

| 场景 | 命令要点 | 退出码 | `status` | 关键数字 |
|---|---|---|---|---|
| A 主路径 | `--input … --output … --verify` | 0 | `success` | `icons_replaced=5`（f1=3、f2=2）；`problems=[]`；`missing_required_outputs=[]`；`mapping_outputs=["style_mapping.json","out/reuse_config.json"]`；`term_replacements` 3 条；输出 9 文件 13,191 字节 |
| A 标签解析 | 同上 | — | — | `stage-a`: `催化`→`exact:alias`→`催化剂`；`g2`: `版 反应器`→`reverse_unique:assets`→`反应器 定稿 版`（confidence 0.667）；`g3`: `探针`→`reverse_unique:assets`→`λ-探针`（0.5）；`a1`: `λ-探针（定稿）`→`contains:assets`；`a2`: `产物`→`exact:assets`；`label_resolutions` 5 条；f1 `stage_detection=class:stage`，f2 `auto` |
| A 结构/文字 | 同上 | — | — | 12 项 `verify` × 2 图全 `true`；6 个 `<tspan>` 数量不变；`note1` 两行整句“μ-reactor chamber”未被折叠（保持 `["μ-reactor","chamber"]`）；`note2`→`μ反应腔`；`note3`→`["μ-reactor","腔体 A"]`；`edge-1` 属性与输入完全一致；`panel` → `fill=#f8fafc stroke=#cbd5e1 stroke-width=2`；所有 `<text>` → `font-family="Arial, Noto Sans CJK SC, sans-serif"`；`edge` 节 2 次 0 命中 + f2 `panel` 0 命中，均只进 `warnings`/`style_sections_no_match` |
| A 素材与 id | 同上 | — | — | f1 图标 id `icon-f1-stage-a-0`/`icon-f1-g2-0`/`icon-f1-g3-0`（文件内 `id` 无重复）；3 个 `<symbol>`；`symbol` 内部 `asset-x…-grad1`、`url(#asset-x…-grad1)`、`#asset-x…-dot` 同步改名；f2 图标 1 `<use>` 指向与 f1 `g3` 相同的 symbol id；f2 图标 2 `<image href="…" xlink:href="../assets/product.png">`，相对路径从 `out/` 解析到 `assets/product.png` 存在；4 个素材副本与输入逐字节相同；`style_mapping.json` 与 `out/reuse_config.json` 逐字节相同；`font_stacks=[["Arial","Noto Sans CJK SC","sans-serif"]]` |
| A 确定性 | 同输入另起目录重跑 + 覆盖重跑 | 0 | `success` | 两次输出树 SHA-256 均为 `b391896ba49392183c0c6bff6cee081f6153edcd8f65886dff1579134d47766e`（与首轮相同） |
| B 复用 | `--reuse <A>/style_mapping.json --verify` | 0 | `success` | 自动探测 2/2 替换；`n1 exact:assets`、`n2 exact:alias`；`n1` 图标 `<use>` 与 A 的 f1 `stage-a` 图标 href 完全相同；3 个输出文件 + 1 素材副本；`cap`→`μ反应腔`；样式节（含 `Arial, …` 回退栈、`panel` 属性）沿用；`verify` 全 `true` |
| C 纯样式 | `--verify` | 0 | `success` | `generation_mode=offline_style_unify`、`icons_replaced=0`；`styled.svg` 交付；`panel` 得 `stroke=#334155` 且 `warnings` 含 `added default visible stroke #334155`；文本得 `Arial, Noto Sans CJK SC, sans-serif`；`verify` 全 `true`；平铺变体同样成功 |
| D 显式 spec | `--spec spec.json --verify` | 0 | `success` | `icons_replaced=1`（输入 2 个图形只换 `circle`）；`verify` 含 `no_placeholder_left=true`（2−1=1）；k1 图标 `x=1 y=2 w=12 h=12`（顶层 `slots` 生效）；k2 `<rect>` 原样保留；契约对象值回填 `unified="sub/fig.svg"`；`style` 字典生效（`fill=#222222`） |
| E PNG（宿主） | `--png --verify` | 0 | `success` | `png_preview` 2 条（`f1.png`/`f2.png`，后端均为 `pymupdf`），`failed_png=[]`，`problems=[]`，两文件非空；`verify` 全 `true` |
| E 契约 PNG 路径（宿主） | `--verify`（不传 `--png`，契约 `previews: ["previews/f1.png","previews/f2.png"]`） | 0 | `success` | 自动尝试渲染（`warnings` 含 `auto-attempting PNG rendering`）；`png_preview` 2 条且 `png` 为 `previews/f1.png`/`previews/f2.png`；`result.json` 顶层 `previews` 回填同值；`missing_required_outputs=[]`；两 PNG 文件存在 |
| E PNG（模拟无后端） | 遮蔽 fitz/cairosvg/PIL + 空 PATH，带 PNG 契约键，无 `--png` | 3 | `partial` | `problems=["missing_required_outputs","failed_png"]`；`failed_png` 2 条，`png` 为 `previews/f1.png`/`previews/f2.png`，原因为 `no available SVG->PNG backend (tried rsvg-convert, inkscape, cairosvg, chromium/google-chrome, PyMuPDF)`；未写出任何 PNG，`previews/` 目录也不存在；SVG 与 `verify` 完整（`icons_replaced=5`）；`warnings` 含 `auto-attempting PNG rendering` |
| E 空白栅格 | 直接调用 `preview.check_png`/`render`（Pillow 存在时） | — | — | 全白 PNG → `(False, "raster is blank (luminance 255..255)")`；全黑 PNG → `(False, …)`；全白 SVG 经 `render` → `ok=False`、`backend=None`、错误 `pymupdf: raster is blank (luminance 255..255)`，PNG 文件已删除 |
| F 输入错误 ×7 | 见上 | 2 | `failed` | alias→`alias '催化' points to '不存在的角色' which is not an asset role (known roles: 催化剂)`；`<script>`→`active content <script> refused`；`onload`→`event attribute onload refused`；坏 SVG→`SVG parse error in f.svg: mismatched tag…`；坏 JSON→`cannot read JSON style.json…`；缺素材→`asset file for role '催化剂' not found: a/cat.svg`；`--strict-labels`→`unresolved labels: 版 反应器`。每个仅写 `result.json`（`problems=["failed"]`、含 `case_id`/`error` 等契约键），stderr 无 `Traceback`、无机器绝对路径 |
| G 冲突标签 | `--verify` | 3 | `partial` | `problems=["unresolved_labels"]`；`icons_replaced=1`（仅 `s1`）；`s2` 的 `<circle>` 与文字保留、无 `asset-icon`；`conflicting_labels` 含 `催化剂`、`产物` 两个角色；`verify` 全 `true` |
| G 未知标签 | `--verify` | 3 | `partial` | `unresolved_labels[0] = {group:"s2", label:"神秘对象"}`；`s1` 正常替换；`verify` 全 `true` |
| G 零替换 | 无 `--verify` | 3 | `partial` | `problems=["missing_required_outputs","semantic_error"]`，`error` 含 `0 icons were replaced`，`icons_replaced=0`，只写 `result.json` |
| G 模型调用失败 | `--model-log calls.json --verify` | 3 | `partial` | `problems=["failed_model_calls"]`；`generation_mode=online_model_and_vector_reuse`；`model_calls` 1 条、`failed_model_calls` 1 条（原样透传）；`icons_replaced=5`、图稿与 `verify` 完整 |
| G 光栅源稿/同名/键冲突 | `--verify` | 3 | `partial` | `problems=["raster_source_figures"]`；`scan.png` 逐字节复制；`same.svg` 与 `same-2.svg` 分别对应两个输入且互不覆盖；契约键 `figures` 回填 `["scan.png","same.svg","same-2.svg"]`，内部明细在 `figure_details`（3 条）；`missing_required_outputs=[]`；`verify.scan={"skipped":"raster source figure"}`，其余 `true` |
| 收尾目录体检 | `selftest.py` 首尾快照比对 | — | — | skill 目录文件清单+SHA-256 前后一致；无 `__pycache__`/`.pyc` |

## 4. 修复前问题的实测证据（同机、同合成样例）

| 问题 | 修复前实测 | 修复后实测 |
|---|---|---|
| `alias` 指向未知角色 | 退出码 **1**，stderr `KeyError: '不存在的角色'` + Traceback，输出目录为空（无 `result.json`） | 退出码 2，`result.json` `status=failed`，`error` 指明别名与已知角色 |
| 多个无 `id` 的 stage 组图标 id 重复 | f1 输出出现两处 `id="icon-f1-g-0"` | `icon-f1-g2-0`、`icon-f1-g3-0`，文件内 id 唯一 |
| `--verify` 的 `no_placeholder_left` 对无 `id` 组不检查 | 仅统计 `g.get("id") in labels`，无 `id` 组（`g2`/`g3`）永不检查 | 改用图形数不变量（输出图形数 = 输入图形数 − 图标数），D 场景实测 2−1=1 |
| `style.json` 的 `edge` 节与 `--verify` 冲突 | 带 `class="edge"` 的 `edge-1` 被改写为 `stroke="#ff0000" stroke-width="3"`，退出码 3、`problems=["verify"]`、`verify.edges=false` | `edge-1` 原样保留，退出码 0、`verify.edges=true`，`edge` 节记 0 命中 warning |
| 空白栅格被当作有效 PNG | `check_png(全白)=(True,'')`、`check_png(全黑)=(True,'')`；全白 SVG 经 `pymupdf` 渲染返回 `ok=True` 并留下 PNG | 两者均 `False`（`raster is blank …`）；全白 SVG 返回 `ok=False`，PNG 被删除 |
| PyMuPDF 向 stdout 打印原生告警 | `--png --verify`（case A）退出码 3、`problems=["failed_png"]`，f2 的 `failed_png.reason="Expecting value: line 1 column 1 (char 0)"`，但 `out/f2.png` 实际已生成（8109 字节） | 两图均 `png_preview` 成功，退出码 0、`problems=[]` |
| 不同子目录同名输入图稿互相覆盖 | `same`（g1）与 `same-2`（g2）输出都写 `same.svg`，最终只剩 g2 内容，退出码 3、`problems=["verify","raster_source_figures"]` | `same.svg` 与 `same-2.svg` 各自正确，`problems` 只剩 `["raster_source_figures"]` |
| `spec.json` 顶层 `slots` 被忽略 | 在 `spec.json` 顶层写 `slots: {"k1": {"x":1,"y":2,"size":12}}` 时，k1 图标按外接框居中落在 `x=22 y=22 16×16` | k1 图标 `x=1 y=2 12×12` |

以下问题由代码审计发现并修复，修复前未单独留对照运行记录，修复后由 `selftest.py` 覆盖：`--reuse` 时旧映射覆盖新输入（优先级反转）；契约/spec 的 PNG 路径未传入 `meta`（修复后由 E 场景契约 `previews/f1.png`/`previews/f2.png` 实测写入并回填）；字符串形态 `stage_selector`/`placeholder_selector` 被忽略；`locate()` 遍历未排序；`--spec` 等绝对路径进入 `error`/stderr；`missing_required_outputs` 同名键重复；`preview.py` 失败时留下新建空目录；`spec.json` 顶层 `slots`/`stages` 未作用于 auto/spec 图稿。

## 5. 未验证的限制（如实声明）

1. **未真实调用在线生图模型**：本机没有可调用工具，也没有网络。只验证了 `--model-log` 的记录透传、`ok:false` 降级和 `generation_mode`；模型生成素材的画质、提示词模板的实际效果、向量/光栅素材是否符合科学含义均未验证。
2. **PNG 后端只实测了 PyMuPDF 分支与“完全无后端”分支**：`rsvg-convert`、`inkscape`、`cairosvg`、`chromium`/`google-chrome` 四条分支未在本机运行（不在 PATH/未安装）。PyMuPDF 会忽略外部 `<image>`（实测 stderr 提示 `svg: ignoring external image '../assets/product.png'`）且不渲染 CSS marker，其预览图只被像素校验为“非空白”，不代表光栅图标与箭头已渲染。
3. **像素校验只在有 Pillow 时生效**：无 Pillow 的环境里 `preview.py` 返回 `unchecked`，此时空白栅格不会被拒绝（`SKILL.md` 已注明“装有 Pillow 时”）。
4. **未在 Linux 沙箱与 `/skills/weekly-skill`、`/input`、`/app/output` 挂载布局下运行**：本地在 Windows 路径下用 `--input/--output` 绝对路径测试，路径分隔符与只读挂载行为（如 `/skills` 只读时脚本是否仍不写入）未实测；脚本不向自身目录写文件已由目录快照验证。
5. **未做“基础 Agent vs 加载 Skill”的对照实验**：`SUBMISSION.md` 中不存在本地对照的增益数字；平台评分（实际效果/使用增益/创新/可靠体验/生态）未预测。
6. **未覆盖的输入形态**：未测试 `inputs/series/` 深层布局、>2 层嵌套的 stage 组、含 `<style>`/CSS 类的素材 SVG（`<symbol>` 内嵌 CSS 选择器不会被重写 id）、超大图稿、`spec.json` 中 `stages` 字典按组给槽位、`placeholder_selector` 字典的 `id_prefix` 分支、非 UTF-8 的 `terms.csv`、JPEG 素材（`.jpg/.jpeg` 仅代码路径与 `.png` 同分支，未单独造样例）。
7. **跨语言/歧义标签**：没有任何自动语义理解，只按四级字符串匹配 + 显式 `alias`/`terms.csv`；歧义时按设计进入 `unresolved_labels` + `partial`，未验证真实工单里的中文/英文/符号混合标签覆盖率。

## 6. 文件清单（写入本文件前的实测字节数）

| 文件 | 字节 | 说明 |
|---|---|---|
| `SKILL.md` | 15,156 | 入口（100 行），frontmatter `name: scientific-series-unify`，`description` 390 字符 |
| `SUBMISSION.md` | 12,891 | 好任务 / 好作品 / 好效果 / 版本变更 |
| `scripts/unify.py` | 61,856 | 主脚本（1023 行），纯标准库 |
| `scripts/preview.py` | 5,307 | PNG 预览后端探测（163 行），纯标准库 |
| `selftest.py` | 56,503 | 本地自检（791 行），纯标准库、仅 `tempfile` |
| `VALIDATION.md` | 本文件 | 验证记录 |
| `GITHUB_URL.txt` | 67 | 保留的公开链接占位文件 |

全部为 UTF-8 文本，无 `__pycache__`、`.pyc`、二进制或符号链接；文件数、单文件大小与总大小满足 ≤50 文件 / 单文件 ≤500 KB / 总计 ≤2 MB。
