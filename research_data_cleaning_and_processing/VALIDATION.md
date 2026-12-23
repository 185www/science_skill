# VALIDATION · 本地合成验证记录（scientific-data-cleaning v3.4.0）

> **性质声明**：以下全部为本地合成样例的实测，输入数据、字典和用例均为本仓库自建，
> **不包含任何平台正式测试案例或判分答案，不代表平台分数**。所有数字来自实际运行输出。

## 1. 环境与复跑命令

- 环境：Linux 容器，Python 3.12（本轮实测；上一轮在 Windows Git Bash + Python 3.13.14 实测）。脚本声明兼容 Python 3.9+ 标准库，无第三方依赖。
- 自测命令（在 skill 目录内执行）：

```bash
cd science_skill/research_data_cleaning_and_processing
PYTHONDONTWRITEBYTECODE=1 python -B selftest.py
```

- 实测输出：`selftest: 206 checks passed, 0 failed` / `ALL PASS`，退出码 0。
  本轮 5 次实测耗时 33.4s / 34.6s / 28.5s / 30.1s / 12.7s（Python 3.12 Linux 容器，随机器负载波动，含多次子进程启动）。
- 所有样例在 `tempfile.TemporaryDirectory()` 中生成（输入、输出、SQLite 库都只在临时目录），
  仓库内不写任何二进制或运行产物。标准场景单次运行约 0.17–0.20 秒（本轮 Linux 实测，含解释器启动与写出 10 个文件）。

## 2. 用例 → 命令 → 实测结果

### 2.1 标准脏表（24 行，分号 + 小数逗号 + 单位换算含 K→°C offset）

命令：`python -B scripts/clean.py --input <tmp>/input --out <tmp>/output`（目录自动发现 `case.json`、`task.md`、`units.json`、`registry.csv`）。

合成输入覆盖：前导零站号（` 0049 ` 去空白保留 `0049`）、小数逗号、等价单位重复
（`4 mg/L` 与 `4000 µg/L`、`12,5 NTU` 与 `12,500 NTU`、`AB-1 12,3 µg/L` 与 `ab-1 12300 ng/L`）、
同键冲突（`0060` 5/7 mg/L）、全角站号 `ａｂ－１`（NFKC 后与 `ab-1` 同键、不同指标独立保留）、
`not detected`/`<DL` 左删失、`N/M`/`NaN` 缺失、字典 `Z`/`true zero` 有效零并参与重复判定、
`98760 µg/L` 越界、`284,15 K = 11.00 °C`、`2,7 mS/cm = 2700 µS/cm`、`12500 µg/L = 12.5 mg/L`、
上边界 `50 mg/L` 保留、负值 `-2,5 C`、`bad`/`???` 非法、非法单位 `s`。

实测（退出码 0，`status=ok`，`warnings=[]`）：

| 指标 | 实测值 |
|-|-|
| 审计行数 | 24（1-based，逐行） |
| counts | `keep=11, duplicate=4, conflict=2, missing=2, censored=2, invalid=2, range=1` |
| 逐行动作 | 独立 oracle 24/24 一致（`audit.json` rows 与 `clean.csv` 逐行比对通过） |
| 独立 Decimal 复算 | 行 6：`284.15-273.15=11.00`；行 7：`2.7×1000=2700`；行 11：`12.3×0.001=0.0123`；行 12：`12300×0.000001=0.0123`（判重复）；行 14：`98.76` 超 `[0,50]` |
| clean.csv | 11 行 keep，列 `station,indicator,value,unit`，保留 `0049`/`AB-1`/全角站号原始拼写，数值 ≥10 位有效数字（零为 `0.000000000`） |
| quality.checks | 4 项全为 true |
| 审计三件套 | `change_log.csv` 40 行（27 条逐格改动 + 13 条 `exclude.*`，与 13 个非 keep 行一一对应）；`field_issues.csv` 20 行（13 类非零 + 7 类零计数，`row_fraction` 为 4 位小数）；`quality_report.json` 8/8 `assertions` 通过，`rules_hit` 求和 24（`keep.first=11, duplicate=4, range.closed=1`）、`recomputed.per_metric_keep_rows={cond:1,lead:6,temp:2,turbidity:2}`、`manual_review` 1 行（第 19 行 `???`，`value.manual_review=1`，原文保留、不进 clean.csv） |
| 契约字段 | `clean_data/audit/qc/quality_report/change_log/field_issues/code/rules/report` 9 个角色全部存在；`code` 副本与 `scripts/clean.py` 字节一致 |

