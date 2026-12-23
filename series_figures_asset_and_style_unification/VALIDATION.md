# VALIDATION · scientific-series-unify（G01）

本文件记录**本地合成样例**的真实运行结果，用于复核 `scripts/unify.py`、`scripts/preview.py` 的行为与 `SKILL.md`/`SUBMISSION.md` 的声明是否一致。所有数字来自本次实际运行（Linux 容器，Python 3.12.4，`PYTHONDONTWRITEBYTECODE=1`）。**本地合成验证，不代表平台分数，也不包含任何正式测试或判分答案。**

## 1. 环境事实

| 项目 | 实测值 |
|---|---|
| 运行环境 | Linux 容器（本交接包解压目录），Python 3.12.4 |
| PNG 后端探测 | `rsvg-convert` / `inkscape` / `chromium` / `google-chrome` 均不在 PATH；`cairosvg`、`fitz`/`pymupdf` 未安装；`Pillow 12.2.0` 可用（因此 `preview.py` 的像素校验生效） |
| 在线生图模型 | 无任何可调用工具；未发生在线生图调用 |
| 网络 | 未使用 |
| 测试输入/输出位置 | 全部在 `tempfile.mkdtemp()` 的系统临时目录，跑完删除；skill 目录零写入 |
| 模拟后端 | 仅测试 K 场景：在临时 `PATH` 放一个 `rsvg-convert` 桩（把预制的非空白渐变 PNG 复制到 `-o` 目标），用于验证“PNG 只从 SVG 母版派生”的流程与哈希链，**不是真实渲染器** |

复跑命令（在 skill 目录下）：

```bash
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py          # 约 8–16 秒，261 项检查
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py --keep   # 保留临时样例目录供人工查看
```

最近一次运行输出（原样摘录）：

```
skill dir : .../science_skill/series_figures_asset_and_style_unification
[A] main path: assets + style + terms + --verify
[B] reuse: --reuse style_mapping.json on a new figure
[C] style-only mode (no assets_map) + flat style form
[D] explicit --spec: selector strings, top-level slots, object-form contract value
[E] PNG preview: host branch + simulated no-backend branch
  note  host PNG backend probe: ok=False backend=None
[H] output_contract aliases, optional keys, unmapped required keys, style_check contract key
[I] --reuse governance: changed figure hash, missing keys, repair-or-redo, --repair-reuse
[J] style_check lint: palette / font / collision / overflow findings never flip status
[K] PNG preview derived from the SVG master (simulated rsvg-convert backend)
[F] input errors -> exit 2, atomic refusal, failed result.json
[G] honest partial paths: conflict/unknown labels, zero icons, model log, raster source, contract collision
checks: 261 passed, 0 failed
RESULT: PASS
```

退出码 0。261 项分布：A 86、B 19、C 12、D 7、E 19、H 10、I 19、J 7、K 10、F 44、G 26、收尾目录零写入 2。**检查数不随宿主有无 PNG 后端变化**：E 场景宿主分支与“无后端”分支各 5 项断言（本轮给无后端分支补了 `failed_png` 目标路径断言，修复了此前无后端宿主少 1 项导致 197 vs 198 的计数差异）。多次计时 7.5–16.2 秒（首次冷启动 23.7 秒）。

## 2. 合成样例

由 `selftest.py` 内的纯标准库代码生成（不向仓库写入任何二进制；光栅样例用 `zlib`+`struct` 现场合成 8×8 / 64×48 PNG，K 场景再合成 32×32 渐变 PNG）：

