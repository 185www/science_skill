# VALIDATION — 本地实测记录（scientific-figure-pipeline / D3，R8）

所有数字来自 2026-12-23 在 Linux 沙箱中的真实运行（命令见下），未引用平台成绩。合成样例
与产物全部写在 `tempfile.mkdtemp()` 临时目录，运行后删除；仓库内不落任何二进制。

## 0. 环境

| 项 | 值 |
|---|---|
| 系统 / shell | Linux 沙箱（bash；`python` 为 `/opt/mamba/bin/python`） |
| Python | 3.12.12 |
| matplotlib | 3.10.9（Agg） |
| Pillow | 12.2.0 |
| PyMuPDF | 1.24.14（最终复核已安装，PDF 读回分支执行；早先子任务沙箱未装时按设计降级 `partial`） |
| fontTools | 4.62.1 |
| 字体 | 本机有 `Noto Sans CJK JP` / `Noto Serif CJK JP`、`DejaVu Sans`（无 Microsoft YaHei / Noto Sans CJK SC） |

> 有 PyMuPDF 时，`selftest.py` 中同一批状态断言期望 `status=ok`，PDF 文本/纯矢量/字体嵌入/
> 坐标读回会执行（R7 曾在 Windows + Python 3.13.12 + matplotlib 3.11.2 + PyMuPDF 1.28.6 上
> 验证过该分支）；早期子任务沙箱无 PyMuPDF 时主路径 `status=partial` 是预期降级，最终复核（已装 PyMuPDF 1.24.14）88/88 通过。

## 1. 自测命令

```sh
cd science_skill/research_data_visualization
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py          # 88 项断言，全部在临时目录内完成
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py -v       # 逐条打印 PASS
```

实测输出：`selftest: 88 passed, 0 failed, 88 checks in 74.2 s`（退出码 0；同一沙箱不同负载下 74.2–146.7 s
均出现过；其中 75 条为 R7 原有断言，13 条为 R8 新增）。`selftest.py` 只用标准库 + 调用本目录脚本；期望值用独立
代码复算（`statistics.stdev` / `statistics.correlation`、自带 type-7 分位数与 `[left,right)`
计数），不导入 `figlib`。

## 2. 合成样例（`selftest.py` 内）

| 文件 | 行数（不含表头） | 用途 / 构造的脏数据 |
|---|---|---|
| `group.csv` | 13 | A×4、B×5、C×1；1 行整行重复、1 个空值、1 个非数值 `abc` |
| `box.csv` | 16 | X×6（1.5–5.5）、Y×10（10–19） |
| `hist.csv` | 16 | 15 个有效值 + 1 行整行重复 |
| `heat.csv` | 10 | a/b/c/d 四列强相关数值 |
| `panels.csv` | 15 | 2 个响应列（y1,y2）× 3 个系列 × 5 个 x；S3 在 x=2 缺 y2 |
| `line.csv` | 10 | 2 个系列 × 5 个有序 x |
| `unicode.csv` | 3 | 组名 `A✓`（非 GBK 字符）+ n=1 组 |
| `glyph.csv` | 4 | 组名含私用区 `U+E000`，用于缺字检查 |
| `many_groups.csv` | 16 | 8 组 × 2 值，用于 `too_many_categories` 反模式 |

## 3. 主路径实测（默认 150×95 mm、300 dpi，`--contract case.json`）

`case.json` 的契约含六个 path 角色 + `summary`（自由字符串、无固定值、未给
`contract_values`），因此 group 在该合成契约下 `partial` 是预期的；`selftest.py` 的完整
contract 用例给 `contract_values.summary` 后，`output_contract_check.ok=true`。本轮无
PyMuPDF，PDF 读回跳过，故所有 kind 也 `partial`；有 PyMuPDF 时为 `ok`。

