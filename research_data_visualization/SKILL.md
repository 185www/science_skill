---
name: scientific-figure-pipeline
description: Turn a CSV or SQLite table into a publication-ready, traceable figure - choose the chart (candidates, rejected kinds, encoding, anti-patterns), write plan.json, render a 300 dpi PNG and vector PDF with caption, per-point marks, stats.json, layout/glyph QA, an independent audit and a --verify replay. Use when a task asks for data visualization, a chart or plot from tabular data, or a result.json that must satisfy an output_contract.
---

# 从数据到可复核图件（scientific-figure-pipeline）

先读 `task.md`、`case.json` 与实际表头，把图型、列名、单位、误差定义、尺寸写进 `plan.json`；
**不要修改 Skill 目录内任何文件**，案例差异只通过 `plan.json`/命令行完成，产物只写 `--out`。
先读 `environment/resources.yaml` 确认可用库与字体。安装：`pip install "matplotlib>=3.5"`
（可选 `PyMuPDF`：缺失时 PDF 矢量/文本/坐标读回降级为 `partial`）。

依赖：`matplotlib>=3.5` 必需（缺失时 `status=failed`、退出码 2，`result.json` 仍写真实
`case_id`、`output_contract_check` 与安装提示）；`PyMuPDF` 可选，缺失时 PDF 矢量/文本/坐标
读回降级为 `partial`；`Pillow` 会被 matplotlib 3.11 自身导入（本机实测缺 Pillow 时
matplotlib 无法导入），若某环境下 matplotlib 可用而 Pillow 缺失，PNG 尺寸/dpi 检查降级为
`partial` 并写入 `limitations`；CJK 字体缺失时中文标签不渲染并写入 `limitations`。

## 调用（最短成功路径）

```sh
python -B <SKILL_DIR>/scripts/make_figure.py --input <INPUT_CSV_OR_SQLITE> \
    --plan <WORK>/plan.json --contract /input/case.json --out /app/output
```

1. 复制最小 `plan.json`（或先用下方 `choose_chart.py` 生成）改实际列名、图型、
   标签、误差、尺寸与单位换算，运行并读 `result.json`（`status`、`limitations`、
   `audit_ok`、`chart_choice`、`stats_file`、`output_contract_check`）。
2. 可选预检：加 `--dry-run` 只做数据加载、清洗、统计与契约字段名校验（不出图、
   不产出图件，`result.json` 标 `dry_run: true`），确认 plan 正确后去掉该参数正式出图。
3. 独立复查：`python -B <SKILL_DIR>/scripts/audit.py --input <INPUT> --out <OUTPUT> --write`
   （退出码 0 = 独立复算全部一致，1 = 有 `issues`；会独立重算 `stats.json`）。
4. 重放校验：`python -B <SKILL_DIR>/scripts/make_figure.py --input <INPUT> \
   --plan <PLAN> --contract <CASE> --out <OUTPUT> --verify`。按相同输入/plan/契约重新渲染
   到临时目录，逐文件比对 SHA-256（含 PNG/PDF、`qa`、`stats.json`、`marks`、`caption`、
   `audit.json` 与 `_meta/`），结果写 `verify.json`；一致退出 0，任何差异会把 `result.json`
   改写为 `status=failed, stage=verify` 并退出 2。也可直接回放
   `python -B <OUTPUT>/plot.py --input <INPUT> --out <FRESH_DIR>`（逐字节一致；导出固定
   PDF 元数据，无时间戳差异）；不要二次修补图件。

可选（推荐先做）：只读数据，按列画像与 `--goal` 选型，写出带 `chart_choice` 的
`plan.json`，再交给上面的 `make_figure.py`：

```sh
python -B <SKILL_DIR>/scripts/choose_chart.py --input <INPUT_CSV_OR_SQLITE> \
    --out <WORK> --goal "compare group means" --unit mg
```

