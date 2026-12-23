# D3 · 科研数据可视化：可回放科研图件 —— 提交说明

本目录即 Skill 根：`SKILL.md`（frontmatter `name: scientific-figure-pipeline`，无题号前缀），
脚本入口 `scripts/choose_chart.py` + `scripts/make_figure.py`，独立审计 `scripts/audit.py`，
面板支持 `scripts/panels.py` 与 `scripts/figlib/`（Python 3.9+；**必需依赖** `matplotlib>=3.5`；
**可选** `PyMuPDF`，缺失时 PDF 读回诚实降级为 `partial`；`fontTools` 缺失时字形覆盖检查
标记 `checked=false`）。清洗、统计与独立审计核心仅用标准库；所有脚本顶部
`sys.dont_write_bytecode = True`，运行不污染只读 Skill 目录。本地自测 `selftest.py`
（**88 项断言**，临时目录内完成），实测记录 `VALIDATION.md`。

## 好任务

科研图件需要把源数据到成图的每一步留下可核对依据：逐行清洗、单位换算、逐点来源、
分组统计量、误差定义、轴标签与单位、300 dpi 导出以及陌生目录中的逐字节重跑。高频失分
集中在：契约要求的输出名与工具自身固定产物名冲突导致整跑失败；非路径契约字段永远无法
满足；部分覆盖输出名即报错；图表选型与数据结构不匹配；散点/分布/相关性图只有冒烟测试
而无独立坐标核验；小画布/长标签/窄控制台把本可成功的运行变成失败或产出缺轴标签的图。

## 好作品

```sh
# 1) 选型（可选但推荐）：写出带候选/否决/编码/反模式的 plan.json
python -B <SKILL_DIR>/scripts/choose_chart.py --input <INPUT_CSV_OR_SQLITE> \
    --out <WORK> --goal "compare group means" --unit mg
# 2) 出图
python -B <SKILL_DIR>/scripts/make_figure.py --input <INPUT_CSV_OR_SQLITE> \
    --plan <WORK>/plan.json --contract /input/case.json --out /app/output
# 3) 重放校验（可选）：逐文件 SHA-256 比对，差异即 failed/stage=verify
python -B <SKILL_DIR>/scripts/make_figure.py --input <INPUT_CSV_OR_SQLITE> \
    --plan <WORK>/plan.json --contract /input/case.json --out /app/output --verify
```

`plan.json` 写真实列名、`kind`（`group`/`box`/`hist`/`heatmap`/`scatter`/`line`，选型表见
`SKILL.md`）、`error`、尺寸 `dpi`、单位/换算、`outputs`（允许部分覆盖与安全子路径）与
`contract_values`（回填自由文本契约字段）；`choose_chart.py` 生成的 plan 另含
`chart_choice`（2–3 候选、被否方案与理由、编码方案、9 项反模式检查）。案例差异只走
`plan.json` 或命令行。

关键流程：CSV/只读 SQLite 读取（`mode=ro` + `query_only`，rowid 稳定定位）→ 清洗（整行
去重、缺失/非数值/未知单位逐行留痕）→ 统计（均值、ddof=1 SD、SEM、type-7 分位数、分箱
计数、逐对 Pearson r）→ 渲染（300 dpi PNG + 纯矢量 PDF，字体嵌入，`font.family` 列表实现
CJK 逐字形回退，边距按刻度行数/宽度自适应）→ `marks.csv` 逐点/逐组/逐格落盘 → `stats.json`
单源统计量 → `caption.md`（组序、n、误差或分箱定义、单位、清洗计数、无显著性声明）→
QA 读回核验（PNG 像素/dpi、PDF 文本/纯矢量/字体嵌入/坐标读回、版面 bbox lint、fontTools
cmap 缺字检查）→ `audit.py` 不导入绘图模块、仅标准库从原始输入独立复算全部数字并核对
`stats.json` → `plot.py` 回放到全新目录逐字节一致，`--verify` 把图件/qa/stats/audit 哈希一起比对。

**契约能力**：`qa=qa.json`、`marks=cleaned.csv` 等命名直接命中（内部元数据移入 `_meta/`）；
非路径契约字段按固定值/allowed 集合/运行状态自动回填，`n_groups`/`n_variables` 由结果回填，
`contract_values` 可显式提供自由文本；`plan.outputs` 部分覆盖与默认名合并后才校验；契约
path 值允许安全相对子路径（`figures/fig1.png`）或指向 `--out` 内部的绝对路径，无法安全
映射的声明忽略并记 limitations 而不拖垮整跑；case 文件没有 `output_contract` 或
`--contract` 文件缺失时降级为 `partial` 并写明原因，不把 case 元数据误当契约；`needs_input`
路径同样写出 `output_contract_check` 与 `plan.template.json`。