- `case_A`（主路径）：`case.json`（契约 `unified_figures` 列表 + `mapping_config` JSON 键 + `result_file`，`alias: {"催化": "催化剂"}`）、`style.json`（`text`/`panel`/`edge` 三节，其中 `edge` 节故意指向受保护连接路径）、`terms.csv`（`raw,canonical` 两行）、`assets_map.json`（4 个角色：`λ-探针`→`assets/probe.svg`、`催化剂`→`assets/catalyst.svg`、`反应器 定稿 版`→`assets/reactor.svg`、`产物`→`assets/product.png`）、`figures/f1.svg`（400×200 横排，3 个 `class="stage"` 组，其中 2 个无 `id`，含连接 `<path id="edge-1" marker-end>`、多 `<tspan>` 注释；`note3` 放在 `x=200 y=190`，使主路径的样式 lint 为干净基线）、`figures/f2.svg`（200×400 竖排，无 `class="stage"`，`<g id="row">` 包住 `a1`/`a2` 两个对象子组，含带 `marker-end` 的内容 `<path>`）。
- `case_B`（纯样式）：无 `assets_map.json`，只有 `style.json`（`panel` 只给 `stroke-width`）、`terms.csv`、`fig.svg`；另有平铺样式键变体（`font_family`/`palette`/`text_color`/`stroke_width`）。
- `case_C`（复用）：仅 `case.json`（`figure: figures/f3.svg`，契约 `unified`）+ `figures/f3.svg`（`<g id="wrap">` 包住 `n1`/`n2`，无 `class="stage"`），通过 `--reuse <A输出>/style_mapping.json` 复用 A 的规则。
- `case_D`（显式 spec）：`spec.json`（`stage_selector: "g.obj"` 字符串、`placeholder_selector: "circle"` 字符串、顶层 `slots`、`figures.fig.output: sub/fig.svg`）、`case.json` 契约值用 `{"type": "path", "value": "sub/fig.svg"}`。
- `case_H`（契约）：`deliverables` 别名 + `style_check: reports/style_check.json` + 可选项 `{"required": false}`；`outputs_contract` 中必填键 `figure_extra` 缺路径；spec 的空 `output_contract` 回落 case。
- `case_I`（复用治理）：由 A 的确认映射派生——删 `terms` 键、删 `style`/`style_sections`、删 `figures.*.sha256`、改动 `f1.svg` 后再用 `--reuse`；分别测试拒绝与 `--repair-reuse`。
- `case_J`（样式 lint）：`style.json` 的 `text` 节被 spec 的 `style_sections` 改成 `.keep` 选择器；面板带 `color="#ff0000"`、两个重叠的 `.keep` 标签、一个越界且字体/字号不在白名单的 `.free` 标签。
- `case_K`（母版→PNG）：case_A + 临时 `rsvg-convert` 桩，`--png --verify`。
- 负例：`alias` 指向未知角色、`<script>`、`on*` 属性、坏 SVG、坏 `style.json`、缺素材文件、`--strict-labels`+仅第 4 级可命中；冲突标签、未知标签、零占位图形（0 图标）、`--model-log` 含 `ok:false`、光栅源稿+不同子目录同名图稿+契约键 `figures` 冲突。
- PNG 模拟无后端：用临时 `PYTHONPATH` 遮蔽 `fitz`/`pymupdf`/`cairosvg`/`PIL`（模块抛 `ImportError`）并把 `PATH` 指向空目录，再以带 `.png` 契约键的 case A 运行 `--verify`（不传 `--png`，触发自动尝试）。

## 3. 实测结果（按场景）

