---
name: multistep-data-analysis
description: "Dual-mode multi-step scientific data analysis: two-table SQLite key alignment, or a single CSV/TSV/SQLite table through profile, clean, statistics, chart and report, with a per-step steps.jsonl ledger, --resume checkpoints and --verify replay. Use when a task asks for cleaning, group comparison, Welch tests, correlation, OLS or an auditable analysis chain from case.json/task.md to output_contract files and result.json."
---

# Multistep data analysis (two-table SQLite alignment or single-table chain)

Use when a case asks for a real analysis chain - import, profile, clean,
statistics, chart and report - over either (A) a SQLite database with a
measurement table plus a key-to-group lookup table, or (B) a single CSV/TSV
table or a single SQLite table. **Never modify files inside this skill
directory while running**; the pipeline copies itself to the code output path
and writes only under `--out`.

## Shortest call

```
python /skills/weekly-skill/pipeline.py --case /input/case.json --out /app/output
```

(`python pipeline.py ...` works too when the current directory is the skill
directory.) `--input <dir-or-file>` auto-discovers `case.json`, `task.md` and
the SQLite/CSV file (one SQLite file or one `.csv/.tsv/.tab/.txt` file in the
directory). Optional flags: `--db`, `--table` (single-table mode for a
multi-table DB), `--group` (grouping column: mode B table column; mode A
lookup-table group column, alias of config `lot`), `--value` (value column,
both modes), `--target` (mode B OLS target), `--config cfg.json`,
`--task task.md`, `--repeat-policy exclude|average` (mode A, default
`exclude`), `--resume` (reuse unchanged steps from `.checkpoint.json`),
`--verify` (replay the whole chain and compare artifact hashes).

`python selftest.py` (shipped beside `pipeline.py`) runs the stdlib-only
regression suite (129 checks) in a temp directory: mode A/B golden
recomputation, contract/status/exit-code checks, adversarial inputs,
byte-identical re-runs, process-ledger/resume/verify checks and a
skill-directory read-only check. It never writes inside the skill directory.

## Process ledger, resume and verify

Each run writes one JSON line per stage to `steps.jsonl` (reset at run start):
`dispatch`,
`load_input`, then `align_clean -> summary -> chart -> report` (mode A) or
`clean -> statistics -> chart -> report` (mode B). A record carries `step`,
`mode`, `status` (`ok`, `reused`, `failed`, `needs_config`), `cmd` (command
line, basenames only), `input_sha256`, `inputs[]` / `outputs[]`
(`path`, `sha256`, `bytes`), `elapsed_sec`, `error`, `reused` and `metrics`.
Data-transforming stages record `metrics.before` / `metrics.after` with
`rows`, `cols`, `distinct_rows`, `missing_cells` and, for a keyed table,
`unique_key` / `null_keys`; `metrics.diagnosis` separates `raw_data_issues`
(recorded once at load: exact duplicates, repeated keys, lookup conflicts,
null keys, missing/non-numeric cells) from `step_changed`, `rows_removed`,
`origin` (`raw_data`, `step_rules`, `none`, `artifact_only`,
`chart_unavailable`) and an `explanation` of the rule applied. `result.json`
and `audit.json` carry the same summary as `steps` / `step_ledger`, plus
`steps_file` and `failed_step` when a stage failed; an early exit still lists
the completed and failed stages. `report.md` has a "Step ledger" table and a
"Number provenance" table mapping every reported number to its step, source
table and row count.

Completed stages store a state snapshot in `.checkpoint.json`. With
`--resume`, a stage is reused only when the checkpoint `case_id` and
`script_version` match, the mode matches, its `input_sha256` matches (case
id, mode, script version, task-text hash, config, contract paths and the
upstream artifact hash are folded in) and every recorded output still exists
with the same SHA-256. A changed input hash, changed task/config, edited or
missing output, or a different script version recomputes that stage and
everything downstream; downstream stages hash the artifacts they read, so
they cannot silently keep stale results. `dispatch` is always re-run and is
not stored for reuse. `run.json` records `resume` and `resume_hits`; a fully
resumed run reproduces the same core artifacts byte for byte.

`--verify` replays the whole chain into a fresh temporary directory and
compares SHA-256 values of every contract artifact that was written, the
input snapshot, SQL file, `pipeline.py`, `result.json` (with `verify` and
`steps` stripped) and the key fields of `steps.jsonl` (`step`,
`input_sha256`, `outputs`, `metrics`). It writes `verify.json` and
`result.verify`; a pass exits 0, a mismatch rewrites `result.json` as
`status: "failed"`, `stage: "verify"` with the mismatching paths and exits 1
(never keeps the old success status). When the primary run exited non-zero,
verify is recorded as `skipped` and the original exit code is preserved.
A `partial` `result.json` skeleton (contract paths null, `steps: []`) is
written before analysis starts and replaced at finalize, so an abrupt exit
still leaves a valid, honest result file.

