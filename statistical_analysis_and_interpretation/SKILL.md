---
name: auditable-statistical-analysis
description: "Auditable statistical analysis for research tables: clean missing/duplicate/conflicting rows; paired or two-group tests (Welch/Student t, Mann-Whitney, Wilcoxon, permutation); one-way Welch ANOVA with multiplicity correction; OLS regression with HC3; or read-only SQLite extraction. Use when case.json and task.md need statistical analysis; result.json honors output_contract: p-values, CIs, effect sizes, plots, audit."
---

# Auditable statistical analysis

Pure Python 3.9+ standard-library skill (no third-party packages, no network). One router
(`stat_run.py`) or five modules; every run writes `result.json`, a Markdown report, the analysis
JSON and row-level audit files into `--out` (at execution time use `/app/output`). Inputs are
read from `--input` (or a directory holding one data file plus `case.json`), `--case
/input/case.json` supplies `case_id` / `output_contract` / unit hints, `--task /input/task.md`
is read only for a `单位` / `unit` label. Nothing is written into the skill directory
(`/skills/weekly-skill`); `sys.dont_write_bytecode = True` in every script.

## Decision table (shortest path first)

| Data / design | Command | Primary output |
|---|---|---|
| Unsure which design | `stat_run.py --input data.csv --case case.json --out out` | routes by content (below) |
| Paired wide table (2 numeric columns, no group) | `stat_run.py --input data.csv --out out` | paired t / Wilcoxon, dz / r_rb, HL, CI |
| Two independent groups | `analyze.py --design independent --arm group --value value --unit specimen --out out` | Welch t (default) / `--test student\|mannwhitney\|permutation` |
| Three or more independent groups | `welch_anova.py --input data.csv --group group --value value --unit specimen --out out` | Welch ANOVA, pairwise Welch t + Holm/BH/Bonferroni |
| Continuous outcome, continuous predictors | `regression.py --input data.csv --y y --x x1,x2 --unit id --out out` | OLS (QR), HC3, VIF, BP, DW, Cook's D, SVG |
| SQLite inspection/extraction (read-only) | `sqlite_extract.py --input data.db --table t --out out` | `data.csv` + read-only audit |

`--group` and `--arm` are the same option in `analyze.py`; abbreviations are disabled so `--group`
never collides with `--group-a/--group-b`. Additional options after the common flags can be
forwarded by the router after `--` (`--out` must come before `--`):

```
python -B stat_run.py --input data.csv --out out --case case.json -- --unit specimen --test mannwhitney
```

SQLite is a two-step pipeline: extract read-only, then analyze the CSV (or pass the `.sqlite`
file straight to `analyze.py --table 测定结果 --arm 组别 --value 活性`):

```
python -B sqlite_extract.py --input results.db --table 测定结果 --out extract
python -B analyze.py --input extract/data.csv --case case.json --design independent --arm 组别 --value 活性 --out out
```

## Auto-routing (`stat_run.py --design auto`)

1. `.db/.sqlite/.sqlite3` input → `sqlite_extract.py`. A directory containing exactly one data
   file (plus optional `case.json`) is resolved to that file for every design.
2. `--pair` present in forwarded args → paired.
3. Otherwise explicit forwarded `--arm`/`--group`/`--value` win if they exist in the header;
   then English vocabulary lists (`ARM_CANDIDATES`, `VALUE_CANDIDATES`, `UNIT_CANDIDATES`);
   then a structural content sniff when a role is still missing
   (`column_inference: "structural_fallback"` recorded in `plan.json` and `limitations`).
4. Group column: ≥3 groups → ANOVA, exactly 2 → independent, 1 → failed exit 2
   (`only a single group detected`). Group counts scan every data row, so an export sorted by
   group still routes correctly.
5. No group column: exactly 2 numeric columns (excluding a detected unit column) → paired,
   **first numeric column in header order is the baseline, the second the comparison**;
   otherwise regression (which then asks for `--y` if no vocabulary outcome exists).
