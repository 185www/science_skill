#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""paper_ppt.py - PDF + template + workorder -> editable deck + result.json.

  paper_ppt.py --pdf P.pdf --template T.pptx --workorder W.json --outdir OUT
                 --case-id ID [--workdir WORK] [--plan plan.json]
  paper_ppt.py inspect --pdf P.pdf --out pdf_index.json

Auto mode and --plan mode pass the SAME checks: quote on cited page, table
cells on cited page, no added significance, supplementary isolation,
template part byte identity (added parts such as theme2.xml never downgrade
a clean run), rendered PDF/PNG read-back (render.py).  output_contract field
names/filenames and workorder success_status are honoured; notes follow
workorder.language (zh/en).
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

SKILL_VERSION = 'R8-2026-12-23'
SCHEMA_VERSION = 2
REQUIRED_DEPENDENCIES = (('pymupdf', 'PyMuPDF', 'pymupdf>=1.24'),
                          ('pptx', 'python-pptx', 'python-pptx>=1.0'),
                          ('PIL', 'Pillow', 'Pillow>=10'),
                          ('lxml', 'lxml', 'lxml>=5'))
INSTALL_COMMAND = 'python -m pip install "pymupdf>=1.24" "python-pptx>=1.0" "Pillow>=10" "lxml>=5"'
SECS_RE = re.compile(r'Talk \((\d+) s\)|讲解（(\d+) 秒）')
NO_SIG_RE = r'do\s+not\s+infer\s+significan|no\s+significance|不声称统计显著性'


class ContractError(ValueError):
    """An output_contract field declared required cannot be mapped (exit 2)."""

    def __init__(self, message, code='UNMAPPED_CONTRACT_FIELD', fields=None):
        super().__init__(message)
        self.code = code
        self.fields = list(fields or [])


def early_partial_payload(case_id):
    """Skeleton written before extraction starts.  If the process dies mid-run
    the output directory still carries an honest partial result.json instead of
    nothing; the real result overwrites it when the run finishes."""
    return {'case_id': case_id, 'status': 'partial', 'stage': 'started',
            'editable_source': '', 'editable_source_sha256': '', 'export_artifact': '',
            'content_map': [], 'compliance_checks': {}, 'exceptions': [], 'notices': [],
            'limitations': ['Run in progress: this is an early partial skeleton written before '
                            'the source PDF was read.'],
            'uncertainty': {'evidence_scope': 'no source page has been read yet'},
            'changes': [], 'runtime': {'python': sys.version.split()[0], 'time': _now_iso()}}


def _now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime())


def normq(s):
    return re.sub(r'\s+', ' ', s or '').strip()


def dumps_short(obj, limit=400):
    return json.dumps(obj, ensure_ascii=False)[:limit]


def _notes_seconds(nt):
    m = SECS_RE.search(nt or '')
    return int(m.group(1) or m.group(2)) if m else None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def missing_dependencies():
    out = []
    for module, dist, spec in REQUIRED_DEPENDENCIES:
        try:
            __import__(module)
        except Exception as e:
            out.append({'module': module, 'package': dist, 'pip_requirement': spec,
                        'import_error': str(e)})
    return out


def case_id_from_args(a):
    cid = getattr(a, 'case_id', None) or 'case'
    case_path = getattr(a, 'case', '') or ''
    if case_path and os.path.exists(case_path):
        try:
            with open(case_path, encoding='utf-8') as f:
                case = json.load(f)
            if isinstance(case, dict):
                nested = [case] + [case[k] for k in ('case', 'meta', 'input', 'task')
                                   if isinstance(case.get(k), dict)]
                cid = next((c.get('case_id') or c.get('id') for c in nested
                            if c.get('case_id') or c.get('id')), cid)
        except Exception:
            pass
    return cid


def dependency_failure_result(case_id, missing):
    names = ', '.join(m['package'] for m in missing)
    return {'case_id': case_id, 'status': 'failed', 'stage': 'dependency',
            'error': 'MISSING_DEPENDENCY: ' + names,
            'editable_source': '', 'editable_source_sha256': '', 'export_artifact': '',
            'content_map': [], 'compliance_checks': {},
            'exceptions': [{'code': 'MISSING_DEPENDENCY', 'detail': 'missing required package(s): %s. '
                            'Install with: %s' % (names, INSTALL_COMMAND)}],
            'limitations': ['No deck was produced because core dependencies are missing; the '
                            'source PDF was not read and no slide content was invented.'],
            'uncertainty': {'evidence_scope': 'run stopped before any PDF page was read'},
            'changes': [], 'dependency_report': {'missing': missing,
                                                 'install_command': INSTALL_COMMAND,
                                                 'reported_by': 'paper_ppt.py'},
            'runtime': {'python': sys.version.split()[0], 'time': _now_iso()}}


def _failure_result(a, e, stage='failed', code='RUN_FAILED'):
    return {'case_id': case_id_from_args(a), 'status': 'failed', 'stage': stage,
            'error': '%s: %s' % (type(e).__name__, e),
            'editable_source': '', 'editable_source_sha256': '', 'export_artifact': '',
            'content_map': [], 'notices': [],
            'compliance_checks': {}, 'exceptions': [{'code': code, 'detail': str(e)}],
            'limitations': ['Run failed before a deck could be produced; see exceptions.'],
            'uncertainty': {'evidence_scope': 'run failed before any deck was written'},
            'changes': [], 'runtime': {'python': sys.version.split()[0], 'time': _now_iso()}}


# --------------------------------------------------------------------------- workorder / contract

def completion_word(workorder):
    """Completion status the workorder asks for (default 'success')."""
    for k in ('success_status', 'completion_status', 'status_on_completion'):
        v = (workorder or {}).get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    m = re.search(r'\bstatus\s+([A-Za-z][\w-]*)\s+on\s+completion',
                  json.dumps(workorder or {}, ensure_ascii=False), re.I)
    return m.group(1) if m else 'success'


def load_workorder(path):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def resolve_path(raw, base_dir):
    return raw if (not raw or os.path.isabs(raw)) else os.path.normpath(os.path.join(base_dir, raw))


DECK_SYNONYMS = {'editable_source', 'deck', 'deck_path', 'pptx', 'pptx_path', 'slides', 'slide_file',
                 'source_pptx', 'editable_deck', 'deck_file', 'presentation', 'editable_file',
                 'editable_pptx', 'deck_output', 'slides_file', 'slide_deck'}
PDF_SYNONYMS = {'export_artifact', 'pdf', 'pdf_path', 'export', 'exported_pdf', 'rendered_pdf',
                'render', 'pdf_export', 'export_file', 'presentation_pdf', 'pdf_file',
                'exported_file', 'rendered_file', 'pdf_output', 'export_pdf'}
RESULT_SYNONYMS = {'result', 'result_json', 'result_file', 'result_path'}
MAP_SYNONYMS = {'content_map', 'evidence_map', 'evidence', 'page_evidence', 'page_evidence_map',
                'evidence_mapping', 'page_level_evidence'}
STATUS_SYNONYMS = {'status', 'final_status', 'run_status', 'completion_status', 'success_status',
                   'status_token', 'generation_status'}
CASE_SYNONYMS = {'case_id', 'case', 'id', 'case_identifier'}
LOGICAL_FIELDS = (DECK_SYNONYMS | PDF_SYNONYMS | RESULT_SYNONYMS | MAP_SYNONYMS
                  | STATUS_SYNONYMS | CASE_SYNONYMS)
FILENAME_RE = r'[\w.\-()\u4e00-\u9fff/ ]+\.\w{2,5}'


