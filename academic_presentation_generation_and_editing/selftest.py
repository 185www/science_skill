#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the academic-slides-editor skill.

Only the standard library is imported at top level. Synthetic fixtures (a
4-slide starting deck, a real template, a real 2-page PDF report, a CSV, a
workorder and case.json) are generated inside ``tempfile.mkdtemp()``; nothing
is written into the skill directory. Optional packages are imported lazily:
when python-pptx / reportlab / PyMuPDF / Pillow / lxml are absent the affected
sections are reported as SKIP instead of failing.

Run:  python -B selftest.py            (set PYTHONDONTWRITEBYTECODE=1 as well)
Exit: 0 = every executed check passed; 1 = at least one FAIL.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
SCRIPTS = SKILL_DIR / 'scripts'
EDIT = SCRIPTS / 'ppt_edit.py'
CLAIMS = SCRIPTS / 'note_claims.py'
READ_SRC = SCRIPTS / 'read_source.py'

HAS_SOFFICE = any(shutil.which(c) for c in ('soffice', 'libreoffice'))
FALLBACK = not HAS_SOFFICE
BOGUS_SOFFICE = 'p2-selftest-no-such-soffice-binary'
RENDERER_MSG = ('renderer_unavailable: real renderer unavailable: LibreOffice not found; '
                'OOXML schematic preview generated')
MISSING_LXML = ('missing_dependency: lxml>=5,<7 required for OOXML parsing; '
                'install with pip install "lxml>=5,<7"')
BASE_KEYS = ('case_id', 'status', 'editable_source', 'export_artifact', 'content_map',
             'compliance_checks', 'exceptions', 'exception_categories', 'blocked_fabrication',
             'limitations', 'changes', 'uncertainty', 'preview_mode', 'input_sha256',
             'pptx_sha256', 'pptx_content_sha256', 'pdf_sha256')
MAP_KEYS = ('slide', 'title', 'claim', 'notes', 'seconds', 'sources', 'changes', 'checks',
            'tables', 'layout', 'limitations')

SOURCE_P1 = [
    'Question',
    'Can catalyst X accelerate degradation of probe A under visible light?',
    '',
    'Methods',
    'All samples were measured in triplicate (n = 3) in a shared water bath at 25 \u00b0C.',
    'Fluence was 8.4 mJ/cm\u00b2 at the sample surface for every run.',
]
SOURCE_P2 = [
    'Results',
    'Median degradation reached 0.80 after 30 min with catalyst X.',
    'The 95% confidence interval was 0.74 to 0.86 across 3 paired runs.',
    'Signal drift stayed below 0.3 dB during each run.',
    '',
    'Limitations',
    'Only 3 paired runs were completed, so the interval is descriptive.',
    'The probe concentration was 120 mg/L in all vials.',
]
CREATE_OPS = {
    'mode': 'create', 'target_template': 'artifacts/template.pptx', 'total_seconds': 240,
    'pages': [
        {'layout': 'Title Slide', 'title': 'Catalyst X accelerates probe A degradation',
         'slots': {'1': 'Group meeting | 25 \u00b0C | 8.4 mJ/cm\u00b2'},
         'notes': 'Question: Can catalyst X accelerate degradation of probe A under visible light? '
                  'Methods: triplicate measurements in a shared water bath at 25 \u00b0C.',
         'sources': [{'file': 'artifacts/report.pdf', 'page': 1,
                      'quote': 'Can catalyst X accelerate degradation of probe A under visible light?'},
                     {'file': 'artifacts/report.pdf', 'page': 1,
                      'quote': 'All samples were measured in triplicate (n = 3) in a shared water bath at 25 \u00b0C.'}],
         'limitations': []},
        {'layout': 'Two Content', 'title': 'Methods: triplicate runs in a shared water bath',
         'slots': {'1': 'All samples were measured in triplicate (n = 3) in a shared water bath at 25 \u00b0C.',
                   '2': 'Fluence was 8.4 mJ/cm\u00b2 at the sample surface for every run.'},
         'notes': 'All samples were measured in triplicate (n = 3) in a shared water bath at 25 \u00b0C. '
                  'Fluence was 8.4 mJ/cm\u00b2 at the sample surface for every run.',
         'sources': [{'file': 'artifacts/report.pdf', 'page': 1,
                      'quote': 'Fluence was 8.4 mJ/cm\u00b2 at the sample surface for every run.'}],
         'limitations': []},
        {'layout': 'Title and Content', 'title': 'Results: Table 2 degradation summary', 'slots': {},
         'table': {'idx': 1, 'rows': [['Endpoint', 'Value'], ['Median degradation', '0.80'],
                                      ['Lower 95% CI', '0.74'], ['Upper 95% CI', '0.86'],
                                      ['Run duration (min)', '30'], ['Drift (dB)', '0.3']],
                   'font_pt': 16, 'min_font_pt': 11, 'label': 'Table 2'},
         'notes': 'Median degradation reached 0.80 after 30 min with catalyst X. '
                  'The 95% confidence interval was 0.74 to 0.86 across 3 paired runs.',
         'sources': [{'file': 'artifacts/report.pdf', 'page': 2,
                      'quote': 'Median degradation reached 0.80 after 30 min with catalyst X.'},
                     {'file': 'artifacts/report.pdf', 'page': 2,
                      'quote': 'The 95% confidence interval was 0.74 to 0.86 across 3 paired runs.'}],
         'limitations': []},
        {'layout': 'Title Only', 'title': 'Limitations: only 3 paired runs were completed', 'slots': {},
         'notes': 'Only 3 paired runs were completed, so the interval is descriptive. '
                  'The probe concentration was 120 mg/L in all vials.',
         'sources': [{'file': 'artifacts/report.pdf', 'page': 2,
                      'quote': 'Only 3 paired runs were completed, so the interval is descriptive.'}],
         'limitations': ['Descriptive interval only.']},
    ],
}


# --------------------------------------------------------------------------- harness
class Report:
    def __init__(self):
        self.passed = 0
        self.failed = []
        self.skipped = []

    def ok(self, name, cond, detail=''):
        detail = '' if detail in ('', None) else ' -> ' + str(detail)
        if cond:
            self.passed += 1
            print('PASS  %s%s' % (name, detail))
        else:
            self.failed.append(name)
            print('FAIL  %s%s' % (name, detail))

    def skip(self, name, why):
        self.skipped.append(name)
        print('SKIP  %s -> %s' % (name, why))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def zip_parts(path):
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


def run_cli(script, args, env_extra=None, cwd=None, python_flags=('-B',)):
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['SOFFICE'] = BOGUS_SOFFICE
    if env_extra:
        env.update(env_extra)
    p = subprocess.run([sys.executable, *python_flags, str(script), *args], capture_output=True,
                       text=True, encoding='utf-8', errors='replace', env=env, cwd=cwd, timeout=300)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def run_edit(case, out, *extra, **kw):
    return run_cli(EDIT, ['run', '--case', str(case), '--out', str(out), *extra], **kw)


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except Exception:
        return None