标准场景 10 个交付文件 SHA-256（用于复跑比对，v3.4.0 实测）：

```
clean.csv            b2bce737d3f668f9fa9d8ed593dcbb64541c1212f4d3be15528e61448b6891c2
audit.json           82ceba8143d762a843c0d2906e686eb6098e32cc9107c332aa5ef01e992c9d2c
quality.json         05e4e02dc956c563afd9e18ff3d1239a3121be756ece2542d48efb8a71fa345e
quality_report.json  92faf6650fc281f033614d3b68b38d5afce1fe364b6bd433fb9ae55e2d2686e1
change_log.csv       4285d79f81b0fd12b9d203ccead7c876fd2c12e15d1a955222e589c5a131f010
field_issues.csv     82ad6652ecf80b7b00524e079d4b5d64a33a3f7b0b51b95cc86d43dd11291972
rules.json           76dbac7d2a36a80190da61b0f5a1e8efbea49d69bcfe9d708b9ddb4ec8c0cfdf
report.md            dde99ae6c2325ccce04c0424153a312a1a8343adea7521cad55259a1c19bf41c
result.json          a772e5e8c53b48b8d24b85c8b4d80016eb84584a4132c178ab0b905fba201bce
clean.py             4057ad7c5f20f2555a9821a146607402ad07e00413a4dda1209f98ecd4cff91d
```

`clean.py` 副本 SHA-256 与 `scripts/clean.py` 一致（`quality_report.manifest.script_sha256` 同值）。

### 2.2 URL 型 / 未文档化 / 字面量契约键

`output_contract` 含 `source_url={"type":"url","value":"https://example.com/data"}`、
`cleaned_table_csv="tables/clean_out.csv"`、`data_quality_report="qa/qc_report.json"`、
`repro_code={"type":"file","path":"code/run.py"}`、`schema_version=2`、`status="ok"`。

- 退出码 **0**，stderr 为空（旧版此处 `OSError` 直接 traceback、退出码 1）。
- `result.json`：`status=partial`，`warnings=5` 条；`source_url=null` 并说明是 URL 数据不是路径泄漏；
  `cleaned_table_csv="tables/clean_out.csv"`（与 `clean.csv` 同 SHA）、`data_quality_report="qa/qc_report.json"`
  （与 `quality.json` 同 SHA）、`repro_code="code/run.py"`（与 `clean.py` 同 SHA）、`schema_version=2` 原样保留。
- 输出 13 个文件：`audit.json, change_log.csv, clean.csv, clean.py, code/run.py, field_issues.csv, qa/qc_report.json, quality.json, quality_report.json, report.md, result.json, rules.json, tables/clean_out.csv`。
- 对象形式 `{"type":"path"}`、位于 `--out` 内的绝对路径（归一化为相对路径）、`result` 键指向 `result.json`、
  非路径文本 `notes` 原样保留：同组用例实测退出码 0，`status=ok`。

### 2.3 宽表数值列歧义（两个高数值列）

6 列未知表头 `code;material;reading_a;reading_b;uom;note`（两个数值列占比均为 1.0）。

- 退出码 **2**，stderr 含 `ERROR:` 且无 traceback；`result.json` 为合法 JSON：`status=failed`，
  `error` 含 `ambiguous` 与 `--value-col` 建议，`column_shape_scores` 记录 6 列五维分数
  （`reading_a/reading_b` 的 `value_frac=1`，`material.metric_frac=1`，`uom.unit_frac=1`）。
