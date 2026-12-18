# D2 · Statistical analysis and interpretation — submission notes

Deliverable: this `skill/` directory. Entry point `SKILL.md`; five executable modules, all
Python 3.9+ standard library only: `stat_run.py` (unified auto-routing entry), `analyze.py`
(two-group), `welch_anova.py` (>=3 groups), `regression.py` (OLS + diagnostics),
`sqlite_extract.py` (read-only extraction), sharing one core library `d2_common.py`. No
third-party packages, no network, no absolute paths, no runtime writes inside the skill tree
(`sys.dont_write_bytecode = True` in every script), deterministic byte-identical reruns.
Bundled evidence: `selftest.py` (stdlib-only, 133 checks, tempfile fixtures) and `VALIDATION.md`
(commands, measured numbers, unverified limits). Version 2.2.0.

## 好任务（Why this task matters）

Real research tables arrive with missing values, duplicate records, per-unit repeats and
conflicts, unclear units and SQLite exports; the questions are concrete (two groups? three
groups? a dose-response slope?) and the answers must carry effect sizes, intervals, assumption
checks and an honest scope. Generic one-off scripts routinely mis-handle Welch-Satterthwaite
df, multiplicity correction, HC3, Cook's distance or read-only database guarantees. This skill
turns that whole chain into one auditable command per design.

## 好作品（How to use it）

Pick from the decision table in `SKILL.md`, or let the router decide:

```
python -B stat_run.py --input data.csv --case case.json --out out
python -B analyze.py --input paired.csv --out out --pair dry:wet --expected-unit MPa
python -B analyze.py --input long.csv --out out --design independent --arm group \
  --value value --unit specimen --test mannwhitney
python -B welch_anova.py --input three_groups.csv --out out --unit specimen --kruskal
python -B regression.py --input data.csv --out out --y outcome --x x1,x2 --order-by run
python -B sqlite_extract.py --input trial.sqlite --out out --table obs --where '{"batch":1}'
python -B sqlite_extract.py --input trial.sqlite --out out --table 测定结果 --columns 编号,组别,活性
```

Every run writes `result.json` (`case_id`, `status`, warnings, limitations, artifact paths,
input SHA-256), the analysis JSON, a Markdown report, row-level audit files and a copy of the
running script. `output_contract` accepts string or object values with common key aliases;
unrecognized keys warn instead of silently dropping. Hard failures (exit 2) still write a
failed `result.json` with all unproduced contract keys null. The `--unit` experimental-unit
column and the physical measurement unit are never conflated (ambiguity yields the neutral
phrase `measurement unit not specified` plus a warning and `unit_source`).

Auto-routing is vocabulary-first with a structural content fallback: when headers are
unfamiliar (`ck_activity`) or fully non-English, value/group/unit columns are sniffed from the
data content and forwarded, so the first single command routes without a failed retry;
`plan.json` records `column_inference: "structural_fallback"`. Grouped designs also write a
deterministic pure-stdlib `group_plot.svg` (scatter + mean marker + 95% CI of the mean).
Within-group repeat conflicts follow one documented policy in both grouped modules
(average to the unit mean with a loud warning, or `--unit-conflict exclude`); UTF-16 BOM
tables and legal non-ASCII SQLite identifiers parse directly. Nonparametric paths are not
p-only: Mann-Whitney adds rank-biserial r_rb, CLES and a Hodges-Lehmann shift with CI,
Wilcoxon adds matched-pairs r_rb and the HL pseudomedian with CI; a paired design whose
differences have degenerate variance reports `partial` with null t/dz instead of a 1e15
artifact; a 0-row SQLite query reports `partial` with an explicit warning.

## 好效果（Verified effect — 本地合成验证，不代表平台分数）

本目录自带 `selftest.py`（纯标准库，SciPy/NumPy 仅作可选对照，缺失时跳过）与
`VALIDATION.md`（逐条命令 + 实测数字 + 未验证限制）。本机（Windows，CPython 3.13.14）实测：

- `python -B selftest.py`：**133 passed, 0 failed**，exit 0；包含 12 项 SciPy/NumPy 独立复算对照
  （本机 scipy 1.18.1 / numpy 2.5.5）全部通过，缺失 SciPy 时这些项只打印 SKIP。
