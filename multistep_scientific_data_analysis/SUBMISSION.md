# D4 双模多步骤科研数据分析 —— 提交说明

作品目录：`skill/`。入口 `SKILL.md`，脚本 `pipeline.py`（Python 3.9+ 单文件；核心分析仅标准库，`matplotlib>=3.5` 仅出图且可选），随包自测脚本 `selftest.py`（纯标准库回归，129 条断言），实测记录 `VALIDATION.md`。版本 3.4.0。

## 好任务

科研交付常是"一批原始表格 + 一句需求"：两表键对齐后分组统计，或单表完成剖析—清洗—统计—出图—报告的连贯链条。手工处理的典型失分点：表方向/角色认错、任务文本明确指定的分组列被启发式误选、重复测量整组丢弃、单位换算量级乱猜、缺失值混入清洗表、失败时既不写 result.json 又声明不存在的产物路径。本作品把这些问题变成一条命令 + 硬不变量。

## 好作品

**调用**：`python /skills/weekly-skill/pipeline.py --case /input/case.json --out /app/output`；`--input/--db/--table/--group/--value/--target/--config/--task/--repeat-policy/--resume/--verify` 可选（`--input` 可自动发现同目录的 `case.json`、`task.md` 与唯一数据文件）。

**双模自动识别**：SQLite 恰有两表 → 模式 A（两表对齐）；单表 SQLite / CSV/TSV → 模式 B（单表多步分析）。