**适用条件与边界**：单图/多面板、分组比较、分布、相关性与散点/趋势图件，以及需要来源
追溯与可重放交付的场景。不负责统计显著性推断、色觉模拟、期刊自动认证或图像美化；
`unit_column`/`scale` 不作用于 heatmap（相关系数对线性缩放不变，如实记录）。

## 好效果（本地合成验证，不代表平台分数）

以下来自本轮 R8 的 Linux 沙箱实测（Python 3.12.12 + matplotlib 3.10.9 + Pillow 12.2.0 +
fontTools 4.62.1；**本沙箱无 PyMuPDF**，PDF 读回按设计降级为 `partial`；有 PyMuPDF 时
同类断言期望 `status=ok`。命令与逐项数字见 `VALIDATION.md`，非平台案例、非平台评分）：

- **出图与核验**：自建 7 组合成数据（group 13 行含重复/空值/非数值、box、hist、4×4
  heatmap、2 面板×3 系列 scatter、line）全部退出码 0、`audit_ok=true`、`audit.py` 独立复算
  `ok=true`；分组 A/B/C 的 n/mean/SD/SEM 与 `statistics.stdev` 独立复算一致（A：n=4，
  mean=3.5，sd=1.9148542155126762；B：n=5，mean=12.8，sd=2.280350850198276；C：n=1 不画
  误差棒），口径等式 `n_plotted == cleaned 行数 == point marks 行数 == Σn = 10` 成立；
  box 五数+IQR、hist 分箱计数 `[3,5,4,1,2]`、heatmap 16 格 r 均与独立实现一致；
  默认 group 出图 PNG 1771×1122 px @300 dpi、共 24 个文件（含 `stats.json`/`_meta`）。
- **图表选择与反模式**：`choose_chart.py` 对 `group.csv`（goal=compare group means）给出
  2 个候选 + 3 个被否方案（均带理由）、9 项反模式检查且 0 触发；8 组且无单位的输入触发
  `too_many_categories` 与 `missing_unit`，主图仍产出、`status=partial`、`audit_ok=true`；
  `make_figure.py` 把 `chart_choice` 原样回显到 `result.json` 与 `qa.json` 并重算触发项。
- **统计量单源**：`stats.json`（`schema=stats/v1`）的 groups 与 `result.json` 逐项相等；
  手动把 A 组 mean 加 1 后 `audit.py` 退出 1 并报告 `stats.json` 不一致（未篡改时退出 0）。
- **排版 lint 与字形**：90×60 mm 小画布下 box/hist/heatmap/scatter 的 `layout_lint.ok=true`
  （修复了 locator 视图外 tick 的假越界与热图色标压住末列标注）；90 mm 画布放不下的长标题
  被报 `text_out_of_canvas`（含 bbox）→ `status=partial`、退出 0、图件保留、audit 仍 ok；
  `U+E000` 缺字被 `glyph_coverage.missing` 记录（`font_chain` 为列表，含 CJK 回退字体）。
- **`--verify` 重放**：同输入/plan/契约重跑后逐文件哈希一致（`verify.json` 记录 23 个文件，
  含 PNG、qa、`stats.json`）；改动 `caption.md` 后 `--verify` 退出 2、`verify.json.ok=false`、
  `result.json` 被改写为 `status=failed, stage=verify`；无既有 `result.json` 时同样结构化失败。
- **确定性**：由 `selftest.py` 覆盖的 group 第二次运行与 `plot.py` 回放、heatmap 回放均为
  **逐文件 SHA-256 全同**（含 `stats.json`/`chart_choice`/audit）。边界：PNG/PDF 记录
  matplotlib 版本但无时间戳，换版本后仅图件字节变化。
- **异常与降级**：缺输入/空文件/只有表头/坏 JSON/plan 非对象/未知 kind/未知 error/非法输出名
  均退出码 2、`failed`、写 `result.json`（含 `case_id`、契约检查、脱敏 traceback），stderr
  仅一行 `FAILED:`、无裸 traceback；缺列与 scatter 缺 `x`/`values` 退出码 3 + `needs_input`
  + `plan.template.json`；拦截 `matplotlib` → 2 + 安装提示；拦截 `PyMuPDF` → 0 + `partial`
  + audit 仍 ok；`--contract` 缺失或 case.json 无 `output_contract` → 0 + `partial` + 说明。
- **布局与终端回归**：长中文组名在 box 中换行不重叠；10 组时如实记
  `x tick labels are tight`；GBK/非 GBK 窄控制台下组名 `A✓` 仍为 `rc=0`、合法 JSON 摘要。