- 统计量实测（合成固定样例，数字均为本地真实运行）：配对 t=4.88569918201839, df=7,
  p=0.0017819760850024677；Welch t=7.96249786264919, df=17.942512420156135, p=2.679036695479779e-07；
  Student t, df=18, p=2.62016237234842e-07；Mann-Whitney exact U=0, p=1.082508822446903e-05；
  Welch ANOVA F=151.73978956744412, df2=17.987662782727895, p=5.4735137667825115e-12，
  pairwise Holm 校正 2.679036695479775e-07 / 2.297879716520221e-12 / 5.976071980153354e-08；
  Kruskal-Wallis H=25.80645161290323；回归 R²=0.634882216211303, F(3,36)=20.86610659026324,
  HC3/Beta/SE/p 与 numpy lstsq+sandwich 最大相对差 ≤5.7e-15；SQLite 中文表名/列名 + where IN +
  order + limit 抽取结果与 SHA-256 前后一致。
- 失败与退化：缺列/空表/仅表头/二进制/损坏 SQLite/非法 SQL 与写注入等均 exit 2、写出
  `status: failed` 的 `result.json`（契约字段置 null）且无裸 traceback；零方差组、全缺失 +
  `--kruskal`、常量结局、完美拟合、零方差配对差均为 exit 0 + `partial` + null 统计量；
  SQLite 0 行结果为 `partial` 并在报告首行给出 WARNING。
- 确定性：paired / independent / ANOVA / regression / sqlite 五条路径复跑输出目录逐字节一致
  （相对路径 + SHA-256，8/8/8/8/5 个文件），置换检验固定种子复跑一致；输出不含时间戳或临时
  绝对路径；Markdown/CSV 打印至多 10 位有效数字，JSON 保留全精度。
- 目录自证：`selftest.py` 运行前后对 skill 目录做（路径 + 文件 SHA-256 + 目录）指纹比对完全
  一致，无 `__pycache__`/`.pyc` 产生；所有脚本 `sys.dont_write_bytecode = True` 且子进程带 `-B`。

相对"朴素做法"（未加载 Skill 的通用脚本/一次性分析）的本地对照说明（同一份合成数据、同一
工具权限；**本地合成验证，不代表平台分数**）：

- 朴素做法通常直接把缺失/重复行带进均值、不区分实验单元列与物理单位、只报 p 值不报效应量与
  CI、不做多重校正、失败直接抛异常。本 Skill 在同一输入上固定给出清洗审计（每行 row/action/
  reason）、效应量与 CI、假设检查、Holm/BH/Bonferroni 校正、单位来源说明、空/退化输入的
  `partial`/`failed` 契约输出，且逐字节可复跑——这些点由 `selftest.py` 断言，非文字自述。

边界：单因素组间设计与线性 OLS；Games-Howell、重复测量、析因/混合模型、自动变量变换不在
范围内并在 `SKILL.md`/`VALIDATION.md` 明示。平台固定案例与正式评分未在本地运行。

## 版本变更（v2.2.0，相对 R6 基线）

代码修复（按影响排序）：

1. `d2_common.py fmt()`：`"%10g"` 误把 10 当宽度而非精度，报告与 `residuals.csv` 实际只打印
   6 位有效数字（如 `t = 4.88570`），与 SKILL 声明"≥10 位有效数字"不符 → 改为 `"%.10g"`，
   现在最多 10 位有效数字。
2. `analyze.py`：独立设计分支在 `resolve_columns` 之后被 `inference = "vocabulary"` 无条件
   覆盖，中文/陌生表头的 `plan.json` 永远写 `vocabulary`（与 limitations 矛盾）→ 去掉覆盖，
   现在正确记录 `structural_fallback`。
3. `d2_common.py read_table_file()`：任一 CSV 行字段少于表头即 `IndexError`，所有模块报
   `unexpected failure: IndexError` 并 exit 2 → 现在短行补空、长行截断，计数记录到
   `input.ragged_rows` 并由审计标为 `incomplete`。