## Dependencies

| Component | Requirement | Without it |
|-|-|-|
| core analysis | Python 3.9+ standard library only | - |
| `figure.png` | `matplotlib>=3.5` | honest degradation: `chart: null`, `figure_error` in audit, `status: "partial"`; all tables/report/audit still written; any import/render error is caught, never crashes |

## Mode A - two-table SQLite alignment

Schema priority: **CLI/`--config` overrides** (`lot`/`group`, `value`, `key`,
`lookup_key`; a configured name missing from the relevant table is a hard
`failed`) > **task text** > structure scoring. The task text may name tables
and units (`cell_readouts（probe, volt，单位 V）`) and, with highest priority,
explicit columns: `按/以/根据 X 分组`, `group by X`, `summary by X`, `by X`,
the first column of a mentioned `summary.csv` list, and value columns
(`统计 X`, `分析 X`, `目标列 X`, `outcome X`) - a hit only counts when the named
column really exists; Chinese text written without spaces (`统计volt的均值`) is
supported. If orientation stays ambiguous, the pipeline **refuses to guess**:
`needs_config`, exit 2, a filled `config_template.json`, unwritten contract
paths stay `null`. The same refusal applies at column level: when the top two
candidate group or value columns score within 0.25 of each other and nothing
names a column, it stops with `needs_config` and a template listing the tied
columns with sample values - never a silent first-wins pick. When the task
text explicitly asks to group by a column (`按/根据 X 分组`, `group by X`) that
is not a column of the lookup table, the run also stops with `needs_config`
instead of substituting a heuristic column.

Behavior: exact-duplicate removal (rowids recorded), strict 1:1 inner join.
Repeated measurements: `--repeat-policy exclude` (default) drops keys measured
several times and records `excluded_ratio` (limitation + hint above 30%);
`average` gives each key its exact mean with repeat counts and within-key SD in
`audit.json` (`measurement_repeats` vs `lookup_key_conflicts` reported
separately). Lookup keys mapping to several groups are always excluded. Unit
conversion only via known SI prefixes with exact `Decimal` (missing source unit
or dimension mismatch is a hard `needs_config`); `clean.csv` is re-read to prove
no null/non-numeric cell; `summary.csv` holds per-group `n, mean, sd` (sample
SD; n=1 leaves sd blank; natural group order 1, 2, 10; labels can be renamed
via config `clean_columns`/`summary_columns` or a `clean.csv 列为 ...` /
`summary.csv 列为 ...` sentence in the task text).

## Mode B - single-table analysis

Reads CSV/TSV (UTF-8/UTF-16/GB18030 auto-detect, delimiters `, ; tab |`,
decimal comma) or a SQLite table (`mode=ro`, `PRAGMA query_only=ON`; input
sha256 unchanged). Steps: (1) profile; (2) auditable cleaning - exact
duplicates removed with row indices, missing/non-numeric flagged and **never
imputed**, exact unit conversion when a target unit is requested; (3)
statistics - grouped `n, mean, sd, median, min, max, IQR` (empty numeric groups
yield empty cells, never a crash), Welch t (2 groups) / Welch ANOVA (k>=3,
exact `stats::oneway.test` formula), Pearson correlation (>=2 numeric columns),
`--target` Householder-QR OLS (needs >=2 numeric columns and complete-case
n > p+1; otherwise skipped with a stated limitation, never a crash); (4) chart
- grouped bars of mean +/- sample SD when a group column exists; (5)
independent re-computation from the written `clean.csv` - any mismatch forces
`failed`. Group and value columns follow the same priority as mode A (config >
task text > heuristic). A column whose unique values nearly equal its row
count is an ID-like column and is never auto-picked as the group column (the
exclusion is stated in `limitations`); if the task text asks for grouping but
no usable group column remains, the run stops with `needs_config` instead of
producing meaningless per-row `n=1` groups.

## Outputs and contract