6. Header-only or empty input → failed exit 2 `no usable data rows in input table`.
   A directory with 0 or >1 data files fails with its own message. All routing failures write
   `result.json` with `status: "failed"` and contract keys null.

## Common conventions

- `--input` accepts CSV/TSV/semicolon/pipe text (UTF-8/BOM, UTF-16 BOM, GB18030, Latin-1;
  decimal comma `10,5` and `1.234,5` parse; NUL bytes are rejected as binary) or a SQLite file
  with `--table` and optional `--where` (JSON object: equality, null, or list → `IN (...)`).
  Short rows are padded with empty cells and counted in `input.ragged_rows`; extra cells are
  dropped; ragged rows are audited as incomplete, never crash.
- `--case case.json`: `case_id` is echoed into every artifact; `output_contract` accepts plain
  strings (`{"analysis": "t.json"}`) or objects (`{"analysis": {"value": "t.json"}}`), honours
  aliases (`anova`/`results`/`model`/`output`→`analysis`, `markdown`→`report`,
  `figure`/`figures`→`plots`, `code`→`script`, `csv`/`table`→`data`), allows nested relative
  paths inside `--out`, rejects absolute paths and `..`, and errors on colliding paths.
  Unrecognized keys, and keys this module does not produce, emit a warning and are ignored.
- `result.json`: `case_id`, `status` (`ok`/`partial`/`failed`), `script_version` (`2.2.0`),
  `warnings`, `limitations`, artifact paths (`analysis`, `report`, `script`; `audit`/`plots` for
  text-table designs; `residuals` for regression; `data` for extraction), and
  `inputs: {file, sha256}`. A `case.json` still overrides artifact paths.
- Exit codes: `0` for `ok` and `partial`, `2` for `failed`. Hard failures write `result.json`
  first (`status: "failed"`, `error`, every contract path key present and `null`), print one
  `ERROR:` line and never a traceback. Exception: argparse usage errors (missing `--input` /
  `--out`, unknown flag, `--out` placed after `--`) exit 2 with usage text and no `result.json`.
- `status: partial` means a statistic is honestly null or reduced: degenerate variance,
  constant outcome, perfect fit, zero-variance group, fewer than 3 groups for ANOVA, empty
  SQLite result, missing/ambiguous measurement unit. Degenerate inputs never fabricate numbers.
- Cleaning: missing tokens (`NA`, `NaN`, `null`, `none`, `n/a`, `missing`, `.`, empty) and
  non-numeric values are excluded complete-case, never imputed; every dropped/repeated row gets
  a 1-based input row number, `action` (`incomplete` / `duplicate` / `conflict` / `aggregated`)
  and `reason` in `audit.json` and `sorted_audit.csv` (`<audit>.json` plus `sorted_audit.csv`).
- Unit cleaning for grouped designs (same policy in both grouped modules): cross-group unit
  conflicts are excluded; exact unit/group/value duplicates keep the first row; within-group
  repeats with distinct values are averaged to the unit mean (default; warning when the spread
  ≥ group SD) or excluded with `--unit-conflict exclude`.
- `--unit` names the *experimental-unit identifier column* (e.g. `specimen`), never a physical
  unit. Physical unit resolution: `--expected-unit` > `case.json` `measurement_unit` /
  `value_unit` / `outcome_unit` (conflicting values → none + warning) > legacy `case.json
  ["unit"]` (only if it neither equals the unit column nor names a reserved id-like header) >
  `task.md` (`单位 mg/L` or `unit: mg/L`). If `case.json["unit"]` is ambiguous but `task.md`
  gives a unit, the task value is used with source `task.md`. Unresolved → `""`; reports say
  `measurement unit not specified` and `unit_source` records the route.
- Outputs contain no wall-clock timestamps or temp paths; reruns are byte-identical (permutation
  tests use a fixed seed, default `20240101`). JSON keeps full float precision; Markdown and
  `residuals.csv` print up to 10 significant digits (`%.10g`).

