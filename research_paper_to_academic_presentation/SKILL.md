---
name: paper-to-academic-deck
description: Turn a paper PDF into an editable academic talk deck (presentation.pptx) built from a fixed PPTX template - source-anchored slides, native tables, real figure crops, speaker notes, page-level evidence map and result.json with all output_contract fields. Use when asked to convert a paper/PDF into editable 学术 PPT / academic slides with a template, slide-count, seconds budget or language constraint.
---

# Paper PDF -> editable academic deck

## Shortest success path (3 commands)

`SKILL` is this skill's directory (installed as `/skills/weekly-skill`); inputs are
`/input/case.json` + `/input/task.md` (+ the paper PDF and template they name);
deliver into `/app/output`, scratch in `/app/work`.

```bash
SKILL=/skills/weekly-skill
# 0. read environment/resources.yaml. Needs PyMuPDF, python-pptx, Pillow, lxml
#    (+ LibreOffice `soffice` only for PDF/PNG rendering).
python $SKILL/scripts/paper_ppt.py --pdf /input/PAPER.pdf --template /input/TEMPLATE.pptx \
    --workorder /input/case.json --outdir /app/output --case-id CASE_ID --workdir /app/work
python $SKILL/scripts/render.py --pptx /app/output/presentation.pptx \
    --outdir /app/output --png-dir /app/output/png
python $SKILL/scripts/deck_to_json.py /app/output/presentation.pptx --result /app/output/result.json --pretty
```

- Add `--verify` to step 1 to replay the same inputs in a temp dir and compare
  the deck hash, `content_map`, `evidence_map`, `deck_check`, `ooxml_check`,
  contract fields and every other deterministic key; a mismatch rewrites
  `result.json` to `status=failed`, `stage=verify` (`VERIFY_MISMATCH`, exit 1).
- Add `--strict-titles` to turn topic/topic-prefixed slide titles into a
  `TITLE_NOT_ACTION` exception (default: they are reported in `deck_check`
  and as `TOPIC_TITLE` / `TOPIC_PREFIXED_TITLE` notices only).
- Step 1 also writes `deck_check.json` (ghost-deck/action-title report) and
  `evidence_map.json` (one page-anchored record per claim) next to
  `result.json`.  Re-run the ghost-deck test on an existing deck with
  `python $SKILL/scripts/paper_ppt.py check-deck --pptx DECK.pptx [--result result.json]`
  (or `--check-deck --pptx DECK.pptx`).

- Install hint, only if step 0 reports `MISSING_DEPENDENCY`:
  `python -m pip install "pymupdf>=1.24" "python-pptx>=1.0" "Pillow>=10" "lxml>=5"`.
  A missing package yields `status=failed`, `MISSING_DEPENDENCY`, the exact
  command and exit 1 - never a bare traceback.
- `--template` optional: falls back to `workorder.target_template`, resolved
  against the workorder's directory (then its parent). `--case /input/case.json`
  reads `case_id`; `--case-id` wins when no case file is readable.
- Then read `result.json`: `status` is the workorder completion word (default
  `success`) only when `exceptions` is empty; `partial` while warnings/exceptions
  remain; `failed` means no deck. When rendering ran, look at
  `/app/output/png/slide-01.png ...`; text checks never replace the pages.

### Hard papers (two-column layouts, merged tables, figures to embed)

```bash
python $SKILL/scripts/paper_ppt.py inspect --pdf PAPER.pdf --out $WORK/pdf_index.json
# author plan.json (below), then add --plan plan.json to step 1
```

## Modes

