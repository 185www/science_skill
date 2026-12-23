---
name: scientific-data-cleaning
description: Clean dirty scientific tables (CSV/TSV/TXT or read-only SQLite) with a dictionary and workorder: exact Decimal unit conversion incl. offsets, range checks, censored vs missing codes, duplicate/conflict rules, change_log/field_issues/quality_report audit, manual_review for unexplained cells, reproducible code. Writes result.json per output_contract; --verify replays by SHA-256. Use when the case supplies a dirty table and dictionary.
---

# Scientific data cleaning (dictionary-driven)

Use when a task supplies dirty delimited table(s) (or read-only SQLite table(s)) plus a JSON
data dictionary of value codes and per-metric unit/scale/range rules, and asks for a cleaned
table with row-level provenance, action counts, rules and reproducible code. **Never modify
this skill directory**; the script copies itself to the contract `code` path. Python 3.9+
standard library only, no network, no input modification, byte-reproducible outputs.

## Shortest successful path

```
python -B /skills/weekly-skill/scripts/clean.py --input /input --out /app/output
# optional replay check: add --verify (re-runs into a temp dir and compares SHA-256)
```

- `/input` normally holds `case.json`, the workorder `task.md`, the table(s) and the dictionary
  JSON; all are auto-discovered. A dictionary embedded in `case.json` (`dictionary`,
  `data_dictionary`, or top-level `codes`/`metrics`) is used when no dictionary file exists.
- `--input` may also be a CSV/TSV/TXT/PSV file or a SQLite `.sqlite`/`.db` file (`--table`
  optional for one table; `--table t1,t2` merges several tables). Repeat `--input` (or
  comma-separate paths) to merge several files. If `task.md` names specific files, pass them
  explicitly; directory mode merges all same-header tables and refuses ambiguous sets.
- Then read `result.json` (`status`, contract path fields, `warnings`, `limitations`,
  `column_mapping`, `inputs`) and open the files it names.
- Other options: `--dictionary`, `--case`, `--station-col/--indicator-col/--value-col/--unit-col`,
  `--keep-extra-cols`, `--success-status`, `--exact-station-case`.

## Minimal invocation example

Everything below is **示意输出（非正式案例结果）** — illustrative only.

Input `registry.csv` (semicolon delimiter, decimal comma, whitespace station):

```
station;indicator;value;unit
 0049 ;delay;4;ms
0049;delay;0,004;s
0052;length;not detected;mm
```

Dictionary `units.json`:

```json
{"codes": {"<DL": "below detection limit", "NA": "missing"},
 "metrics": {"length": {"canonical": "mm", "scale": {"mm": 1, "cm": 10}, "inclusive": [0, 100]},
             "delay":  {"canonical": "ms", "scale": {"ms": 1, "s": 1000}, "inclusive": [0, 500]},
             "temp":   {"canonical": "C", "scale": {"K": {"factor": 1, "offset": -273.15}, "C": 1}}}}
```

Run: `python -B /skills/weekly-skill/scripts/clean.py --input /input --out /app/output`;
illustrative `result.json` fragment:

```json
{"case_id": "demo", "status": "ok", "stage": "complete", "warnings": [],
 "clean_data": "clean.csv", "audit": "audit.json", "qc": "quality.json",
 "quality_report": "quality_report.json", "change_log": "change_log.csv", "field_issues": "field_issues.csv",
 "code": "clean.py", "rules": "rules.json", "report": "report.md",
 "manual_review": [], "limitations": ["No imputation: only rows with action keep enter clean.csv; ..."]}
```

Illustrative `clean.csv` (row 2 dropped: `0,004 s` equals kept `4 ms`; row 3 `not detected`
is left-censored, not a measurement):

```
station,indicator,value,unit
0049,delay,4.000000000,ms
```

Row 2 is `duplicate`, row 3 is `censored` in `audit.json`; `quality.json` `counts` reports
`keep=1, duplicate=1, censored=1` and zeros for the other actions. `change_log.csv` has a
cell entry per changed cell plus an `exclude.<action>` row for every non-keep row;
`field_issues.csv` carries per-field counts; `quality_report.json` recomputes counts from the
written `clean.csv`/audit rows and lists explicit assertions (all true).

## Workorder translation (defaults already match)