| 场景 | 命令要点 | 退出码 | `status` | 关键数字 |
|---|---|---|---|---|
| A 主路径 | `--input … --output … --verify` | 0 | `success` | `icons_replaced=5`（f1=3、f2=2）；`problems=[]`；`missing_required_outputs=[]`；`mapping_outputs=["style_mapping.json","out/reuse_config.json"]`；`term_replacements` 3 条；输出 10 文件 18,606 字节；`artifacts` 9 条且 `artifacts_consistent=true`；`reuse_check` 不出现 |
| A 标签解析 | 同上 | — | — | `stage-a`: `催化`→`exact:alias`→`催化剂`；`g2`: `版 反应器`→`reverse_unique:assets`→`反应器 定稿 版`（confidence 0.667）；`g3`: `探针`→`reverse_unique:assets`→`λ-探针`（0.5）；`a1`: `λ-探针（定稿）`→`contains:assets`；`a2`: `产物`→`exact:assets`；`label_resolutions` 5 条；f1 `stage_detection=class:stage`，f2 `auto` |
| A 结构/文字 | 同上 | — | — | 13 项 `verify` × 2 图全 `true`（含 `master_hash_matches`）；6 个 `<tspan>` 数量不变；`note1` 两行整句“μ-reactor chamber”未被折叠（保持 `["μ-reactor","chamber"]`）；`note2`→`μ反应腔`；`note3`→`["μ-reactor","腔体 A"]`；`edge-1` 属性与输入完全一致；`panel` → `fill=#f8fafc stroke=#cbd5e1 stroke-width=2`；所有 `<text>` → `font-family="Arial, Noto Sans CJK SC, sans-serif"`；`edge` 节 2 次 0 命中 + f2 `panel` 0 命中，均只进 `warnings`/`style_sections_no_match` |
| A 素材与 id | 同上 | — | — | f1 图标 id `icon-f1-stage-a-0`/`icon-f1-g2-0`/`icon-f1-g3-0`（文件内 `id` 无重复）；3 个 `<symbol>`；`symbol` 内部 `asset-x…-grad1`、`url(#asset-x…-grad1)`、`#asset-x…-dot` 同步改名；f2 图标 1 `<use>` 指向与 f1 `g3` 相同的 symbol id；f2 图标 2 `<image href="…" xlink:href="../assets/product.png">`，相对路径从 `out/` 解析到 `assets/product.png` 存在；4 个素材副本与输入逐字节相同；`style_mapping.json` 与 `out/reuse_config.json` 逐字节相同；`font_stacks=[["Arial","Noto Sans CJK SC","sans-serif"]]` |
| A 样式 lint | 同上 | — | — | `style_check.json` schema `series-style-check/1`、`figures_checked=["f1","f2"]`；6 项 checks 全 `true`、issues 全 0；`palette.declared=["#0f172a","#475569","#cbd5e1","#f8fafc"]`；字体白名单 `["Arial, Noto Sans CJK SC, sans-serif"]`、字号白名单 `["13"]`；5 个图标全部溯源到角色、4 个素材副本 `match=true`；`result.json` 的 `style_check` 摘要 `ok=true` |
| A 母版哈希 | 同上 | — | — | mapping/props：f1 输入 sha `13810bcc7c10…`、输出 `9cf31918a2e5…`；f2 输入 `892bfef6f662…`、输出 `c98342654910…`；`artifacts` 含 `svg_master`/`style_mapping`/`style_check`/`asset_copy`，逐条 sha 与磁盘一致 |
| A 确定性 | 同输入另起目录重跑 + 覆盖重跑 | 0 | `success` | 两次输出树 SHA-256 均为 `86bb496b99355cfb14e67415bf7c59f4d507a0706b12e917524d315ea955ff91` |
| B 复用（新增图） | `--reuse <A>/style_mapping.json --verify` | 0 | `success` | 自动探测 2/2 替换；`n1 exact:assets`、`n2 exact:alias`；`n1` 图标 `<use>` 与 A 的 f1 `stage-a` 图标 href 完全相同；5 个输出文件 8,828 字节；`cap`→`μ反应腔`；样式节（含 `Arial, …` 回退栈、`panel` 属性）沿用；`verify` 全 `true`；`reuse_check.action="none"`、`missing_keys=[]`、`mismatched=[]`、`figures_checked=[{f3, match: null}]`；`style_check` 对 f3 全过 |
| C 纯样式 | `--verify` | 0 | `success` | `generation_mode=offline_style_unify`、`icons_replaced=0`；4 个输出文件 6,245 字节；`styled.svg` 交付；`panel` 得 `stroke=#334155` 且 `warnings` 含 `added default visible stroke #334155`；文本得 `Arial, Noto Sans CJK SC, sans-serif`；`verify` 全 `true`；`style_check` 全过；平铺变体同样成功 |
| D 显式 spec | `--spec spec.json --verify` | 0 | `success` | `icons_replaced=1`（输入 2 个图形只换 `circle`）；`verify` 含 `no_placeholder_left=true`（2−1=1）；k1 图标 `x=1 y=2 w=12 h=12`（顶层 `slots` 生效）；k2 `<rect>` 原样保留；契约对象值回填 `unified="sub/fig.svg"`；`style` 字典生效（`fill=#222222`） |
| E PNG（宿主无后端） | `--png --verify` | 3 | `partial` | `problems=["failed_png"]`；`failed_png` 2 条（`out/f1.png`/`out/f2.png`，原因 `no available SVG->PNG backend (tried rsvg-convert, inkscape, cairosvg, chromium/google-chrome, PyMuPDF)`）；未写出 PNG；SVG 与 `verify` 完整（`icons_replaced=5`） |
| E 契约 PNG 路径 | `--verify`（不传 `--png`，契约 `previews: ["previews/f1.png","previews/f2.png"]`） | 3 | `partial` | `warnings` 含 `auto-attempting PNG rendering`；`failed_png` 按契约路径 2 条；`previews/` 目录不存在；`missing_required_outputs` 含 `previews`；SVG 与 `verify` 完整 |
| E 模拟无后端 | 遮蔽 fitz/cairosvg/PIL + 空 PATH，带 PNG 契约键，无 `--png` | 3 | `partial` | `problems=["missing_required_outputs","failed_png"]`；`failed_png` 2 条且原因 `no available SVG->PNG backend …`；未写出任何 PNG；`warnings` 含自动尝试；`verify` 全 `true`、`icons_replaced=5` |
| E 空白栅格（单测） | 直接调用 `preview.check_png`/`render`（Pillow 存在） | — | — | 全白 PNG → `(False, "raster is blank (luminance 255..255)")`；全黑 PNG → `(False, …)`；全白 SVG 经 `render` 因本机无后端返回 `ok=False`（PNG 未生成）；`check_png` 的空白拒绝逻辑已独立验证 |
| H 契约别名/必填键 | `--verify` | 0/2 | `success`/`failed` | `deliverables` 成功、`unified="o.svg"`、`style_check="reports/style_check.json"`、`style_check_summary.outputs=["style_check.json","reports/style_check.json"]`、`notes` 可选项不臆造；`figure_extra` 缺路径 → 退出 2、`error` 点名键、只写 `result.json`；空 spec 契约回落 case（`unified="case/o.svg"`） |
| I 复用治理 | 见 `case_I` | 0/2 | `success`/`failed` | 同一映射原样复用：`action="none"`、2 图 checked；删 `terms`：退出 2、`action="repair"`、`missing_keys=["terms"]`、只写 `result.json`；`--repair-reuse` 后 `repaired=true`、warning、映射恢复完整；删 `style`+`style_sections`：即使 `--repair-reuse` 仍退出 2、`action="redo"`、`unusable`；删 `figures.*.sha256`：退出 2、`action="redo"`、两图 reason `confirmed figure record has no input sha256`；改 `f1.svg`：退出 2、`action="redo"`、mismatched `13810bcc7c10` → `4f8fac6d4eb4`，`error` 含 `repair-or-redo` 与 `--repair-reuse`；`--repair-reuse` 后退出 0、`action="repair"`、新哈希写回映射、`verify` 全 `true` |
| J 样式 lint 违规 | `--spec spec.json --verify` | 0 | `success` | `problems=[]`（lint 不翻转状态）；`verify` 全 `true`；`style_check`：`palette=false(1)`、`font_family=false(1)`、`font_size=false(1)`、`label_collisions=false(1)`、`label_overflow=false(1)`、`icon_sources=true(0)`、`summary.ok=false`；`warnings` 含 `style_check reported issue(s)`；`result.json` 的 `style_check.ok=false` |
| K 母版→PNG（模拟后端） | `--png --verify`，临时 `rsvg-convert` 桩 | 0 | `success` | `png_preview` 2 条（后端 `rsvg-convert`，`source`/`derived_from` 均为 `out/f1.svg`/`out/f2.svg`）；`source_sha256` 等于对应 SVG 母版哈希（f1 `9cf31918a2e5…`）；PNG sha 均为 `3991d790bc51…`（桩写入同一张渐变 PNG）；`verify` 含 `derived_png_matches_master=true`；`figures[].derived`、映射 `figures.<key>.derived`、`artifacts` 的 `png_preview` 三处哈希链一致；`artifacts_consistent=true`；12 个输出文件 22,420 字节 |
| F 输入错误 ×7 | 见上 | 2 | `failed` | alias→`alias '催化' points to '不存在的角色' which is not an asset role (known roles: 催化剂)`；`<script>`→`active content <script> refused`；`onload`→`event attribute onload refused`；坏 SVG→`SVG parse error in f.svg: mismatched tag…`；坏 JSON→`cannot read JSON style.json…`；缺素材→`asset file for role '催化剂' not found: a/cat.svg`；`--strict-labels`→`unresolved labels: 版 反应器`。每个仅写 `result.json`（`problems=["failed"]`、含 `case_id`/`error` 等契约键），stderr 无 `Traceback`、无机器绝对路径 |
| G 冲突标签 | `--verify` | 3 | `partial` | `problems=["unresolved_labels"]`；`icons_replaced=1`（仅 `s1`）；`s2` 的 `<circle>` 与文字保留、无 `asset-icon`；`conflicting_labels` 含 `催化剂`、`产物` 两个角色；`verify` 全 `true` |
| G 未知标签 | `--verify` | 3 | `partial` | `unresolved_labels[0] = {group:"s2", label:"神秘对象"}`；`s1` 正常替换；`verify` 全 `true` |
| G 零替换 | 无 `--verify` | 3 | `partial` | `problems=["missing_required_outputs","semantic_error"]`，`error` 含 `0 icons were replaced`，`icons_replaced=0`，只写 `result.json` |
| G 模型调用失败 | `--model-log calls.json --verify` | 3 | `partial` | `problems=["failed_model_calls"]`；`generation_mode=online_model_and_vector_reuse`；`model_calls` 1 条、`failed_model_calls` 1 条（原样透传）；`icons_replaced=5`、图稿与 `verify` 完整 |
| G 光栅源稿/同名/键冲突 | `--verify` | 3 | `partial` | `problems=["raster_source_figures"]`；`scan.png` 逐字节复制；`same.svg` 与 `same-2.svg` 分别对应两个输入且互不覆盖；契约键 `figures` 回填 `["scan.png","same.svg","same-2.svg"]`，内部明细在 `figure_details`（3 条）；`missing_required_outputs=[]`；`verify.scan={"skipped":"raster source figure"}`，其余 `true` |
| 收尾目录体检 | `selftest.py` 首尾快照比对 | — | — | skill 目录文件清单+SHA-256 前后一致；无 `__pycache__`/`.pyc` |

