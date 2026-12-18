# VALIDATION —— 本地合成验证记录（不代表平台分数）

本文件记录 `pipeline.py` v3.3.0 + `selftest.py` 在本机真实运行的结果。所有数字来自
2026-12-17 的本地实测；全部样例为 `selftest.py` 内用 `tempfile` 现造的合成数据，
**不含任何官方固定案例、正式答案或平台评分**。

## 1. 环境与复跑命令

- 环境：Windows，Python 3.13.14，matplotlib 3.11.2（仅出图用；`selftest.py` 本身只依赖标准库）。
- 复跑（在 skill 目录内，零写入）：

```
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

- 最近三次完整运行：**103/103 checks passed**，耗时 **57.4 s / 76.5 s / 77.5 s**（随机器负载波动），退出码均为 0。
- `selftest.py` 全部输出写到 `tempfile.mkdtemp(prefix="d4_selftest_")`，结束即删；
  结束时对 skill 目录做 SHA-256 前后对比，确认 **0 文件变化、0 `__pycache__`、0 `.pyc`**。

## 2. 断言分布（103 条）

| 场景 | 断言数 | 覆盖内容 |
|-|-|-|
| A 模式 A 两表 SQLite（exclude/average/确定性） | 24 | 任务文本指定分组/数值列、`V→mV`、精确重复/重复测量/键冲突/未匹配键、审计字段、报告数字、无绝对路径泄漏、复跑字节一致 |
| A2 模式 A 无 task.md（纯结构打分） | 5 | 方向/键/数值/分组列识别、无目标单位保持源单位、金标准统计 |
| A3 / A3b / A3c 模式 A 歧义与覆盖 | 8 | 并列分组列 `needs_config`+模板；`--group`/任务文本/`--config` 三路解除歧义；坏列名 `failed`；任务指定缺失分组列（两表都不存在 / 仅在主表）→ `needs_config` |
| A4 模式 A 单位拒绝 | 3 | 源单位缺失、量纲不匹配 → `needs_config`（退出码 2，不猜系数）；`--config` 指定单位后可解 |
| B1 模式 B 变体（GB18030/分号/十进制逗号/Unicode 表头） | 14 | 清洗表逐格核对、分组统计金标准、Welch ANOVA 的 F/df2/p、自定义状态词、自定义/未知契约键、报告数字与环境行 |
| B2 模式 B 单表 SQLite + OLS | 7 | 独立正规方程金标准系数、列级统计、ID 列排除说明、输入 sha256 不变 |
| B3 模式 B 完整链（CSV：剖析→清洗→统计→出图→报告） | 15 | 行数/重复行号/缺失计数、清洗表口径、8 列统计金标准、Welch p、Pearson r、PNG 魔数与 `figure_data` 一致、复跑字节一致 |
| B4 任务文本优先/中文无空格/弱 `by` 不误拒 | 7 | 并列文本列无任务→`needs_config`；任务点名→命中；`--group`→命中；缺失列→`needs_config`；`by IQR` 不触发硬拒绝；`按反应釜分组，统计电压_mV的均值` 命中 |
| B5 / B5b 编码与输入发现 | 3 | UTF-16 BOM + Tab；`--input <dir>` 自动发现；`--input <csv>` 直接指定 |
| C1–C16 对抗与边界 | 16 | 截断 `case.json`、并列列、缺列、空 CSV、损坏库、无数据、桩 matplotlib、空 SQLite 表、3 表库、非法 `--config`、`--value/--target` 缺列、`--target` 全空、越界契约路径、契约别名冲突、非法 `--repeat-policy` |
| skill 目录只读检查 | 1 | SHA-256 前后一致 + 无字节码 |

## 3. 关键实测数字（代表样例，均为自建合成数据）

### 模式 A（两表对齐，13 行 readings + 13 行 lots，任务文本指定 `group_name` 分组、`volt`→`mV`）

- 退出码 0，`status=ok`，`chart=figure.png`；`clean.csv` 6 行数据，`summary.csv`：

```
group_name,n,mean,sd
G1,3,1666.666667,763.7626158
G2,2,3250.000000,353.5533906
G3,1,4000.000000,
```

- `repeat_policy=exclude`：`excluded_repeat_rows=2`，`excluded_ratio=0.1667`（2/12 去重后行）。
- `--repeat-policy average`：G2 `n=3, mean=2900.000000, sd=655.743852`（S-06 两次测量取精确均值并记录键内 SD）。
- `figure.png` 25,249 字节；`clean.csv` 141 字节；`report.md` 2,350 字节。
- 复跑确定性（两次独立运行）：`clean.csv / summary.csv / audit.json / report.md / result.json /
  figure.png / sqlite_queries.sql / input_snapshot.sqlite` 全部逐字节一致；仅 `run.json` 不同（时间戳/耗时）。
- 结构打分（无 task.md）：退出码 0，`resolution=structure`，识别 `readings.lot_id = lots.lot_id`、`value=volt`、`lot=group_name`。
- 并列分组列（`batch` vs `group_name`）：退出码 2，`status=needs_config`，`config_template.json` 的 `lot=["batch","group_name"]` 并带真实样例值；`--group batch` / 任务文本 `按 batch 分组` / `--config {"lot":"batch"}` 均退出码 0 且命中 `batch`（B1 n=3 mean=1.833333333，B2 n=3 mean=2.666666667）。
- 单位拒绝：源单位缺失（目标 mV）退出码 2；`V→m` 量纲不匹配退出码 2，均写出 `config_template.json`，契约路径保持 `null`。

### 模式 B（CSV 完整链：10 行原始 → 9 行清洗，3 组）

- 退出码 0，`status=ok`，`chart=figure.png`；`rows_raw=10, rows_clean=9, duplicate_row_indices=[8]`；
  缺失 `yield_g: 1`、非数值 `abc` 保留且不插补。
- `summary.csv`（分组统计，10 位有效数字）：

```
reactor,n,mean,sd,median,min,max,iqr
R1,2,72.35000000,1.626345597,72.35000000,71.20000000,73.50000000,1.150000000
R2,3,67.83333333,1.357694124,68.00000000,66.40000000,69.10000000,1.350000000
R3,2,74.75000000,1.060660172,74.75000000,74.00000000,75.50000000,0.7500000000
```

- Welch ANOVA：`F=15.88065843, df1=2, df2=2.253989801, p=0.04694461875`（与 scipy 1.18.1 独立复算一致，F/df2 相对误差 < 1e-9）。
- Pearson 相关（成对完整观测）：`r(yield_g, temperature)=0.303`，`n=7`（与 scipy 的 0.3030000595 在 6 位舍入内一致）。
- 出图：`figure.png` 22,114 字节，PNG 魔数校验通过；`audit.figure_data = {labels:[R1,R2,R3], means:[72.35, 67.83333333, 74.75], sds:[...], n:[2,3,2]}` 与 `summary.csv` 逐项一致。
- 审计 `checks` 3/3 `pass`（清洗表写出、图非空、从落盘 `clean.csv` 独立回算一致）。
- 复跑确定性：`clean.csv / summary.csv / audit.json / report.md / result.json / figure.png / input_snapshot.csv / pipeline.py` 全部逐字节一致。
- GB18030 + 分号 + 十进制逗号变体：Welch ANOVA `F=258.185567, df2=3.137254902, p=0.000330482612`（scipy 复算一致）；`clean.csv` 10 行数据，分析列转点号（`10.50000000`），其余列原样保留（`23,2`、空值、`abc`）。
- Welch t（两组）：`t=-0.08988405098569903, df=1.3901688483222228, p=0.9395724882352916`（与 scipy 一致）。
- OLS（5 行 SQLite 单表，`--target 产率`）：系数与独立正规方程解一致（相对误差 < 1e-9）。

### 契约、状态机与失败边界

- `output_contract` 自定义路径（含子目录、`{"type":"path","value":...}`）、自定义状态词 `complete`、未知键 `null + warnings` 均按文档生效。
- 绝对路径 `/abs/clean.csv` 与越界路径 `../escape.csv` 被拒绝：写默认路径并在 `result.json` 如实报告 `clean.csv` / `summary.csv`，同时记 `warnings` 与 `limitations`；未在输出目录之外创建任何文件。
- 契约别名冲突（`clean` 与 `clean_table` 指向不同路径）：退出码 1，回退 `result.json` 仍镜像全部原始契约键为 `null`。
- 空 SQLite 表：退出码 1，错误信息点名表名 `only_one`；3 表库：退出码 2；非法 `--config`：退出码 1；`--target` 指向全空列：退出码 0，`Regression skipped` 写入 `limitations`，无 traceback（修复前为 `IndexError` → `failed`）。
- 输出目录内 `result.json / audit.json / report.md / run.json` 均不含临时目录绝对路径。

## 4. 目录体检

提交前实测（`science_skill/multistep_scientific_data_analysis/`）：**6 个文件、总计约 190 KB**，全部 UTF-8 文本（无 BOM、无 NUL 字节），无 `__pycache__`/`.pyc`/二进制：

| 文件 | 字节 | 说明 |
|-|-|-|
| `SKILL.md` | 10,507 | frontmatter 经 PyYAML 解析通过：`name=multistep-data-analysis`，`description` 344 字符 |
| `pipeline.py` | 101,888 | 主脚本（v3.3.0） |
| `selftest.py` | 54,453 | 103 条断言的自测脚本 |
| `SUBMISSION.md` | 13,035 | 提交说明（好任务/好作品/好效果/版本变更） |
| `VALIDATION.md` | 约 9.7 KB | 本文件 |
| `GITHUB_URL.txt` | 67 | 原有链接文件，未改动 |

满足 ≤50 文件、单文件 ≤500 KB、总计 ≤2 MB 的文本提交约束。

## 5. 未验证的限制

- **未在平台 3 个固定案例上运行**（UCI Concrete / Iris / Wine 快照与真实 `case.json`、`task.md` 本地不可得）；上述数字仅证明合成样例上的正确性与可复现性，不代表平台分数或相对基础 Agent 的增益。
- **未在 Linux 容器**的 `/skills/weekly-skill`、`/input`、`/app/output` 真实挂载下运行；本机以绝对脚本路径 + 临时输入/输出目录模拟，skill 目录只读由 selftest 的 SHA-256 检查覆盖。
- **未目检 `figure.png` 图像内容**（仅校验 PNG 魔数、字节数 > 0、`figure_data` 与 `summary.csv` 数值一致）。
- **未在本机实测"缺 matplotlib"环境**：无图降级路径用桩 `matplotlib` 模块（`use()` 抛 `AttributeError`）验证，得到 `partial` + `chart: null`。
- SQLite `view` 与无 `rowid` 表未验证支持（读取按 `ORDER BY rowid`）；超大数据量（> 数千行）性能未测（合成样例均 ≤ 13 行）。
- 契约键名仅覆盖 `SKILL.md` 列出的规范键与别名；未知键一律 `null + warning`，不猜测语义。
- argparse 用法错误（未知参数、非法 `--repeat-policy`）退出码 2 且不写 `result.json`（已用 C16 固定该行为）。
- 未做"未加载本 Skill 的基础 Agent vs 加载本 Skill"的同输入对照实验（平台提供对照，参赛者不提供白板）。