- 失败时 `clean_data/audit/...=null` 且磁盘上无 `clean.csv`；`case_id` 仍取自 `case.json`（`ambig-1`）。
- 追加 `--value-col reading_a` 复跑：退出码 0，`status=ok`，`keep=8`，`rules.column_mapping.value.binding="override"`。

### 2.4 复跑确定性

同一标准输入分别输出到 3 个独立目录，再向第 1 个目录原地复跑：

- 4 次全部退出码 0；3 个目录的 10 个交付文件 SHA-256 映射完全相等，且与首次标准场景完全相等
  （即上表 7 个哈希）；输出不含时间戳或用例目录绝对路径。

### 2.5 skill 目录零写入

`selftest.py` 在全部用例前后对 `science_skill/research_data_cleaning_and_processing/` 做全文件 SHA-256 快照：快照完全一致；运行期间未出现
`__pycache__`、`.pyc` 或任何新文件（子进程均以 `python -B` + `PYTHONDONTWRITEBYTECODE=1` 启动，
脚本头部也设置 `sys.dont_write_bytecode = True`）。

### 2.6 编码 / 存储故障

| 样例 | 实测 |
|-|-|
| Latin-1 表（`µg/L` 为 0xB5 单字节） | `rules.input_parsing.encoding=windows-1252`（或 `latin-1`），2 行均 `keep`，`12,5 µg/L → 0.0125 mg/L`；旧版误按 GB18030 解成 `礸/L` 判 invalid |
| GBK 中文表头/单元格（`未检出`） | `encoding=gb18030`，第 1 行 `censored`，第 2 行 `keep` |
| UTF-16 LE 带 BOM | 正常解码，`keep` + `censored` |
| 含 NUL 字节二进制 | 退出码 2，`status=failed`，`error` 含 `NUL byte` |

### 2.7 字典容错、精度与嵌入字典

`case.json` 内嵌字典（无独立字典文件），`codes` 为“类别→记号列表”，`metrics` 为对象列表，
其中一个指标无 `scale`（按 canonical 恒等换算），一个只用 `max: 50`，一个 `inclusive: {"min": 0, "max": "1e40"}`。

- 退出码 0，`status=ok`；动作序列 `missing, censored, keep, range, keep, keep, keep, keep`；
  `inputs.dictionary_file="case.json#dictionary"`；`rules.metrics.lead.inclusive=[null, 50]`。
- 31 位数值 `1234567890123456789012345678901` 在 `clean.csv`/`audit.json` 中原样保留（旧版被 28 位上下文舍入为 `...679000`）。
- 列表形式因子 `"1000"`：`1.5 ku → 1500 u` 精确。

### 2.8 失败路径与 SQLite

| 用例 | 实测 |
|-|-|
| 字典 JSON 语法损坏 | 退出码 2，`status=failed`，`error` 含 `invalid JSON`，9 个契约角色字段均为 `null` |
| `--input` 路径不存在 | 退出码 2，`status=failed`，`error` 含 `input path not found` |
| 全部数据行 invalid | 退出码 0，`status=partial`，`invalid=2, keep=0`，`clean.csv` 仅表头 |
| 契约路径碰撞（`clean_data` 与 `audit` 同为 `x.csv`） | 退出码 2，`status=failed`，`error` 含 `collide`，`case_id` 来自 `case.json` |
| SQLite 双表 `--table t1,t2` | 退出码 0；库文件读前读后 SHA-256 相同；动作为 `keep, conflict, duplicate, conflict, keep`（跨表大小写近重复与冲突）；每行有 `source_table`；`rules.inputs.sqlite_read_only_verified=true`、`sqlite_tables=["t1","t2"]` |
| 过期输出目录 + 新运行失败 | 同一 `--out` 先成功再让字典损坏：第二次退出码 2，`result.json` 为 `status=failed` 且契约字段为 `null`（不冒领上次遗留文件、不把旧成功结果当本次结果） |