| Workorder phrase | Script behaviour |
|-|-|
| semicolon / decimal comma | delimiter auto-detected (`,` `;` tab pipe); comma = decimal separator; exact `Decimal` arithmetic with high local precision (no 28-digit rounding) |
| dictionary keys | `codes` also `value_codes`/`missing_codes`/`code_map`/`labels`; `metrics` also `metrics_rules`/`metric_rules`/`indicators`/`fields`/`variables`/`parameters`; a wrapper object (`dictionary`, `data_dictionary`, `units_dictionary`, ...) is unwrapped |
| code declarations | `{"ND": "not detected"}` (code → label/semantic), `{"censored": ["<DL", "ND"]}` (class → token list), `[{"code": "Z", "action": "zero"}]`; semantic words `missing`/`censored`/`invalid`/`zero` are accepted directly |
| per-metric unit/QC rules | `canonical` (aliases `canonical_unit`/`target_unit`/`target`/`unit`); `scale` (`scales`/`units`/`unit_scale`/`conversions`; number or `{"factor": f, "offset": o}`, metric-level `offset` added to every unit; omitted scale = identity for the canonical unit); `inclusive` (`range`/`valid_range`/`qc_range`/`limits`; `[low, high]`, `{"min": .., "max": ..}`, or `min`/`max`; either bound may be omitted). Metrics may be a mapping or a list of objects with a `name` |
| encoding / storage faults | UTF-16 BOM → UTF-8/BOM → GB18030 vs Windows-1252/Latin-1, chosen by dictionary label/unit coherence then a byte-context heuristic (a Latin-1 `µg/L` or `°C` is never mis-decoded as CJK); NUL bytes or >5% control bytes are rejected (exit 2), never Latin-1-masked |
| station trim, leading zeros | strip whitespace incl. full-width/zero-width; never numeric-cast, so `0049` stays `0049` |
| case/width near-duplicates | grouping key = station stripped, NFKC-normalised, casefolded, so `AB-1`/`ab-1`/`ａｂ－１` share one key; clean.csv keeps the first kept row's original spelling; `--exact-station-case` groups by exact spelling |
| key + precedence | valid rows grouped by (station key, canonical indicator); missing identifier → dictionary/default code → unparseable numeric → unknown metric/unit → conversion → closed range |
| duplicates / conflicts | equal canonical values: first `keep`, later `duplicate`; >1 distinct: all valid rows `conflict`; never impute |
| convert, closed range | `raw * factor + offset` (exact Decimal, values beyond 28 digits preserved); outside `inclusive` → `range` (boundary values kept) |
| `clean.csv` | UTF-8, comma, decimal point, keep rows only, ≥10 significant digits (zero as `0.000000000`), columns `station,indicator,value,unit` (+ verbatim extras with `--keep-extra-cols`) |
| `audit.json` | root `rows`: 1-based global `row` (input order across merged sources), verbatim four-field `raw`, `action`, `reason`, `rule_id`, cleaned fields, `source_file` and `source_table`, `needs_review`; `duplicates`/`conflicts` carry `station_key` and `station_variants`; `near_duplicate_keys` lists merged spellings; `manual_review` lists unexplained cells |
| `quality.json` | root `counts` for all seven actions (zeros included); same `status` as `result.json`; `checks`; change_log/field_issues/manual_review counts |
| `change_log.csv` | cell-level evidence: `row,column,old_value,new_value,rule_id,action`; one entry per changed cell (station trim, indicator canonicalisation, value/unit conversion) plus an `exclude.<action>` row for every row excluded from `clean.csv` |
| `field_issues.csv` | field-level issue counts: `field,issue,count,row_fraction,example_rows,rule_id` (all issue types listed, zero counts included) |
| `quality_report.json` | single-source report: rule hit counts (`rules_hit`), retained/excluded/per-metric keep counts recomputed from the written `clean.csv` and final audit rows, 8 explicit `assertions` (all must pass), `manifest` with input/dictionary/script SHA-256, version and options, `manual_review`, file map |
| `rules.json` | codes, scales with factor/offset formulas, ranges, precedence, `key_normalization`, `column_mapping` with binding mode, `column_shape_scores` for heuristic probes, per-source sha256 (and `sqlite_read_only_verified` for SQLite, single or multi-table), `input_format`, `audit_trail`, `exit_codes`, `verify_policy` |
| `report.md` / code copy | summary, keep table, non-keep action/reason detail, near-duplicate spellings, audit-trail pointers, manual-review rows; script copied byte-for-byte to the contract `code` path |

Action vocabulary is exactly `keep, duplicate, conflict, missing, censored, invalid, range`.

## Audit trail, manual review and replay (v3.4.0)

- **Every change has a cell witness**: `change_log.csv` records row, column, old value, new value
  and rule id; `field_issues.csv` aggregates per field; `quality_report.json` recomputes its
  counts from the written `clean.csv` and audit rows (not from copied numbers) and fails the
  run's self-check if any of its 8 assertions is false.