def fingerprint(root):
    out = {}
    for p in sorted(Path(root).rglob('*')):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    return out


# --------------------------------------------------------------------------- fixtures
def make_pdf(path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    for lines in (SOURCE_P1, SOURCE_P2):
        y = h - 72
        for ln in lines:
            c.setFont('Helvetica', 11)
            c.drawString(60, y, ln)
            y -= 18
        c.showPage()
    c.save()


def make_starting_deck(path, notes_on=(1, 2, 3)):
    from pptx import Presentation
    data = [
        ('Photocatalytic degradation of probe A', ['Group meeting report', 'Catalyst X under visible light']),
        ('Methods: triplicate runs in a shared water bath',
         ['Samples measured in triplicate (n = 3)', 'Shared water bath at 25 \u00b0C', 'Fluence 8.4 mJ/cm\u00b2']),
        ('Results: degradation kinetics',
         ['Median degradation 0.80 after 30 min', '95% confidence interval 0.74 to 0.86', 'Signal drift below 0.3 dB']),
        ('Limitations', []),
    ]
    notes_txt = {1: 'Opening frame: the question and why it matters.',
                 2: 'Methods summary for the group.',
                 3: 'Old note placeholder that should be replaced.'}
    prs = Presentation()
    layout = prs.slide_layouts[1]  # Title and Content
    for i, (title, bullets) in enumerate(data, 1):
        s = prs.slides.add_slide(layout)
        s.shapes.title.text = title
        tf = s.placeholders[1].text_frame
        tf.text = bullets[0] if bullets else ''
        for b in bullets[1:]:
            tf.add_paragraph().text = b
        if i in notes_on and i in notes_txt:
            s.notes_slide.notes_text_frame.text = notes_txt[i]
    prs.save(str(path))


def make_template(path):
    from pptx import Presentation
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = 'Example title to be removed'
    s.placeholders[1].text = 'Example subtitle'
    prs.save(str(path))


def make_case(root, request=None, notes_on=(1, 2, 3), workorder=True, title='Photocatalytic degradation of probe A'):
    root = Path(root)
    art = root / 'artifacts'
    art.mkdir(parents=True, exist_ok=True)
    make_pdf(art / 'report.pdf')
    make_template(art / 'template.pptx')
    (art / 'table.csv').write_text('sample,fluence_mJ_cm2,drift_dB,replicates\nA,8.4,0.3,3\nB,8.4,0.25,3\n',
                                   encoding='utf-8')
    make_starting_deck(art / 'starting_deck.pptx', notes_on)
    if workorder:
        (art / 'slide-workorder.json').write_text(json.dumps({
            'mode': 'edit', 'starting_deck': 'artifacts/starting_deck.pptx',
            'target_template': 'artifacts/template.pptx', 'total_seconds': 300, 'slide_count': 4,
            'status_on_completion': 'completed',
            'request': request or ('Replace slide 3 title with "Results: catalyst X degradation kinetics" '
                                   'and update slide 3 notes from the source; do not infer statistical significance.'),
        }, ensure_ascii=False, indent=1), encoding='utf-8')
    (root / 'case.json').write_text(json.dumps({
        'case_id': 'SYN-P2-001',
        'output_contract': {'required': ['case_id', 'status', 'editable_source', 'export_artifact',
                                         'content_map', 'compliance_checks', 'exceptions', 'limitations',
                                         'preview_mode']},
    }, ensure_ascii=False, indent=1), encoding='utf-8')
    return root


def deps_missing():
    missing = []
    for mod in ('pptx', 'reportlab', 'pymupdf', 'PIL', 'lxml'):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    return missing


# --------------------------------------------------------------------------- sections
def section_edit(r, tmp):
    case = make_case(tmp / 'case_edit')
    out = tmp / 'out_edit'
    rc, so, se = run_edit(case, out)
    res = load(out / 'result.json')
    r.ok('edit: no traceback on stderr', se == '', se[-160:])
    r.ok('edit: result.json written with case_id and full schema',
         isinstance(res, dict) and res.get('case_id') == 'SYN-P2-001' and all(k in res for k in BASE_KEYS),
         'missing=%s' % ([k for k in BASE_KEYS if not isinstance(res, dict) or k not in res]))
    if FALLBACK:
        r.ok('edit: exit 2, status partial, only renderer_unavailable',
             rc == 2 and res['status'] == 'partial' and res['exceptions'] == [RENDERER_MSG]
             and res['exception_categories'] == ['renderer_unavailable'], (rc, res['exceptions']))
        r.ok('edit: completion word not claimed while partial', res['status'] != 'completed')
    else:
        r.skip('edit: fallback-only exception', 'LibreOffice present; run may complete (rc 0)')
    r.ok('edit: editable_source set, export null without renderer',
         res['editable_source'] == 'presentation.pptx' and (res['export_artifact'] is None) == FALLBACK
         and (out / 'presentation.pptx').is_file() and (not (out / 'presentation.pdf').exists() if FALLBACK else True),
         res['export_artifact'])
    cm = res['content_map']
    r.ok('edit: content_map covers 4 slides with full fields',
         len(cm) == 4 and all(all(k in m for k in MAP_KEYS) for m in cm)
         and all(all(k in m['checks'] for k in ('quote_matched', 'notes_present', 'notes_supported',
                                                 'layout_resolved', 'table_native', 'preview_present')) for m in cm))
    r.ok('edit: seconds sum to workorder total 300', sum(m['seconds'] for m in cm) == 300
         and res['compliance_checks']['total_seconds'] == 300)
    r.ok('edit: every page cites at least one verified quote',
         all(m['sources'] and m['checks']['quote_matched'] for m in cm),
         [m['checks']['quote_matched'] for m in cm])
    # independent byte-level comparison of starting deck vs delivered deck
    a = zip_parts(case / 'artifacts' / 'starting_deck.pptx')
    b = zip_parts(out / 'presentation.pptx')
    changed = sorted(n for n in a.keys() & b.keys() if a[n] != b[n])
    r.ok('edit: exactly notesSlide3.xml + slide3.xml differ (independent zip diff)',
         changed == ['ppt/notesSlides/notesSlide3.xml', 'ppt/slides/slide3.xml']
         and not (set(a) ^ set(b)), changed)
    untouched_same = all(
        a.get('ppt/slides/slide%d.xml' % k) == b.get('ppt/slides/slide%d.xml' % k)
        and a.get('ppt/notesSlides/notesSlide%d.xml' % k) == b.get('ppt/notesSlides/notesSlide%d.xml' % k)
        for k in (1, 2, 4))
    r.ok('edit: unauthorized slides 1/2/4 and their notes byte-identical', untouched_same
         and 'ppt/notesSlides/notesSlide4.xml' not in b)
    exp_hash = {}
    for k in (1, 2, 4):
        exp_hash[str(k)] = {'slide': sha(a['ppt/slides/slide%d.xml' % k]),
                            'notes': sha(a['ppt/notesSlides/notesSlide%d.xml' % k])
                            if 'ppt/notesSlides/notesSlide%d.xml' % k in a else None}
    c = res['compliance_checks']
    r.ok('edit: compliance changed_parts / authorized / untouched flags',
         c['changed_parts'] == [{'part': 'ppt/notesSlides/notesSlide3.xml', 'change': 'modified'},
                                {'part': 'ppt/slides/slide3.xml', 'change': 'modified'}]
         and c['changed_parts_authorized'] is True and c['edited_pages'] == [3]
         and c['untouched_pages'] == [1, 2, 4] and c['untouched_pages_byte_identical'] is True
         and c['untouched_pages_drifted_parts'] == []
         and c['untouched_page_sha256'] == exp_hash, c['changed_parts'])
    r.ok('edit: structural_pass and template parts match',
         c['structural_pass'] is True and c['template_parts_match'] is True
         and c['template_added_parts'] == ['ppt/theme/theme2.xml'])
    r.ok('edit: slide 3 title and notes updated, limits kept verbatim',
         cm[2]['title'] == 'Results: catalyst X degradation kinetics'
         and cm[2]['claim'] == cm[2]['title'] and '0.80' in cm[2]['notes'] and '8.4 mJ/cm\u00b2' in cm[2]['notes']
         and '120 mg/L' in cm[2]['notes'] and 'Do not infer statistical significance' in cm[2]['notes'],
         cm[2]['title'])
    r.ok('edit: untouched notes not rewritten; slide 4 stays empty without blocking exception',
         cm[0]['notes'] == 'Opening frame: the question and why it matters.'
         and cm[1]['notes'] == 'Methods summary for the group.' and cm[3]['notes'] == ''
         and cm[3]['checks'].get('notes_untouched_preexisting') is True
         and cm[3]['checks']['notes_supported'] is False
         and not any('missing_notes' in e for e in res['exceptions'])
         and any('slide 4 has no pre-existing notes' in x for x in res['limitations'])
         and any('slide 4 has no pre-existing notes' in x for x in cm[3]['limitations']))
    r.ok('edit: ooxml preflight passes (no bounds/text-fit/xml issues)',
         c['ooxml']['status'] == 'pass' and c['ooxml']['issues'] == []
         and c['ooxml']['xml_well_formed'] is True and c['ooxml']['broken_relationships'] == [],
         c['ooxml']['issues'])
    r.ok('edit: changes list has scoped title + notes edits',
         [ch['kind'] for ch in res['changes']] == ['text', 'notes']
         and res['changes'][0]['old'] == 'Results: degradation kinetics'
         and res['changes'][0]['object']['placeholder'] == 'title')
    r.ok('edit: deck-level limitations record source limits, untouched-notes note and visual-review boundary',
         len(res['limitations']) >= 4 and any('visual' in x for x in res['limitations'])
         and any('Only 3 paired runs were completed' in x for x in res['limitations'])
         and any('slide 4 has no pre-existing notes' in x for x in res['limitations'])
         and any('not infer statistical significance' in x for x in res['limitations']),
         len(res['limitations']))
    # determinism (second run into a fresh folder)
    out_b = tmp / 'out_edit_b'
    rc2, so2, se2 = run_edit(case, out_b)
    res_b = load(out_b / 'result.json')
    r.ok('edit: rerun is byte-identical (presentation.pptx, result.json, page PNGs)',
         rc2 == rc and (out / 'presentation.pptx').read_bytes() == (out_b / 'presentation.pptx').read_bytes()
         and res == res_b
         and all((out / ('page-%02d.png' % i)).read_bytes() == (out_b / ('page-%02d.png' % i)).read_bytes()
                 for i in (1, 2, 3, 4)),
         res['pptx_content_sha256'][:16])
    r.ok('edit: plan.json written for replay with scoped edits only',
         [e['op'] for e in load(out / 'work' / 'plan.json')['edits']] == ['set_text', 'set_notes'])
    return case, out, res


def section_fallback(r, out, res):
    if not FALLBACK:
        r.skip('fallback: ooxml-schematic preview', 'LibreOffice present')
        return
    c = res['compliance_checks']
    r.ok('fallback: preview_mode=ooxml-schematic, export_artifact=null, status partial',
         res['preview_mode'] == 'ooxml-schematic' and res['export_artifact'] is None
         and res['status'] == 'partial' and c['renderer'] == 'ooxml-schematic' and c['preview_only'] is True)
    prev = out / 'ooxml-preview.pdf'
    pngs = sorted(out.glob('page-*.png'))
    r.ok('fallback: labelled schematic PDF + one PNG per slide exist',
         prev.is_file() and prev.read_bytes()[:5] == b'%PDF-' and len(pngs) == 4
         and all(p.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n' and p.stat().st_size > 1000 for p in pngs)
         and c['preview_png'] == ['page-%02d.png' % i for i in (1, 2, 3, 4)])
    r.ok('fallback: limitations state the preview is not an Office export',
         any('OOXML schematic previews, not PowerPoint/LibreOffice exports' in x for x in res['limitations']))
    r.ok('fallback: page map carries preview/preview_kind and no PDF text claim',
         all(m.get('preview_kind') == 'ooxml-schematic' and m.get('preview') == 'page-%02d.png' % m['slide']
             and m['checks'].get('ooxml_preview') is True and m['checks'].get('pdf_page_text') is False
             and m['checks'].get('preview_present') is True for m in res['content_map']))
    r.ok('fallback: invalid SOFFICE path recorded in renderer_fallback',
         BOGUS_SOFFICE in (c.get('renderer_fallback') or ''), c.get('renderer_fallback'))
    r.ok('fallback: no presentation.pdf masquerading as a real export', not (out / 'presentation.pdf').exists())


def section_create(r, tmp):
    case = make_case(tmp / 'case_create', workorder=False)
    (case / 'ops.json').write_text(json.dumps(CREATE_OPS, ensure_ascii=False, indent=1), encoding='utf-8')
    out = tmp / 'out_create'
    rc, so, se = run_edit(case, out, '--ops', 'ops.json', cwd=str(tmp))
    res = load(out / 'result.json')
    r.ok('create: no traceback; --ops resolved relative to --case from a foreign cwd',
         se == '' and isinstance(res, dict), so[:160])
    if FALLBACK:
        r.ok('create: exit 2 partial, only renderer_unavailable', rc == 2 and res['status'] == 'partial'
             and res['exceptions'] == [RENDERER_MSG], res['exceptions'])
    else:
        r.skip('create: fallback-only exception', 'LibreOffice present')
    c, cm = res['compliance_checks'], res['content_map']
    r.ok('create: no fabrication block', res['blocked_fabrication'] is None
         and all(m['checks'].get('content_blocked') is None for m in cm))
    r.ok('create: layouts/count/duration/template checks pass',
         c['layout_names_match'] is True and c['slide_count'] == 4 and c['total_seconds'] == 240
         and c['template_parts_match'] is True and c['structural_pass'] is True
         and c['template_added_parts'] == ['ppt/theme/theme2.xml'],
         {k: c.get(k) for k in ('layout_names_match', 'slide_count', 'template_parts_match')})
    reps = c['build_reports']
    tab = reps[2]['tables'][0] if reps[2]['tables'] else {}
    r.ok('create: build report records 4 slides and a 6x2 native table at 16 pt',
         [x['layout'] for x in reps] == [p['layout'] for p in CREATE_OPS['pages']]
         and tab.get('name') == 'Table 2' and tab.get('rows') == 6 and tab.get('cols') == 2
         and tab.get('requested_font_pt') == 16.0 and tab.get('effective_font_pt') == 16.0
         and tab.get('autofit_scaled') is False, tab)
    r.ok('create: "Table 2" caption ordinal in the title is not treated as a fabricated number',
         cm[2]['title'] == 'Results: Table 2 degradation summary'
         and cm[2]['checks']['slide_text_supported'] is True
         and cm[2]['checks']['table_cells_supported'] is True
         and cm[2]['checks']['table_matches_plan'] is True
         and cm[2]['checks']['notes_supported'] is True, cm[2]['checks'].get('offending_strings'))
    r.ok('create: per-page provenance checks all true with verified quotes',
         all(m['checks']['quote_matched'] and m['checks']['notes_present'] and m['checks']['notes_supported']
             and m['checks']['slide_text_supported'] and m['checks']['table_native'] for m in cm)
         and all(m['sources'] for m in cm) and all(m['checks']['source_details'] for m in cm))
    r.ok('create: table cells and native table listed in content_map',
         len(cm[2]['tables']) == 1 and len(cm[2]['tables'][0]['rows']) == 6
         and cm[2]['tables'][0]['rows'][1] == ['Median degradation', '0.80']
         and cm[2]['checks']['native_table_rows'] == [{'name': 'Table 2', 'rows': 6, 'cols': 2}])
    r.ok('create: ooxml preflight clean, native editability recorded',
         c['ooxml']['status'] == 'pass' and c['ooxml']['issues'] == []
         and c['ooxml']['native_editability'] == {'text_shapes': 7, 'tables': 1, 'pictures': 0,
                                                  'full_slide_bitmap': False},
         c['ooxml']['native_editability'])
    # template system parts must be byte-identical to the real template
    tpl = zip_parts(case / 'artifacts' / 'template.pptx')
    made = zip_parts(out / 'presentation.pptx')
    sys_parts = lambda d: {n: v for n, v in d.items()
                           if n.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/')) and n.endswith('.xml')}
    r.ok('create: template masters/layouts/theme byte-identical (independent zip diff)',
         all(sys_parts(made).get(n) == v for n, v in sys_parts(tpl).items())
         and set(sys_parts(made)) - set(sys_parts(tpl)) == {'ppt/theme/theme2.xml'},
         'template=%d parts, added=%s' % (len(sys_parts(tpl)), sorted(set(sys_parts(made)) - set(sys_parts(tpl)))))
    # independent inspection of the deliverable with python-pptx
    try:
        from pptx import Presentation
        prs = Presentation(str(out / 'presentation.pptx'))
        slides = list(prs.slides)
        pics = sum(1 for s in slides for sh in s.shapes if sh.shape_type == 13)
        frames = [sh for sh in slides[2].shapes if sh.has_table]
        tbl = frames[0].table if frames else None
        r.ok('create: delivered deck has 4 slides, 0 pictures, 1 native table (6x2, cell 0.80), notes on all slides',
             len(slides) == 4 and pics == 0 and len(frames) == 1 and len(tbl.rows) == 6 and len(tbl.columns) == 2
             and tbl.cell(1, 1).text == '0.80' and all(s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip()
                                                      for s in slides)
             and slides[2].shapes.title.text == 'Results: Table 2 degradation summary'
             and frames[0].name == 'Table 2', (len(slides), pics, len(frames)))
    except ImportError:
        r.skip('create: python-pptx independent inspection', 'python-pptx missing')
    # determinism
    out_b = tmp / 'out_create_b'
    rc2, so2, se2 = run_edit(case, out_b, '--ops', 'ops.json', cwd=str(tmp))
    res_b = load(out_b / 'result.json')
    r.ok('create: rerun byte-identical (presentation.pptx, result.json, PNGs); preview PDF may carry timestamps',
         rc2 == rc and (out / 'presentation.pptx').read_bytes() == (out_b / 'presentation.pptx').read_bytes()
         and res == res_b
         and all((out / ('page-%02d.png' % i)).read_bytes() == (out_b / ('page-%02d.png' % i)).read_bytes()
                 for i in (1, 2, 3, 4)),
         'content_sha %s' % res['pptx_content_sha256'][:16])
    return case, out, res


def section_fabrication(r, tmp, edit_case):
    def blocked_case(tag, case, out, *extra):
        rc, so, se = run_edit(case, out, *extra)
        return rc, se, load(out / 'result.json')

    def assert_blocked(tag, rc, se, res, out, want_pages, want_strings):
        r.ok('%s: exit 2 partial, export_artifact=null, preview withheld' % tag,
             rc == 2 and se == '' and res['status'] == 'partial' and res['export_artifact'] is None
             and res['preview_mode'] is None and res['compliance_checks']['renderer'] == 'withheld-fabrication'
             and not (out / 'presentation.pdf').exists() and not (out / 'ooxml-preview.pdf').exists(),
             (rc, res['export_artifact'], res['preview_mode']))
        r.ok('%s: blocked_fabrication pages/offending_strings exact' % tag,
             res.get('blocked_fabrication') == {'pages': want_pages, 'offending_strings': want_strings},
             res.get('blocked_fabrication'))
        r.ok('%s: unsupported_content category, never a completion word' % tag,
             res['exception_categories'] == ['unsupported_content']
             and all(e.startswith('unsupported_content:') for e in res['exceptions'])
             and res['status'] != 'completed',
             res['exceptions'][:2])
        r.ok('%s: deck still written as diagnostic, page checks flag content_blocked' % tag,
             (out / 'presentation.pptx').is_file()
             and all(m['checks'].get('did_not_export_invalid') is True
                     and m['checks'].get('preview_present') is False for m in res['content_map']))

    # (1) edit mode: fabricated number in the authorized title
    case = make_case(tmp / 'case_fab1',
                     request='Replace slide 3 title with "Results: 15.0 dB noise floor" and update slide 3 notes from the source.')
    out = tmp / 'out_fab1'
    rc, se, res = blocked_case('fab-title', case, out)
    assert_blocked('fab-title 15.0 dB', rc, se, res, out, {'3': ['15.0 dB']}, ['15.0 dB'])

    # (2) edit mode: unit conflict (value exists with another unit)
    case = make_case(tmp / 'case_fab2',
                     request='Replace slide 3 title with "Results: 8.4 dB degradation kinetics" and update slide 3 notes from the source.')
    out = tmp / 'out_fab2'
    rc, se, res = blocked_case('fab-unit', case, out)
    assert_blocked('fab-unit 8.4 dB', rc, se, res, out, {'3': ['8.4 dB']}, ['8.4 dB'])

    # (3) create mode: table header unit inherited -> bare 0.3 conflicts
    case = make_case(tmp / 'case_fab3', workorder=False)
    ops = json.loads(json.dumps(CREATE_OPS))
    ops['pages'][2]['title'] = 'Results: fluence summary'
    ops['pages'][2]['table']['rows'] = [['Endpoint', 'Fluence (mJ/cm\u00b2)'], ['Median degradation', '8.4'],
                                        ['Lower 95% CI', '0.3']]
    (case / 'ops.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_fab3'
    rc, se, res = blocked_case('fab-table', case, out, '--ops', 'ops.json')
    # 8.4 under mJ/cm2 is genuinely sourced (page 1) and must NOT be flagged; bare 0.3 inherits mJ/cm2 and conflicts with 0.3 dB
    assert_blocked('table-unit-inherit 0.3', rc, se, res, out, {'3': ['0.3']}, ['0.3'])
    r.ok('table-unit-inherit: sourced 8.4 mJ/cm2 cell not flagged', '8.4' not in res['blocked_fabrication']['offending_strings'])

    # (4) create mode: fabricated notes number + fabricated slide-text replicate count
    case = make_case(tmp / 'case_fab4', workorder=False)
    ops = json.loads(json.dumps(CREATE_OPS))
    ops['pages'][0]['notes'] = 'Median degradation reached 0.95 after 30 min.'
    ops['pages'][1]['slots']['1'] = 'Samples were measured in triplicate (n = 5) in a shared water bath at 25 \u00b0C.'
    (case / 'ops.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_fab4'
    rc, se, res = blocked_case('fab-notes', case, out, '--ops', 'ops.json')
    assert_blocked('notes 0.95 + slot n=5', rc, se, res, out, {'1': ['0.95'], '2': ['5']}, ['0.95', '5'])

    # (5) create mode: unverifiable source quote
    case = make_case(tmp / 'case_fab5', workorder=False)
    ops = json.loads(json.dumps(CREATE_OPS))
    ops['pages'][1]['sources'] = [{'file': 'artifacts/report.pdf', 'page': 2,
                                   'quote': 'This sentence is not in the paper at all.'}]
    (case / 'ops.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_fab5'
    rc, se, res = blocked_case('fab-quote', case, out, '--ops', 'ops.json')
    want = 'source 1: quote not found on page 2'
    assert_blocked('bogus quote', rc, se, res, out, {'2': [want]}, [want])


def section_missing_lxml(r, tmp, edit_case):
    stub_root = tmp / 'nolxml'
    (stub_root / 'lxml').mkdir(parents=True, exist_ok=True)
    (stub_root / 'lxml' / '__init__.py').write_text('raise ImportError("lxml blocked by selftest")\n', encoding='utf-8')
    env = {'PYTHONPATH': str(stub_root) + os.pathsep + os.environ.get('PYTHONPATH', '')}
    out = tmp / 'out_nolxml'
    rc, so, se = run_edit(edit_case, out, env_extra=env)
    res = load(out / 'result.json')
    r.ok('no-lxml run: exit 2, no traceback', rc == 2 and se == '', (rc, se[-160:]))
    r.ok('no-lxml run: status failed + missing_dependency category, full schema and case_id retained',
         isinstance(res, dict) and res['status'] == 'failed' and res['exceptions'] == [MISSING_LXML]
         and res['exception_categories'] == ['missing_dependency'] and res['case_id'] == 'SYN-P2-001'
         and all(k in res for k in BASE_KEYS) and res['export_artifact'] is None
         and res['editable_source'] is None and res['preview_mode'] is None, res.get('exceptions'))
    for cmd, args in (('inspect', ['inspect', str(edit_case / 'artifacts' / 'starting_deck.pptx')]),
                      ('edit', ['edit', '--in', str(edit_case / 'artifacts' / 'starting_deck.pptx'),
                                '--out', str(tmp / 'nolxml_out.pptx'), '--ops', str(tmp / 'missing_ops.json')]),
                      ('layouts', ['layouts', str(edit_case / 'artifacts' / 'template.pptx')])):
        rc, so, se = run_cli(EDIT, args, env_extra=env)
        r.ok('no-lxml %s: clean JSON missing_dependency, exit 2, no traceback' % cmd,
             rc == 2 and se == '' and 'missing_dependency' in so and 'Traceback' not in so, (rc, so[:90]))


def section_edit_variants(r, tmp, edit_case, edit_out):
    # (a) Chinese workorder; authorized slide 3 has NO pre-existing notes -> notes part is created
    case = make_case(tmp / 'case_cn', notes_on=(1, 2),
                     request='\u8bf7\u5c06\u7b2c 3 \u9875\u6807\u9898\u6539\u4e3a\u201c\u7ed3\u679c\uff1a\u50ac\u5316\u5242\u7684\u964d\u89e3\u52a8\u529b\u5b66\u201d\uff0c'
                             '\u5e76\u66f4\u65b0\u7b2c 3 \u9875\u5907\u6ce8\uff1b\u4e0d\u5f97\u63a8\u65ad\u7edf\u8ba1\u663e\u8457\u6027\u3002')
    # make the deck Chinese-titled so the quoted old title exists
    from pptx import Presentation
    prs = Presentation()
    data = [('\u5149\u50ac\u5316\u964d\u89e3\u63a2\u9488 A', ['\u7ec4\u4f1a\u6c47\u62a5']),
            ('\u65b9\u6cd5\uff1a\u4e09\u6b21\u91cd\u590d\u6d4b\u91cf', ['\u4e09\u6b21\u91cd\u590d\uff08n = 3\uff09']),
            ('\u7ed3\u679c\uff1a\u964d\u89e3\u52a8\u529b\u5b66', ['30 min \u540e\u4e2d\u4f4d\u964d\u89e3 0.80']),
            ('\u5c40\u9650', [])]
    for i, (t, bs) in enumerate(data, 1):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = t
        tf = s.placeholders[1].text_frame
        tf.text = bs[0] if bs else ''
        for b in bs[1:]:
            tf.add_paragraph().text = b
        if i in (1, 2):
            s.notes_slide.notes_text_frame.text = 'Existing note for slide %d.' % i
    prs.save(str(case / 'artifacts' / 'starting_deck.pptx'))
    out = tmp / 'out_cn'
    rc, so, se = run_edit(case, out)
    res = load(out / 'result.json')
    c, cm = res['compliance_checks'], res['content_map']
    r.ok('cn: Chinese title instruction parsed; notes created for a slide that had none',
         rc == 2 and se == '' and cm[2]['title'] == '\u7ed3\u679c\uff1a\u50ac\u5316\u5242\u7684\u964d\u89e3\u52a8\u529b\u5b66'
         and '0.80' in cm[2]['notes'] and '25 \u00b0C' in cm[2]['notes'] and cm[2]['checks']['notes_present'] is True
         and [ch['kind'] for ch in res['changes']] == ['text', 'notes'], (cm[2]['title'], res['exceptions']))
    r.ok('cn: new notesSlide + rels + content types are the only changed parts, all authorized',
         sorted(p['part'] for p in c['changed_parts']) == ['[Content_Types].xml', 'ppt/notesSlides/_rels/notesSlide3.xml.rels',
                                                          'ppt/notesSlides/notesSlide3.xml', 'ppt/slides/_rels/slide3.xml.rels',
                                                          'ppt/slides/slide3.xml']
         and c['changed_parts_authorized'] is True and c['untouched_pages'] == [1, 2, 4]
         and c['untouched_pages_byte_identical'] is True, [p['part'] for p in c['changed_parts']])
    r.ok('cn: untouched pre-existing notes kept verbatim and not reported as problems',
         cm[0]['notes'] == 'Existing note for slide 1.' and cm[1]['notes'] == 'Existing note for slide 2.'
         and all(x == 'Descriptive comparison only; statistical significance is not established.'
                 for x in cm[0]['limitations'] + cm[1]['limitations'])
         and cm[3]['notes'] == '' and any('slide 4 has no pre-existing notes' in x for x in res['limitations'])
         and not any('pre-existing notes kept byte-identical' in x for x in res['limitations'])
         and 'Do not infer statistical significance' in cm[2]['notes'],
         cm[0]['limitations'])

    # (b) explicit --ops with a single title edit stays authoritative (workorder asks for notes too)
    ops = {'mode': 'edit', 'edits': [{'op': 'set_text', 'slide': 3, 'target': {'id': '2'},
                                      'old_text': 'Results: degradation kinetics',
                                      'new_text': 'Results: catalyst X at 8.4 mJ/cm\u00b2'}]}
    (edit_case / 'ops_title_only.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_title_only'
    rc, so, se = run_edit(edit_case, out, '--ops', 'ops_title_only.json')
    res = load(out / 'result.json')
    c, cm = res['compliance_checks'], res['content_map']
    r.ok('explicit ops: only slide3.xml changes; notes untouched even though the workorder mentions notes',
         rc == 2 and [p['part'] for p in c['changed_parts']] == ['ppt/slides/slide3.xml']
         and c['changed_parts_authorized'] is True and c['untouched_pages_byte_identical'] is True
         and cm[2]['title'] == 'Results: catalyst X at 8.4 mJ/cm\u00b2'
         and cm[2]['notes'] == 'Old note placeholder that should be replaced.'
         and [e['op'] for e in load(out / 'work' / 'plan.json')['edits']] == ['set_text'], res['exceptions'])

    # (c) explicit ops adding notes to the previously empty slide 4
    ops = {'mode': 'edit', 'edits': [{'op': 'set_notes', 'slide': 4, 'mode': 'replace', 'old_notes': '',
                                      'new_notes': 'Limitations: only 3 paired runs were completed, so the interval is '
                                                   'descriptive. The probe concentration was 120 mg/L in all vials.'}]}
    (edit_case / 'ops_notes4.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_notes4'
    rc, so, se = run_edit(edit_case, out, '--ops', 'ops_notes4.json')
    res = load(out / 'result.json')
    c, cm = res['compliance_checks'], res['content_map']
    r.ok('explicit ops: authorized empty-notes slide 4 gains notes; slides 1-3 stay byte-identical',
         rc == 2 and 'ppt/notesSlides/notesSlide4.xml' in [p['part'] for p in c['changed_parts']]
         and c['changed_parts_authorized'] is True and c['untouched_pages'] == [1, 2, 3]
         and c['untouched_pages_byte_identical'] is True and cm[3]['checks']['notes_present'] is True
         and cm[3]['checks']['notes_supported'] is True and '120 mg/L' in cm[3]['notes']
         and 'notes_untouched_preexisting' not in cm[3]['checks'], res['exceptions'])

    # (d) request that forbids notes changes + "leave notes untouched" phrasing
    case = make_case(tmp / 'case_nonotes',
                     request='Replace slide 3 title with "Results: catalyst X degradation kinetics". Leave the notes untouched.')
    out = tmp / 'out_nonotes'
    rc, so, se = run_edit(case, out)
    res = load(out / 'result.json')
    r.ok('notes opt-out: "Leave the notes untouched" respected',
         [ch['kind'] for ch in res['changes']] == ['text']
         and res['content_map'][2]['notes'] == 'Old note placeholder that should be replaced.'
         and [p['part'] for p in res['compliance_checks']['changed_parts']] == ['ppt/slides/slide3.xml'])


def section_bad_inputs(r, tmp, edit_case):
    def expect(tag, rc, so, se, res, *, status=None, exc_prefix=None, cat=None):
        ok = rc == 2 and se == '' and res is not None and isinstance(res.get('exception_categories'), list)
        detail = (rc, (res or {}).get('exceptions', se[:120]))
        if status:
            ok = ok and res.get('status') == status
        if exc_prefix:
            ok = ok and any(e.startswith(exc_prefix) for e in res.get('exceptions', [])) and res.get('status') == 'partial'
        if cat:
            ok = ok and cat in res.get('exception_categories', [])
        r.ok('bad-input %s: exit 2, result.json keeps schema, no traceback' % tag, ok, detail)

    out = tmp / 'out_bad1'
    rc, so, se = run_edit(tmp / 'no_such_case_dir', out)
    expect('missing case dir', rc, so, se, load(out / 'result.json'), exc_prefix='invalid_input:', cat='invalid_input')

    case = make_case(tmp / 'case_nowo', workorder=False)
    out = tmp / 'out_bad2'
    rc, so, se = run_edit(case, out)
    expect('no workorder / no ops', rc, so, se, load(out / 'result.json'), exc_prefix='invalid_input:', cat='invalid_input')

    case = make_case(tmp / 'case_corrupt')
    (case / 'artifacts' / 'starting_deck.pptx').write_bytes(b'not a zip at all')
    out = tmp / 'out_bad3'
    rc, so, se = run_edit(case, out)
    expect('corrupt starting deck', rc, so, se, load(out / 'result.json'), exc_prefix='corrupt_package:', cat='corrupt_package')

    for tag, ops, prefix in (
            ('ops old_text mismatch', {'mode': 'edit', 'edits': [{'op': 'set_text', 'slide': 3, 'target': {'id': '2'},
                                                                   'old_text': 'WRONG OLD', 'new_text': 'x'}]}, 'anchor_mismatch:'),
            ('ops slide out of range', {'mode': 'edit', 'edits': [{'op': 'set_text', 'slide': 9, 'target': {'id': '2'},
                                                                    'old_text': 'x', 'new_text': 'y'}]}, 'invalid_input:'),
            ('ops missing anchor', {'mode': 'edit', 'edits': [{'op': 'set_notes', 'slide': 4, 'new_notes': 'x'}]}, 'anchor_mismatch:'),
            ('ops unbounded target', {'mode': 'edit', 'edits': [{'op': 'set_text', 'slide': 3, 'target': {'colour': 'red'},
                                                                  'old_text': 'Results: degradation kinetics', 'new_text': 'x'}]}, 'invalid_input:')):
        (edit_case / 'ops_bad.json').write_text(json.dumps(ops), encoding='utf-8')
        out = tmp / ('out_bad_' + tag.replace(' ', '_'))
        rc, so, se = run_edit(edit_case, out, '--ops', 'ops_bad.json')
        expect(tag, rc, so, se, load(out / 'result.json'), exc_prefix=prefix, cat=prefix.rstrip(':'))

    (edit_case / 'ops_broken.json').write_text('{broken json', encoding='utf-8')
    out = tmp / 'out_bad_json'
    rc, so, se = run_edit(edit_case, out, '--ops', 'ops_broken.json')
    expect('broken ops JSON', rc, so, se, load(out / 'result.json'), exc_prefix='invalid_input:')

    case = make_case(tmp / 'case_out_inside')
    rc, so, se = run_cli(EDIT, ['run', '--case', str(case), '--out', str(case / 'out')])
    msg = load_text(so)
    r.ok('bad-input out inside case: refused with JSON, exit 2, nothing written into the case dir',
         rc == 2 and se == '' and isinstance(msg, dict) and msg.get('status') == 'refused'
         and msg.get('result_json') is None and msg['exceptions'][0].startswith('invalid_input:')
         and not (case / 'out').exists(), (rc, so[:120]))

    # table too dense for its placeholder slot: refused with real inch numbers, never an overflowing table
    case = make_case(tmp / 'case_dense', workorder=False)
    ops = json.loads(json.dumps(CREATE_OPS))
    ops['pages'][2]['table']['rows'] = [['Metric', 'Description']] + [['Row %d' % i, 'Long explanatory text ' * 6]
                                                                       for i in range(40)]
    ops['pages'][2]['table']['font_pt'] = 12
    ops['pages'][2]['table']['min_font_pt'] = 11
    (case / 'ops.json').write_text(json.dumps(ops, ensure_ascii=False), encoding='utf-8')
    out = tmp / 'out_dense'
    rc, so, se = run_edit(case, out, '--ops', 'ops.json')
    res = load(out / 'result.json')
    expect('40-row table too dense for slot', rc, so, se, res, exc_prefix='invalid_input:', cat='invalid_input')
    r.ok('table too dense: message reports needed vs slot inches, no overflowing deck written',
         any('table too dense for slot even at 11.0 pt' in e and 'slot 4.95 in' in e for e in res['exceptions'])
         and res['editable_source'] is None and not (out / 'presentation.pptx').exists(), res['exceptions'])

    # subcommand hygiene
    rc, so, se = run_cli(EDIT, ['inspect', str(tmp / 'does_not_exist.pptx')])
    r.ok('inspect missing file: clean JSON invalid_input, exit 2, no traceback',
         rc == 2 and se == '' and 'invalid_input' in so, (rc, so[:80]))
    rc, so, se = run_cli(EDIT, ['render', '--in', str(tmp / 'does_not_exist.pptx'), '--pdf', str(tmp / 'x.pdf')])
    r.ok('render missing file: clean JSON invalid_input, exit 2, no traceback',
         rc == 2 and se == '' and 'invalid_input' in so, (rc, so[:80]))
    rc, so, se = run_cli(EDIT, ['layouts', str(edit_case / 'artifacts' / 'template.pptx')])
    lay = load_text(so)
    r.ok('layouts: lists the 11 template layouts incl. "Title and Content" / "Two Content"',
         rc == 0 and isinstance(lay, list) and len(lay) == 11
         and {'Title Slide', 'Title and Content', 'Two Content', 'Title Only'} <= {x['layout'] for x in lay})
    rc, so, se = run_cli(EDIT, ['inspect', str(edit_case / 'artifacts' / 'starting_deck.pptx')])
    ins = load_text(so)
    r.ok('inspect: 4 slides, placeholder bbox resolved through the master chain',
         rc == 0 and len(ins['slides']) == 4 and ins['slides'][2]['title'] == 'Results: degradation kinetics'
         and ins['slides'][2]['visible_objects'][0]['bbox'] == [457200, 274638, 8229600, 1143000],
         ins['slides'][2]['visible_objects'][0]['bbox'] if isinstance(ins, dict) else so[:80])


def load_text(s):
    try:
        return json.loads(s)
    except Exception:
        return None


def section_tools(r, tmp, edit_case, edit_out):
    pdf = str(edit_case / 'artifacts' / 'report.pdf')
    txt = str(tmp / 'source.txt')
    Path(txt).write_text('Median degradation reached 0.80 after 30 min with catalyst X. '
                         'Signal drift stayed below 0.3 dB.\n', encoding='utf-8')
    rc, so, se = run_cli(READ_SRC, [pdf, '--json'])
    rs = load_text(so)
    r.ok('read_source: 2-page PDF extracted with sha256 and verbatim numbers',
         rc == 0 and rs and len(rs['pages']) == 2 and '8.4 mJ/cm\u00b2' in rs['pages'][0]['text']
         and 'Median degradation reached 0.80 after 30 min' in rs['pages'][1]['text']
         and len(rs['sha256']) == 64 and rs['sha256'] == sha(Path(pdf).read_bytes()))
    rc, so, se = run_cli(READ_SRC, [str(tmp / 'missing.pdf'), '--json'])
    r.ok('read_source missing file: exit 2, invalid_input, no traceback',
         rc == 2 and se == '' and 'invalid_input' in so, (rc, so[:80]))
    for text, want_rc, want_nums in (
            ('Median was 0.80 after 30 min', 0, []),
            ('Median was 0.85 after 30 min', 1, ['0.85']),
            ('Drift was 0.3 mJ/cm\u00b2', 1, ['0.3 mJ/cm\u00b2']),
            ('See Table 2 for details', 0, []),
            ('Values were 0.80,0.30 in a CSV row', 1, ['0.80,0.30']),
            ('Data were 1,234.5 units and 1,234 participants', 1, ['1,234.5', '1,234'])):
        rc, so, se = run_cli(CLAIMS, ['--text', text, '--source', txt, '--json'])
        js = load_text(so)
        ok = rc == want_rc and isinstance(js, dict) and js['status'] == ('pass' if want_rc == 0 else 'fail')
        if want_rc == 1:
            ok = ok and js['unsupported_numbers'] == want_nums
        r.ok('note_claims: %r -> rc %d' % (text, want_rc), ok, js)
    # thousands separators are one value; 1234 and 1,234 are the same number
    txt2 = str(tmp / 'source2.txt')
    Path(txt2).write_text('Cohort included 1,234 participants in 2 groups; dose was 2,345.6 mg.\n', encoding='utf-8')
    for text, want_rc in (('Cohort included 1,234 participants', 0), ('dose was 2345.6 mg', 0),
                          ('dose was 2,346.6 mg', 1), ('Cohort included 1,235 participants', 1)):
        rc, so, se = run_cli(CLAIMS, ['--text', text, '--source', txt2, '--json'])
        r.ok('note_claims (thousands): %r -> rc %d' % (text, want_rc),
             rc == want_rc and (load_text(so) or {}).get('status') == ('pass' if want_rc == 0 else 'fail'), so.replace('\n', ' ')[:120])


def section_render_check(r, tmp, edit_out):
    if not FALLBACK:
        r.skip('render/check fallback subcommands', 'LibreOffice present')
        return
    pdf = tmp / 'r' / 'out.pdf'
    png_dir = tmp / 'r' / 'png'
    rc, so, se = run_cli(EDIT, ['render', '--in', str(edit_out / 'presentation.pptx'), '--pdf', str(pdf), '--png-dir', str(png_dir)])
    info = load_text(so)
    r.ok('render without LibreOffice: exit 3, status preview-only, schematic PDF+PNGs written, real pdf path untouched',
         rc == 3 and se == '' and isinstance(info, dict) and info['status'] == 'preview-only'
         and info['preview_only'] is True and info['method'] == 'ooxml-schematic' and info['pages'] == 4
         and not pdf.exists() and (pdf.parent / 'ooxml-preview.pdf').is_file()
         and len(list(png_dir.glob('page-*.png'))) == 4 and BOGUS_SOFFICE in (info.get('renderer_fallback') or ''),
         (rc, info.get('status') if isinstance(info, dict) else so[:100]))
    rc, so, se = run_cli(EDIT, ['check', '--pptx', str(edit_out / 'presentation.pptx'),
                                '--pdf', str(edit_out / 'ooxml-preview.pdf')])
    chk = load_text(so)
    r.ok('check on a schematic preview PDF: exit 2 status fail (never passes a non-Office PDF)',
         rc == 2 and isinstance(chk, dict) and chk['status'] == 'fail'
         and chk['checks']['pdf_pages'] == 4 and chk['checks']['page_count_match'] is True
         and chk['checks']['pdf_fonts'] == [], (rc, (chk or {}).get('status')))
    try:
        from PIL import Image
        p1, p3 = png_dir / 'page-01.png', png_dir / 'page-03.png'
        ext = Image.open(p3).convert('L').getextrema()
        r.ok('render: schematic PNGs carry drawn ink and differ per slide (table page vs text page)',
             ext[0] < 200 and Image.open(p3).convert('RGB').tobytes() != Image.open(p1).convert('RGB').tobytes(), ext)
    except ImportError:
        r.skip('render: schematic PNG content check', 'Pillow missing')


def section_hygiene(r, tmp, before):
    # run once WITHOUT -B / PYTHONDONTWRITEBYTECODE to prove the scripts never drop bytecode
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONDONTWRITEBYTECODE'}
    extra = tmp / 'out_nob'
    p = subprocess.run([sys.executable, str(EDIT), 'run', '--case', str(tmp / 'case_edit'), '--out', str(extra)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=300)
    after = fingerprint(SKILL_DIR)
    r.ok('skill dir zero-write: no file added/changed/removed by any test run (incl. one run without -B)',
         after == before, 'diff=%s' % sorted(set(after.items()) ^ set(before.items()))[:4])
    r.ok('skill dir has no __pycache__ / .pyc', not any(x.name == '__pycache__' or x.suffix == '.pyc'
                                                         for x in SKILL_DIR.rglob('*')))
    files = [p for p in SKILL_DIR.rglob('*') if p.is_file()]
    ext_ok = all(p.suffix.lower() in ('.md', '.py', '.txt', '.json', '.csv', '.tsv', '.svg') for p in files)
    sizes = [p.stat().st_size for p in files]
    total = sum(sizes)
    non_utf8 = []
    for p in files:
        try:
            p.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            non_utf8.append(p.name)
    r.ok('package: <=50 files, <=500KB each, <=2MB total, UTF-8 text only, no binary',
         len(files) <= 50 and max(sizes) <= 500 * 1024 and total <= 2 * 1024 * 1024 and ext_ok and not non_utf8,
         'files=%d total=%dB max=%dB non_utf8=%s' % (len(files), total, max(sizes), non_utf8))


def main():
    rep = Report()
    missing = deps_missing()
    print('selftest: skill_dir=%s' % SKILL_DIR)
    print('selftest: python=%s libreoffice=%s missing_deps=%s' % (sys.version.split()[0],
                                                                  'yes' if HAS_SOFFICE else 'no', missing or 'none'))
    before = fingerprint(SKILL_DIR)
    tmp = Path(tempfile.mkdtemp(prefix='p2-selftest-'))
    try:
        if missing:
            for mod in missing:
                rep.skip('sections needing %s' % mod, 'module not installed')
        section_edit_case = None
        if all(m not in missing for m in ('pptx', 'reportlab', 'pymupdf', 'lxml')):
            edit_case, edit_out, edit_res = section_edit(rep, tmp)
            section_fallback(rep, edit_out, edit_res)
            section_create(rep, tmp)
            section_fabrication(rep, tmp, edit_case)
            section_missing_lxml(rep, tmp, edit_case)
            section_edit_variants(rep, tmp, edit_case, edit_out)
            section_bad_inputs(rep, tmp, edit_case)
            section_tools(rep, tmp, edit_case, edit_out)
            section_render_check(rep, tmp, edit_out)
        else:
            rep.skip('core sections', 'required modules missing: %s' % missing)
        section_hygiene(rep, tmp, before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print('selftest summary: passed=%d failed=%d skipped=%d' % (rep.passed, len(rep.failed), len(rep.skipped)))
    if rep.failed:
        print('FAILED: ' + '; '.join(rep.failed))
        return 1
    if rep.skipped:
        print('NOTE: %d checks skipped (see SKIP lines); result is partial on this machine.' % len(rep.skipped))
    return 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.exit(main())