### 2.9 多文件合并 + `--keep-extra-cols` + 工单成功状态

`--input a.csv --input b.csv`，两文件列顺序不同（b 为 `note,unit,station,value,indicator`），
`task.md` 写 `success_status: complete`。

- 退出码 0；6 行动作 `keep, conflict, conflict, conflict, duplicate, conflict`（跨文件去重/冲突 + 同键两组冲突）；
  `source_file` 每行正确，附加列 `note` 按首文件列序对齐透传；
- `result.json`、`quality.json`、`report.md` 三处状态均为 `complete`。

### 2.10 清洗审计三件套与人工复核（v3.4.0）

标准场景（同 2.1）实测：

- `change_log.csv`：10 行标准输入中 40 条记录；含 `normalize.station_trim`（行 1，` 0049 `→`0049`）、`convert.value`（行 6，`284,15`→`11.00`）、`convert.unit`（行 6，`K`→`C`）等逐格证据；13 条 `exclude.<action>` 与 13 个非 keep 行完全一致。
- `field_issues.csv`：20 行（20 类问题全列出，含零计数）；`value/duplicate=4`、`value/conflict=2`、`unit/converted=8`、`row/kept_in_clean=11`、`row/excluded_from_clean=13`（`row_fraction=0.4583`）、`value/manual_review=1`。
- `quality_report.json`：`counts == quality.json counts`；`recomputed.total_rows=24`、`retained_keep_rows=11`、`excluded_rows=13`、`per_metric_keep_rows={cond:1, lead:6, temp:2, turbidity:2}`；8 条 `assertions` 全 `passed`；`manifest` 含 `script_sha256`/`data_sha256`/`dictionary_sha256`、`version=3.4.0`、`deterministic=true`、`random_seed=null`；`files` 映射与 `result.json` 角色字段一致；`change_log_rows=40`、`field_issue_rows=20`、`manual_review_rows=1`。
- 人工复核：标准场景仅第 19 行 `???` 进入 `manual_review`（`column=value, rule_id=invalid.value`，原文保留、行排除）；明确非法词 `bad`（第 23 行）不列入。另一 4 行样例中未知单位 `Bq`、未知指标 `zinc`、无法解析 `trace` 三行均进入 `manual_review`（规则分别为 `invalid.unit`/`invalid.metric`/`invalid.value`），`field_issues` 记 `unit/unknown_unit=1`、`indicator/unknown_metric=1`、`value/unparsable=1`、`value/manual_review=3`；未映射字典码 `MYSTERY` → `status=partial`、`unmapped_codes` + 行级 `unmapped_code=true`、`manual_review` 1 条（`code.dictionary.unmapped`）、`clean.csv` 仅表头。

### 2.11 `--verify` 重放、必填契约键与 early skeleton（v3.4.0）