- **No silent edits**: a value token, indicator or unit that the dictionary cannot adjudicate
  stays `action=invalid` with the original value verbatim in `audit.json` `raw`, is excluded
  from `clean.csv`, and is listed in `manual_review` (in `result.json`, `audit.json` and
  `quality_report.json`). Explicit invalid tokens such as `bad`/`error` are not manual-review rows.
  Unmapped dictionary code labels are flagged both in `unmapped_codes` and on the row, and
  downgrade the status to `partial`.
- **`--verify` replay**: re-runs the same cleaning from the same inputs into a temporary
  directory and compares the SHA-256 of every deliverable file plus every `result.json` key.
  Match → prints `VERIFY OK`, leaves `--out` untouched, exit 0. Mismatch → rewrites
  `result.json` with `status=failed`, `stage=verify`, `verify.mismatches` and `verify_error`,
  exit 2. An `--out` with no prior `result.json` writes a structured `failed`/`verify` result
  and exits 1 (nothing produced).
- **Exit codes**: `0` cleaned table produced (`status` = success value or `partial`, limits in
  `limitations`); `1` nothing was produced to verify; `2` invalid input/structure, unmapped
  required contract key, contract path collision, undecodable binary or `--verify` mismatch.
  A structured `result.json` is always written first.
- **Fail-open skeleton**: once `case_id` is parsed, an early `result.json` with `status: partial`,
  `stage: starting` and null contract paths is written; a completed run replaces it, and a hard
  failure replaces it with `status: failed` (never claiming stale files from an earlier run).

## Output contract and status

- Value forms: plain relative path string, `{"type": "path", "value": ...}`, `{"path": ...}`, or
  the same with type aliases `file`/`artifact`/`output`/`csv`/`json`/`md`/`code`/...
- Role aliases: cleaned table `clean_data/cleaned/cleaned_table/clean_csv/data/output_table`; row audit `audit/row_audit/row_evidence/provenance/changes`; quality `qc/quality/quality_json/qc_json/summary/counts`; quality report `quality_report/quality_report_json/quality_summary`; change log `change_log/changelog/changes_log/cell_changes`; field issues `field_issues/field_issue/field_issues_csv/issue_list`; code `code/script/clean_script/pipeline`; rules `rules/rules_json/config`; report `report/report_md/markdown_report`; `result`/`result_json` refers to `result.json`.
- Undocumented contract keys: when the value looks like a path and the key name/extension implies a role (`cleaned_table_csv`, `data_quality_report`, `repro_code`, ...), the role's file is copied to that path and the field points at it. Non-path scalar/list/object values (`notes`, `schema_version`, ...) are preserved verbatim in `result.json`. Unresolvable keys, URL values and unsafe paths stay `null`, add `warnings`/`limitations` and downgrade the status to `partial`.
- Required keys: `required_keys` / `required_output_keys` / `required_contract_keys` / `required_outputs` / `output_contract.required` (or per-entry `"required": true`) must each resolve to a file actually written; any unmapped or literal/URL required key aborts with exit 2 and a `failed` result naming the key. Optional unknown keys stay `null` + `partial` instead.
- Paths: `./` stripped, `\` → `/`; an absolute path under `--out` is normalized to relative; paths escaping `--out`, containing `..` or invalid characters, or colliding with another output fail or stay `null` with a warning.
- URL values (`{"type": "url", ...}` or `https://...`) are data: never fetched, never treated as path leaks; field `null`, warning, `partial`, exit 0.
- `result.json` fills every contract key (contract key names first) plus the role defaults, all pointing at files actually written.
- Success status: `case.json` `success_status`/`completion_status`, `output_contract.status` (string or `{"allowed": [...]}` first entry), a `task.md` `success_status:` line, or `--success-status`; default `ok`. `result.json`, `quality.json` and `report.md` always share one status value.

## Column binding

Headers are matched against alias tables first (case-insensitive; token-based names such as
`result_val`/`sample_id` are recognised for the four roles); unknown four-column tables fall
back to positional `(station, indicator, value, unit)` binding. For wider unknown headers the
script probes each column's data shape (metric-name, numeric/code, unit, identifier, non-empty
fractions over the first 200 rows) and records the per-column scores in `rules.json`
`column_shape_scores`. The `value` column is only bound when its `value_frac` is at least
0.65 **and** leads the runner-up by at least 0.15; a genuine ambiguity (two high-numeric
columns) fails with exit 2 and a legal `result.json` carrying the per-column scores and the
suggested `--value-col` re-run instead of guessing. The binding mode
(`alias`, `override`, `positional`, `heuristic`) is recorded per role in `rules.json`
`column_mapping`, and a heuristic binding adds a `limitations` entry.