## Minimal example (illustrative output only, not a formal case result)

`sample.csv`:

```csv
specimen,group,value
S1,A,10.1
S2,A,10.4
S3,B,12.2
S4,B,12.5
S5,C,14.3
S6,C,14.7
```

`case.json` (valid JSON):

```json
{"case_id": "demo", "measurement_unit": "MPa",
 "output_contract": {"analysis": "anova.json", "report": "report.md"}}
```

```
python -B welch_anova.py --input sample.csv --case case.json \
  --group group --value value --unit specimen --out out
```

Abridged `out/result.json` (illustrative): `{"case_id": "demo", "status": "ok",
"script_version": "2.2.0", "analysis": "anova.json", "report": "report.md",
"warnings": [], "inputs": {"sha256": "<input sha256>"}}`

Abridged `out/anova.json` (numbers illustrative only): `{"case_id": "demo", "n_total": 6,
"F": 52.71, "df1": 2, "df2": 2.9, "p": 0.00531, "unit": "MPa", "pairwise":
[{"comparison": "B vs A", "p": 0.01, "adjusted_p": 0.03, "cohens_d": 4.2}]}`

## Module notes

- `analyze.py` — paired (`--pair base:comp`, difference = comparison − baseline) or independent
  (`--design independent`, difference = group_b − group_a; groups sorted, `--group-a/--group-b`
  select them). Tests: `--test welch|student|permutation|mannwhitney|wilcoxon` (default welch).
  Paired mode: `welch`/`student` → paired t (`test: paired_t`), `wilcoxon` → Wilcoxon. When no
  experimental-unit column is given or detected, each row is treated as its own pair
  (`plan.json: column_inference: "row_index"`, limitation recorded) instead of failing;
  `--pair`/`--unit` columns must exist in the header. `mannwhitney` and `permutation` are
  rejected in paired mode (exit 2). Effect sizes: Cohen d / Hedges g with approximate CI
  (independent t-tests), Cohen dz with CI (paired; null with `partial` when the difference SD
  is degenerate), rank-biserial r_rb + CLES + Hodges-Lehmann shift with CI (Mann-Whitney),
  matched-pairs r_rb + HL pseudomedian with CI (Wilcoxon). Independent mode adds one-sided
  permutation test `p = (ge + 1)/(n_perm + 1)` (default 5000 permutations) and stores a Welch t
  under `sensitivity.welch_t`; the report prints the permutation p without an NA CI. Diagnostics:
  descriptives with mean CI, Shapiro-Wilk, Levene (median-centred); method is never switched
  automatically. Writes `analysis.json`, `report.md`, `audit.json`, `sorted_audit.csv`,
  `group_plot.svg`, `plan.json`, script copy, `result.json`.
- `welch_anova.py` — Welch (1951) F with w_i = n_i/s_i², Welch-Satterthwaite df2; pairwise
  two-sided Welch t between all pairs with raw and adjusted p (`--correction
  holm|bh|bonferroni|none`, default holm), pointwise CIs, Cohen d / Hedges g; `--kruskal` adds a
  tie-corrected Kruskal-Wallis (chi-square approximation, guarded for empty data); Brown-Forsythe
  (median-centred Levene) and per-group Shapiro-Wilk; classical eta² / omega² (descriptive, not
  a partition of Welch F); `group_plot.svg`; `--groups a,b` selects/orders a subset (unknown
  names are listed in limitations). Fewer than 3 groups after cleaning, a zero-variance group or
  a group with n < 2 → `status: partial` with null F/p and a note. Games-Howell is not
  implemented.