退出码：`0` = `ok`/`partial`；`2` = `failed`；`3` = `needs_input`（已写
`plan.template.json`，补齐列名后重跑）。自动化调用方按退出码即可区分三种结局；
stdout 最后一行是一条 JSON 摘要（窄代码页终端下自动退化为 `\uXXXX` 转义，不会因编码报错）。

## 图表选型决策表

| 分析目的 | 推荐 `kind` | 说明 |
|---|---|---|
| 分组均值比较 + 误差线 + 原始点 | `group` | 均值菱形、SD/SEM 误差棒、逐点散点与逐点 marks |
| 分组分布（中位数/IQR/全距） | `box` | 箱线 + 原始散点，marks 记每组 n/min/q1/median/q3/max/iqr |
| 单变量分布 | `hist` | 分箱边界与计数全部落盘，无 KDE/密度臆造 |
| 多变量线性相关 | `heatmap` | 逐格标注 Pearson r 与有效 n，色标固定 [-1, 1] |
| 连续 x–y 关系 | `scatter` / `line` | 面板式；`line` 系列内 x 不可重复，缺 y 断线 |

不提供饼图（无序分类比较）与并列柱（时间序列）等不匹配图型；工单要求时写入 limitations。

## 图表选择记录（chart_choice）

`scripts/choose_chart.py --input <表> --out <WORK> --goal "<读者要记住什么>" [--unit mg]`
按真实表头的列画像（数值/分类/基数/缺失）推荐图型并写 `plan.json`：

- `chart_choice.candidates`：2–3 个候选（`recommended` + `alternative`），每个带选择理由；
- `chart_choice.rejected`：被否方案（`pie`、`dual_axis`、`bar` 等）与原因；
- `chart_choice.encoding`：x/y/颜色/形状/面积/分面的映射（如 group：x=组、y=值、颜色与形状=组，
  面积固定；heatmap 颜色固定 Pearson r ∈ [-1, 1]）；
- `chart_choice.anti_patterns`：9 项反模式检查（饼图 >5 类、双轴、面积/角度编码、截断轴、
  对数轴当线性、类别 >7、密集热图标注、缺单位、`line` 重复 x），每项带 `triggered`/`detail`。

`plan.json` 也可手写 `chart_choice`；`make_figure.py` 运行时按实际画出的数据重算触发项
（不照抄旧声明），合并结果写进 `result.json` 与 `qa.json`。触发项只把 `status` 降为
`partial` 并在 `limitations` 记 `chart choice anti-pattern: <id>`，**不阻断主图**；
`chart_choice.ok` 为真表示本次无触发项。`choose_chart.py` 失败时 stderr 一行 `FAILED:`、退出 2。

## 最小示例（示意）

`example.csv`：`id,group,value` + 4 行（s1,A,2 / s2,A,4 / s3,B,6 / s4,B,8）。示意输出非正式案例结果。

```json
{"kind":"group","group":"group","value":"value","unit":"mg","id":"id","error":"sd",
 "width_mm":150,"height_mm":95,"dpi":300}
```

运行后 A、B 各 2 个观测，均值 3 和 7 mg。默认产出 `figure.png`/`figure.pdf`、`caption.md`、
`marks.csv`、`cleaned.csv`、`plot.py`、`export.json`（qa）、`stats.json`、`result.json`、
`audit.json` 与 `_meta/`（`recipe.json`、`case-lock.json`、`replay/` 脚本副本）；
`--verify` 另写 `verify.json`。`scatter`/`line` 不写 `cleaned.csv`（逐点来源在
`marks.csv` 的 `source_loc`）。

## plan.json 字段（工单到参数）