## 4. 本轮修复/加固的实测证据

| 问题 | 修复前实测（同机） | 修复后实测 |
|---|---|---|
| 多节选择器重叠（`text` 后 `caption` 覆盖同一文本）时 `style_applied` 误报 | 临时样例 `style_sections: {"caption": ".caption"}`：退出码 3、`status=partial`、`problems=["verify"]`，`style_check` 同时报 `palette=2/label_collisions=1/label_overflow=1` | 同一输入重跑：退出码 0、`status=success`、`problems=[]`、`verify.<key>` 全 `true`、`style_check` 仍如实报违规（J 场景及该样例均验证） |
| 契约键恰名为 `style_check` 时摘要覆盖路径 | `result.json` 的 `style_check` 是字符串 `"reports/sc.json"`，lint 摘要丢失（手工探针实测） | `style_check="reports/style_check.json"` 且 `style_check_summary.outputs=["style_check.json","reports/style_check.json"]`（H 场景断言） |
| 旧映射缺 `figures.<key>.sha256` 可被静默接受 | 旧版映射没有该字段，复用不会拦截（本轮新增字段前无此校验） | 移除 f1/f2 的 `sha256` 后 `--reuse` → 退出 2、`action="redo"`、逐图 reason `confirmed figure record has no input sha256`（I 场景断言） |
| 无后端宿主比有后端宿主少 1 项自检断言 | 本机（无 PNG 后端）此前 `197 passed`，有 PyMuPDF 的宿主为 `198` | 无后端分支补 `failed_png` 目标路径断言，基线稳定 198，本轮总计 261（A/B/E 等新增断言后） |
| 契约根键为空对象/只有元键时遮蔽 case 契约 | 代码审计：`contract_items` 在 spec 上得到空列表即 `return []`，不再看 case | 改为无可用项继续回落；H 场景空 spec 契约回落 `unified="case/o.svg"`（selftest 断言） |
| 输入通过校验后、处理前没有落盘结果 | 处理中意外中断时输出目录没有 `result.json` | 新增 `write_skeleton`：先写 `status=partial`、`stage=processing`、`problems=["incomplete"]` 的骨架，终算覆盖（A/B/C 等所有正常路径的最终结果均验证为完整结果） |