| kind | 退出码 | status（无 PyMuPDF / 有） | audit_ok | 复跑差异 | plot.py 回放差异 | audit.py CLI | 单次耗时 |
|---|---|---|---|---|---|---|---|
| group（sd，manifest marks） | 0 | partial / ok | true | 0 | 0 | rc 0 / ok | ~2.5 s |
| group（sem，points marks） | 0 | partial / ok | true | 0 | 0 | rc 0 / ok | ~2.5 s |
| box | 0 | partial / ok | true | — | — | rc 0 / ok | ~2.7 s |
| hist（bins=5） | 0 | partial / ok | true | — | — | rc 0 / ok | ~2.6 s |
| heatmap（4×4，90×60 与 150×95） | 0 | partial / ok | true | — | 0 | rc 0 / ok | ~2.7 s |
| scatter（2 面板 × 3 系列） | 0 | partial / ok | true | — | — | rc 0 / ok | ~2.7 s |
| line（1 面板 × 2 系列） | 0 | partial / ok | true | — | — | rc 0 / ok | ~2.4 s |
| `--dry-run`（group） | 0 | ok（`dry_run: true`） | — | — | — | — | 0.39 s |

默认 group 产物共 **24 个文件**（10 个根文件 + `_meta/recipe.json`、`case-lock.json` +
`_meta/replay/` 下 12 个脚本副本；根文件含 `stats.json`）。`figure.png` 为
**1771×1122 px @300 dpi**（149.94×95.0 mm）。`stats.json` 为 `stats/v1`，groups 与
`result.json` 逐项相等；`chart_choice` 含 9 项反模式（本用例 0 触发）；`layout_lint` 对
13 个文字对象检查通过。

## 4. 关键数值（与独立复算逐一相等）

- **group**（`group.csv`）：清洗 `n_raw=12`、重复 0、缺值 1、非数值 1、`n_plotted=10`。
  A：n=4，mean=3.5，sd(ddof=1)=1.9148542155126762，sem=0.9574271077563381；
  B：n=5，mean=12.8，sd=2.280350850198276，sem=1.019803902718557；
  C：n=1，mean=5.0，sd/sem/err 均为 `null`（不画误差棒）。
  `selftest` 用 `statistics.stdev` 复算误差 <1e-9（相对），并核对 marks.csv 逐点 y、
  均值/上下误差棒 y = mean、mean±sd，以及口径等式
  `n_plotted == cleaned 行数 == point marks 行数 == Σn = 10`。
- **box**（`box.csv`，type-7 分位数）：X：n=6，min=1.5，q1=2.125，median=2.75，q3=3.75，
  max=5.5，IQR=1.625；Y：n=10，min=10.0，q1=12.25，median=14.5，q3=16.75，max=19.0，IQR=4.5。
- **hist**（`hist.csv`，bins=5）：有效 15 行、1 重复；counts `[3, 5, 4, 1, 2]`（`[left,right)`，edges `[1.2, 2.94, 4.68, 6.42, 8.16, 9.9]`），
  合计 15；bin_edges 与独立计算逐一相等。
- **heatmap**（`heat.csv`）：16 格；每格 n=10；r 与 `statistics.correlation` 复算一致
  （相对误差 <1e-9）；对角线 r=1.0。
- **scatter / line**：marks.csv 的 `x,y` 与源单元格数值逐一相等，`source_loc` 指向源行号，
  单位列随面板写入；scatter 29 个有效 mark、1 个缺失响应。

## 5. 复跑确定性

- `selftest.py` 内：group 第二次运行到全新目录、`plot.py` 回放到全新目录、heatmap 回放
  均为**逐文件 SHA-256 全同**（含 PNG/PDF、`stats.json`、`qa`、marks、cleaned、caption、
  `plot.py`、result/audit、`_meta/*`）。`chart_choice` 与 `stats.json` 内容确定。
- `--verify`（box 输出副本）：同一输入/plan/契约重渲染后 `verify.json.ok=true`，
  `checked_files=23`，`checked_names` 含 `figure.png`、`export.json`、`stats.json`，
  `difference_count=0`，退出码 0。
- 确定性边界：PNG 含 `tEXt Software=Matplotlib version…`，PDF `Producer=Matplotlib pdf
  backend v…`、`CreationDate/ModDate` 为空 —— **无时间戳**，但记录 matplotlib 版本；换机器/
  换 matplotlib 版本后 PNG/PDF 字节会变，数据类产物不变（`--verify` 会如实报告差异）。
- 运行全程 Skill 目录树哈希不变、无 `__pycache__`/`.pyc`（`selftest` 前后比对 +
  `PYTHONDONTWRITEBYTECODE=1`）。

## 6. 失败 / 边界路径退出码（实测，无 PyMuPDF 时）