| 工单表述 | plan 字段 / 值 |
|---|---|
| 图型 | `"kind"`：`group`（默认）/`box`/`hist`/`heatmap`/`scatter`/`line` |
| 分组/数值/编号列 | `"group"`、`"value"`、`"id"`（取自真实表头） |
| 组顺序 / 误差线 | `"group_order": [...]`；`"error": "sd"`（ddof=1）/`"sem"`/`"none"`；n<2 不画 |
| 直方图分箱 | `"bins": 10`（默认）或显式 `"bin_edges": [lo,...,hi]`（严格递增） |
| 热图变量 | `"columns": ["a","b"]`（≥2 列；缺省自动选全数值列，非数值列记 limitations） |
| 尺寸、分辨率、标题、轴标签 | `"width_mm"`、`"height_mm"`、`"dpi"`、`"title"`、`"x_label"`、`"y_label"` |
| 全局换算 / 目标单位 | `"scale": 1000, "unit": "ms"`（也可 `"scale_unit"`） |
| 每行按单位列换算 | `"unit_column": "<列>", "unit_factors": {"s":1000,"ms":1}, "unit":"ms"`；未知单位行不画并记 limitations |
| 逐点 marks（仅 group） | `"marks_schema": {"layout":"points","id":"<列>","stats":["n","mean","sem"]}` |
| 输出文件名 | `"outputs": {"figure":"fig1.png"}`——**允许部分覆盖**，未写的键沿用默认名，合并后才校验；可用安全相对子路径（`figures/fig1.png`） |
| 契约非路径字段回填 | `"contract_values": {"<契约键>": "<值>"}`，给契约**没有固定 value** 的非 path 字段提供值（覆盖带固定 value 的字段会被契约校验标 `bad`） |
| 多面板 | `"x"`、`"values": [...]`、`"series"`、`"units": {"<列>":"<单位>"}`（见下） |
| 选型记录（可选） | `"chart_choice"`：`choose_chart.py` 写出（候选/否决/编码/反模式）；运行时触发项会重算并回显 |

`plan` 必须是一个 JSON 对象；`_` 开头的键（如 `_comment`、`choose_chart.py` 写的
`_headers`/`_profile`）不会进入 `_meta/recipe.json`。

## output_contract 规则

- 六个输出角色 `figure/vector/caption/marks/script/qa` 的文件名可由契约 path 值或
  `plan.outputs` 覆盖；`qa=qa.json`、`marks=cleaned.csv` 等**完全允许**：内部元数据自动
  移入 `_meta/`。`plan.outputs` 里的 `result.json`、`plan.json`、`plan.template.json`、
  `_meta`、`_` 前缀、`..`、绝对路径与错误扩展名直接报错（退出码 2）。
- 契约 path 值会先规范化：允许裸文件名、安全相对子路径（`figures/fig1.png`，自动建目录）
  以及指向 `--out` 内部的绝对路径；无法安全映射的声明（`..`、`/etc/...`、`_meta/...`）
  **不使整跑失败**，保留默认名、把说明写入 `limitations` 并在契约检查中记 `bad`。
- 非路径字段（`string/number/boolean/integer/array/object` 或 `ok_state`/`success_status`/
  `completion_status`）：有固定 `value` 或 `allowed`/`enum` 时按规则回填（运行状态在集合内
  时优先），状态键缺省回填运行状态；`contract_values` 可显式覆写非 path 字段；
  `n_groups`/`n_variables` 无固定值时用本次结果自动回填；其余自由文本字段请用
  `contract_values` 提供。
- 未知键名（含中文契约键）的 path 字段：同名根/子路径文件已产出则直接别名，否则按扩展名
  镜像复制后别名（如 `报告摘要: summary.md` 复制自 caption）。
- `--contract` 指向的 JSON：带 `output_contract` 对象则取它；不带且整体是「字段→规格」映射
  则当作裸契约；否则（例如没有 `output_contract` 的 case 文件）视为无契约——不报错、
  不镜像杂项文件，`status=partial` 并写入 `contract not checked: ...`。`--contract` 文件
  不存在时同样降级：图照出，`partial` + `limitations` 说明。