def _normalize_spec(v):
    """str -> filename (with ext) / alias / description; dict -> path/literal.
    A dict entry may carry "required": true - an unmappable required field is
    an input error (exit 2), never silently left empty."""
    required = bool(isinstance(v, dict) and v.get('required'))
    if isinstance(v, (bool, int, float)):
        spec = {'literal': v}
    elif isinstance(v, str):
        s = v.strip()
        if re.fullmatch(FILENAME_RE, s):
            spec = {'filename': s, 'ext': s.rsplit('.', 1)[-1].lower()}
        else:
            spec = {'alias': s.lower()} if s.lower() in LOGICAL_FIELDS else {'description': s}
    elif isinstance(v, dict):
        t = str(v.get('type', '')).lower()
        val = v.get('value', v.get('path', v.get('name')))
        if t == 'path' and isinstance(val, str):
            val = val.strip()
            spec = {'filename': val, 'ext': val.rsplit('.', 1)[-1].lower()}
        elif t in ('string', 'text', 'number', 'bool', 'int', 'float'):
            spec = {'literal': val}
        else:
            spec = _normalize_spec(val) if isinstance(val, str) else {}
    else:
        spec = {}
    if required:
        spec = dict(spec)
        spec['required'] = True
    return spec


def parse_output_contract(workorder):
    """Accept list / dict / str / {'type':'path','value':...} forms."""
    raw = (workorder or {}).get('output_contract')
    if raw is None:
        return {}
    if isinstance(raw, str):
        s = raw.strip()
        if s[:1] in ('{', '['):
            try:
                raw = json.loads(s)
            except Exception:
                return {}
        elif re.fullmatch(FILENAME_RE, s):
            return {'editable_source': {'filename': s}}
        else:
            return {}
    if isinstance(raw, list):
        fields = {}
        for item in raw:
            if isinstance(item, str):
                fields[item] = _normalize_spec(item)
            elif isinstance(item, dict):
                fields.update({k: _normalize_spec(v) for k, v in item.items()})
        return fields
    return {k: _normalize_spec(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def contract_filename(contract, synonyms, default):
    for k, spec in (contract or {}).items():
        if k.lower() in synonyms and spec.get('filename'):
            return spec['filename']
    return default


def contract_filename_by_ext(contract, ext, default):
    return next((spec['filename'] for spec in (contract or {}).values()
                 if spec.get('ext') == ext), default)


CORE_RESULT_FIELDS = {'case_id', 'status', 'stage', 'editable_source', 'editable_source_sha256',
                      'export_artifact', 'content_map', 'compliance_checks', 'exceptions',
                      'notices', 'dropped_items', 'limitations', 'uncertainty', 'changes',
                      'table_pairing_diagnostics', 'template', 'source_pdf', 'runtime',
                      'elapsed_seconds', 'evidence_map', 'evidence_map_summary', 'deck_check',
                      'ooxml_check', 'contract_report', 'version_record', 'verify',
                      'split_events'}


def validate_contract_required(contract, workorder=None):
    """Required contract fields must map to something concrete.  A required
    field without a filename/literal/known alias (or listed in
    workorder.output_contract_required but absent from the contract) raises
    ContractError -> exit 2, with the field names in the message."""
    required = set()
    for k, spec in (contract or {}).items():
        if isinstance(spec, dict) and spec.get('required'):
            required.add(k)
    listed = (workorder or {}).get('output_contract_required')
    if isinstance(listed, str):
        listed = [listed]
    for k in (listed or []):
        if isinstance(k, str) and k.strip():
            required.add(k.strip())
    bad = []
    for k in sorted(required):
        if k in CORE_RESULT_FIELDS:
            continue
        spec = (contract or {}).get(k)
        if not isinstance(spec, dict) or not spec:
            bad.append(k)
            continue
        if 'literal' in spec or spec.get('filename'):
            continue
        alias = spec.get('alias') or (k.lower() if k.lower() in LOGICAL_FIELDS else '')
        if alias in LOGICAL_FIELDS or k in CORE_RESULT_FIELDS:
            continue
        bad.append(k)
    if bad:
        raise ContractError('required output_contract field(s) could not be mapped to a '
                            'produced artifact: %s' % ', '.join(bad), fields=bad)
    return sorted(required)


def apply_contract(result, contract, case_id, deck_name, note_unfilled=True):
    """Fill result.json top-level keys with the contract's own field names.
    Core result keys keep their computed values.  Artifact path fields follow
    what was actually produced: `deck_name` is '' on a failed run, so a failed
    result never claims a deck that was not written."""
    unfilled, filled, mapped_via = [], [], {}
    for k, spec in (contract or {}).items():
        if k in CORE_RESULT_FIELDS:
            continue
        if 'literal' in spec:
            result[k] = spec['literal']
            filled.append(k)
            mapped_via[k] = 'literal'
            continue
        if spec.get('filename'):
            ext = spec.get('ext')
            result[k] = deck_name if ext == 'pptx' else (
                'result.json' if ext == 'json' else result.get('export_artifact', ''))
            filled.append(k)
            mapped_via[k] = 'filename:' + str(ext)
            continue
        kl = spec.get('alias') or (k.lower() if k.lower() in LOGICAL_FIELDS else '')
        if kl in DECK_SYNONYMS:
            result[k] = deck_name
            filled.append(k)
            mapped_via[k] = 'alias:deck'
        elif kl in PDF_SYNONYMS:
            result[k] = result.get('export_artifact', '')
            filled.append(k)
            mapped_via[k] = 'alias:pdf'
        elif kl in RESULT_SYNONYMS:
            result[k] = 'result.json'
            filled.append(k)
            mapped_via[k] = 'alias:result'
        elif kl in MAP_SYNONYMS:
            result[k] = result.get('content_map')
            filled.append(k)
            mapped_via[k] = 'alias:evidence_map'
        elif kl in STATUS_SYNONYMS:
            result[k] = result.get('status')
            filled.append(k)
            mapped_via[k] = 'alias:status'
        elif kl in CASE_SYNONYMS:
            result[k] = case_id
            filled.append(k)
            mapped_via[k] = 'alias:case_id'
        elif kl and kl in result:
            result[k] = result[kl]
            filled.append(k)
            mapped_via[k] = 'alias:result_key'
        else:
            cand = re.sub(r'[^a-z0-9]', '', k.lower())
            hit = next((rk for rk in result if re.sub(r'[^a-z0-9]', '', rk.lower()) == cand), None)
            if hit is not None:
                result[k] = result[hit]
                filled.append(k)
                mapped_via[k] = 'alias:normalized:' + hit
            else:
                result[k] = ''
                unfilled.append(k)
    if unfilled and note_unfilled:
        result.setdefault('limitations', []).append(
            'output_contract field(s) %s could not be mapped to a produced artifact; they are '
            'reported empty rather than invented.' % ', '.join(unfilled))
    result['contract_report'] = {
        'fields': sorted((contract or {}).keys()),
        'filled': sorted(filled),
        'unfilled': sorted(unfilled),
        'required_unmapped': [],
        'mapped_via': mapped_via,
        'aliases': {'deck': sorted(DECK_SYNONYMS), 'pdf': sorted(PDF_SYNONYMS),
                    'evidence_map': sorted(MAP_SYNONYMS)}}
    return result['contract_report']


# --------------------------------------------------------------------------- planning

def plan_slides(claims, workorder):
    """Role plan with claim de-duplication.  A repeated 'result' role gets the
    NEXT unused evidence item (first result table, then figure, then next
    table/sentence), so Table 1 is never pasted twice and Figure 1 is not
    pushed out by the budget.  Over-budget trimming removes filler pages
    first and drops experimental figures last."""
    n_slides = max(1, int(workorder.get('slide_count', 4) or 4))
    by_kind = {}
    for c in claims:
        by_kind.setdefault(c['kind'], []).append(c)
    labelled = lambda kind: [c for c in by_kind.get(kind, []) if not c.get('supplementary')]
    wanted = workorder.get('role_order')
    if not wanted:
        req = (workorder.get('request') or '').lower()
        wanted = ([r for r, p in (('opening', r'opening|title slide|cover'), ('method', r'method'),
                                  ('result', r'result|table|finding'),
                                  ('limit', r'limit|conclusion|closing')) if re.search(p, req)]
                  or ['opening', 'method', 'result', 'limit'])
    result_main = labelled('result')
    result_supp = [c for c in by_kind.get('result', []) if c.get('supplementary')]
    used = set()
    seen_result = 0
    plan, dropped = [], []

    def take_first(items):
        for c in items:
            if id(c) not in used:
                used.add(id(c))
                return c
        return None

    for role in wanted:
        if role == 'opening':
            plan.append(('opening', [take_first(labelled('question')[:1]) or None]
                         if labelled('question') else []))
            if plan and plan[-1][1] and plan[-1][1][0] is None:
                plan[-1] = (plan[-1][0], [])
        elif role == 'method':
            picks = [c for c in (take_first(labelled('method')[:1]),
                                 take_first(labelled('question')[:1])) if c]
            plan.append(('findings', picks))
        elif role == 'result':
            t, f, res = labelled('table'), labelled('figure'), result_main
            seen_result += 1
            # 1st result role -> first result table; a repeated result role
            # prefers the still-unused experimental figure, then next table.
            pick = ((take_first(t) or take_first(f) or take_first(res)) if seen_result == 1
                    else (take_first(f) or take_first(t) or take_first(res)))
            if pick is None:
                plan.append(('findings', []))
                continue
            if pick.get('kind') == 'table':
                plan.append(('result_table', [pick]))
            elif pick.get('kind') == 'figure':
                plan.append(('figure', [pick]))
            else:
                plan.append(('findings', [pick]))
            plan.extend([('supp_excluded', []) for _ in result_supp
                         if len(plan) + 1 <= n_slides + 2])
        elif role in ('limit', 'closing'):
            plan.append(('closing', [take_first(labelled('limit')[:1]) or None]
                         if labelled('limit') else []))
            if plan and plan[-1][1] and plan[-1][1][0] is None:
                plan[-1] = (plan[-1][0], [])
        else:
            items = [c for c in by_kind.get(role, []) if id(c) not in used]
            used.update(id(c) for c in items[:1])
            plan.append((role, items[:1]))

    def drop_priority(i):
        role, cs = plan[i]
        if not cs:
            return 0                       # empty filler page first
        if role == 'supp_excluded':
            return 1
        if role in ('opening', 'closing'):
            return 5
        if role in ('result_table', 'table'):
            return 4                       # data table: dropped last
        if role == 'figure':
            # auto mode only has a caption-pointer figure page (no embedded
            # crop), so it yields to a table that carries the printed values
            return 3
        return 2

    while len(plan) > n_slides:
        order = sorted(range(len(plan)), key=drop_priority)
        drop = order[0]
        dropped.append(plan.pop(drop))
    while len(plan) < n_slides:
        plan.insert(max(0, len(plan) - 1 if plan and plan[-1][0] == 'closing' else len(plan)),
                    ('findings', []))
    return plan, dropped


# --------------------------------------------------------------------------- verification

def verify_deck(pptx_path, workorder):
    """Independent read-back of the saved PPTX (notes, seconds, tables,
    pictures, bounds, estimated overflow, leftover template text)."""
    from pptx import Presentation
    from deck_build import text_w
    prs = Presentation(pptx_path)
    n = len(prs.slides)
    rep = {'n_slides': n, 'slide_count_ok': n == int(workorder.get('slide_count', n)), 'slides': [],
           'texts': [], 'tables': 0, 'pictures': 0, 'overflow': [], 'leftover_text': [],
           'has_notes': 0, 'seconds': [], 'notes_missing': [], 'layouts': []}
    for si, slide in enumerate(prs.slides):
        txt, boxes = [], []
        rep['layouts'].append(slide.slide_layout.name)
        for sh in slide.shapes:
            if sh.has_text_frame:
                txt.append(sh.text_frame.text)
                if sh.text_frame.text.strip() and sh.left is not None:
                    boxes.append((int(sh.left), int(sh.top), int(sh.width), int(sh.height)))
            if getattr(sh, 'has_table', False) and sh.has_table:
                rep['tables'] += 1
                txt.extend(cell.text for row in sh.table.rows for cell in row.cells)
                boxes.append((int(sh.left), int(sh.top), int(sh.width), int(sh.height)))
            if sh.shape_type is not None and 'PICTURE' in str(sh.shape_type):
                rep['pictures'] += 1
            if sh.has_text_frame and sh.text_frame.text.strip() and sh.width and sh.height:
                sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs
                         if r.font.size is not None]
                size = max(sizes) if sizes else 18.0
                est = sum(max(1, math.ceil(text_w(line, size) / max(1, int(sh.width) - 182880)))
                          for line in sh.text_frame.text.split('\n'))
                if est * size * 12700 * 1.3 > int(sh.height) * 1.05:
                    rep.setdefault('text_overflow', []).append(si + 1)
            if None not in (sh.left, sh.top, sh.width, sh.height) and (
                    sh.left < 0 or sh.top < 0 or sh.left + sh.width > prs.slide_width + 20000
                    or sh.top + sh.height > prs.slide_height + 20000):
                rep['overflow'].append(si + 1)
        rep.setdefault('text_overflow', [])
        for sh in slide.shapes:
            if sh.has_text_frame and any(m in sh.text_frame.text for m in
                                         ('Replace this title', 'Template content only',
                                          'Click to edit', 'Sample only')):
                rep['leftover_text'].append(si + 1)
        if slide.has_notes_slide:
            nt = slide.notes_slide.notes_text_frame.text
            if nt and nt.strip():
                rep['has_notes'] += 1
            else:
                rep['notes_missing'].append(si + 1)
            secs = _notes_seconds(nt)
            rep['seconds'].append(secs) if secs is not None else rep['notes_missing'].append(si + 1)
        rep['slides'].append({'index': si + 1, 'title': txt[0] if txt else ''})
        rep['texts'].append(' '.join(txt))
    rep['notes_ok'] = rep['has_notes'] == n
    for k in ('overflow', 'text_overflow'):
        rep[k] = sorted(set(rep[k]))
    return rep


def make_content_map(plan, secs, slides_info, pdf, claims, workorder=None, lang='en'):
    """Per-slide evidence map; claims carry page/quote/rows in both modes.
    A text claim's `claim` is the verbatim source sentence (truncated only
    for display); table/figure claims keep their label-based title.  A
    sources[] entry is recorded only when a quote AND a cited page exist, so
    a plan slide without sources[] raises NO_SOURCE_CLAIM."""
    from deck_build import claim_title, infer_table_headers, limit_sentences_from_claims, short_title
    wo = workorder or {}
    no_sig = bool(re.search(NO_SIG_RE, wo.get('request') or '', re.I))
    pdf_file = os.path.basename(getattr(pdf, 'path', 'source.pdf'))
    limit_sents = limit_sentences_from_claims(claims)
    cmap = []
    for k, ((role, cs), sec, info) in enumerate(zip(plan, secs, slides_info)):
        entry = {'slide': k + 1, 'role': role, 'seconds': sec, 'title': info['title'],
                 'layout': info['layout'], 'claims': [], 'sources': [], 'changes': [], 'checks': {}}
        for x in cs:
            if x is None:
                continue
            q, cited = x.get('quote') or '', x.get('page')
            ok = bool(q and cited and normq(q) in pdf.page_text(cited))
            if x.get('kind') in ('table', 'figure'):
                claim_text = claim_title(x, lang)
            else:
                claim_text = short_title(q, 120) or claim_title(x, lang)
            rec = {'claim': claim_text, 'source_page': cited, 'quote': q,
                   'verbatim_quote': q, 'quote_on_cited_page': ok,
                   'status': 'verified' if ok else 'unverified',
                   'supplementary': bool(x.get('supplementary'))}
            if not ok and q:
                other = pdf.find_quote(q)
                if other and other != cited:
                    rec['found_on_page'] = other
            if x.get('caption_page') and x.get('caption_page') != cited:
                rec['caption_page'] = x['caption_page']
            if x.get('supplementary_quote'):
                rec['excluded_supplementary'] = x['supplementary_quote']
            if x.get('rows'):
                rec['rows_verified'] = [bool(x.get('supplementary') or (
                    normq(r[0]) in pdf.page_text(cited) and normq(r[1]) in pdf.page_text(cited)))
                    for r in x['rows'] if len(r) >= 2]
            if x.get('kind') == 'figure':
                rec['figure_number'] = x.get('label')
            entry['claims'].append(rec)
            if q and cited:
                src = {'file': pdf_file, 'page': cited, 'quote': q, 'claim': rec['claim'],
                       'verbatim_quote': q, 'status': 'verified' if ok else 'unverified',
                       'kind': x.get('kind', ''), 'label': x.get('label', ''),
                       'quote_on_cited_page': ok, 'supplementary': rec['supplementary'],
                       'rows': x.get('rows', []), 'rows_verified': rec.get('rows_verified', [])}
                if x.get('caption_page') and x.get('caption_page') != cited:
                    src['caption_page'] = x['caption_page']
                entry['sources'].append(src)
        if entry['claims']:
            pages = sorted(set(c['source_page'] for c in entry['claims'] if c['source_page']))
            if pages:
                entry['source_page'] = pages[0] if len(pages) == 1 else pages
        cs = [c for c in cs if c is not None]
        is_table = role in ('table', 'result_table') and bool(cs)
        if is_table:
            tbl = next((c for c in cs if c.get('kind') == 'table'), cs[-1])
            entry.update({'table_rows': tbl.get('rows', []), 'table_label': tbl.get('label', ''),
                          'table_title': tbl.get('title', ''),
                          'table_pair_method': tbl.get('pair_method', ''),
                          'table_header': infer_table_headers(
                              tbl.get('rows', []), tbl.get('title', ''),
                              max(2, max((len(r) for r in tbl.get('rows', [])), default=2)),
                              header=tbl.get('header'))})
        if role == 'figure' and cs:
            entry['figure_label'] = cs[0].get('label')
            if cs[0].get('figure_kind'):
                entry.update({'figure_kind': cs[0]['figure_kind'], 'figure_page': cs[0]['figure_page']})
        entry['checks'] = {'quote_on_cited_page': all(c['quote_on_cited_page'] for c in entry['claims']),
                           'sources_present': bool(entry['sources']),
                           'notes_present': bool(info.get('notes', '').strip()),
                           'seconds_match_notes': _notes_seconds(info.get('notes', '')) == sec}
        entry['fit_action'] = info.get('fit_action', 'fits')
        entry['fit'] = {'fit_action': entry['fit_action'],
                        'font_pt': info.get('font_pt'),
                        'estimated_lines': info.get('estimated_lines'),
                        'fit_overflow': bool(info.get('fit_overflow')),
                        'max_pt': info.get('fit_max_pt'),
                        'min_pt': info.get('fit_min_pt', 12)}
        if info.get('table_fit'):
            entry['table_fit'] = info['table_fit']
        if is_table:
            entry['checks'].update({'native_table': True, 'table_cells_verified': all(
                v for c in entry['claims'] for v in (c.get('rows_verified') or [True]))})
        entry['changes'] = [
            {'type': 'layout', 'detail': 'Role %s on template layout "%s".' % (role, info['layout'])},
            {'type': 'evidence', 'detail': '%d claim(s) with verbatim quote(s) on p%s.'
             % (len(entry['claims']), entry.get('source_page', ''))}]
        page_limits = (list(limit_sents) + (['No statistical significance is claimed.'] if no_sig else [])) \
            if role == 'closing' else []
        page_limits.append('Page-local verbatim quote match verifies presence on the cited page, '
                           'not semantic completeness.')
        entry['limitations'] = list(dict.fromkeys(page_limits))
        cmap.append(entry)
    return cmap


def _plan_claims(plan):
    """Adapt plan.json slides into claim-like records so plan mode reuses the
    same make_content_map / checks as auto mode."""
    out = []
    for sp in plan.get('slides') or []:
        src, tbl, crop = (sp.get('sources') or [{}])[0], sp.get('table') or {}, sp.get('figure_crop') or {}
        out.append({'kind': 'table' if tbl else ('figure' if crop else 'text'),
                    'label': str(tbl.get('label') or crop.get('caption') or src.get('label') or ''),
                    'title': str(sp.get('title') or ''),
                    'quote': str(src.get('quote') or ' '.join(sp.get('bullets') or [])),
                    'page': int(src.get('page') or 0) or None,
                    'rows': [[str(c) for c in r] for r in (tbl.get('rows') or [])],
                    'header': [str(h) for h in (tbl.get('header') or [])],
                    'sentences': [str(b) for b in (sp.get('bullets') or [])],
                    'figure_kind': str(crop.get('kind') or 'experimental') if crop else '',
                    'figure_page': int(crop.get('page') or 0) if crop else 0})
    return out


def _common_checks(rep, wo, content_map, pdf, stext, exceptions, notices):
    def add(code, detail):
        exceptions.append({'code': code, 'detail': detail})

    if not rep['slide_count_ok']:
        add('SLIDE_COUNT', '%d slides vs required %s' % (rep['n_slides'], wo.get('slide_count')))
    for code, key, fmt in (('OVERFLOW', 'overflow', 'shapes beyond slide bounds on %s'),
                           ('TEXT_OVERFLOW', 'text_overflow',
                            'estimated wrapped text taller than its box on slides %s')):
        if rep.get(key):
            add(code, fmt % rep[key])
    if rep['leftover_text']:
        add('TEMPLATE_PLACEHOLDER', 'leftover template sample text on slides %s' % rep['leftover_text'])
    if not rep['notes_ok']:
        add('NOTES_MISSING', 'slides without a talk note: %s' % (rep['notes_missing'] or '?'))
    if rep['seconds'] and all(s == 0 for s in rep['seconds']) and int(
            wo.get('total_seconds', 0) or 0) > 0:
        add('SECONDS_ALL_ZERO', 'every slide was allocated 0 seconds; the split failed')
    if rep['seconds'] and sum(rep['seconds']) != int(wo.get('total_seconds', sum(rep['seconds'])) or 0):
        add('SECONDS_TOTAL', 'talk seconds %s != budget %s' % (sum(rep['seconds']),
                                                               wo.get('total_seconds')))
    if rep['seconds'] != [m['seconds'] for m in content_map]:
        add('NOTES_SECONDS_MISMATCH', 'notes say %s, plan is %s' % (rep['seconds'],
                                                                    [m['seconds'] for m in content_map]))
    for m in content_map:
        if not m['claims'] and (m.get('role') in ('supp_excluded',)
                                or str(m.get('title', '')).startswith(('No source', '无来源'))):
            add('NO_SOURCE_CLAIM', 'slide %d (%s) has no claim on the cited pages' % (m['slide'], m['role']))
        for c in m['claims']:
            if not c['quote_on_cited_page']:
                if c.get('supplementary'):
                    add('SUPPLEMENTARY_USED', 'slide %d cites supplementary material: %s'
                        % (m['slide'], c['quote'][:80]))
                else:
                    extra = (' (found on p%s)' % c['found_on_page']) if c.get('found_on_page') else ''
                    add('QUOTE_NOT_ON_CITED_PAGE', 'slide %d: %s%s' % (m['slide'], c['quote'][:80], extra))
            if c.get('rows_verified') and not all(c['rows_verified']):
                add('TABLE_VALUE_NOT_ON_CITED_PAGE', 'slide %d: not every table cell occurs on p%s'
                    % (m['slide'], c['source_page']))
    for w in pdf.coverage_warnings():
        add('PDF_PAGE_EMPTY', w)
    for hit in getattr(pdf, 'inline_caption_hits', []):
        notices.append({'code': 'CAPTION_INLINE_UNPARSED',
                        'detail': 'p%s: caption-like reference inside a sentence is not extracted as '
                                  'a caption block: %s' % (hit['page'], hit['excerpt'])})
    all_src = pdf.all_text().lower()
    positive_sig = []
    for text in stext:
        for m in re.finditer(r'\bsignificant(?:ly)?\b|\bsignificance\b', text, re.I):
            # only the same sentence / bullet counts as the negation scope, so
            # a 'not' in a previous bullet can never excuse this claim
            window = text[max(0, m.start() - 55):m.start()]
            prefix = re.split(r'[\n.!?;]', window)[-1].casefold()
            if not re.search(r'\b(no|not|without|cannot|unable|avoid|do not|does not|never|neither)\b',
                             prefix):
                positive_sig.append(m.group(0))
    if positive_sig and not re.search(r'\bsignifican\w*\b', all_src):
        add('SIGNIFICANCE_NOT_IN_SOURCE', 'slide text uses positive significance wording %s absent '
            'from the PDF' % sorted(set(positive_sig)))
    for phrase in (r'\bcaused?\b', r'\bproves?\b'):
        if any(re.search(phrase, s, re.I) for s in stext) and not re.search(phrase, all_src, re.I):
            add('SIGNIFICANCE_NOT_IN_SOURCE', 'slide text uses %s, absent from the PDF' % phrase)


def _resolve_template(a, wo):
    wo_dir = os.path.dirname(os.path.abspath(a.workorder))
    template_path = a.template or resolve_path(wo.get('target_template'), wo_dir)
    if not template_path:
        raise FileNotFoundError('no template given (--template or workorder.target_template)')
    candidates = [template_path]
    if not a.template and wo.get('target_template') and not os.path.isabs(wo['target_template']):
        base = os.path.basename(wo['target_template'])
        candidates += [os.path.normpath(os.path.join(wo_dir, base)),
                       os.path.normpath(os.path.join(wo_dir, '..', base))]
    template_path = next((c for c in candidates if os.path.exists(c)), None)
    if template_path is None:
        raise FileNotFoundError('template not found: %s' % candidates[0])
    return template_path


def build_evidence_map(content_map):
    """Flatten every page-level claim into one evidence record: cited PDF page,
    verbatim quote, figure/table label and the page-local verification result.
    `unverified` is explicit - a claim is never silently upgraded."""
    entries = []
    for m in content_map or []:
        for c in m.get('claims', []) or []:
            ok = bool(c.get('quote_on_cited_page'))
            entries.append({
                'slide': m.get('slide'),
                'role': m.get('role', ''),
                'point': c.get('claim', ''),
                'source_page': c.get('source_page'),
                'quote': c.get('quote', ''),
                'verbatim_quote': c.get('quote', ''),
                'figure_or_table': c.get('figure_number') or m.get('table_label') or '',
                'quote_on_cited_page': ok,
                'status': 'verified' if ok else 'unverified',
                'found_on_page': c.get('found_on_page')})
    verified = sum(1 for e in entries if e['quote_on_cited_page'])
    return {
        'schema': 'evidence_map/1',
        'policy': 'Every point carries its cited PDF page and a verbatim quote. '
                  'quote_on_cited_page is a page-local string match; it verifies presence, '
                  'not semantic completeness, and a mismatch is marked unverified.',
        'entries': entries,
        'summary': {'points': len(entries), 'verified': verified,
                    'unverified': len(entries) - verified,
                    'all_verified': bool(entries) and verified == len(entries)}}


def replay_compare(a, b):
    """Compare two result.json dicts from the same inputs, ignoring only timing
    (elapsed_seconds, runtime, verify).  Returns a machine-readable report."""
    ignore = {'elapsed_seconds', 'runtime', 'verify'}
    keys = sorted((set(a or {}) | set(b or {})) - ignore)
    mismatches = [k for k in keys if (a or {}).get(k) != (b or {}).get(k)]
    return {'ok': not mismatches, 'mismatches': mismatches, 'checked': keys,
            'original_sha256': (a or {}).get('editable_source_sha256', ''),
            'replay_sha256': (b or {}).get('editable_source_sha256', ''),
            'compared': 'editable_source_sha256, content_map, evidence_map, deck_check, '
                        'ooxml_check, compliance_checks, contract fields and every other '
                        'deterministic top-level key; timing keys are excluded'}


def build_version_record(pdf_path, template_path, workorder_path, deck_hash):
    scripts = {}
    for fn in ('paper_ppt.py', 'pdf_extract.py', 'deck_build.py', 'deck_check.py',
               'render.py', 'deck_to_json.py'):
        p = os.path.join(HERE, fn)
        if os.path.exists(p):
            scripts[fn] = sha256_file(p)

    def finfo(path):
        return {'path': os.path.basename(path), 'sha256': sha256_file(path)} \
            if path and os.path.exists(path) else {'path': '', 'sha256': ''}
    return {
        'schema': 'version_record/1',
        'skill_version': SKILL_VERSION,
        'schema_version': SCHEMA_VERSION,
        'scripts_sha256': scripts,
        'inputs': {'pdf': finfo(pdf_path), 'template': finfo(template_path),
                   'workorder': finfo(workorder_path)},
        'deck_sha256': deck_hash,
        'change_log': 'R8: action-title/ghost-deck check, OOXML structure check, evidence_map, '
                      'fit_action overflow report, --verify replay, required contract fields, '
                      'early partial result, version record.'}


def run(args):
    import deck_build
    import pdf_extract
    from deck_build import template_parts_identity
    t0 = time.time()
    os.makedirs(args.outdir, exist_ok=True)
    os.makedirs(args.workdir, exist_ok=True)
    case_id = case_id_from_args(args)
    # save an honest partial skeleton first: a crash mid-run still leaves a
    # readable result.json instead of an empty output directory
    try:
        with open(os.path.join(args.outdir, 'result.json'), 'w', encoding='utf-8') as f:
            json.dump(early_partial_payload(case_id), f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    wo = load_workorder(args.workorder)
    contract = parse_output_contract(wo)
    validate_contract_required(contract, wo)
    pdf = pdf_extract.PDFDoc(args.pdf)
    template_path = _resolve_template(args, wo)
    deck_name = contract_filename(contract, DECK_SYNONYMS, 'presentation.pptx')
    pdf_name = contract_filename(contract, PDF_SYNONYMS, 'presentation.pdf') \
        if contract_filename(contract, PDF_SYNONYMS, '') else \
        contract_filename_by_ext(contract, 'pdf', 'presentation.pdf')
    tpl = deck_build.TemplateInfo(template_path)
    out_pptx = os.path.join(args.outdir, deck_name)
    exceptions, notices, dropped_records, lang, title_front = [], [], [], 'en', None
    ooxml_rep, split_events = None, []
    if args.plan:
        with open(args.plan, 'r', encoding='utf-8') as f:
            plan_json = json.load(f)
        if not isinstance(plan_json, dict) or not isinstance(plan_json.get('slides'), list):
            raise ValueError('plan.json must be an object with a "slides" list; no deck was built')
        lang = deck_build.language_of(wo, plan_json)
        # overflow policy: shrink to the readable floor first, then split into
        # continuation pages only when the workorder slide budget has a free slot
        n_budget = int(wo.get('slide_count', 0) or 0)
        if n_budget > len(plan_json['slides']):
            try:
                box = deck_build.plan_text_box(tpl)
                split = deck_build.split_overflow_specs(plan_json, box['w'], box['h'],
                                                        n_budget, lang)
                plan_json = split['plan']
                split_events = split['events']
            except Exception as e:
                notices.append({'code': 'FIT_SPLIT_SKIPPED',
                                'detail': 'overflow split could not be evaluated: %s' % e})
        claims = _plan_claims(plan_json)
        plan = [(('result_table' if sp.get('table') else
                  ('figure' if sp.get('figure_crop') else ('opening' if i == 0 else 'findings'))), [c])
                for i, (sp, c) in enumerate(zip(plan_json['slides'], claims))]
        if plan and plan[-1][0] == 'findings':
            plan[-1] = ('closing', plan[-1][1])
        secs, slides_info, fig_errors, ooxml_rep = deck_build.build_deck_from_plan(
            plan_json, wo, tpl, out_pptx, pdf)
        content_map = make_content_map(plan, secs, slides_info, pdf, claims, wo, lang)
        exceptions += [{'code': 'FIGURE_CROP_FAILED', 'detail': 'slide %s: %s' % (e['slide'], e['error'])}
                       for e in fig_errors]
        exceptions += [{'code': 'NO_SOURCE_CLAIM', 'detail': 'plan slide %d has no sources[] entry; '
                        'every slide needs a page-anchored quote' % m['slide']}
                       for m in content_map if not m['sources']]
    else:
        if pdf.pages and pdf.pages[0]['lines']:
            first = pdf.pages[0]['lines'][0]['text']
            if not pdf_extract.heading_of(first) and not pdf_extract.is_caption_start(first):
                title_front = (first, 1)
        claims = pdf_extract.build_claims(pdf)
        lang = deck_build.language_of(wo)
        plan, dropped = plan_slides(claims, wo)
        secs, slides_info, ooxml_rep = deck_build.build_deck(plan, claims, wo, tpl, out_pptx, pdf,
                                                            title_front, lang)
        content_map = make_content_map(plan, secs, slides_info, pdf, claims, wo, lang)
        exceptions += [{'code': 'TABLE_PAIR_FAILED', 'detail': '%s (p%s): %d line(s) could not be '
                        'paired into rows: %s' % (c.get('label'), c.get('caption_page'),
                                                  len(c['pair_failed_lines']),
                                                  '; '.join(c['pair_failed_lines'][:5]))}
                       for c in claims if c.get('pair_failed_lines') and not c.get('supplementary')]
        for dr, dcs in dropped:
            for x in dcs:
                if x.get('supplementary') or x.get('kind') not in (
                        'table', 'figure', 'question', 'method', 'result', 'limit'):
                    continue
                is_evidence = x.get('kind') in ('table', 'figure')
                dropped_records.append({'type': x['kind'], 'label': x.get('label', ''),
                                        'title': x.get('title') or ''.join(x.get('sentences') or [])[:120],
                                        'source_page': x.get('page'),
                                        'reason': 'did not fit the %d-slide budget; not shown' % len(plan)})
                if is_evidence:
                    exceptions.append({'code': x['kind'].upper() + '_DROPPED', 'detail':
                                       '%s (%s) exists on p%s but did not fit the %d-slide budget; '
                                       'not shown' % (x.get('label', x.get('num', '')),
                                                      x.get('title', ''), x.get('page'), len(plan))})
        excluded = [c for c in claims if c.get('supplementary') and c.get('kind') in
                    ('table', 'figure', 'supp_question', 'supp_method', 'supp_result', 'supp_limit')]
        if excluded:
            notices.append({'code': 'SUPPLEMENTARY_EXCLUDED', 'detail': 'supplementary material kept '
                            'off main slides: ' + ' | '.join('%s (p%s)' % (
                                c.get('label') or c.get('title'),
                                c.get('caption_page', c.get('page'))) for c in excluded)})
    for ev in getattr(pdf, 'backend_events', []):
        notices.append({'code': 'TABLE_GRID_BACKEND_FALLBACK',
                        'detail': 'p%s: PyMuPDF find_tables() backend failed (%s); fell back to '
                                  'value-first line pairing (pair_rows); rows are still verified '
                                  'verbatim.' % (ev.get('page'), ev.get('error'))})
    if ooxml_rep is None:
        ooxml_rep = deck_build.validate_ooxml(out_pptx)
    if not ooxml_rep.get('ok'):
        exceptions.append({'code': 'OOXML_INVALID', 'detail': 'OOXML structure check failed: %s'
                           % (ooxml_rep.get('errors') or [])[:5]})
    overflow_slides = [m['slide'] for m in content_map
                       if (m.get('fit') or {}).get('fit_overflow')]
    if overflow_slides:
        exceptions.append({'code': 'TEXT_OVERFLOW_AT_MIN_PT',
                           'detail': 'slide(s) %s still overflow their box at the readable floor '
                                     '(12 pt); shorten or split the text' % overflow_slides})
    if split_events:
        done_splits = [e for e in split_events if e.get('split_into', 1) > 1]
        if done_splits:
            notices.append({'code': 'SLIDE_SPLIT_FOR_FIT',
                            'detail': 'overflowing text slide(s) split into continuation pages: %s'
                                      % dumps_short(done_splits)})
    rep = verify_deck(out_pptx, wo)
    _common_checks(rep, wo, content_map, pdf, rep['texts'], exceptions, notices)
    try:
        import deck_check
        deck_rep = deck_check.ghost_deck(
            [{'slide': m['slide'], 'title': m.get('title', ''), 'role': m.get('role', '')}
             for m in content_map], lang)
    except Exception as e:
        deck_rep = {'schema': 'deck_check/1', 'story_ok': False, 'strict_ok': False,
                    'n_slides': len(content_map), 'topic_titles': [], 'weak_titles': [],
                    'error': '%s: %s' % (type(e).__name__, e)}
    if deck_rep.get('topic_titles'):
        notices.append({'code': 'TOPIC_TITLE',
                        'detail': 'topic-only slide title(s) (not a claim): %s'
                                  % dumps_short(deck_rep['topic_titles'])})
    if deck_rep.get('weak_titles'):
        notices.append({'code': 'TOPIC_PREFIXED_TITLE',
                        'detail': 'topic-prefixed slide title(s) with no claim: %s'
                                  % dumps_short(deck_rep['weak_titles'])})
    if deck_rep.get('empty_titles'):
        notices.append({'code': 'TITLE_MISSING',
                        'detail': 'slide(s) with an empty title: %s'
                                  % deck_rep['empty_titles']})
    if getattr(args, 'strict_titles', False) and not deck_rep.get('strict_ok'):
        exceptions.append({'code': 'TITLE_NOT_ACTION',
                           'detail': '--strict-titles: every content title must be a claim '
                                     'sentence or an evidence label with its caption; topic/weak/'
                                     'empty titles: %s' % dumps_short(
                                         (deck_rep.get('topic_titles') or []) +
                                         (deck_rep.get('weak_titles') or []) +
                                         [{'slide': s, 'title': ''}
                                          for s in (deck_rep.get('empty_titles') or [])])})
    done_status = completion_word(wo)
    tpl_identical, tpl_diffs, tpl_added = template_parts_identity(template_path, out_pptx)
    if not tpl_identical:
        exceptions.append({'code': 'TEMPLATE_PARTS_MODIFIED',
                           'detail': 'template parts modified or missing: %s' % tpl_diffs})
    status = done_status if not exceptions else 'partial'
    if title_front and not any(c.get('kind') == 'question' for c in claims):
        status = 'partial'
    from deck_build import limit_sentences_from_claims
    top_limits = list(dict.fromkeys(limit_sentences_from_claims(claims)))
    if re.search(NO_SIG_RE, wo.get('request') or '', re.I):
        top_limits.append('Descriptive comparison only; no statistical significance is claimed.')
    top_limits.append('Page-local verbatim quote checks verify source presence, not semantic '
                      'completeness; review content_map and rendered PNGs.')
    table_slides = [m for m in content_map if m.get('table_label')]
    table_detail = 'No native table was required by this source.'
    if table_slides:
        tm = table_slides[0]
        table_detail = ('Native editable %s with %d data row(s), shape name matching the caption '
                        'label, and headers %s.' % (tm['table_label'], len(tm.get('table_rows', [])),
                                                    ' / '.join(tm.get('table_header', []))))
    n_claims = sum(len(m['claims']) for m in content_map)
    deck_hash = deck_build.deck_content_sha256(out_pptx)
    ev_map = build_evidence_map(content_map)
    fit_actions = [{'slide': m['slide'], 'role': m.get('role'), 'fit_action': m.get('fit_action'),
                    'font_pt': (m.get('fit') or {}).get('font_pt'),
                    'estimated_lines': (m.get('fit') or {}).get('estimated_lines')}
                   for m in content_map]
    result = {
        'case_id': case_id, 'status': status, 'stage': 'complete',
        'editable_source': deck_name,
        'editable_source_sha256': deck_hash,
        'export_artifact': '', 'content_map': content_map, 'exceptions': exceptions,
        'notices': notices, 'dropped_items': dropped_records, 'limitations': top_limits,
        'evidence_map': ev_map['entries'], 'evidence_map_summary': ev_map['summary'],
        'deck_check': deck_rep, 'ooxml_check': ooxml_rep, 'split_events': split_events,
        'compliance_checks': {
            'slide_count': rep['n_slides'], 'slide_count_ok': rep['slide_count_ok'],
            'notes_on_all_slides': rep['notes_ok'], 'native_tables': rep['tables'],
            'pictures': rep.get('pictures', 0), 'overflow': rep['overflow'],
            'leftover_text': rep['leftover_text'], 'text_overflow': rep.get('text_overflow', []),
            'seconds': rep['seconds'], 'seconds_total': sum(rep['seconds']),
            'seconds_budget': wo.get('total_seconds'), 'layouts_used': rep['layouts'],
            'template_parts_identical': tpl_identical, 'template_parts_diff': tpl_diffs,
            'template_added_parts': tpl_added, 'language': lang, 'status_token': done_status,
            'generation_status': status, 'export_artifact_name': pdf_name,
            'ooxml_ok': bool(ooxml_rep.get('ok')),
            'ooxml_checks': ooxml_rep.get('checks', {}),
            'ooxml_errors': len(ooxml_rep.get('errors') or []),
            'fit_actions': fit_actions,
            'fit_overflow_slides': overflow_slides,
            'deck_ghost_story_ok': deck_rep.get('story_ok'),
            'deck_strict_titles_ok': deck_rep.get('strict_ok'),
            'evidence_points': ev_map['summary']['points'],
            'evidence_all_verified': ev_map['summary']['all_verified']},
        'uncertainty': {'scanned_pages': pdf.coverage_warnings(), 'source_page_count': pdf.n_pages,
                        'evidence_scope': 'only quotes on the cited page were used; supplementary '
                                          'items are reported, not used as main evidence',
                        'title_line': title_front[0] if title_front else '',
                        'coverage': 'section-level quotes; a hit is a page-local string match, '
                                    'not a semantic verification of the claim'},
        'changes': [
            {'type': 'claims', 'detail': '%d source-anchored claims across %d slides from %d PDF '
             'page(s)' % (n_claims, len(content_map), pdf.n_pages)},
            {'type': 'numbers', 'detail': 'values copied verbatim with units; no rounding, '
             'conversion or significance added'},
            {'type': 'mode', 'detail': 'agent plan mode (--plan); the same quote/table/template '
             'checks apply' if args.plan else 'auto extraction mode'},
            {'type': 'table', 'detail': table_detail},
            {'type': 'notes', 'detail': 'speaker notes on %d/%d slides; planned seconds %s total %s '
             '(language %s)' % (rep['has_notes'], rep['n_slides'], rep['seconds'],
                                sum(rep['seconds']), lang)},
            {'type': 'template', 'detail': 'slides built from %s layouts %s; master/layout/theme '
             'identical=%s, added parts=%s' % (os.path.basename(template_path),
                                               sorted(getattr(tpl, '_used', set())) or rep['layouts'],
                                               tpl_identical, tpl_added)},
            {'type': 'checks', 'detail': 'OOXML structure ok=%s (%d checks); ghost-deck story_ok=%s, '
             'strict_ok=%s, action titles %d/%d; evidence points verified %d/%d; fit actions %s'
             % (bool(ooxml_rep.get('ok')), len(ooxml_rep.get('checks') or {}),
                deck_rep.get('story_ok'), deck_rep.get('strict_ok'),
                (deck_rep.get('counts') or {}).get('action', 0), len(content_map),
                ev_map['summary']['verified'], ev_map['summary']['points'],
                [m.get('fit_action') for m in content_map])}],
        'table_pairing_diagnostics': [{'table': m.get('table_label'),
                                       'method': m.get('table_pair_method', 'plan'),
                                       'rows': len(m.get('table_rows', [])),
                                       'header': m.get('table_header')}
                                      for m in content_map if m.get('table_label')] + \
                  [{'table': ev.get('code'), 'page': ev.get('page'),
                    'method': 'pair_rows (fallback)', 'backend_error': ev.get('error')}
                   for ev in getattr(pdf, 'backend_events', [])],
        'template': {'path': os.path.basename(template_path), 'sha256': sha256_file(template_path),
                     'latin_font': tpl.latin, 'layouts_used': sorted(set(rep['layouts']))},
        'source_pdf': {'path': os.path.basename(args.pdf), 'sha256': sha256_file(args.pdf),
                       'pages': pdf.n_pages, 'title_line': title_front[0] if title_front else ''},
        'runtime': {'python': sys.version.split()[0], 'time': _now_iso(),
                    'python_pptx': getattr(__import__('pptx'), '__version__', '?'),
                    'pymupdf': getattr(pdf_extract.fitz, '__version__', '?'),
                    'output_contract': {'deck_name': deck_name, 'pdf_name': pdf_name,
                                        'deck_fields': sorted(k for k in contract
                                                              if k.lower() in DECK_SYNONYMS),
                                        'pdf_fields': sorted(k for k, spec in contract.items()
                                                             if spec.get('ext') == 'pdf')}},
        'version_record': build_version_record(args.pdf, template_path, args.workorder,
                                               deck_hash),
        'elapsed_seconds': round(time.time() - t0, 2)}
    apply_contract(result, contract, case_id, deck_name)
    return result


def write_sidecars(outdir, result):
    """deck_check.json + evidence_map.json live next to result.json.  Never
    written for a failed run that has no content_map (failure paths stay
    result.json-only)."""
    written = []
    if not result.get('content_map'):
        return written
    dc = result.get('deck_check')
    if isinstance(dc, dict) and dc:
        with open(os.path.join(outdir, 'deck_check.json'), 'w', encoding='utf-8') as f:
            json.dump(dc, f, ensure_ascii=False, indent=2)
        written.append('deck_check.json')
    ev = result.get('evidence_map')
    if ev is not None:
        payload = {'schema': 'evidence_map/1',
                   'policy': 'Every point carries its cited PDF page and a verbatim quote; '
                             'quote_on_cited_page is a page-local string match, not semantic '
                             'completeness.',
                   'entries': ev, 'summary': result.get('evidence_map_summary')}
        with open(os.path.join(outdir, 'evidence_map.json'), 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        written.append('evidence_map.json')
    return written


def verify_replay(a, result):
    """Re-run the same inputs in a temp dir and compare every deterministic
    output field (hash, content_map, evidence_map, checks, contract fields)."""
    tmp = tempfile.mkdtemp(prefix='paper_ppt_verify_')
    try:
        ns = argparse.Namespace(**vars(a))
        ns.outdir = os.path.join(tmp, 'out')
        ns.workdir = os.path.join(tmp, 'work')
        ns.verify = False
        replay = run(ns)
        return replay_compare(result, replay)
    except Exception as e:
        return {'ok': False, 'mismatches': ['replay_failed'],
                'error': '%s: %s' % (type(e).__name__, str(e)[:300]), 'checked': [],
                'original_sha256': result.get('editable_source_sha256', ''),
                'replay_sha256': ''}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_deck_cli(argv):
    """Standalone ghost-deck check: `paper_ppt.py check-deck --pptx deck.pptx`
    or `paper_ppt.py --check-deck --pptx deck.pptx`."""
    args = list(argv)
    if args and args[0] == 'check-deck':
        args = args[1:]
    ap = argparse.ArgumentParser(prog='paper_ppt.py check-deck')
    ap.add_argument('--check-deck', action='store_true', help='ghost-deck check mode')
    ap.add_argument('--pptx', required=True)
    ap.add_argument('--result', default='', help='optional result.json for slide roles')
    ap.add_argument('--out', default='', help='deck_check.json path (default: next to deck)')
    ap.add_argument('--strict-titles', action='store_true',
                    help='also fail on topic-prefixed titles')
    a = ap.parse_args(args)
    if not os.path.isfile(a.pptx):
        print(json.dumps({'status': 'failed', 'code': 'DECK_UNREADABLE',
                          'detail': 'deck not found: %s' % os.path.basename(a.pptx)},
                         ensure_ascii=False))
        return 1
    try:
        from pptx import Presentation
        prs = Presentation(a.pptx)
    except Exception as e:
        print(json.dumps({'status': 'failed',
                          'code': 'PPTX_READ_TOOL_UNAVAILABLE' if 'pptx' in str(e).lower()
                          else 'DECK_UNREADABLE',
                          'detail': '%s: %s' % (type(e).__name__, str(e)[:300])},
                         ensure_ascii=False))
        return 1
    roles = []
    if a.result and os.path.isfile(a.result):
        try:
            with open(a.result, encoding='utf-8') as f:
                roles = [m.get('role', '') for m in (json.load(f).get('content_map') or [])]
        except Exception:
            roles = []
    records = []
    for i, s in enumerate(prs.slides):
        title = s.shapes.title.text if s.shapes.title is not None else ''
        records.append({'slide': i + 1, 'title': title,
                        'role': roles[i] if i < len(roles) else ''})
    try:
        import deck_check
        rep = deck_check.ghost_deck(records)
    except Exception as e:
        print(json.dumps({'status': 'failed', 'code': 'DECK_CHECK_FAILED',
                          'detail': '%s: %s' % (type(e).__name__, e)}, ensure_ascii=False))
        return 1
    rep['pptx'] = os.path.basename(a.pptx)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.pptx)), 'deck_check.json')
    try:
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)
    except Exception as e:
        rep['write_error'] = str(e)
    ok = rep.get('strict_ok') if a.strict_titles else rep.get('story_ok')
    print(json.dumps({'status': 'success' if ok else 'partial',
                      'deck_check': {'story_ok': rep.get('story_ok'),
                                     'strict_ok': rep.get('strict_ok'),
                                     'topic_titles': rep.get('topic_titles'),
                                     'weak_titles': rep.get('weak_titles'),
                                     'counts': rep.get('counts')},
                      'out': os.path.basename(out)}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and (argv[0] == 'check-deck' or '--check-deck' in argv):
        return check_deck_cli(argv)
    if argv and argv[0] == 'inspect':
        ap = argparse.ArgumentParser(prog='paper_ppt.py inspect')
        ap.add_argument('--pdf', required=True)
        ap.add_argument('--out', required=True)
        a = ap.parse_args(argv[1:])
        if missing_dependencies():
            print(json.dumps({'status': 'failed', 'exceptions': [{'code': 'MISSING_DEPENDENCY',
                  'detail': 'install with: ' + INSTALL_COMMAND}]}, ensure_ascii=False))
            return 1
        try:
            if not os.path.exists(a.pdf):
                raise FileNotFoundError('PDF not found: %s' % a.pdf)
            import pdf_extract
            idx = pdf_extract.inspect_pdf(a.pdf)
            with open(a.out, 'w', encoding='utf-8') as f:
                json.dump(idx, f, ensure_ascii=False, indent=1)
        except Exception as e:
            print(json.dumps({'status': 'failed', 'exceptions': [{'code': 'INSPECT_FAILED',
                  'detail': '%s: %s' % (type(e).__name__, str(e)[:300])}]}, ensure_ascii=False))
            return 1
        print(json.dumps({'status': 'success', 'out': a.out, 'pages': len(idx.get('pages', []))},
                         ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser(prog='paper_ppt.py')
    ap.add_argument('--pdf', required=True)
    ap.add_argument('--template', default='')
    ap.add_argument('--workorder', required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--case-id', default='case')
    ap.add_argument('--case', default='')
    ap.add_argument('--workdir', default='work')
    ap.add_argument('--plan', default='', help='agent plan.json: per-slide title/bullets/table/'
                    'figure_crop/notes/seconds/sources')
    ap.add_argument('--verify', action='store_true',
                    help='replay the same inputs and compare deterministic outputs; mismatch -> '
                         'status=failed, stage=verify')
    ap.add_argument('--strict-titles', action='store_true',
                    help='treat topic/topic-prefixed slide titles as exceptions')
    a = ap.parse_args(argv)
    os.makedirs(a.outdir, exist_ok=True)
    missing = missing_dependencies()
    exit_code = 0
    contract_error_fields = None
    if missing:
        result = dependency_failure_result(case_id_from_args(a), missing)
        exit_code = 1
    else:
        try:
            result = run(a)
        except ContractError as e:
            result = _failure_result(a, e, stage='contract', code=e.code)
            result['contract_report'] = {'fields': [], 'filled': [], 'unfilled': [],
                                         'required_unmapped': e.fields, 'mapped_via': {}}
            contract_error_fields = e.fields
            exit_code = 2
        except Exception as e:
            result = _failure_result(a, e)
    if result.get('status') == 'failed' and not result.get('content_map'):
        # a failed run still carries every output_contract field: readable
        # workorder fields are reported empty (no deck was produced), literals kept
        try:
            contract = parse_output_contract(load_workorder(a.workorder))
            if contract:
                apply_contract(result, contract, result.get('case_id') or case_id_from_args(a),
                               '', note_unfilled=False)
        except Exception:
            pass
    if contract_error_fields:
        cr = result.setdefault('contract_report', {})
        cr['required_unmapped'] = contract_error_fields
    if getattr(a, 'verify', False) and result.get('status') != 'failed':
        ver = verify_replay(a, result)
        result['verify'] = ver
        if not ver.get('ok'):
            result['status'] = 'failed'
            result['stage'] = 'verify'
            result.setdefault('exceptions', []).append(
                {'code': 'VERIFY_MISMATCH',
                 'detail': 'replay did not match: %s' % (ver.get('mismatches') or ver.get('error'))})
            exit_code = 1
    with open(os.path.join(a.outdir, 'result.json'), 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    try:
        write_sidecars(a.outdir, result)
    except Exception:
        pass
    if result.get('status') == 'failed' and not exit_code:
        exit_code = 1
    if result.get('status') != 'failed':
        exit_code = 0
    try:
        import deck_check
        dc_summary = deck_check.summary(result.get('deck_check') or {})
    except Exception:
        dc_summary = None
    print(json.dumps({'status': result.get('status'), 'stage': result.get('stage'),
                      'n_map': len(result.get('content_map', [])),
                      'checks': result.get('compliance_checks'),
                      'exceptions': result.get('exceptions'),
                      'notices': result.get('notices'),
                      'deck_check': dc_summary,
                      'ooxml_ok': (result.get('ooxml_check') or {}).get('ok'),
                      'verify_ok': (result.get('verify') or {}).get('ok')},
                     ensure_ascii=False))
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