| Mode | When | What it does |
|-|-|-|
| auto (default) | text-layer PDF, own-line captions, value lines or grid tables | extracts claims/tables/figures, plans slides, builds the deck |
| `inspect` | before planning any complex paper | per-page text, per-line bbox, `find_tables()` grids, image bboxes |
| `--plan plan.json` | complex papers, real figure crops, multi-column tables | the agent authors slides; the SAME checks still apply (quote on cited page, table cells on cited page, no added significance, template identity); overflow text is shrunk to 12 pt, then split into a `(cont.)` page when the workorder slide budget has a free slot |
| `--verify` | before delivery / for a deterministic audit | replays step 1 in a temp dir and compares hash, content_map, evidence_map, deck_check, ooxml_check, contract fields; mismatch -> `failed` + `stage=verify` |
| `check-deck` / `--check-deck` | quick ghost-deck gate on any existing deck | reads only slide titles (+ result.json roles) -> `deck_check.json`; exit 0 when the title sequence tells the story, 1 otherwise (`--strict-titles` also fails topic-prefixed titles) |

`plan.json` (minimal; `sources[0].page` is the cited page):

```json
{"language": "en", "slides": [
  {"title": "Opening claim", "subtitle": "Lab meeting", "bullets": ["..."], "notes": "opening cue",
   "seconds": 40, "sources": [{"quote": "verbatim sentence on that page", "page": 1}]},
  {"title": "Table 1: ...", "table": {"label": "Table 1", "title": "printed caption title",
   "header": ["Run", "Removal"], "rows": [["Run 1", "71.6 %"]], "page": 2},
   "sources": [{"quote": "printed caption text", "page": 2}]},
  {"title": "Figure 1: ...", "figure_crop": {"page": 2, "bbox": [55, 285, 330, 385],
   "caption": "Figure 1. ...", "kind": "experimental"}, "sources": [{"quote": "...", "page": 2}]}
]}
```

- Every slide needs `sources[0].quote` (verbatim, whitespace-normalised
  substring of the cited page) + `page`: missing ones raise `NO_SOURCE_CLAIM`.
  A quote found on another page raises `QUOTE_NOT_ON_CITED_PAGE` with
  `found_on_page`; table cells absent from the cited page raise
  `TABLE_VALUE_NOT_ON_CITED_PAGE`; significance/cause/prove wording the PDF
  never states raises `SIGNIFICANCE_NOT_IN_SOURCE`. Fix the plan and re-run;
  exceptions are never suppressed.
- `kind`: `experimental` (default) or `schematic` - printed in the crop caption
  so a schematic is never presented as measured data.
- `bullets` on a table/figure slide go into a strip above the graphic; `notes`
  is the cue (numbers from the quote/rows are appended), `seconds` relative
  weights (see Timing).

## Workorder / contract

Read from the workorder: `slide_count`, `total_seconds`, `language` (`zh` ->
Chinese notes/disclaimers/labels, else English), `role_order`, `target_template`,
`request` (e.g. "Do not infer significance."); `audience` is informational and
not printed on slides. `role_order` roles: `opening`, `method`, `result` (one per
evidence item), `limit`. Missing `role_order` is inferred from `request`, else
`opening, method, result, limit`.

`output_contract` (list / dict / str / `{"type":"path","value":...}`) sets the
deck/PDF filenames (e.g. `deck_file` -> `汇报幻灯片.pptx`) and fills result.json's
top-level keys with the contract's own field names (literal numbers/strings
kept; unmappable names reported empty, never invented). Core result keys
(`status`, `case_id`, `content_map`, ...) keep their computed values. The same
contract keys are present in a `failed` result (empty artifact values).
`contract_report` records `filled`, `unfilled`, `required_unmapped` and the
alias used per field. A field marked `"required": true` (or named in
`output_contract_required`) that has no filename / literal / known alias raises
`UNMAPPED_CONTRACT_FIELD`, exit 2, with the field names in `exceptions` and
`contract_report.required_unmapped`.
Completion status: `success_status` / `completion_status` / `status_on_completion`
key, or the phrase `status X on completion` (default `success`).

## Guarantees (both modes)