- 模式解析优先级：**CLI/`--config` 显式覆盖**（模式 A 的 `lot`/`group`、`value`、`key`、`lookup_key`，两模的 `--group`/`--value`；点名列不存在即硬 `failed`）> **任务文本**（表名/列名/单位；`按/以/根据 X 分组`、`group by X`、`summary by X`、`by X`、`summary.csv` 列清单首列、`统计/分析/目标列 X`、`outcome X` 显式指名的分组列与数值列为**最高优先级**，仅当列真实存在时生效，中英文皆可，支持中文无空格写法如"统计volt的均值"）> 结构打分（SI 单位后缀强加分）。方向仍有歧义时**拒绝猜测**：`status=needs_config`（退出码 2），写出含真实表名/列名/样例值的 `config_template.json`，未落盘契约路径一律 `null`。
- 列级同样拒绝猜测：候选分组列/数值列**得分平分或差值 < 0.25** 且无任何显式指名时，绝不按遍历顺序静默挑第一个，统一 `needs_config`（退出码 2）+ `config_template.json`（含并列列与真实样例值）；高基数疑似 ID 列（唯一值数 ≈ 行数）**绝不被自动选为分组列**（在 limitations 说明排除原因；任务要求分组却无合格列时升为 `needs_config`），小表不再产出逐行 n=1 的无意义汇总。
- **任务文本点名的分组列不存在时两种模式都拒绝替代**：模式 B 或模式 A（两表）里 `按/根据 X 分组`、`group by X` 的 X 不在表中（或不在查找表中）→ `needs_config`，绝不静默换成启发式列；仅有弱 `by X` 措辞时不触发硬拒绝，避免误伤正常任务描述。
- 重复测量透明处理（模式 A）：默认 `--repeat-policy exclude` 保持 1:1 严格排除并记录 `excluded_ratio`（>30% 时在 limitations 显著提示）；`--repeat-policy average` 对每键求精确均值并在 audit 记录重复次数与键内 SD；`measurement_repeats` 与 `lookup_key_conflicts` 在审计中分别记录。
- 单位硬不变量：目标单位存在而源单位不可推断或量纲不匹配 → `needs_config`，绝不静默 `factor=1`；可换算时用精确 `Decimal`。
- 清洗硬不变量：`clean.csv` 写后重读校验无空值/非数值单元；失败即 `failed`。缺失/非数值绝不插补。
- 统计内核：分组 `n/mean/sd/median/min/max/IQR`（空数值组输出空单元格，绝不崩溃）；Welch t 与 k≥3 Welch ANOVA 采用与 R `stats::oneway.test` 完全一致的精确公式（F/df2/p 经独立实现与 scipy 交叉校验）；Pearson 相关矩阵；`--target` 时 Householder QR OLS（目标列全空/样本不足时诚实跳过并记 limitation，绝不崩溃）；从落盘 `clean.csv` 独立回算，不一致即 `failed`。
- 契约全覆盖：`output_contract` 支持规范键名与常见别名（clean/clean_table/summary_table/stats/statistics/report_md/report_doc/figure/plot/figure_png/audit_json/evidence/script/run_log 等），原始键名镜像写入 `result.json` 顶层；无法映射的未知键**绝不静默忽略**（置 `null` 并写入 `warnings`/`limitations`）；**越界契约路径（绝对路径、`..`）一律拒绝**，改写默认相对路径并如实报告、记 warning，绝不在 `result.json` 里声明一个没写过的路径。
- 诚实路径：任何未预料异常都被兜底捕获并写出合法 `result.json`（含 `case_id`、错误信息、未落盘路径 `null`，回退路径仍镜像原始契约键）；绘图段整体 try/except，matplotlib 导入/渲染/保存任一失败均降级 `partial`、`chart=null`；空表（CSV 无数据行或 SQLite 0 行表）为硬 `failed`（退出码 1，错误信息点名表名）。
- **非法 JSON 的 `case.json`（或 `--config`）同样安全**：解析失败降级为空 case 并记录 `invalid case.json: ...` / `config file could not be read: ...` 错误，Run 脚手架照常建立，仍写出合法 `result.json`（`status=failed`、退出码 1、未落盘契约路径 `null`），绝不裸 traceback 崩溃；`--group/--value/--target` 指向不存在列时报 `configured ... column not found: X (available: ...)`。
- 证据链：实际 SQL、输入快照 + sha256、重复 rowid、双侧未匹配键、排除键及原因、`audit.checks`、脚本自复制、两种模式的 `audit.figure_data`（labels/means/sds/n）与 `summary.csv` 同源、报告头部一行环境摘要、报告 Limitations 段与 `result.json` 完全一致、`audit.clean_csv_format` 说明非分析列保留原值文本口径、跨次复跑核心产物逐字节一致（时间戳仅入 `run.json`）、输出不含宿主机绝对路径。
- **过程级记录（R8）**：两种模式每次运行都写 `steps.jsonl`，每个阶段一行（`dispatch / load_input / align_clean·clean / summary·statistics / chart / report`），含 `step`、`mode`、`status`（ok/reused/failed/needs_config）、`cmd`（仅 basename）、`input_sha256`、`inputs[]`/`outputs[]`（path+sha256+bytes）、`elapsed_sec`、`error`、`reused`、`metrics`；数据步带 `before`/`after` 的 `rows/cols/distinct_rows/missing_cells/unique_key/null_keys`，`diagnosis` 把原始 `raw_data_issues`（精确重复、重复测量键、查找冲突、空键、缺失、非数值）与步骤规则改动（`step_changed/rows_removed/origin/explanation`）分开；`result.json` 与 `audit.json` 同步 `steps`/`step_ledger`、`steps_file`、`failed_step`，早退也列出已完成与失败步骤；`report.md` 内置 Step ledger 与 Number provenance 表，每个报告数字可回到 step、源表与行数。
- **检查点续跑（R8）**：`.checkpoint.json` 保存各阶段状态快照；`--resume` 仅在 `case_id`、脚本版本、模式一致，`input_sha256`（含 case/模式/脚本版本/任务文本哈希/config/契约路径/上游产物哈希）一致，且记录的全部输出文件仍存在并 SHA-256 匹配时复用；任一变化重算该步及下游（下游哈希读取实际产物，不会沿用旧结果）；`dispatch` 不缓存；`run.json` 记 `resume`/`resume_hits`；全复用运行的核心产物与首次运行逐字节一致。
- **整链重放（R8）**：`--verify` 在全新临时目录重跑整链，比对每个已落盘契约产物、输入快照、SQL、`pipeline.py`、`result.json`（剥离 `verify`/`steps`）与 `steps.jsonl` 关键字段的 SHA-256；通过写 `verify.json` 与 `result.verify` 并退出 0；不一致把 `result.json` 改写为 `status=failed`、`stage=verify`（列出差异路径）并退出 1，不保留旧成功状态；主运行非 0 时 verify 记 `skipped` 且保留原退出码。
- **先落盘（R8）**：解析出 `case_id` 后、分析前先写 `partial` 的 `result.json` 骨架（契约路径 null、`steps: []`、`steps_file=steps.jsonl`），finalize 覆盖；退出码语义不变：0=ok/partial，1=failed，2=needs_config；异常早退仍写出合法 `result.json` 并把已完成/失败步骤写入 `steps`。