## Dictionary code semantics

Labels (and bare cell tokens) are NFKC-normalised, casefolded and stripped of decoration punctuation, then matched (priority: valid zero → censored → missing → invalid). An explicit dictionary `codes` entry always wins over these defaults.

| class | accepted labels |
|-|-|
| `missing` | `missing`, `na`, `n/a`, `nan`, `null`, `none`, `.`, `not measured`, `not tested`, `no result`, `no data`, `缺失`, `未检测`, `未测`, `未测定`, `无数据`, `未录入`, `录入缺失` |
| `censored` | `censored`, `left censored`, `below`, `below detection limit`, `below lod/loq`, `<dl`, `<lod`, `<loq`, `dl`, `lod`, `loq`, `blq`, `bql`, `nd`, `n.d.`, `未检出`, `低于检出限`, `检出限`, `删失`, `not detected`, `undetected` |
| valid `zero` | `true zero`, `truezero`, `valid zero`, `zero`, `真值0`, `真值 0`, `有效零`, `零值` |
| `invalid` | `invalid`, `error`, `bad`, `非法`, `无效`, `不可用` |

Domain default: `not detected`/`undetected`/`nd`/`n.d.`/`未检出` mean a value below the detection limit → `censored` (left-censored, never imputed); `not measured`/`not tested`/`NA`/`无数据` mean the measurement or entry is absent → `missing`. Both classes are excluded from clean.csv but counted and reasoned separately.

A valid-zero label continues through conversion/range as `Decimal(0)`. Any unmatched label lands in `unmapped_codes`, is treated as `invalid` with a per-row reason, and downgrades the status to `partial`.

## Multi-file and multi-table merging

`--input a.csv --input b.csv` (or `--input a.csv,b.csv`) concatenates all rows into one
cleaning: row numbers are global in input order, `audit.json` records `source_file` per
row (and `source_table` for SQLite rows), and duplicates/conflicts are detected across
files through the same `(station key, canonical indicator)` rules. SQLite inputs accept
`--table t1,t2` for the same cross-table merge; tables are opened `mode=ro` +
`PRAGMA query_only=ON` and the database sha256 must be identical before and after reading
(recorded in `rules.json` `inputs`). Headers must match exactly, or be the same column set in
a different order (realigned to the first input). Each source's sha256 is recorded in
`rules.json` `inputs.sources`.

## Encoding, status and failure boundaries

- Text decode: UTF-16 (BOM) → UTF-8/BOM → GB18030 vs Windows-1252/Latin-1 (scored by dictionary label/unit hits, then byte-context heuristic). A NUL byte or >5% non-text control bytes makes the file undecodable (exit 2, no silent Latin-1 downgrade).
- Status values: success (default `ok`), `partial` (all rows invalid, unmapped dictionary labels, or unmaterialised path contract keys incl. URL values — still exit 0 with full audit evidence), `failed` (hard failures: missing/undecodable table, missing dictionary, empty file or directory, unmappable or ambiguous columns, colliding contract paths). A dictionary JSON candidate that fails to parse keeps its original `invalid JSON` diagnostic.
- On hard failure the script first writes a structured `result.json` (`case_id` from `case.json` when readable, `status: "failed"`, specific `error`, limitations, computed input fingerprints, contract fields non-null only for files written by this run), then prints `ERROR: ...` to stderr and exits 2. Unexpected OS/value/SQLite/Unicode errors go through the same structured path (no bare traceback). Stale files from an earlier run in the same `--out` are never claimed.
- A post-write self-check failure after a completed (possibly `partial`) run never overwrites the honest `result.json`: the error is appended as `verify_error`, the status is kept and the exit code is 2. (This is distinct from the explicit `--verify` replay mode, which rewrites `result.json` to `status=failed`/`stage=verify` on a mismatch.)
- Once `case_id` is known an early `partial` skeleton `result.json` is written; it is always replaced by the final result or the structured `failed` result.
- No imputation, no population inference, no modelling. Outputs contain no timestamps and no absolute machine paths (the self-check strips URL schemes before path-leak scanning), so identical reruns are byte-identical for every deliverable file.

## Self-check

`python -B scripts/selftest.py` runs the bundled stdlib-only regression suite entirely in
temporary directories (no writes to this skill directory); see `VALIDATION.md` for measured
results.