- `regression.py` — Householder-QR OLS with intercept; classical SE/t/p/CI plus HC3 sandwich
  sensitivity; R², adjusted R², overall F, RMSE, residual SD; standardized beta;
  Pearson/Spearman summary (t approximation); VIF, Breusch-Pagan LM (df = p−1), Durbin-Watson
  (no p-value; pass `--order-by`; numeric and text order values both accepted), leverage,
  internally studentized residuals and Cook's D flagged but never auto-deleted; two-panel SVG;
  per-row `residuals.csv`. `--y` or a vocabulary outcome is required; with unusual headers the
  script fails (exit 2) instead of guessing. Predictors come from `--x` (comma or repeated) or
  auto-selection of numeric columns excluding the outcome, unit/order columns and id-like
  vocabulary names (`id`, `specimen`, `batch`, `sample`, ...; limitation recorded). Rank-deficient
  designs fail (exit 2). Constant outcome → `partial` (analysis JSON + report + audit only;
  `result.json` sets `residuals` and `plots` to null and no residual files are written). Perfect
  fit (SSE ≈ 0) → `partial` with null SE/t/p and file-level artifacts kept.
- `sqlite_extract.py` — read-only via URI `mode=ro` + `PRAGMA query_only=ON` + authorizer
  (only SELECT/READ/FUNCTION/RECURSIVE; writes, DDL, `load_extension`, `readfile`, `writefile`,
  `zeroblob` denied) + SHA-256 and size compared before/after (plus `-wal/-shm/-journal` sidecar
  listing). `--table/--columns/--where/--order-by/--limit` accept legal non-ASCII identifiers
  (validated against the schema, quoted; only empty/NUL/control names rejected), or one
  `SELECT`/`WITH` via `--sql` + named `--sql-params`. NULL → empty cell, BLOB → base64,
  non-finite floats counted. Missing/corrupt/not-a-database input or rejected SQL exit 2 with a
  failed `result.json`, never a traceback. A query returning 0 rows exits 0 with `partial`, an
  explicit warning and a report starting with `> WARNING: query returned 0 rows`.
- `stat_run.py` — router described above; it resolves the input once, forwards `--case/--task/
  --table` and all extra arguments, and writes failed results itself for routing failures.
  `--design paired` without `--pair` tries to auto-detect exactly two numeric columns; if that
  is impossible it exits 2 with a failed `result.json` explaining `--pair baseline:comparison`.

## Interpretation and boundaries

- State direction, magnitude (in the physical unit if known), CI, statistic, df, p, alpha,
  effect size and correction. A CI is for a mean/difference/coefficient, not individuals; a CI
  crossing 0 is not proof of equivalence; non-significance is not proof of no effect;
  p < alpha is not proof of practical importance.
- Diagnostics are screening aids; scripts never silently switch methods. Partial/failed outputs
  say why a statistic is null; degenerate inputs never fabricate numbers.
- Scope: one-way between-subjects designs and linear OLS only — no repeated measures, factorial,
  mixed/weighted models, automatic transformations, multiplicity across separate runs, or causal
  claims. Shapiro-Wilk supports 3 ≤ n ≤ 5000 (Royston 1995 approximation; all-equal values →
  null). Mann-Whitney is exact for tie-free na, nb ≤ 25 (integer lattice-path DP) and otherwise
  a tie-corrected, continuity-corrected normal approximation; Wilcoxon is exact for tie-free
  n ≤ 25 (zeros dropped) and otherwise a tie-corrected normal approximation without continuity
  correction (matches `scipy.stats.wilcoxon(method="approx")`). The `mode` field in JSON always
  records which branch ran; exact branches ignore ties by construction, so tied data always
  takes the documented approximation.
- Figures: group designs write `group_plot.svg` (scatter + mean marker + CI of the mean,
  n/mean labelled); regression writes its two-panel SVG; never draw an uncomputed contrast.
  HTML/Office rendering is out of scope; SVG is plain text.
- Self-check: `python -B selftest.py` (stdlib only; SciPy optional) runs synthetic fixtures
  under a temp directory and verifies numbers, failure paths, determinism and that the skill
  folder is untouched.