## 清洗与统计口径

- 输入文本表自动探测分隔符（TSV `\\t`、分号 `;`、逗号 `,`、竖线 `|`，按首行频次与
  优先级判定），兼容 UTF-8/UTF-16/UTF-32 BOM 与 GB18030 编码；十进制逗号数值照常解析。
  SQLite 输入按后缀 `.db/.sqlite/.sqlite3` 识别并以只读模式打开。
- `group`/`box`/`hist` 整行去重（空白/数值归一/大小写规范化后相同只留首行）；`heatmap`
  不去行，缺失只降低逐对 n。缺失/非数值（`NA`/`NaN`/`null`/`.` 等）不绘图并逐行计数留痕。
- 统计：均值、样本 SD（ddof=1）、SEM=SD/√n；分位数线性插值（type 7）；直方图按
  `[left, right)` 计数（末箱含右端点）；Pearson r 逐对完整行计算。
- 口径等式 `n_plotted == cleaned.csv 行数 == marks 逐点行数 == 各组 n 之和`（heatmap 例外）。
- `audit.py` 用独立代码（仅标准库、不导入 figlib）从原始输入复算全部数字与坐标，并检查
  交付的 JSON/CSV/MD 中不含本机绝对路径。

## 统计量单源、排版 lint 与字形覆盖

- `stats.json`（`schema: stats/v1`）是图中统计量的唯一来源：group/box 存每组
  `n/mean/sd/sem/err`，hist 存 `bin_edges/counts/total_count`，heatmap 存
  `variables/correlations`，scatter/line 存 `points_by_panel/points_by_series/n_points`；
  `result.json` 与 `qa.json` 的 `stats_file` 指向它。`audit.py` 从原始输入独立重算并逐项
  比对 `stats.json`，篡改任一统计量即 audit 失败（退出 1）。
- `qa.json.layout_lint` 来自渲染后 Agg renderer 对可见文字 bbox 的实测：
  `text_out_of_canvas`（越界，带 bbox 与画布 pt 尺寸）、`text_overlap`（文字互压，带双方 bbox
  与重叠面积）、`min_font_size`（<5.5 pt）、`legend_overlaps_axes`（图例压坐标区）。只检查真正
  绘制的刻度（locator 给到视图外、实际不画的 tick 不算）。警告不阻断主图：
  `status=partial` 且 `limitations` 记 `layout lint: ...`；审计核对“有警告必须在 limitations 披露”。
- 字体：`font.family` 始终写成列表（选定字体 → 已装 CJK 字体 → DejaVu Sans），matplotlib 才会
  逐字形回退；`fontTools` cmap 检查所有标签码位，缺字写 `glyph_coverage.missing`（字符+码位）
  并记 limitations/`partial`，不画方框、不静默。`qa.json` 记录 `font_used` 与 `font_chain`；
  缺 `fontTools` 时 `glyph_coverage.checked=false`（不伪造覆盖结论）。

## 状态、失败与边界

- 状态：`ok`；`partial` 缺可选检查（如无 PyMuPDF）、契约字段未满足、或 layout lint / 缺字 /
  反模式警告；`failed` 运行/审计/`--verify` 失败；`needs_input` 缺列。
  `ok_state`/`success_status` 类契约键回填的就是这个状态。
- `needs_input`：退出码 `3`；`result.json` 含 `case_id`、`limitations`、
  `output_contract_check`、`plan_file`，六产物字段全 `null` 不伪造；同时写
  `plan.template.json`（含真实表头）。触发条件：`group`/`box` 缺 `group`/`value` 列、
  `hist` 缺 `value` 列、`heatmap` 列缺失或全数值列不足 2 个、`scatter`/`line` 缺 `x` 或
  `values` 列（或 `series` 列不存在）——`--dry-run` 与正式运行走同一判定。