### 首轮已记录的历史修复证据（Windows 11 + Python 3.13，本轮未复测，仅存档）

| 问题 | 修复前实测 | 修复后实测 |
|---|---|---|
| `alias` 指向未知角色 | 退出码 1，stderr `KeyError` + Traceback，无 `result.json` | 退出码 2，`result.json` `status=failed` |
| 多个无 `id` 的 stage 组图标 id 重复 | f1 出现两处 `id="icon-f1-g-0"` | `icon-f1-g2-0`、`icon-f1-g3-0` 唯一 |
| `--verify` 的 `no_placeholder_left` 忽略无 `id` 组 | 无 `id` 组（`g2`/`g3`）永不检查 | 图形数不变量（输出=输入−图标数） |
| `style.json` 的 `edge` 节改写连接路径 | 退出码 3、`problems=["verify"]` | `edge-1` 原样保留、退出 0 |
| 空白栅格被当作有效 PNG | `check_png(全白/全黑)=(True,'')` | 均 `False`（`raster is blank …`） |
| PyMuPDF 向 stdout 打印告警 | `--png --verify` 误报 `failed_png` | 按行解析 JSON，成功 |
| 不同子目录同名输入图稿互相覆盖 | 只剩 `same.svg` 后一份 | `same.svg`/`same-2.svg` 各自正确 |
| `spec.json` 顶层 `slots` 被忽略 | 图标按外接框居中 | 顶层 `slots` 生效（`x=1 y=2 12×12`） |