**适用边界**：单库两表 1:1 对齐或单表分析；描述统计 + 报告性检验（不臆造因果、不插补、不加权、不做多对多）；歧义即需配置而非猜测；argparse 用法错误退出码 2 且不写 `result.json`。

## 好效果（本地合成验证，不代表平台分数）

> 以下全部数字来自本机 `selftest.py` 的真实运行（2026-12-23，Linux / Python 3.12.4 / matplotlib 3.10.9），样例均为自建合成数据，**不是**平台固定案例结果，也不代表官方评分；完整记录见 `VALIDATION.md`。

- **自测**：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py` → **129/129 通过**，耗时 78.1 s / 80.1 s / 49.8 s（三次运行，随负载波动），退出码 0；skill 目录 SHA-256 前后一致、零 `__pycache__`。
- **模式 A（两表 SQLite，任务文本指定 `group_name`、`volt→mV`）**：退出码 0、`status=ok`；G1 `n=3 mean=1666.666667 sd=763.762616`、G2 `n=2 mean=3250`、G3 `n=1 sd 空`，与独立金标准一致；`exclude` 记录 `excluded_ratio=0.1667`，`average` 下 G2 `mean=2900 sd=655.743852`；结构打分（无 task.md）同样正确识别表方向与列。
- **歧义/失败路径**：并列分组列 → 退出码 2 + 带真实样例值的 `config_template.json`；`--group`、任务文本、`--config` 三种方式均可解除歧义；源单位缺失、量纲不匹配 → 退出码 2；截断 `case.json`、损坏库、空 CSV、空 SQLite 表、非法 `--config`、缺列 → 退出码 1 且 `result.json` 合法；3 表库 → 退出码 2；越界契约路径被拒并如实报告默认路径。
- **模式 B（CSV 剖析→清洗→统计→出图→报告）**：10 行原始→9 行清洗（重复行号 `[8]` 入审计，缺失与非数值保留不插补）；分组统计与金标准一致（R1 `mean=72.35 sd=1.626345597` 等）；Welch ANOVA `F=15.88065843, df2=2.253989801, p=0.04694461875`（与 scipy 复算一致）；Pearson `r=0.303 (n=7)`；`figure.png` 为非空 PNG（PNG 魔数校验），`audit.figure_data` 与 `summary.csv` 逐项一致；审计 `checks` 3/3 通过。
- **GB18030 + 分号 + 十进制逗号 + Unicode 表头 + 自定义契约/状态词**：全部通过，Welch ANOVA `F=258.185567, p=0.000330482612`（scipy 一致），未知契约键置 `null` 并告警。
- **确定性**：模式 A 8 个核心文件、模式 B 8 个核心文件（含 `figure.png`）两次独立运行逐字节一致，仅 `run.json` 含时间戳而不同。
- **过程级证据（R8 实测）**：模式 A `steps.jsonl` 6 条记录（`dispatch→load_input→align_clean→summary→chart→report`），每条含 `cmd`、64 位 `input_sha256`、输出文件 path+sha256、耗时与 `metrics`；`load_input.metrics.diagnosis.raw_data_issues` 记 `main_repeated_measurement_keys=1, lookup_key_conflicts=1, main_exact_duplicate_groups=1, missing_value_cells=1, non_numeric_value_cells=1`；`align_clean` before/after `rows 8→6, cols 3→3, unique_key 8→6, missing_cells 1→0, origin=step_rules, rows_removed=2`；`summary` `rows 6→3, cols 3→4, origin=step_rules`。模式 B `steps.jsonl` 6 条记录；`load_input rows 10→9 (duplicate_row_indices=[8], missing_cells=1)`，`clean rows 9→9 (missing_cells=1, unique_key=3, origin=none)`，`statistics rows 9→3, cols 4→8`。
- **续跑与重放（R8 实测）**：复制输出目录后 `--resume` → `resume_hits=5`，5 个步骤状态 `reused`，核心产物与首次逐字节一致；把 `.checkpoint.json` 的 `script_version` 改成 `0.0.0` → `resume_hits=0`（拒绝复用旧版本检查点）；把输入 `S-01` 电压 +1 V 后 `--resume` → `resume_hits=0`，G1 均值 `1666.666667→2000.000000`（下游全部重算）。`--verify` 通过时 `verify.json.status=pass`、比对 10 项、`steps_match=true`；在输出目录放入陈旧 `config_template.json` 后 `--verify` → 退出码 1、`result.status=failed`、`stage=verify`、`mismatches=["config_template.json"]`。模式 B `--resume` hits=5、`--verify` pass。
- **早退与骨架（R8 实测）**：80,000 行输入运行途中读取 `result.json` 得到 `status=partial`、契约路径全 `null`、`steps=[]`、含 "Early partial skeleton" 说明（进程仍在分析）；最终结果已替换该骨架。3 表库 `needs_config` + `--verify` → 退出码 2，`result.json.steps` 含 `dispatch=ok` 与 `pipeline=needs_config`、`failed_step=pipeline`，`verify=skipped`。
- **相对朴素做法的差异（定性，同一合成样例）**：朴素脚本通常直接按首个文本列分组、对重复键做多对多连接或静默取首行、缺单位时默认系数 1、失败时不写 `result.json`、无法说明数据哪一步被改；本 Skill 在这些点上一律"拒绝猜测 + 给出可配置模板 / 如实降级 + 写全契约 + 每步可复核"。

## 依赖与版本

Python 3.9+ 标准库（`sqlite3/csv/json/decimal/math/hashlib/pathlib/argparse` 等）；`matplotlib>=3.5` 可选（缺失或渲染失败时诚实降级，不中断）。运行不联网、不改输入、规范输出不含绝对路径；所有脚本以 `sys.dont_write_bytecode = True` 开头，运行全程零 `__pycache__`。`selftest.py` 为随包交付的可选自测资源（自建夹具、纯临时目录运行，不含正式测试产物）；`VALIDATION.md` 为其最近一次实测记录。

## 版本变更

- **3.4.0**（R8 改版：过程级记录 + 检查点续跑 + 整链重放 + 早退骨架；借鉴 [zjunlp/DataMind](https://github.com/zjunlp/DataMind) 过程级监督、[c-narcissus/paper-framework-figure-studio-pro](https://github.com/c-narcissus/paper-framework-figure-studio-pro) 检查点、[HKUDS/Paper2Slides](https://github.com/HKUDS/Paper2Slides) `--from-stage` 与 [ZhiangzhangTH/bohrium-nine-challenges](https://github.com/ZhiangzhangTH/bohrium-nine-challenges) V6 先保底/退出码，来源见 `docs/github_research_round2.md` 第 0/4 节）
  1. **`steps.jsonl` 过程账本（两种模式）**：每阶段一行，记录 `step/mode/status/cmd/input_sha256/inputs[]/outputs[]/elapsed_sec/error/reused/metrics`；输出 SHA-256 与磁盘文件一致（selftest 逐条复核）；`result.json`/`audit.json` 同步 `steps`/`step_ledger`、`steps_file`、`failed_step`。
  2. **失败定位（原始数据 vs 步骤规则）**：`load_input` 先记录 `raw_data_issues`（精确重复、重复测量键、查找冲突、空键、缺失、非数值）；`align_clean/clean/summary/statistics` 记录 `before/after` 的 `rows/cols/distinct_rows/missing_cells/unique_key/null_keys`，`diagnosis` 给出 `step_changed/rows_removed/origin/explanation`；`chart/report` 标 `artifact_only`/`chart_unavailable`。
  3. **`--resume` 检查点续跑**：`.checkpoint.json` 保存阶段状态；仅当 `case_id`、脚本版本、模式一致，`input_sha256`（含模式/脚本版本/任务文本哈希/config/契约路径/上游产物哈希）一致且输出文件仍存在并 SHA-256 匹配才复用，否则重算该步及下游；`dispatch` 不缓存；`run.json` 记 `resume`/`resume_hits`；全复用核心产物逐字节一致。
  4. **`--verify` 整链重放**：临时目录重跑并比对全部落盘契约产物、输入快照、SQL、`pipeline.py`、`result.json`（剥离 `verify`/`steps`）与 `steps.jsonl` 关键字段的 SHA-256；通过写 `verify.json`/`result.verify` 退出 0；不一致把 `result.json` 改写为 `failed`、`stage=verify` 并退出 1；主运行非 0 时 verify 记 `skipped` 且保留原退出码。
  5. **早期 `partial` 骨架 + 退出码**：分析前先写 `result.json` 骨架（契约路径 null、`steps: []`、`steps_file`），finalize 覆盖；0/1/2 退出码语义不变；异常早退仍把已完成/失败步骤写入 `result.json`。
  6. **修复三个实际缺陷**：① 模式 A 首次运行 `align_clean` 未给 `factor_str` 赋值，导致 `report` 阶段 `UnboundLocalError`（复现：模式 A 新输出目录直接运行 → 修：定义 `factor_str = format(factor, "f")` → 回归：A/A2/A3/A4 全部通过）；② `--resume` 部分复用后 `restore_snapshot` 重绑定 `run.audit`，`run_mode_a/b` 的局部别名仍指向旧 dict，重算 `align_clean` 时 `KeyError: 'readings_raw'`（复现：改 `clean.csv` 后 `--resume` → 修：原地 `clear/update` → 回归：D1 篡改/续跑断言通过）；③ 旧脚本版本检查点可能被误复用（修：检查 `script_version` 并在 `hash_inputs` 纳入 `VERSION`；selftest 篡改版本号验证 `resume_hits=0`）。
  7. **小修**：`align_clean` 的 `after.unique_key` 改用主键列（8→6 而非组数 3）；`load_input.origin` 仅在有原始问题时为 `raw_data`；`dispatch.inputs` 补入 `--config`；检查点只保存当前模式的可复用步骤。
  8. **验证补齐**：`selftest.py` 由 103 条扩到 **129 条**（新增场景 D：两种模式 steps 账本/前后度量、`--resume` 复用/版本失效/输入变更重算、`--verify` 通过/不一致失败/失败跳过、早期骨架被进程中途捕获、早退步骤记录）；`SKILL.md` 增补过程账本/续跑/重放/输出文件与边界；`SUBMISSION.md`/`VALIDATION.md` 更新实测数字。
- **3.3.0**（R7 改版；仅修真实缺陷 + 补验证，不重写架构）
  1. **修复 `--group`/`--value`/`--config lot,value` 在模式 A 被静默忽略**：此前两表库未同时给出 `main_table`+`lookup_table` 时，`--group` 不生效（并列列仍报 `needs_config` 或静默选启发式列）。现在模式 A 的 CLI/配置覆盖（`lot`/`group`、`value`、`key`、`lookup_key`）在任务文本与结构打分之前生效，点名列不存在直接 `failed` 并列出可用列；`--group` 帮助与 `SKILL.md` 已同步。
  2. **修复 `--target` 指向无数值/全空列时 `IndexError` 崩溃**（此前 `regression_summary` 对空设计矩阵取 `X[0]` 抛 `IndexError`，整个运行变 `failed`）。现在诚实跳过回归：`audit.regression=null` + `limitations` 记 `Regression skipped: ...`，退出码 0（`ok/partial`）；目标列不存在时错误信息补上 `(available: ...)`；数值列不足两列也记 limitation。
  3. **修复 `result.json` 声明未落盘路径**：越界/绝对 `output_contract` 路径此前被静默忽略且原始键镜像成 `/abs/clean.csv`（实际写在 `clean.csv`）。现在拒绝越界路径、写默认相对路径、如实报告并在 `warnings`/`limitations` 说明；`safe_rel` 同时拒绝盘符与 `\` 开头。
  4. **修复模式 A 任务文本点名的分组列不存在时被启发式静默替代**（与模式 B 行为不一致）：两表模式同样 `needs_config`（退出码 2），区分"两表都不存在"与"仅在主表不在查找表"两种提示；同时把模式 B 的硬拒绝限定为强分组指令（`按/根据 X 分组`、`group by X`），弱 `by X` 短语不再误拒；拒绝判断提前到启发式并列检查之前，避免被并列错误掩盖。
  5. **修复中文无空格任务文本漏识别数值列**（如 `统计电压_mV的均值` 此前捕获整段"电压_mV的均值"匹配失败）：`_task_column_hits` 现在接受"以已存在列名开头且紧跟中文字符"的最长匹配。
  6. **修复模式 B 出图后 `audit.json` 缺 `figure_data`**（只有模式 A 写），导致单表模式图表无法从审计核对；现在两种模式成功出图都写 `figure_data`（labels/means/sds/n/unit），失败时显式 `null`。
  7. **修复 `report.md` 与 `result.json` 的 Limitations 不一致**：`ok` 状态且无其它限制时，报告 Limitations 段此前为空，而 `result.json` 有默认"描述统计"限制。现在默认限制在写报告前统一追加，两处一致。
  8. **修复 `Run` 初始化失败（如契约别名冲突）时回退 `result.json` 丢失原始契约键**：回退路径现在把 `output_contract` 原始键全部镜像为 `null`，仍保留 `case_id`、`errors`、`limitations`、`script_version`、`inputs`。
  9. **小修**：空 SQLite 表错误信息改为点名表名（此前打印文件名）；契约别名补充 `statistics/summary_stats/report_file/chart_png/audit_log/log_file/script_path` 等常见写法；`VERSION=3.3.0`。
  10. **验证补齐**：`selftest.py` 由 32 条扩到 **103 条**断言（新增模式 A 结构打分/覆盖/单位拒绝、模式 B 完整链含 Welch p 与 Pearson 金标准/PNG/确定性、任务文本优先与中文无空格、UTF-16、空 SQLite 表、3 表库、非法 config、越界契约、契约冲突、argparse 等）；新增 `VALIDATION.md`；`SKILL.md` 重写为路径明确（`/skills/weekly-skill/pipeline.py`、`/input`、`/app/output`）、与脚本逐条一致；frontmatter `name` 改为 `multistep-data-analysis`，`description` 改为触发导向英文（344 字符）。
- **3.2.0**（R6 基线）：双模管线、歧义拒猜与列级并列检测、重复测量策略、精确单位换算、契约别名与未知键告警、32 条 selftest。