| Guarantee | How |
|-|-|
| Sections | numbered headings with or without a dot (`1 Introduction`, `1. Introduction`, `一、方法`), Chinese headings, `Abstract` (also a fallback opening claim) - checked BEFORE value lines, so `1 Introduction` is never eaten as a number |
| Evidence map | every slide records claim -> page -> verbatim quote; a text claim's `claim` is the printed sentence (truncated for display only); `QUOTE_NOT_ON_CITED_PAGE` (+ `found_on_page`) when the quote is not on the cited page; a table claim's quote is the caption's printed text (never a synthesized caption+rows string) |
| Tables | PyMuPDF `find_tables()` grids when a drawn grid exists (all-empty merged columns dropped), else value-first pairing that accepts row labels (`Run 1`, `样品 S1`, `Trial 2`), ranges (`68.2–74.1`), `±`, tab/multi-space/single-space columns; a header-like line right under the caption (`Run Removal`) becomes the column header; `TABLE_VALUE_NOT_ON_CITED_PAGE` / `TABLE_PAIR_FAILED` + `table_pairing_diagnostics`; a `find_tables()` exception is recorded as `TABLE_GRID_BACKEND_FALLBACK`, never silent |
| Captions | printed word kept: `表 1` / `图 1` stay Chinese, English captions read `Table 1` / `Figure 1` |
| Numbers | copied verbatim with units; a trailing unit must be a real scientific unit (mg, mL, V, Hz, %, °C, mol/L ...), so heading words are never treated as units; no rounding, conversion, p-values; positive `significant(ly)`/`significance`, `cause`/`prove` wording absent from the PDF raises `SIGNIFICANCE_NOT_IN_SOURCE` (negation counts only inside the same sentence) |
| Pages | a repeated `result` role gets the next unused item (first result table, then figure, then the next sentence); over-budget plans drop empty pages, then method/text pages, then auto-mode caption-pointer figures, keeping the data table; every drop is listed in `dropped_items` (`TABLE_DROPPED`/`FIGURE_DROPPED`); every non-empty content page keeps at least 10 s when the budget allows, and the integer seconds sum to `total_seconds` exactly |
| Supplementary | `Supplementary`/`Appendix`/`Table S1`/`补充材料` items never become main evidence (`SUPPLEMENTARY_EXCLUDED` notice) |
| Template fidelity | slides come from the template's OWN layouts picked by placeholder shape (renamed layouts work); master/layout/theme parts of the template stay byte-identical; parts python-pptx adds (e.g. `theme2.xml` for the notes master) are listed in `template_added_parts` and never downgrade a clean run |
| Figures | `figure_crop` embeds a real PyMuPDF page crop with a caption box sized to its text and an experimental/schematic marker; auto-mode figure slides are honest caption pointers; an empty/out-of-page bbox raises `FIGURE_CROP_FAILED` |
| Render | LibreOffice PDF + per-page PNG; page count, non-empty pages, fonts and their embedding read back (`PDF_FONT_NOT_EMBEDDED`, `PDF_PAGE_COUNT_MISMATCH`, `PDF_PAGE_EMPTY`); no renderer -> `RENDER_UNAVAILABLE`, `status=partial` (when a deck exists), no PDF is fabricated |
| Notes | zh `讲解（N 秒）：要点…｜精确保留数值…｜过渡…｜来源：第 N 页。`; en `Talk (N s): Cue: ... Keep exactly: ... Next: ... Source: pN.` - never a copy of the slide text |
| Timing | a plan whose integer seconds already sum to `total_seconds` is kept verbatim; otherwise given seconds act as relative weights and are rescaled (integers, exact sum, never negative) |
| Action titles / ghost deck | `deck_check` classifies every title (`action`, `evidence_label`, `nominal`, `topic`, `topic_prefixed`, `empty`), lists `topic_titles` / `weak_titles` and builds the title-only `story_titles`; `story_ok` needs no topic-only titles and enough claim/evidence titles, `strict_ok` also rejects topic prefixes; written to `deck_check.json` and `result.json`; `--strict-titles` turns failures into `TITLE_NOT_ACTION` |
| OOXML structure | immediately after every `prs.save()` (all slide XML written) `validate_ooxml()` checks: zip integrity, required parts, every XML part parses, `[Content_Types].xml` covers every part, every internal relationship target exists, slide `r:id`/`r:embed` resolve, `cNvPr` shape ids unique per slide/layout/master, `sldIdLst` ids unique/increasing and in slide-part order; report in `ooxml_check`, failure -> `OOXML_INVALID` |
| Evidence map | `evidence_map` (and `evidence_map.json`) has one record per claim: slide, role, point, `source_page`, verbatim `quote`, figure/table label, `quote_on_cited_page`, `status` = `verified`/`unverified`, `found_on_page`; summary counts points/verified/unverified; a mismatch is never upgraded |
| Text fit | `fit_size_report()` estimates wrapped lines; shrinks only down to 12 pt and records `fit_action` (`fits`, `shrunk_to_<n>pt`, `overflow_at_min_pt_needs_split`, `split_into_<n>`, `fits_with_graphic`, `table_height_clipped`) per slide in `content_map[].fit` and `compliance_checks.fit_actions`; still overflowing at 12 pt -> `TEXT_OVERFLOW_AT_MIN_PT`; a free workorder slide slot is used to split into `(cont.)` pages (`SLIDE_SPLIT_FOR_FIT`) |
| Version record | `version_record` records skill/schema version, SHA-256 of the scripts, input PDF/template/workorder, deck hash and a change log; `render.py` adds `render.json` / `runtime.render` with backend, fonts, page text and previews |
| Early partial | a `status=partial`, `stage=started` result skeleton is written before extraction; a mid-run crash leaves a readable result instead of nothing; the final result overwrites it |
| Determinism | `editable_source_sha256` = sha256 over sorted `part: sha256(bytes)` of the saved PPTX (zip entry mtimes, which vary per run, are excluded); `result.json` differs across reruns only in `elapsed_seconds` and `runtime.time`; `--verify` replays and compares every deterministic key |