| 场景 | 退出码 | status | case_id 来源 | result.json | 裸 traceback |
|---|---|---|---|---|---|
| 输入不存在（带 `--contract`） | 2 | failed | case.json `case_id` | 有，契约字段全 missing + `produced` | 无（stderr 仅一行 `FAILED: …`） |
| 空文件 | 2 | failed | 输入文件名 | 有 | 无 |
| 只有表头 | 2 | failed（`header row but no data rows`） | 输入文件名 | 有 | 无 |
| plan 非法 JSON | 2 | failed | plan/输入名 | 有 | 无 |
| plan 是数组 | 2 | failed（`plan must be a JSON object (got list)`） | 同上 | 有 | 无 |
| 缺列（group 列不存在） | 3 | needs_input | case.json `case_id` | 有 + `plan.template.json`（含真实表头），六角色为 null | 无 |
| scatter 缺 `x`/`values` | 3 | needs_input | 输入文件名 | 同上 | 无 |
| 未知 kind（`pie`） | 2 | failed | plan/输入名 | 有 | 无 |
| 未知 `error`（`iqr`） | 2 | failed | plan/输入名 | 有 | 无 |
| `plan.outputs` 用 `../escape.png` | 2 | failed | plan/输入名 | 有，out 之外无任何写入 | 无 |
| `--contract` 指向不存在的文件 | 0 | partial（图照出，`contract not checked: contract file not found: …`） | plan/输入名 | 有 | 无 |
| case.json 没有 `output_contract` | 0 | partial（`no output_contract found in the case file`），不镜像杂项文件 | case.json `case_id` | 有 | 无 |
| 缺 `matplotlib`（meta_path 拦截） | 2 | failed，`limitations` 含安装提示，`case_id` 与 `output_contract_check` 保留，仅 `result.json` | case.json | 有 | 无 |
| 缺 `PyMuPDF`（本沙箱即此路径） | 0 | partial，audit 仍 ok，limitations 记 PDF 读回不可用 | — | 有 | 无 |
| `--verify` 但 `--out` 无既有 result.json | 2 | failed（`no existing result.json`） | 按参数/输入解析 | 有 | 无（由 `verify_run` 结构化写出） |
| `--verify` 且 caption 被手改 | 2 | failed、`stage=verify`，`verify.json.ok=false`，limitations 记差异文件名 | 原 result 的 case_id | 有（旧 success 被改写） | 无 |

说明：`result.json` 的 `traceback` 字段已把 Skill 目录与 `--out` 路径替换为 `<skill>/scripts`、
`<out>`；stderr 只打印一行摘要。

## 7. 契约容错实测

- `qa=qa.json`、`marks=cleaned.csv` 等重命名直接命中，不产生重名冲突；`n_groups` 自动回填 3；
  `ok_state`（allowed `[ok,partial,failed]`）回填运行状态（无 PyMuPDF 时为 `partial`，有
  PyMuPDF 时为 `ok`）；`contract_values.summary` 回填自由文本字段 → `occ.ok=true`。
- 嵌套路径 `figures/heatmap.png`、`text/caption.md`、`tables/marks.csv`、`reports/qa.json`
  自动建子目录、audit 仍 ok、回放逐字节一致；`--out` 内部绝对路径映射为相对名。
- 越界声明（`../escape.pdf`、`/abs/escape.md`）：忽略并保留默认名，写 limitations，
  契约检查记 `bad=['vector','caption']` → `status=partial`，`--out` 之外无文件生成。
- `contract_values` 覆盖契约里带固定 `value` 的字段：值被采纳，但契约校验记 `bad` → partial
  （不静默通过）。
- 中文契约键 `报告摘要: summary.md` 由 caption 镜像复制；`report.json` 由 qa 镜像复制。

## 8. R8 新能力与布局 / 可读性回归

- **图表选择**：`choose_chart.py --goal "compare group means" --unit mg` 对 `group.csv` 输出
  `kind=group`、2 个候选（group 推荐 / box 备选，均有理由）、3 个被否方案（pie/dual_axis/bar
  均有理由）、9 项反模式（0 触发）、编码映射（x=group、y=value、colour=group、shape=group、
  area fixed）。`make_figure.py` 原样回显并重算；`qa.json.chart_choice == result.chart_choice`。