4. `analyze.py` 配对设计：无实验单元列（如 `before,after`）时直接失败，与 SKILL 决策表
   "2 numeric columns, no group → paired" 矛盾 → 无单元列时按行号作为配对 id
   （`plan.json column_inference: "row_index"`，附 limitation）；同时显式 `--test permutation`
   在配对设计下原先静默当作配对 t → 现在明确 exit 2 拒绝（`mannwhitney` 同理已有拒绝）。
5. `analyze.py` 置换检验报告：`mean difference ... 95% CI [NA, NA]` → 无 CI 时不再打印 CI，
   并补一行置换检验 p / 次数 / 种子。
6. `stat_run.py`：
   - 显式 `--design paired` 且未给 `--pair` 时原先只打 stderr 并 exit 2、不写 `result.json` →
     现在尝试自动识别恰两列数值列（同 auto），否则写 `failed` 的 `result.json` 后 exit 2；
   - 输入为目录（含单个数据文件 ± `case.json`）在 `.db` 路由时把目录原样传给
     `sqlite_extract.py` 导致 `input file not found` → 统一下先用 `find_input` 解析输入，
     同时 `sqlite_extract.py` 也改用 `find_input`；
   - 自动配对原先对两列数值列按字母序取 `sorted(numeric_cols)`，会把 `after:before` 当
     "baseline:comparison" 反向 → 改为表头顺序（第一列 baseline，第二列 comparison）；
   - 路由 sniff 原先忽略转发参数里的 `--arm/--group/--value` 显式覆盖 → 现在优先采纳；
   - `routing_failure` 中畸形 `case.json` 会让 `load_case` 抛未捕获异常 → 现在容错并在错误
     信息追加 `case.json also unusable`；目标模块缺失也改为写 failed `result.json`。
7. `d2_common.py kruskal_wallis()`：全缺失/空数据 (`n=0`) 时 `12/(n*(n+1))` 除零，导致
   `welch_anova.py --kruskal` 报 `unexpected failure: ZeroDivisionError` exit 2 → 现在返回
   H=null 并保持 `partial` exit 0。
8. `analyze.py` / `welch_anova.py` / `regression.py`：仅表头（0 数据行）的文本表分别表现为
   退出 0 的 `partial`（配对）或含义模糊的报错 → 统一为 `failed` exit 2
   `no usable data rows in input table`，与 `stat_run.py` 一致。
9. `regression.py`：
   - `--order-by` 列混有数值与文本时排序比较 `TypeError` → 数值优先、文本其后，均按确定顺序；
   - 无 `--x` 时自动把 `id` 等标识列选作自变量（导致近似共线或伪显著）→ 自动选择排除
     unit/order 列及 UNIT_CANDIDATES 词表标识名（`id`/`specimen`/`batch`/`sample` …），并在
     limitations 写明所选列；
   - 常量结局的 `partial` 分支原先 `result.json` 引用未生成的 `residuals.csv`、analysis 缺少
     `design/coefficients` 等字段 → 现在 `residuals`/`plots` 置 null 且与磁盘一致，补齐字段。
10. `d2_common.py parse_contract()`：模块不产出的合法契约键（如 `analyze.py` 收到 `data`）原先
    被静默忽略 → 现在发 warning 并保留默认路径（与 SKILL "never silently dropped" 一致）。
11. `d2_common.py resolve_unit()`：legacy `case.json["unit"]` 与单元列同名（歧义）时直接返回
    空单位，不再看 `task.md` → 现在保留 warning 并继续回退到 `task.md`（找到则
    `unit_source: task.md`），否则仍为 `case.json:unit(ambiguous)`。
12. 版本号 `VERSION` 2.1.0 → 2.2.0；`SKILL.md` 同步更新（`name: auditable-statistical-analysis`、
    简短英文 description、auto 路由细则、退出码与 argparse 例外、ragged/row_index/常量结局/
    permutation 边界等，删去与脚本不符或过时的描述）。

新增文件：`selftest.py`（133 项断言，纯标准库 + 可选 SciPy 对照）、`VALIDATION.md`
（本地实测记录与未验证限制）。