## result.json (contract fields always present)

Always: `case_id`, `status`, `stage`, `editable_source`, `editable_source_sha256`,
`export_artifact`, `content_map`, `compliance_checks`, `exceptions`,
`limitations`; plus `notices` (`SUPPLEMENTARY_EXCLUDED`, `CAPTION_INLINE_UNPARSED`,
`TABLE_GRID_BACKEND_FALLBACK`, `TOPIC_TITLE`, `TOPIC_PREFIXED_TITLE`, `TITLE_MISSING`,
`SLIDE_SPLIT_FOR_FIT`), `dropped_items`, `uncertainty`, `changes`,
`table_pairing_diagnostics`, `template` / `source_pdf` (basename + sha256),
`runtime`, `elapsed_seconds`, `evidence_map` / `evidence_map_summary`,
`deck_check`, `ooxml_check`, `split_events`, `contract_report`, `version_record`,
every `output_contract` field, and `verify` when `--verify` ran.
Sidecar files next to `result.json`: `deck_check.json`, `evidence_map.json`
(never written when no deck/content_map exists).

`content_map[]` per slide: `slide`, `role`, `seconds`, `title`, `layout`,
`fit_action` / `fit` (`font_pt`, `estimated_lines`, `fit_overflow`, `max_pt`,
`min_pt`), `claims[]` (`claim`, `source_page`, `quote`, `verbatim_quote`,
`quote_on_cited_page`, `status` = `verified`/`unverified`, `rows_verified`,
`figure_number`, `found_on_page`, `caption_page`), `sources[]` (`file`, `page`,
`quote`, `verbatim_quote`, `status`, `claim`, `kind`, `label`, `rows`,
`rows_verified`; present only when a quote and its cited page exist),
`table_*` / `figure_*`, `table_fit` (plan mode), `checks`
(`quote_on_cited_page`, `sources_present`, `notes_present`, `seconds_match_notes`,
plus `native_table` / `table_cells_verified` on table slides; `pdf_page_text` /
`preview_present` are added by `render.py`), `changes`, `limitations`.

`render.py` writes `render.json` next to the deck and updates `result.json`:
`export_artifact`, contract PDF fields, `compliance_checks.pdf_*`,
`runtime.render`. With no renderer: `export_artifact=""`, `status=partial` (deck
exists), exception `RENDER_UNAVAILABLE`, exit 1.