| 用例 | 实测 |
|-|-|
| 干净重放 | 退出码 0，stdout `VERIFY OK: 9 deliverable file(s) match SHA-256 and result.json keys`，`--out` 逐字节不变，stderr 为空 |
| 篡改 `clean.csv` 后重放 | 退出码 2，stderr 含 `ERROR:` 与 `sha256 differs: clean.csv`；`result.json` 改写为 `status=failed`/`stage=verify`，`verify.passed=false`、`verify.mismatches` 与 `verify_error` 点名 `clean.csv`，`checked_files` ≥9 |
| 空 `--out` 重放 | 退出码 1（未产出），写入结构化 `status=failed`/`stage=verify` 的 `result.json`，`error` 含 `no prior result.json` |
| `--out` 内绝对路径契约重放 | 首次运行归一化为 `nested/clean.csv`；重放退出码 0 `VERIFY OK`（修复重放时绝对/相对路径告警不一致导致的 `report.md`/`limitations` 误报） |
| 未映射必填键 `required_keys: ["obscure_output"]` | 退出码 2，`status=failed`，`error` 点名 `obscure_output`；`clean_data=null` 且未写 `clean.csv` |
| 条目级 `{"path": ..., "required": true}`（`change_log`/`quality_report`） | 退出码 0，`status=ok`，别名路径 `logs/change_log.csv`/`qa/quality_report.json` 落盘并写回 `result.json`；`change_log` 与默认角色文件逐字节一致，`quality_report` 仅 `files` 映射随路径不同 |
| 顶层 `required_keys` + `required_output_keys` 指向文档化默认角色 | 退出码 0，`clean_data="clean.csv"`、`audit="audit.json"`、`quality_report="quality_report.json"` |
| 必填字面量 `notes` / 必填 URL `source_url` | 均退出码 2、`status=failed` 且 `error` 点名键名 |
| 阻塞输出路径（`clean_data="blocked"` 被同名目录占用） | 退出码 2、无 traceback、`ERROR:`；早期骨架被 `failed/failed` 覆盖，`clean_data=null`，stderr 与 `result.json` 中均不含临时目录绝对路径（脱敏为 `<out>`） |
| 早期骨架 + 字典损坏 | 退出码 2，`result.json` 为 `failed/failed` + `invalid JSON`，无 `clean.csv`，契约路径为 null |

## 3. 未验证的限制（诚实边界）

1. **未跑平台正式案例**：`/input/case.json` 的真实 `output_contract` 键名、字典字段布局、注入故障类型均未知，
   本地只用合成布局与多种变体做了覆盖；不构成对平台得分的任何声明。
2. **仅在 Linux 容器 Python 3.12 与 Windows Python 3.13 实测**：未在 Python 3.9–3.11 上逐项跑通
   （代码只用标准库与跨平台 API；SQLite URI 在 Windows/Linux 均已验证；`--verify` 只在本地合成样例上验证）。
3. **编码启发式非万能**：主编码为 UTF-16(BOM)/UTF-8/GB18030/Windows-1252/Latin-1 五类；
   UTF-16 无 BOM 会按二进制 NUL 拒绝；同一文件混用多种编码、或 UTF-8 中个别字节损坏的情况不做自动修复，
   按 GB18030 或 Latin-1 解码可能导致部分单元格异常（会在逐行 `invalid`/`unmapped_codes` 中暴露，不会静默插补）。
4. **字典格式容忍有边界**：支持对象/列表/类别列表/嵌入 `case.json` 及常见别名，但非 JSON 的字典
   （YAML/自然语言工单表格）不会被解析，需要 Agent 先给出 JSON 并用 `--dictionary` 指定。
5. **契约键推断是启发式**：未文档化键名按名称/扩展名映射到最相近角色并复制文件；若官方契约某个陌生键
   实际语义不是这 9 类产物之一，会被保守置 `null` + `partial` 或映射到相近角色副本（均有 `warnings` 记录）。
6. **性能未压测**：行级审计在内存中构建，样例行数为数十到数百；十万行以上大表的耗时与内存未验证。
7. **不做统计/插补/建模**：按题目要求仅做字典驱动清洗，缺失/删失不填补；不接受 Excel/二进制表格输入（除只读 SQLite）。
8. **`GITHUB_URL.txt` 指向本目录的公开仓库路径**（`.../tree/main/research_data_cleaning_and_processing`），本环境无网络，未验证远端可访问性。

## 主对话最终复核（2026-12-23）

- 环境：Linux 沙箱，Python 3.12.4；numpy/scipy/matplotlib/pandas/sympy/python-pptx 1.0.2/PyMuPDF 1.24.14/lxml/reportlab/Pillow/fontTools 已装，LibreOffice 24.2 可用；无网络。
- 命令：`PYTHONDONTWRITEBYTECODE=1 python -B selftest.py`（在本题目录），退出码 0。
- 实测：**206 checks passed, 0 failed**，耗时约 8 s。
- 本文件前文如出现「缺依赖/跳过/待复跑」字样，均为子任务沙箱当时的中间状态，以本节完整依赖复核为准。