- **反模式不阻断**：8 组且无单位的 `many_groups.csv` → `too_many_categories` 与
  `missing_unit` 触发，退出码 0、图件保留、`status=partial`、`audit_ok=true`、
  limitations 记 `chart choice anti-pattern: …`；pie/dual_axis/truncated_axis 保持 false。
- **stats 单源与篡改**：`stats.json` 与结果一致；手改 A 组 mean +1 后 `audit.py` 退出 1 并
  报 `stats.json` 不一致；未篡改时退出 0。
- **排版 lint**：90×60 mm 下 box/hist/heatmap/scatter 的 `layout_lint.ok=true`（修复前
  heatmap 的色标标签与末列 `+1.00\nn=10` 重叠、box 的视图外 tick `24` 被误报越界）；
  90 mm 画布 + 超长标题 → `text_out_of_canvas`（bbox 保留）→ `status=partial`、退出 0、
  图件保留、audit 仍 ok、limitations 记 `layout lint: …`。
- **字形覆盖**：组名含 `U+E000` → `glyph_coverage.ok=false`、`missing=[{char, codepoint:
  U+E000}]`、`status=partial`、limitations 记 `missing glyphs in labels: …`、audit 仍 ok；
  `font_chain` 为列表（`['Noto Sans CJK JP', 'Noto Serif CJK JP', 'DejaVu Sans']` 之类），
  `font_used == font_chain[0]`。
- **布局回归**：默认 150×95 mm 短组名 `axes_rect` 与图例位置不变；90×60 mm 的
  group/box/hist/heatmap 均 `layout_lint.ok=true`；长中文组名在 box 中换行不重叠；10 组时
  如实记 `x tick labels are tight`；GBK/非 GBK 窄控制台 + 组名 `A✓` 仍为 `rc=0`、合法 JSON。
- **数据格式**：TSV + 十进制逗号（`1,5`→1.5）、GB18030 编码中文表头、SQLite（中文表名/列名 +
  `unit_column` 逐行换算 s→ms）均通过，SQLite 库文件 SHA-256 运行前后不变。

## 9. 未验证 / 仍有限制

- **PyMuPDF 读回分支本轮未执行**：本沙箱无 `fitz`/`pymupdf`，PDF 文本/纯矢量/字体嵌入/坐标
  读回仅在 R7 的 Windows 环境验证过；R8 的 lint/字形/verify 改动不依赖 PyMuPDF，但在有
  PyMuPDF 的平台上 `selftest.py` 应期望 `status=ok`（代码已按是否可导入分支）。
- **平台 3 个固定案例未见过**：`/input/case.json` 的 `output_contract` 真实形态（字段名、
  `type` 取值、是否要求多文件/图表类型）未知；本 Skill 对契约的容错按「path 字符串 / 规格
  对象 / 固定值 / allowed 集合」推断实现，真实契约若有其他形态可能只得到 `partial`。
- **只在 Linux Python 3.12.12 + matplotlib 3.10.9 实测**；Windows / Python 3.9–3.11 与
  matplotlib 3.11 未在本轮重跑。CJK 字体只用 `Noto Sans CJK JP` 验证，字体选择表含
  `Microsoft YaHei` / `Noto Sans CJK SC` / `WenQuanYi` 等名字，未在本轮逐个验证。
- 换 matplotlib 版本后 PNG/PDF 字节不一致（数据类产物仍一致）；`--verify` 会如实报告差异
  并判失败，不做跨版本归一化。
- 缺 Pillow 但 matplotlib 可用的组合未能在本机实测；只对 `qa.png_report` 的 `skipped=True`
  分支做了单元级验证。缺 fontTools 时 `glyph_coverage.checked=false` 的分支未在真实缺包
  环境运行（仅代码路径）。
- `layout_lint` 只检查文字–文字/画布/图例的 bbox，不做文字压数据点的像素级检测；不做
  色觉模拟或灰度打印模拟（仅有 `grayscale_encoding` 设计记录）。
- 多面板只支持 1 个 y 轴/面板、1–4 个响应列、≤7 个系列；未测试超大表（>10 万行）性能。
- 未在平台提交、未测「基础 Agent vs 加载 Skill」的对照增益；本文件所有结论均为本地合成验证。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**88 passed, 0 failed**，耗时约 76 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
