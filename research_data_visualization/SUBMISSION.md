# D3 · 科研数据可视化：可回放科研图件 —— 提交说明

本目录即 Skill 根：`SKILL.md`（frontmatter `name: scientific-figure-pipeline`，无题号前缀），
脚本入口 `scripts/make_figure.py`，独立审计 `scripts/audit.py`，面板支持 `scripts/panels.py`
与 `scripts/figlib/`（Python 3.9+；**必需依赖** `matplotlib>=3.5`；**可选** `PyMuPDF`，
缺失时 PDF 读回诚实降级为 `partial`）。清洗、统计与独立审计核心仅用标准库；所有脚本顶部
`sys.dont_write_bytecode = True`，运行不污染只读 Skill 目录。本地自测 `selftest.py`
（75 项断言，临时目录内完成），实测记录 `VALIDATION.md`。

## 好任务

科研图件需要把源数据到成图的每一步留下可核对依据：逐行清洗、单位换算、逐点来源、
分组统计量、误差定义、轴标签与单位、300 dpi 导出以及陌生目录中的逐字节重跑。高频失分
集中在：契约要求的输出名与工具自身固定产物名冲突导致整跑失败；非路径契约字段永远无法
满足；部分覆盖输出名即报错；图表选型与数据结构不匹配；散点/分布/相关性图只有冒烟测试
而无独立坐标核验；小画布/长标签/窄控制台把本可成功的运行变成失败或产出缺轴标签的图。

## 好作品

```sh
python -B <SKILL_DIR>/scripts/make_figure.py --input <INPUT_CSV_OR_SQLITE> \
    --plan <WORK>/plan.json --contract /input/case.json --out /app/output
```

`plan.json` 写真实列名、`kind`（`group`/`box`/`hist`/`heatmap`/`scatter`/`line`，选型表见
`SKILL.md`）、`error`、尺寸 `dpi`、单位/换算、`outputs`（允许部分覆盖与安全子路径）与
`contract_values`（回填自由文本契约字段）。案例差异只走 `plan.json` 或命令行。

关键流程：CSV/只读 SQLite 读取（`mode=ro` + `query_only`，rowid 稳定定位）→ 清洗（整行
去重、缺失/非数值/未知单位逐行留痕）→ 统计（均值、ddof=1 SD、SEM、type-7 分位数、分箱
计数、逐对 Pearson r）→ 渲染（300 dpi PNG + 纯矢量 PDF，字体嵌入，CJK 字体自动选择，
边距按刻度行数/宽度自适应）→ `marks.csv` 逐点/逐组/逐格落盘 → `caption.md`（组序、n、
误差或分箱定义、单位、清洗计数、无显著性声明）→ QA 读回核验（PNG 像素/dpi、PDF 文本/
纯矢量/字体嵌入、PDF 矢量坐标逐点读回）→ `audit.py` 不导入绘图模块、仅标准库从原始输入
独立复算全部数字 → `plot.py` 回放至全新目录逐字节一致。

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

以下全部来自本机 Windows 11 + Python 3.13.12 + matplotlib 3.11.2 的真实运行（命令与逐项
数字见 `VALIDATION.md`，非平台案例、非平台评分）：

- **出图与核验**：自建 7 组合成数据（group 13 行含重复/空值/非数值、box、hist、4×4
  heatmap、2 面板×3 系列 scatter、line）全部退出码 0、`audit_ok=true`、`audit.py` 独立复算
  `ok=true`；分组 A/B/C 的 n/mean/SD/SEM 与 `statistics.stdev` 独立复算一致（A：n=4，
  mean=3.5，sd=1.9148542155126762；B：n=5，mean=12.8，sd=2.280350850198276；C：n=1 不画
  误差棒），口径等式 `n_plotted == cleaned 行数 == point marks 行数 == Σn = 10` 成立；
  box 五数+IQR、hist 分箱计数 `[2,4,4,3,0,2]`、heatmap 16 格 r 均与独立实现一致；
  PNG 1771×1122 px @300 dpi、PDF 150×95 mm 0 位图/字体嵌入，矢量读回 10/10 点可见。
- **确定性**：7 个用例各跑两次到全新目录、再用 `plot.py` 回放到全新目录，**逐文件 SHA-256
  全同**（PNG/PDF/marks/cleaned/caption/plot.py/JSON/audit）。边界：PNG/PDF 记录
  matplotlib 版本但无时间戳，换版本后仅图件字节变化。
- **异常与降级**：缺输入/空文件/只有表头/坏 JSON/plan 非对象/未知 kind/未知 error/非法输出名
  均退出码 2、`failed`、写 `result.json`（含 `case_id`、契约检查、脱敏 traceback），stderr
  仅一行 `FAILED:`、无裸 traceback；缺列与 scatter 缺 `x`/`values` 退出码 3 + `needs_input`
  + `plan.template.json`；拦截 `matplotlib` → 2 + 安装提示；拦截 `PyMuPDF` → 0 + `partial`
  + audit 仍 ok；`--contract` 缺失或 case.json 无 `output_contract` → 0 + `partial` + 说明。
- **布局与终端回归**：90×60 mm 小画布下 group/box/hist/heatmap 全部 `ok`（修复前 group 的
  x 轴标目被裁 → QA 失败 → 整跑 `failed`）；长中文组名在 box 中换行不重叠；10 组时如实
  记 `x tick labels are tight`；GBK 窄控制台 + 组名 `A✓`（修复前把成功运行改写成
  `failed`/退出码 2）现为 `rc=0`、`status=ok`、stdout 为 `\u2713` 转义的合法 JSON。
- **自测**：`python -B selftest.py` → `75 passed, 0 failed in 47.9 s`（43.7–57.6 s 波动），
  含 Skill 目录前后哈希一致、无 `__pycache__`。
- **相对朴素做法**（本地自建样例的定性对照，未做平台白板对照）：直接让通用绘图脚本出图
  时，误差线定义、ddof、逐点来源、清洗计数、PDF 文本/矢量读回与契约字段通常要人工补；
  本 Skill 在一次调用内同时产出图件、逐点/逐组 marks、图注、QA、独立审计与可回放脚本，
  并把不确定处写入 `limitations`/`status`。**这不是平台分数，也不代表相对基础 Agent 的
  实测增益。**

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
   `selftest.py`（75 项断言）与 `VALIDATION.md`（实测数字与未验证限制）。

## 依赖与复核

- 必需：`pip install "matplotlib>=3.5"`；可选：`pip install PyMuPDF`（Pillow 随 matplotlib）。
- 独立复核：`python -B <SKILL_DIR>/scripts/audit.py --input <INPUT> --out <OUTPUT> --write`
  （退出码 0 表示独立复算全部一致，六种图型均支持）。
- 回放：`python -B <OUTPUT>/plot.py --input <INPUT> --out <FRESH_DIR>`。
- 自测：`python -B <SKILL_DIR>/selftest.py`（只用临时目录，不向仓库写二进制）。
- 失败路径：缺 `matplotlib` 时 `result.json` 仍写出真实 `case_id` 与
  `output_contract_check` 及安装提示，退出码 2 且不产出图件。