- **自测**：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py` →
  `88 passed, 0 failed, 88 checks in 74.2 s`（Linux 沙箱，单次耗时随机器负载在 74.2–146.7 s 间波动；含 Skill 目录前后哈希一致、无
  `__pycache__`）。
- **相对朴素做法**（本地自建样例的定性对照，未做平台白板对照）：直接让通用绘图脚本出图
  时，误差线定义、ddof、逐点来源、清洗计数、图型选择理由、版面/字形检查、PDF 文本/矢量
  读回与契约字段通常要人工补；本 Skill 在一次调用内同时产出图件、逐点/逐组 marks、
  `stats.json`、图注、QA、独立审计与可回放脚本，并把不确定处写入 `limitations`/`status`。
  **这不是平台分数，也不代表相对基础 Agent 的实测增益。**

## 版本变更（R8）

落地第二轮调研的 5 条做法（来源：`Alto-R/nature-figure-craft` 的 chart-type-chooser、
`everynight31/nature-scivis-studio` 的 figure_lint、`figrecipe` 的逐字形回退、96 分标杆的
`--verify`、`66Union` 的单源数字）：

1. **图表选择可核验**（新增 `scripts/choose_chart.py`、`scripts/figlib/choice.py`）：
   按真实列画像 + `--goal` 生成 `plan.json`，含 2–3 个候选图型与理由、被否方案（pie/
   dual_axis/bar 等）与理由、位置/颜色/形状/面积/分面编码方案、9 项反模式检查。
   `make_figure.py` 运行时按实际数据重算反模式并回显到 `result.json`/`qa.json`；触发项只
   降 `partial` + limitations，不阻断主图。
2. **渲染器 bbox 排版 lint**（新增 `scripts/figlib/lint.py`，group/box/hist/heatmap/
   scatter/line 全部接入）：对可见文字实测 bbox，报 `text_out_of_canvas` / `text_overlap` /
   `min_font_size` / `legend_overlaps_axes`（带 bbox 与面积），写 `qa.json.layout_lint`；
   warnings 不阻断主图，只 `partial` + limitations，`audit.py` 核对警告是否披露。
   修复两个真实缺陷：① locator 在视图外的 tick（如 ylim 20 却生成 tick 24）从未真正绘制，
   却被 bbox 当成越界——lint 现在只量 `axis._update_ticks()` 真正绘制的 tick；② 90×60 mm
   热图色标刻度/标签与最后一列 `+1.00\nn=10` 重叠——收窄矩阵区并把色标右移，两种画布均通过。
3. **CJK 逐字形回退 + 缺字检查**（`figlib/kit.py`）：`font.family` 写成列表（选定字体 →
   已装 CJK 字体 → DejaVu Sans）；用 `fontTools` cmap 对标签全部码位做覆盖检查，缺字写
   `glyph_coverage.missing`（字符+码位）+ limitations/`partial`；无 fontTools 时
   `checked=false`，不伪造通过。
4. **`--verify` 重放**（`scripts/make_figure.py`）：按相同 `--input/--plan/--contract`
   重渲染到临时目录，逐文件 SHA-256 比对（PNG/PDF、qa、`stats.json`、marks、cleaned、
   caption、audit、`_meta`），写 `verify.json`（含 `checked_names`）；任何差异把
   `result.json` 改写为 `status=failed, stage=verify` 并退出 2；无既有结果时也结构化失败。
5. **单源统计量**（`scripts/make_figure.py` + `scripts/audit.py`）：新增 `stats.json`
   （`schema=stats/v1`），图中统计量只从它来；`audit.py` 从原始输入独立重算并逐项比对
   `stats.json`，篡改任一数字即审计失败。`result.json`/`qa.json` 记 `stats_file`。
6. **自测与文档**：`selftest.py` 75 → **88 条断言**（新增 13 条覆盖选择器/反模式、stats
   单源与篡改、lint 告警不阻断、字形缺失、缺 matplotlib 降级、`--verify` 正/反路径；状态断言按有无 PyMuPDF
   自适应，不减少原断言）；`SKILL.md`/`SUBMISSION.md`/`VALIDATION.md` 与脚本行为对齐。

## 版本变更（R7）

1. **终端编码不再把成功运行改写成失败**（`scripts/make_figure.py`）：`finish`/`needs_input`/
   `--dry-run` 的 JSON 摘要改用 `emit()`，在窄代码页（本机 GBK）无法编码组名/表头时退回
   `ensure_ascii=True`；`main` 的 `FAILED:` 行改用 `say()`。修复前：组名 `A✓` + n=1 的
   group 用例在 GBK 管道下 `print` 抛 `UnicodeEncodeError` → 被顶层 `except` 捕获 →
   `result.json` 被覆盖成 `status=failed`/退出码 2（产物与 audit 实际已通过）；`needs_input`
   含非 GBK 表头时退出码 2 而非 3。
2. **契约来源判定**（`extract_contract`）：`--contract` 指向的 JSON 若无 `output_contract`
   且不是「字段→规格」映射（例如普通 case.json），视为无契约 → `partial` + 说明；修复前
   把整个 case.json 当契约，产出 `checked_fields=['case_id','materials',…]`、`bad=['case_id']`
   并镜像出杂项文件（实测多出 `notes.json`）。`--contract` 文件不存在时同样降级（修复前
   整跑 `failed`）。
3. **契约 path 值规范化**（`_claim_rel`）：支持安全相对子路径（`figures/fig1.png`，自动建
   目录）与指向 `--out` 内部的绝对路径；`..`、`/etc/...`、`_meta/...` 等声明忽略并记
   `limitations`/`bad`，不再使整跑 `failed`。修复前 `value="figures/fig1.png"` 直接
   `ValueError: unsafe output name`。`plan.outputs` 仍严格校验。
4. **scatter/line 缺列走 `needs_input`**：`run()` 与 `--dry-run` 共用 `_panel_plan_problem`；
   修复前 `--dry-run` 返回 3，正式运行却因 `p["x"]` `KeyError`/`unknown fields` 返回 2。
   同时修 `"units": null` 导致的 `TypeError: 'NoneType' object is not iterable`。
5. **小画布/长标签布局**（`figlib/kit.py` 的 `fit_bottom`/`fit_left`，`figlib/kinds.py` 的 box
   换行）：底/左边距按刻度行数与刻度字符数自适应，box 对 >12 字符组名换行；默认
   150×95 mm 的 `axes_rect` 与图例位置保持不变。修复前 90×60 mm 的 group 图 x 轴标目被
   画布裁掉 → `qa` 报 `PDF size/text check failed` → `status=failed`；10 组 90×60 的
   y 轴标目被裁。组数过多时新增如实提示 `x tick labels are tight …`。
6. **QA 问题写入 `limitations`**：`finish` 把 `checks["problems"]` 以 `QA: …` 追加到
   `limitations`，失败原因不再只藏在 `qa.json`。
7. **其它小修**：`plan` 非对象 → 明确 `ValueError: plan must be a JSON object`；只有表头的
   CSV → `LoadError: input table has a header row but no data rows`；清洗后无有效行的报错
   带原始/重复/缺失/非数值计数；`traceback` 中 Skill 与 `--out` 路径替换为 `<skill>`/`<out>`；
   `_meta/recipe.json` 跳过 `_` 前缀键、`replay` 复制前清理旧副本；`audit.py` 的绝对路径
   扫描覆盖契约子目录（仍跳过 `_meta/`）；group 图注措辞 `specimen` → `observation`；
   契约 path 比较接受规范化后的相对名。
8. **文档与证据**：`SKILL.md` frontmatter `name` 改为 `scientific-figure-pipeline`、description
   改写为「做什么 + 何时触发」（402 字符，保留 data visualization / chart / plot /
   plan.json / result.json / output_contract 等触发词），正文逐条对齐脚本行为；新增
   `selftest.py`（R7 时 75 项断言，R8 扩至 88 项）与 `VALIDATION.md`（实测数字与未验证限制）。

## 依赖与复核

- 必需：`pip install "matplotlib>=3.5"`；可选：`pip install PyMuPDF`（Pillow 随
  matplotlib）；`fontTools` 预装时做 cmap 缺字检查（缺包时 `glyph_coverage.checked=false`）。
- 选型：`python -B <SKILL_DIR>/scripts/choose_chart.py --input <INPUT> --out <WORK> --goal "…" --unit mg`。
- 独立复核：`python -B <SKILL_DIR>/scripts/audit.py --input <INPUT> --out <OUTPUT> --write`
  （退出码 0 表示独立复算全部一致，六种图型均支持，并核对 `stats.json`）。
- 回放：`python -B <OUTPUT>/plot.py --input <INPUT> --out <FRESH_DIR>`；
  或 `make_figure.py ... --verify`（写 `verify.json`，差异即退出 2 / `stage=verify`）。
- 自测：`PYTHONDONTWRITEBYTECODE=1 python -B <SKILL_DIR>/selftest.py`（只用临时目录，不向仓库写二进制）。
- 失败路径：缺 `matplotlib` 时 `result.json` 仍写出真实 `case_id` 与
  `output_contract_check` 及安装提示，退出码 2 且不产出图件。