## Input requirements & failure table

- Captions must stand on their own line; an inline `Table 2.` inside a sentence
  is reported as `CAPTION_INLINE_UNPARSED`, not extracted.
- A page without a text layer is flagged `PDF_PAGE_EMPTY` (scanned page, OCR
  needed) - nothing is invented for it.

| Situation | Result |
|-|-|
| missing package | `failed` + `MISSING_DEPENDENCY` + install command, exit 1 |
| missing/corrupt workorder, corrupt / 0-byte / password-protected PDF, missing template | `failed` + `RUN_FAILED`, exit 1, no deck file, `case_id` + readable contract fields kept |
| bad/empty `--plan` (invalid JSON, no `slides` list, `"slides": []`) | `failed` + `RUN_FAILED`, exit 1, no deck |
| required contract field unmappable (`"required": true` or `output_contract_required`) | `failed` + `UNMAPPED_CONTRACT_FIELD`, exit 2, field names in `contract_report.required_unmapped` |
| `--verify` replay differs | `failed`, `stage=verify`, `VERIFY_MISMATCH`, exit 1 (old `success` is not kept) |
| text still overflows at the 12 pt floor | `TEXT_OVERFLOW_AT_MIN_PT`, `partial`; with a free slide slot the page is split first (`SLIDE_SPLIT_FOR_FIT`) |
| OOXML structure check fails | `OOXML_INVALID`, `partial` (deck is not silently shipped as clean) |
| no soffice / soffice fails | `render.py` exit 1, `render_unavailable`, result `partial`, no PDF |
| quote / table cell not on the cited page | exception + `partial` (deck kept; fix inputs, re-run) |
| plan slide without `sources[]` | `NO_SOURCE_CLAIM` (+ `QUOTE_NOT_ON_CITED_PAGE`), `partial` |
| table text not parseable | text claim kept, `TABLE_PAIR_FAILED` diagnostics, `partial` |
| evidence page cut by the slide budget | `TABLE_DROPPED` / `FIGURE_DROPPED` + `dropped_items`, `partial` |
| PDF font not embedded / page count mismatch | `PDF_FONT_NOT_EMBEDDED` / `PDF_PAGE_COUNT_MISMATCH`, `partial` |

## Limits

- Text-layer PDFs with own-line captions are the supported auto case;
  layout-heavy two-column papers and merged tables need `--plan` (that is what
  `inspect` is for). Rows inside a merged grid come back as the PDF grid prints
  them; a phantom no-border table may be missed by `find_tables()` and then
  parsed by value-first pairing.
- A page-local string match proves the quote is on the page, not that the
  claim is semantically complete; `content_map` is for human review.
- Rendering depends on installed LibreOffice and the template's fonts;
  embedding is reported, not repaired. Without `soffice` no PDF/PNG exists and
  the result stays `partial` with `render_unavailable`.
- No numeric significance, causality or comparison is inferred when the source
  does not state it.
- `deck_check` is a heuristic over title strings: it flags topic-only titles and
  counts claim/evidence titles, but cannot prove the story is semantically
  complete; review `story_titles` and the rendered pages.
- OOXML checks cover package structure, not whether PowerPoint/WPS will render
  every shape identically; `render.py` read-back needs LibreOffice.
- Overflow is estimated from character widths (CJK treated as 1 em), not a real
  text layout engine; `fit_action` is a plan/report signal, not a measurement.

## Self-test

`python $SKILL/selftest.py` builds synthetic PDF/PPTX fixtures and workorders in
a `tempfile` directory only (writes nothing into the skill directory), runs the
three commands plus failure/plan/verify/overflow/ghost-deck paths and prints
per-check pass/fail.  Dependency-free groups (OOXML structure, title
classification, fit/split, contract mapping, evidence map, replay compare,
version record, sidecars) run even when PyMuPDF / python-pptx are absent; the
fixture groups print `SKIPPED ... skipped-groups` in that case.