## 5. 未验证的限制（如实声明）

1. **未真实调用在线生图模型**：本机没有可调用工具，也没有网络。只验证了 `--model-log` 的记录透传、`ok:false` 降级和 `generation_mode`；模型生成素材的画质、提示词模板的实际效果、向量/光栅素材是否符合科学含义均未验证。
2. **本容器没有任何真实 SVG→PNG 后端**：`rsvg-convert`、`inkscape`、`cairosvg`、`chromium`/`google-chrome`、PyMuPDF 均不可用；因此只实测了“完全无后端”分支与临时 `rsvg-convert` 桩（K 场景）验证的母版→PNG 哈希链。桩不渲染 SVG，真实渲染器的版面/字形保真、PyMuPDF 忽略外部 `<image>` 且不渲染 CSS marker 的行为本轮未重测（首轮在 Windows + PyMuPDF 上记录过）。
3. **像素校验依赖 Pillow**：无 Pillow 时 `preview.py` 返回 `unchecked`，空白栅格不会被拒绝（`SKILL.md` 已注明）。
4. **样式 lint 是估算**：`label_collisions`/`label_overflow` 按字号与字符宽度估算文本外接框（CJK 按 1 个字号、拉丁按 0.55），不是渲染测量；`palette` 只检查被样式节命中的元素，未改动的底图/`<symbol>` 内部不在检查范围。
5. **`--repair-reuse` 不判断语义**：脚本只核对哈希与结构，无法判断改动后的图稿科学内容是否正确；需人工先核对再使用。旧版映射缺少 `figures.<key>.sha256` 会按设计要求 repair-or-redo。
6. **未在 `/skills/weekly-skill`、`/input`、`/app/output` 挂载布局下运行**：本轮在 Linux 绝对路径下用 `--input/--output` 测试；只读挂载行为与平台容器权限未实测（脚本不向自身目录写文件已由目录快照验证）。
7. **未覆盖的输入形态**：未测试 `inputs/series/` 深层布局、>2 层嵌套的 stage 组、含 `<style>`/CSS 类的素材 SVG（`<symbol>` 内嵌 CSS 选择器不会被重写 id）、超大图稿、`spec.json` 中 `stages` 字典按组给槽位、`placeholder_selector` 字典的 `id_prefix` 分支、非 UTF-8 的 `terms.csv`、JPEG 素材（`.jpg/.jpeg` 仅代码路径与 `.png` 同分支，未单独造样例）。
8. **跨语言/歧义标签**：没有任何自动语义理解，只按四级字符串匹配 + 显式 `alias`/`terms.csv`；歧义时按设计进入 `unresolved_labels` + `partial`，未验证真实工单里的中文/英文/符号混合标签覆盖率。
9. **本轮未在 Windows 上重跑**：首轮在 Windows 11 + Python 3.13 运行；本轮全部实测在 Linux 容器 Python 3.12.4。路径分隔符（`os.path`/POSIX 分支）与 `fake_rsvg_env` 在非 POSIX 平台会跳过 K 场景（K 不在 Windows 上执行，文档已注明）。

## 6. 文件清单（写入本文件前的实测字节数）

| 文件 | 字节 | 说明 |
|---|---|---|
| `SKILL.md` | 21,685 | 入口（118 行），frontmatter `name: scientific-series-unify`，`description` 441 字符 |
| `SUBMISSION.md` | 21,777 | 好任务 / 好作品 / 规则可核验表 / 好效果 / 版本变更（R8） |
| `scripts/unify.py` | 83,925 | 主脚本（1349 行），纯标准库 |
| `scripts/preview.py` | 5,307 | PNG 预览后端探测（163 行），纯标准库 |
| `selftest.py` | 78,965 | 本地自检（1031 行，261 项检查），纯标准库、仅 `tempfile` |
| `VALIDATION.md` | 本文件 | 验证记录 |
| `GITHUB_URL.txt` | 93 | 保留的公开链接占位文件 |

全部为 UTF-8 文本，无 `__pycache__`、`.pyc`、二进制或符号链接；文件数、单文件大小与总大小满足 ≤50 文件 / 单文件 ≤500 KB / 总计 ≤2 MB。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**261 passed, 0 failed**，耗时约 10 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