Default files under `--out`: `clean.csv`, `summary.csv`, `audit.json`,
`report.md`, `figure.png`, `pipeline.py` (copied), `run.json`, `steps.jsonl`,
plus `result.json`; SQLite input also writes `sqlite_queries.sql` and
`input_snapshot.sqlite`; CSV/TSV input writes `input_snapshot.<ext>`;
`needs_config` writes `config_template.json`. `--verify` adds `verify.json`;
completed stages write `.checkpoint.json` (used by `--resume`). `output_contract` may rename any
path (string or `{"type": "path", "value": "evidence/x.csv"}`; subdirectories
work) using the canonical keys `cleaned/summary/report/chart/audit/code/log` or
common aliases (`clean`, `clean_table`, `summary_table`, `stats`,
`statistics`, `report_md`, `report_doc`, `figure`, `plot`, `figure_png`,
`audit_json`, `evidence`, `row_audit`, `script`, `replay_script`, `run_log`,
`execution_log`, ...). A contract path must be relative and stay inside
`--out`; an absolute or `..` path is refused, the default path is written and
reported instead, and a warning plus limitation is recorded. Raw contract key
names are mirrored at the top level of `result.json` with the path actually
written; keys mapping to no role are **never silently ignored** (`null` plus
`warnings`/`limitations`). A custom success word: `{"status": {"value":
"complete"}}` or `success_status`. `result.json` carries `case_id`, `status`,
`limitations`, the seven contract roles (a path is listed **only when that file
was really written**, otherwise `null`), `script_version`, `inputs` (file +
sha256), `steps` / `steps_file`, and, when present, `warnings` / `errors` /
`config_template` / `failed_step` / `verify`. Core
outputs (`clean.csv`, `summary.csv`, `audit.json`, `report.md`,
`figure.png`, `result.json`, snapshots, SQL) are byte-identical across re-runs;
timestamps and elapsed time live only in `run.json`. `report.md` carries a
one-line environment summary (Python version, matplotlib availability) and its
Limitations section matches `result.json`; `audit.json` records `figure_data`
(labels/means/sds/n) whenever a chart is drawn in either mode, and records the
`clean.csv` format: the analysis column is normalized to dot-decimal, all other
columns keep their original cell text verbatim. Absolute host paths never
appear in outputs.

## Status, exit codes and failure boundaries

- `ok` (or custom word, exit 0): tables, audit, report, chart and all checks
  pass. `result.json` still carries the default "descriptive statistics only"
  limitation.
- `partial` (exit 0): everything except the chart, or no usable rows; reason in
  `limitations`.
- `needs_config` (exit 2): ambiguous schema, task-named grouping column missing
  from the lookup table/table, missing source unit with a requested target
  unit, dimension mismatch, too many tables/files, or near-tied candidate
  group/value columns; a `config_template.json` with real table/column/sample
  values is written.
- `failed` (exit 1): unreadable/missing/corrupt input, **empty tables** (CSV
  with no data rows or 0-row SQLite table), bad configured names, a failed
  re-computation/no-null check, or a `--verify` replay mismatch (`stage:
  "verify"`, `verify.json` lists the differing paths). An invalid or unreadable `case.json` (or
  `--config`) degrades to an empty case with the parse error recorded and
  still lands here with a valid `result.json`. Any unexpected internal error
  is caught and also lands here. A valid `result.json` with
  `errors`/`limitations` is always kept; unwritten contract paths stay `null`;
  nothing is faked. Missing configured columns report
  `configured group/value column not found: X (available: ...)`.
- Invalid CLI usage (unknown flag or bad `--repeat-policy` value) is rejected
  by argparse with exit code 2 and no `result.json`; use valid flags.

## Minimal example (illustrative output, not a formal case result)

`python /skills/weekly-skill/pipeline.py --case /input/case.json --out /app/output`
then yields, for a two-table input with `uA -> mA`:

```csv
clean.csv: specimen_id,reactor,mA          summary.csv: reactor,n,mean,sd
S-01,R1,10.00000000                        R1,3,25.00000000,5.000000000
```

```json
{"case_id": "example", "status": "partial", "chart": null, "cleaned": "clean.csv",
 "summary": "summary.csv", "steps_file": "steps.jsonl",
 "limitations": ["No chart: matplotlib not installed..."]}
```

## Boundaries

One SQLite database (two tables for mode A) or one table file per run; 1:1 key
alignment (repeated measurements are excluded or averaged, never many-to-many);
descriptive statistics plus Welch/correlation/OLS reports. Not for imputation,
weighting, mixed/hierarchical models or causal inference - state that instead
of forcing it. Missing values are never replaced. `steps.jsonl`,
`.checkpoint.json` and `verify.json` are runtime evidence, not contract roles;
`--verify` runs the pipeline a second time (roughly double runtime) and needs a
writable temp directory; `.checkpoint.json` stores full stage snapshots, so
delete it to force a fresh run or after moving the output directory.