- `failed`：退出码 `2`；`result.json` 含 `case_id`（按 `--case-id` > case 文件 > plan >
  输入文件名解析）、`limitations`（`类型: 信息`）、`traceback`（Skill 与 `--out` 路径已替换
  为 `<skill>`/`<out>`）、`output_contract_check`（字段全 `missing`、`produced` 列出已写
  文件）；stderr 只有一行 `FAILED: ...`，不打印裸 traceback。空文件、只有表头、坏 JSON、
  plan 不是对象、未知 `kind`/`error`、非法输出名、清洗后无有效行均走此路径。
- SQLite：`mode=ro` + `query_only`；多表必填 `table`；rowid 稳定排序保留来源定位；视图/
  WITHOUT ROWID 明确失败；`"where"` 仅等值字典；CSV 列名不可重复。
- 未实现显著性推断、色觉模拟、期刊自动认证；`unit_column`/`scale` 不作用于 heatmap、
  `unit_column` 不作用于 hist，均如实写入 limitations，不伪造星号或结论。
- 图例为紧凑语义图例（`observation / mean / ±1 SD|SEM`），每组 `n` 标在 x 轴组标签下方
  与 `caption.md`；图例三阶自适应（右侧 8.5pt → 7pt → 坐标轴下方水平排列并预留边距），
  退避记入 `qa.json` 与 `limitations`。底边距/左边距按刻度行数与刻度宽度自适应，小画布
  （如 90×60 mm）或长组名不再裁掉轴标签；组数多到刻度标签挤在一起时写入
  `x tick labels are tight ...` 提示加大 `width_mm`（超过 7 组配色与形状会重复，同样提示）。
- 热图变量超过 6×6 时逐格仅标注 `r`（6pt），完整 `(r, n)` 保留在 `marks.csv`，
  并记入 limitations。

## 多面板（scatter / line）

`"x": "<横轴列>"`，`"values": ["<响应列>", ...]`（1–4 个），可选 `"series"`（≤7 个系列）、
`"units": {"<列>": "<单位>"}`、`"title"`；每面板 ≥55 mm、`width_mm >= 85`、`scale` 必须为 1。
`marks.csv` 按源行记录 `panel,series,source_loc,raw_x,raw_y,x,y,unit`；同 x 多观测仅 scatter
允许，`line` 遇重复 x 报错；缺 x 或系列名的行在 scatter 记入 `cleaning.excluded`，在 `line`
报错；缺 y 记入 `cleaning.missing_response`（line 断线）。面板缺单位时写入 limitations
并 `partial`；PDF 面板读回按面板坐标逐点核对。

## 已知限制

- 逐字节复跑一致的前提是同一台机器、同一 matplotlib/Pillow/PyMuPDF 版本与同一套字体：
  PNG 的 `Software` 文本块与 PDF 的 `Producer` 记录 matplotlib 版本（无时间戳），换版本后
  只有 PNG/PDF 字节变化，`marks.csv`/`cleaned.csv`/`caption.md`/`result.json` 不受影响。
- 每面板只画 1 个 y 轴（无双 y 轴）；不做多页/多文件输出；不做图像后期美化。
- `audit.py` 的路径扫描只覆盖交付的 JSON/CSV/MD（不含 `_meta/` 与二进制图件）。
- `layout_lint` 只在文字与文字/画布/图例之间做 bbox 检查，不量化文字压住数据点的比例，
  也不做像素级视觉回归；`min_font_size` 只针对 matplotlib 文字对象（色标刻度同样覆盖）。
- `--verify` 的逐字节一致要求同一机器、同一 matplotlib/Pillow/PyMuPDF 版本与同一套字体；
  换版本/字体只影响图件字节，数据类产物仍可比对，但 `--verify` 会按设计报告差异并判失败。
- `glyph_coverage` 依赖 fontTools 的 cmap；无 fontTools 时跳过并在 `checked=false` 说明，
  不声称已检查字形。
