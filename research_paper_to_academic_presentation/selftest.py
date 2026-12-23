#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py - local regression for the paper-to-academic-deck skill.

Everything is built inside a tempfile directory: synthetic paper PDFs (English,
Chinese, grid-table, supplementary/blank-page variants), a renamed-layout
template PPTX, workorders and plans.  Nothing is written into the skill
directory; the skill tree is hashed before and after and must be unchanged.

  python selftest.py            # standard-library runner; fixtures need PyMuPDF + python-pptx
  PYTHONDONTWRITEBYTECODE=1 python selftest.py

Exit code 0 = every check passed, 1 = at least one failed.  When PyMuPDF /
python-pptx are not installed the dependency-free groups (OOXML structure,
action titles / ghost deck, text fit, contract mapping, evidence map, replay
compare, version record, sidecars) still run and the fixture groups are printed
as SKIPPED; the exit code is then based on the dependency-free checks.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(ROOT, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
PAPER_PPT = os.path.join(SCRIPTS, 'paper_ppt.py')
RENDER = os.path.join(SCRIPTS, 'render.py')
TO_JSON = os.path.join(SCRIPTS, 'deck_to_json.py')
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
SECS = 300
RESULTS = []
SKIPPED = []


def check(name, cond, detail=''):
    ok = bool(cond)
    RESULTS.append((name, ok, detail))
    print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  :: ' + str(detail)[:220]))
    return ok


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def tree_snapshot(root):
    out = {}
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for fn in sorted(files):
            p = os.path.join(d, fn)
            out[os.path.relpath(p, root).replace('\\', '/')] = sha256(p)
    return out


def run(args, cwd=None, env=None, timeout=240):
    p = subprocess.run([sys.executable] + args, cwd=cwd, env=env or ENV,
                       capture_output=True, text=True, timeout=timeout)
    return p


def build(work, pdf, tpl, wo, out, case_id='case', plan=None, extra=(), env=None):
    args = [PAPER_PPT, '--pdf', pdf, '--template', tpl, '--workorder', wo,
            '--outdir', out, '--case-id', case_id, '--workdir', os.path.join(work, 'scratch')]
    if plan:
        args += ['--plan', plan]
    p = run(args + list(extra), cwd=work, env=env)
    rj = os.path.join(out, 'result.json')
    result = json.load(open(rj, encoding='utf-8')) if os.path.exists(rj) else {}
    return p, result


def codes(result):
    return sorted({e.get('code') for e in result.get('exceptions', []) if isinstance(e, dict)})


def notice_codes(result):
    return sorted({e.get('code') for e in result.get('notices', []) if isinstance(e, dict)})


# --------------------------------------------------------------------------- fixtures

EN_P1 = [
    ('Visible-Light Photocatalytic Removal of Methylene Blue on Nitrogen-Doped ZnO Films', 13),
    ('Abstract', 11),
    ('We ask whether nitrogen doping improves the removal of methylene blue under', 10),
    ('visible light. Removal efficiency was measured for eight runs at one lamp power.', 10),
    ('1 Introduction', 12),
    ('This study asks whether nitrogen-doped ZnO removes more methylene blue than', 10),
    ('undoped ZnO under visible light at 25 C.', 10),
    ('2 Methods', 12),
    ('Films were tested under a 450 nm LED at 0.72 W. Illumination lasted 60 min per', 10),
    ('run and removal efficiency was measured by absorbance at 664 nm.', 10),
]
EN_TABLE = ['71.6 %', '68.2 %', '74.1 %', '69.5 %', '73.0 %', '70.4 %', '72.2 %', '68.8 %']
EN_P2_HEAD = [
    ('3 Results', 12),
    ('Nitrogen-doped ZnO reached a removal efficiency of 71.6 % after 60 min, whereas', 10),
    ('undoped ZnO reached 48.3 % under the same lamp.', 10),
    ('Table 1. Removal efficiency of each run after 60 min under visible light', 10),
    ('Run Removal', 10),
] + [('Run %d %s' % (i, v), 10) for i, v in enumerate(EN_TABLE, 1)]
EN_P2_TAIL = [('Figure 1. Removal of methylene blue over time for doped and undoped ZnO', 10)]


def en_pdf(path, extra_page=None, blank_page=False):
    import pymupdf as fitz
    doc = fitz.open()
    y = 70
    page = doc.new_page(width=595, height=842)
    for i, (t, size) in enumerate(EN_P1):
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
        y += 28 if i == 0 else 17
    page = doc.new_page(width=595, height=842)
    y = 70
    for t, size in EN_P2_HEAD:
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
        y += 17
    y += 6
    for t, size in EN_P2_TAIL:
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
    # a simple drawn bar chart right under the figure caption (crop source)
    chart_top = y + 10
    page.draw_rect(fitz.Rect(60, chart_top, 280, chart_top + 80), color=(0, 0, 0), width=0.8)
    page.draw_rect(fitz.Rect(85, chart_top + 20, 105, chart_top + 78), color=None, fill=(0.2, 0.4, 0.8))
    page.draw_rect(fitz.Rect(150, chart_top + 45, 170, chart_top + 78), color=None, fill=(0.5, 0.5, 0.5))
    y = chart_top + 96
    for t, size in [('4 Limitations', 12),
                    ('The measurements cover a single dye concentration and one lamp power.', 10),
                    ('Long-term stability of the films was not tested.', 10)]:
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
        y += 17
    if extra_page:
        page = doc.new_page(width=595, height=842)
        y = 70
        for t in extra_page:
            page.insert_text((50, y), t, fontname='helv', fontsize=10.5)
            y += 20
    if blank_page:
        doc.new_page(width=595, height=842)
    doc.save(path)
    doc.close()
    return {'fig_bbox': [55, round(chart_top - 4, 1), 290, round(chart_top + 84, 1)]}


ZH_PAGES = [
    ['氮掺杂氧化锌薄膜可见光催化降解亚甲基蓝研究', '摘要',
     '本文研究氮掺杂是否提升可见光下亚甲基蓝的去除率。', '1 引言',
     '本研究要回答的问题是在可见光下氮掺杂氧化锌是否比未掺杂样品去除更多亚甲基蓝。', '2 方法',
     '样品在 450 nm 光源下测试，光源功率为 0.72 W，每次照射 60 min，用吸光度测定去除率。'],
    ['3 结果', '氮掺杂样品在 60 min 后的去除率为 71.6 %，未掺杂样品为 48.3 %。',
     '表 1 各样品 60 min 后的去除率', '样品 去除率', '样品 S1 71.6 %', '样品 S2 68.2 %',
     '样品 S3 74.1 %', '样品 S4 69.5 %', '图 1 氮掺杂与未掺杂样品的去除率对比', '4 局限',
     '本研究只覆盖单一染料浓度与单一光源功率，未测试长期稳定性。'],
]


def zh_pdf(path):
    import pymupdf as fitz
    doc = fitz.open()
    for lines in ZH_PAGES:
        page = doc.new_page(width=595, height=842)
        y = 70
        for i, t in enumerate(lines):
            page.insert_text((50, y), t, fontname='china-s', fontsize=14 if i == 0 else 10.5)
            y += 30 if i == 0 else 22
    doc.save(path)
    doc.close()


GRID_ROWS = [['Loading', 'Conversion'], ['2 wt %', '41.2 %'], ['5 wt %', '62.8 %'], ['10 wt %', '78.5 %']]


def grid_pdf(path):
    import pymupdf as fitz
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 70
    for t, size in [('Grid Table Study of Catalyst Loading', 13), ('Abstract', 11),
                    ('We ask whether catalyst loading changes the conversion of ethanol at 250 C.', 10),
                    ('1 Introduction', 12),
                    ('This study asks whether catalyst loading changes ethanol conversion.', 10),
                    ('2 Methods', 12),
                    ('Each run used a fixed bed at 250 C and measured conversion after 30 min.', 10),
                    ('3 Results', 12),
                    ('Conversion rose from 41.2 % to 78.5 % as loading increased from 2 wt % to 10 wt %.', 10),
                    ('Table 1. Conversion of ethanol for each catalyst loading', 10)]:
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
        y += 26 if size > 12 else 17
    y += 4
    x0, colw, rh = 60, 150, 20
    for ri, row in enumerate(GRID_ROWS):
        for ci, cell in enumerate(row):
            cx, cy = x0 + ci * colw, y + ri * rh
            page.draw_rect(fitz.Rect(cx, cy, cx + colw, cy + rh), color=(0, 0, 0), width=0.8)
            page.insert_text((cx + 5, cy + 14), cell, fontname='helv', fontsize=10)
    y += len(GRID_ROWS) * rh + 26
    for t, size in [('Figure 1. Conversion versus catalyst loading', 10), ('4 Limitations', 12),
                    ('Only one temperature and one catalyst batch were tested.', 10)]:
        page.insert_text((50, y), t, fontname='helv', fontsize=size)
        y += 17
    doc.save(path)
    doc.close()


def template_pptx(path):
    from pptx import Presentation
    prs = Presentation()
    names = {'Title Slide': 'Cover X1', 'Title and Content': 'Body X2', 'Section Header': 'Divider X3',
             'Two Content': 'Duo X4', 'Comparison': 'Versus X5', 'Title Only': 'Head Only X6',
             'Blank': 'Empty X7', 'Content with Caption': 'Cap X8', 'Picture with Caption': 'Pic X9'}
    for lay in prs.slide_layouts:
        if lay.name in names:
            lay.name = names[lay.name]
    prs.save(path)


def write_json(path, obj):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    return path


def workorder(path, **kw):
    wo = {'case_id': 'syn-case-001', 'language': 'en', 'slide_count': 5, 'total_seconds': SECS,
          'audience': 'lab meeting', 'role_order': ['opening', 'method', 'result', 'result', 'limit'],
          'request': 'Do not infer significance; keep values as printed.',
          'target_template': 'template.pptx',
          'output_contract': {'deck_file': {'type': 'path', 'value': 'presentation.pptx'},
                              'export_pdf': {'type': 'path', 'value': 'presentation.pdf'},
                              'page_count': 0}}
    wo.update(kw)
    return write_json(path, wo)


def plan_base(fig_bbox):
    return {'language': 'en', 'total_seconds': SECS, 'slides': [
        {'title': 'Visible-Light ZnO Photocatalysis of Methylene Blue', 'subtitle': 'Lab meeting - 5 min',
         'bullets': ['Nitrogen-doped vs undoped ZnO films'],
         'sources': [{'quote': 'We ask whether nitrogen doping improves the removal of methylene blue under visible light.', 'page': 1}],
         'seconds': 40, 'notes': 'Open with the comparison.'},
        {'title': 'Methods: LED tests at 0.72 W', 'bullets': ['450 nm LED at 0.72 W', '60 min per run', 'absorbance at 664 nm'],
         'sources': [{'quote': 'Films were tested under a 450 nm LED at 0.72 W.', 'page': 1}], 'seconds': 50},
        {'title': 'Table 1: Removal efficiency of each run', 'label': 'Table 1',
         'table': {'label': 'Table 1', 'title': 'Removal efficiency of each run after 60 min under visible light',
                   'header': ['Run', 'Removal'], 'rows': [['Run %d' % i, v] for i, v in enumerate(EN_TABLE, 1)]},
         'sources': [{'quote': 'Removal efficiency of each run after 60 min under visible light', 'page': 2}], 'seconds': 80},
        {'title': 'Figure 1: Removal over time',
         'figure_crop': {'page': 2, 'bbox': fig_bbox,
                         'caption': 'Figure 1. Removal of methylene blue over time for doped and undoped ZnO',
                         'kind': 'experimental'},
         'bullets': ['Real crop taken from page 2'],
         'sources': [{'quote': 'Removal of methylene blue over time for doped and undoped ZnO', 'page': 2}], 'seconds': 60},
        {'title': 'Limitations', 'bullets': ['One dye concentration, one lamp power', 'Long-term stability not tested'],
         'sources': [{'quote': 'Long-term stability of the films was not tested.', 'page': 2}], 'seconds': 70},
    ]}


# --------------------------------------------------------------------------- test groups

MINI_CT = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
           '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
           'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
           '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.'
           'openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
           '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.'
           'openxmlformats-officedocument.presentationml.slide+xml"/></Types>')
MINI_RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" Type="x" Target="ppt/presentation.xml"/></Relationships>')
MINI_PRES = ('<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
             '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>')
MINI_PRELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="x" Target="slides/slide1.xml"/></Relationships>')
MINI_SLIDE = ('<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
              'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>'
              '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
              '<p:grpSpPr/><p:sp><p:nvSpPr><p:cNvPr id="2" name="t"/><p:cNvSpPr/><p:nvPr/>'
              '</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
              '</p:spTree></p:cSld></p:sld>')


def min_ooxml(path, mutate=None, extra=None):
    import zipfile
    parts = {'[Content_Types].xml': MINI_CT, '_rels/.rels': MINI_RELS,
             'ppt/presentation.xml': MINI_PRES, 'ppt/_rels/presentation.xml.rels': MINI_PRELS,
             'ppt/slides/slide1.xml': MINI_SLIDE}
    if extra:
        parts.update(extra)
    if mutate:
        mutate(parts)
    with zipfile.ZipFile(path, 'w') as z:
        for n, v in parts.items():
            z.writestr(n, v)
    return path


def t_pure(tmp):
    """Dependency-free checks: OOXML structure, action titles / ghost deck, text
    fit, contract mapping, evidence map, replay comparison, version record and
    sidecar writing.  These run even when PyMuPDF / python-pptx are absent."""
    import deck_check
    import deck_build
    import paper_ppt

    d = os.path.join(tmp, 'pure')
    os.makedirs(d)

    # --- OOXML structural validator on a minimal hand-built package
    ok = min_ooxml(os.path.join(d, 'ok.pptx'))
    rep = deck_build.validate_ooxml(ok)
    check('pure.ooxml-valid-package', rep.get('ok') is True and rep.get('slide_count') == 1
          and all(rep.get('checks', {}).values()) and len(rep.get('checks', {})) == 8, rep)
    p = min_ooxml(os.path.join(d, 'dup.pptx'),
                  mutate=lambda ps: ps.__setitem__('ppt/slides/slide1.xml',
                                                   MINI_SLIDE.replace('id="2"', 'id="1"')))
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-duplicate-shape-id', 'SHAPE_ID_DUPLICATE' in rc, rc)
    p = min_ooxml(os.path.join(d, 'rel.pptx'),
                  mutate=lambda ps: ps.__setitem__(
                      'ppt/_rels/presentation.xml.rels',
                      MINI_PRELS.replace('slides/slide1.xml', 'slides/slide9.xml')))
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-missing-rel-target', 'REL_TARGET_MISSING' in rc, rc)
    p = min_ooxml(os.path.join(d, 'ct.pptx'), extra={'ppt/media/x.jpg': 'x'})
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-missing-content-type', 'CONTENT_TYPE_MISSING' in rc, rc)
    p = min_ooxml(os.path.join(d, 'xml.pptx'), extra={'ppt/bad.xml': '<bad'})
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-unparsable-xml', 'XML_UNPARSABLE' in rc, rc)
    p = min_ooxml(os.path.join(d, 'req.pptx'),
                  mutate=lambda ps: ps.pop('ppt/presentation.xml'))
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-required-part', 'REQUIRED_PART_MISSING' in rc, rc)
    p = os.path.join(d, 'garbage.pptx')
    open(p, 'wb').write(b'not a zip')
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-not-a-zip', 'ZIP_UNREADABLE' in rc, rc)
    # two slides in the wrong sldIdLst order -> order error (rides on the r:id attr fix)
    pres2 = MINI_PRES.replace('<p:sldId id="256" r:id="rId1"/>',
                              '<p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId1"/>')
    prels2 = MINI_PRELS.replace('</Relationships>',
                                '<Relationship Id="rId2" Type="x" Target="slides/slide2.xml"/>'
                                '</Relationships>')
    ct2 = MINI_CT.replace('</Types>', '<Override PartName="/ppt/slides/slide2.xml" '
                          'ContentType="application/vnd.openxmlformats-officedocument.'
                          'presentationml.slide+xml"/></Types>')
    p = min_ooxml(os.path.join(d, 'order.pptx'), extra={'ppt/slides/slide2.xml': MINI_SLIDE},
                  mutate=lambda ps: ps.update({'[Content_Types].xml': ct2,
                                               'ppt/presentation.xml': pres2,
                                               'ppt/_rels/presentation.xml.rels': prels2}))
    rc = [e['code'] for e in deck_build.validate_ooxml(p)['errors']]
    check('pure.ooxml-sldid-order', 'SLDID_ORDER' in rc, rc)

    # --- action title / ghost deck
    topics = ['Methods', 'Results', 'Discussion', 'Limitations', 'Conclusions', '引言', '方法',
              'Table 1', 'Figure 2']
    check('pure.action-title-topic-labels',
          all(deck_check.classify_title(t)['kind'] == 'topic' and
              deck_check.classify_title(t)['action_title'] is False for t in topics),
          [(t, deck_check.classify_title(t)['kind']) for t in topics])
    check('pure.action-title-topic-prefix',
          deck_check.classify_title('Methods: LED tests at 0.72 W')['kind'] == 'topic_prefixed',
          deck_check.classify_title('Methods: LED tests at 0.72 W'))
    check('pure.action-title-evidence-label',
          deck_check.classify_title('Table 1: Removal efficiency of each run')['kind']
          == 'evidence_label' and deck_check.classify_title('图 1 去除率对比')['kind']
          == 'evidence_label')
    check('pure.action-title-claim',
          deck_check.classify_title('Nitrogen-doped ZnO reached 71.6 % after 60 min.')['action_title']
          is True and deck_check.classify_title('Still water samples were tested at 25 C.')['action_title']
          is True)
    check('pure.action-title-opening-nominal',
          deck_check.classify_title('Visible-Light ZnO Photocatalysis of Methylene Blue', 'opening')
          ['kind'] == 'nominal')
    good_titles = [
        {'slide': 1, 'role': 'opening',
         'title': 'Visible-Light Photocatalytic Removal of Methylene Blue on ZnO Films'},
        {'slide': 2, 'role': 'findings',
         'title': 'Films were tested under a 450 nm LED at 0.72 W.'},
        {'slide': 3, 'role': 'result_table',
         'title': 'Table 1: Removal efficiency of each run after 60 min'},
        {'slide': 4, 'role': 'figure',
         'title': 'Figure 1: Removal of methylene blue over time'},
        {'slide': 5, 'role': 'closing',
         'title': 'The measurements cover a single dye concentration and one lamp power.'}]
    gd = deck_check.ghost_deck(good_titles)
    check('pure.ghost-deck-good-story', gd['story_ok'] is True and gd['strict_ok'] is True
          and gd['topic_titles'] == [] and gd['counts']['action'] == 2
          and gd['counts']['evidence_label'] == 2, deck_check.summary(gd))
    bad = deck_check.ghost_deck([{'slide': 1, 'title': 'Introduction'},
                                 {'slide': 2, 'title': 'Methods'},
                                 {'slide': 3, 'title': 'Results'},
                                 {'slide': 4, 'title': 'Conclusions'}])
    check('pure.ghost-deck-topic-fails', bad['story_ok'] is False
          and len(bad['topic_titles']) == 4 and bad['checks']['no_topic_titles'] is False,
          deck_check.summary(bad))
    weak = deck_check.ghost_deck([{'slide': 1, 'title': 'Methods: LED tests at 0.72 W'},
                                  {'slide': 2, 'title': 'Films reached 71.6 % after 60 min.'}])
    check('pure.ghost-deck-prefixed-weak', weak['story_ok'] is True and weak['strict_ok'] is False
          and len(weak['weak_titles']) == 1, deck_check.summary(weak))

    # --- text fit / split
    r = deck_build.fit_size_report(['Short claim.'], 3000000, 1000000, 22, 12, bullet=True)
    check('pure.fit-fits-at-max', r['fit_action'] == 'fits' and r['size'] == 22
          and r['overflow'] is False, r)
    r = deck_build.fit_size_report(['A sentence that wraps across a few lines here'],
                                   1500000, 900000, 22, 12, bullet=True)
    check('pure.fit-shrinks-not-below-floor',
          r['fit_action'].startswith('shrunk_to_') and 12 <= r['size'] < 22
          and r['overflow'] is False and r['estimated_lines'] >= 1, r)
    r = deck_build.fit_size_report(['A moderately long sentence ' * 20], 600000, 200000,
                                   22, 12, bullet=True)
    check('pure.fit-overflow-at-floor',
          r['fit_action'] == 'overflow_at_min_pt_needs_split' and r['size'] == 12
          and r['overflow'] is True, r)
    chunks = deck_build.split_text_chunks(['A sentence that wraps across a few lines here ' * 3] * 6,
                                          1500000, 900000, 22, 12, bullet=True)
    check('pure.split-text-chunks', len(chunks) > 1
          and sum(len(c) for c in chunks) == 6, [len(c) for c in chunks])
    spill = {'slides': [{'title': 'Claim', 'bullets': ['A moderately long sentence ' * 12] * 8,
                         'seconds': 40, 'sources': [{'quote': 'q', 'page': 1}]}]}
    sp = deck_build.split_overflow_specs(spill, 1000000, 400000, 4)
    check('pure.plan-overflow-split', len(sp['plan']['slides']) > 1
          and sp['split_count'] == len(sp['plan']['slides']) - 1
          and sum(s.get('seconds', 0) for s in sp['plan']['slides']) == 40
          and sp['events'][0]['fit_action'].startswith('split_into_'), sp['events'])
    sp0 = deck_build.split_overflow_specs(spill, 1000000, 400000, 1)
    check('pure.plan-overflow-no-spare', len(sp0['plan']['slides']) == 1 and sp0['split_count'] == 0
          and sp0['events'][0]['fit_action'] == 'overflow_at_min_pt_needs_split', sp0['events'])

    # --- output_contract: aliases, literal, required field
    c = paper_ppt.parse_output_contract({'output_contract': {
        'slides': {'type': 'path', 'value': 'talk.pptx'}, 'page_count': 3,
        'evidence': 'evidence_map', 'run_status': 'status'}})
    check('pure.contract-parse-forms',
          c['slides']['filename'] == 'talk.pptx' and c['page_count']['literal'] == 3
          and c['evidence']['alias'] == 'evidence_map' and c['run_status']['alias'] == 'status', c)
    c2 = paper_ppt.parse_output_contract({'output_contract': 'deck.pptx'})
    check('pure.contract-string-filename', c2['editable_source']['filename'] == 'deck.pptx', c2)
    try:
        paper_ppt.validate_contract_required(
            paper_ppt.parse_output_contract({'output_contract': {
                'mystery': {'type': 'metric', 'required': True}}}))
        bad_req = None
    except paper_ppt.ContractError as e:
        bad_req = e
    check('pure.contract-required-unmapped', bad_req is not None
          and bad_req.fields == ['mystery'] and 'mystery' in str(bad_req), bad_req)
    try:
        paper_ppt.validate_contract_required(
            paper_ppt.parse_output_contract({'output_contract': {'deck_file': 'talk.pptx'}}),
            {'output_contract_required': ['absent_field']})
        bad_req2 = None
    except paper_ppt.ContractError as e:
        bad_req2 = e
    check('pure.contract-required-workorder-list', bad_req2 is not None
          and bad_req2.fields == ['absent_field'], bad_req2)
    check('pure.contract-required-mapped-ok',
          paper_ppt.validate_contract_required(
              paper_ppt.parse_output_contract({'output_contract': {
                  'deck_file': 'talk.pptx', 'page_count': 0,
                  'note': {'type': 'string', 'value': 'x', 'required': True}}})) ==
          ['note'])
    res = {'status': 'done', 'editable_source': 'talk.pptx', 'export_artifact': '',
           'content_map': [{'slide': 1}], 'limitations': []}
    cr = paper_ppt.apply_contract(res, paper_ppt.parse_output_contract({'output_contract': {
        'deck_file': 'talk.pptx', 'page_count': 0, 'evidence': 'evidence_map',
        'run_status': 'status'}}), 'c1', 'talk.pptx')
    check('pure.contract-apply-report',
          res['deck_file'] == 'talk.pptx' and res['page_count'] == 0
          and res['evidence'] == [{'slide': 1}] and res['run_status'] == 'done'
          and set(cr['filled']) == {'deck_file', 'page_count', 'evidence', 'run_status'}
          and cr['unfilled'] == [], cr)
    res2 = {'status': 'done', 'content_map': [], 'limitations': []}
    cr2 = paper_ppt.apply_contract(
        res2, paper_ppt.parse_output_contract({'output_contract': {'mystery': 'free text value'}}),
        'c1', '')
    check('pure.contract-unmapped-optional', cr2['unfilled'] == ['mystery']
          and res2['mystery'] == '' and any('mystery' in x for x in res2['limitations']),
          (cr2, res2.get('limitations')))
    check('pure.completion-word',
          paper_ppt.completion_word({'success_status': 'done'}) == 'done'
          and paper_ppt.completion_word({'request': 'report status ok on completion'}) == 'ok'
          and paper_ppt.completion_word({}) == 'success')

    # --- early partial skeleton, evidence map, replay compare, version record
    sk = paper_ppt.early_partial_payload('case-x')
    check('pure.early-partial-skeleton',
          sk['status'] == 'partial' and sk['stage'] == 'started' and sk['case_id'] == 'case-x'
          and sk['content_map'] == [] and 'limitations' in sk, sk)
    cmap = [{'slide': 1, 'role': 'findings', 'table_label': 'Table 1', 'claims': [
        {'claim': 'a', 'source_page': 1, 'quote': 'q1', 'quote_on_cited_page': True},
        {'claim': 'b', 'source_page': 2, 'quote': 'q2', 'quote_on_cited_page': False,
         'found_on_page': 1}]},
        {'slide': 2, 'role': 'closing', 'claims': []}]
    ev = paper_ppt.build_evidence_map(cmap)
    check('pure.evidence-map-statuses',
          ev['summary'] == {'points': 2, 'verified': 1, 'unverified': 1, 'all_verified': False}
          and ev['entries'][0]['status'] == 'verified'
          and ev['entries'][1]['status'] == 'unverified'
          and ev['entries'][1]['found_on_page'] == 1
          and ev['entries'][0]['verbatim_quote'] == 'q1'
          and ev['entries'][0]['figure_or_table'] == 'Table 1', ev['summary'])
    a = {'status': 'success', 'editable_source_sha256': 'h', 'content_map': [],
         'runtime': {'time': 't1'}, 'elapsed_seconds': 1.0, 'verify': {'ok': True}}
    b = {'status': 'success', 'editable_source_sha256': 'h', 'content_map': [],
         'runtime': {'time': 't2'}, 'elapsed_seconds': 2.0}
    check('pure.replay-compare-ignores-timing', paper_ppt.replay_compare(a, b)['ok'] is True,
          paper_ppt.replay_compare(a, b))
    b2 = dict(b, content_map=[{'slide': 9}])
    rc = paper_ppt.replay_compare(a, b2)
    check('pure.replay-compare-detects-mismatch', rc['ok'] is False
          and 'content_map' in rc['mismatches'], rc['mismatches'])
    f1, f2, f3 = (os.path.join(d, n) for n in ('in.pdf', 'in.pptx', 'in.json'))
    for f in (f1, f2, f3):
        open(f, 'w', encoding='utf-8').write('x')
    vr = paper_ppt.build_version_record(f1, f2, f3, 'deadbeef')
    check('pure.version-record',
          vr['skill_version'].startswith('R8') and vr['deck_sha256'] == 'deadbeef'
          and vr['inputs']['pdf']['sha256'] == sha256(f1)
          and len(vr['scripts_sha256'].get('paper_ppt.py', '')) == 64
          and len(vr['scripts_sha256'].get('deck_check.py', '')) == 64, vr)

    # --- sidecar files
    sdir = os.path.join(d, 'side')
    os.makedirs(sdir)
    res = {'content_map': [{'slide': 1}], 'deck_check': {'story_ok': True, 'topic_titles': []},
           'evidence_map': [{'slide': 1, 'status': 'verified'}],
           'evidence_map_summary': {'points': 1, 'verified': 1}}
    written = paper_ppt.write_sidecars(sdir, res)
    dc = json.load(open(os.path.join(sdir, 'deck_check.json'), encoding='utf-8')) \
        if os.path.exists(os.path.join(sdir, 'deck_check.json')) else {}
    em = json.load(open(os.path.join(sdir, 'evidence_map.json'), encoding='utf-8')) \
        if os.path.exists(os.path.join(sdir, 'evidence_map.json')) else {}
    check('pure.sidecars-written', written == ['deck_check.json', 'evidence_map.json']
          and dc.get('story_ok') is True and em.get('entries', [{}])[0].get('status') == 'verified'
          and em.get('summary', {}).get('points') == 1, (written, dc, em))
    sdir2 = os.path.join(d, 'side_empty')
    os.makedirs(sdir2)
    check('pure.sidecars-skipped-without-map',
          paper_ppt.write_sidecars(sdir2, {'content_map': []}) == []
          and os.listdir(sdir2) == [], os.listdir(sdir2))


def t_auto_en(tmp):
    d = os.path.join(tmp, 'en')
    os.makedirs(d)
    pdf, tpl, wo = os.path.join(d, 'paper.pdf'), os.path.join(d, 'template.pptx'), os.path.join(d, 'case.json')
    meta = en_pdf(pdf)
    template_pptx(tpl)
    workorder(wo)
    out = os.path.join(d, 'out')
    p, r = build(d, pdf, tpl, wo, out, case_id='syn-case-001')
    check('en.exit0', p.returncode == 0, p.stderr[-300:] or p.stdout[-300:])
    check('en.status-success', r.get('status') == 'success', codes(r))
    check('en.no-exceptions', r.get('exceptions') == [], r.get('exceptions'))
    check('en.no-notices', r.get('notices') == [], r.get('notices'))
    cc = r.get('compliance_checks') or {}
    cm = r.get('content_map') or []
    check('en.5-slides', cc.get('slide_count') == 5 and cc.get('slide_count_ok') is True, cc.get('slide_count'))
    secs = cc.get('seconds') or []
    check('en.seconds-sum-300', sum(secs) == SECS and all(isinstance(s, int) and s >= 10 for s in secs), secs)
    check('en.notes-all', cc.get('notes_on_all_slides') is True, cc.get('notes_on_all_slides'))
    check('en.roles', [m['role'] for m in cm] == ['opening', 'findings', 'result_table', 'figure', 'closing'],
          [m['role'] for m in cm])
    check('en.every-quote-on-cited-page', all(m['checks']['quote_on_cited_page'] for m in cm)
          and all(c['quote_on_cited_page'] for m in cm for c in m['claims']))
    check('en.source-pages', [m['sources'][0]['page'] for m in cm] == [1, 1, 2, 2, 2],
          [m['sources'][0]['page'] for m in cm])
    check('en.claims-are-printed-sentences',
          cm[1]['claims'][0]['claim'].startswith('Films were tested under a 450 nm LED')
          and cm[4]['claims'][0]['claim'].startswith('The measurements cover a single dye'),
          [m['claims'][0]['claim'][:50] for m in cm])
    tb = cm[2]
    check('en.table-header', tb.get('table_header') == ['Run', 'Removal'], tb.get('table_header'))
    check('en.table-8-rows-verbatim', tb.get('table_rows') == [['Run %d' % i, v] for i, v in enumerate(EN_TABLE, 1)]
          and tb['checks'].get('table_cells_verified') is True, tb.get('table_rows'))
    check('en.table-quote-verbatim-caption',
          tb['claims'][0]['quote'] == 'Removal efficiency of each run after 60 min under visible light',
          tb['claims'][0]['quote'])
    check('en.native-table-1', cc.get('native_tables') == 1 and tb.get('table_pair_method') == 'pair_rows',
          (cc.get('native_tables'), tb.get('table_pair_method')))
    check('en.figure-number', cm[3].get('figure_label') == 'Figure 1'
          and cm[3]['claims'][0].get('figure_number') == 'Figure 1' and cm[3].get('figure_page') is None,
          (cm[3].get('figure_label'), cm[3]['claims'][0].get('figure_number')))
    check('en.template-identical', cc.get('template_parts_identical') is True and cc.get('template_parts_diff') == [],
          cc.get('template_parts_diff'))
    check('en.template-added-only-theme2', cc.get('template_added_parts') == ['ppt/theme/theme2.xml'],
          cc.get('template_added_parts'))
    check('en.renamed-layouts-used', set(cc.get('layouts_used') or []) <= {'Cover X1', 'Body X2', 'Head Only X6', 'Divider X3', 'Duo X4'}
          and all(str(n).endswith(('X1', 'X2', 'X6', 'X3', 'X4')) for n in (cc.get('layouts_used') or [])),
          cc.get('layouts_used'))
    check('en.template-sha', r['template']['sha256'] == sha256(tpl) and r['source_pdf']['sha256'] == sha256(pdf))
    check('en.contract-fields', r.get('deck_file') == 'presentation.pptx' and r.get('export_pdf') == ''
          and r.get('page_count') == 0 and r.get('editable_source') == 'presentation.pptx',
          (r.get('deck_file'), r.get('export_pdf'), r.get('page_count')))
    h = r.get('editable_source_sha256', '')
    check('en.content-hash', len(h) == 64 and all(c in '0123456789abcdef' for c in h), h)
    check('en.no-temp-path-leak', tmp.replace('\\', '/') not in json.dumps(r, ensure_ascii=False)
          and tmp not in json.dumps(r, ensure_ascii=False))
    raw = open(os.path.join(out, 'result.json'), encoding='utf-8').read()
    check('en.no-abs-temp-in-raw-result', tmp not in raw)
    # R8: OOXML structure, ghost deck, evidence map, fit report, sidecars, version record
    oo = r.get('ooxml_check') or {}
    check('en.ooxml-ok', oo.get('ok') is True and all((oo.get('checks') or {}).values())
          and len(oo.get('checks') or {}) == 8 and cc.get('ooxml_ok') is True
          and cc.get('ooxml_errors') == 0, oo)
    dc = r.get('deck_check') or {}
    check('en.deck-check-ghost-story', dc.get('story_ok') is True and dc.get('strict_ok') is True
          and dc.get('topic_titles') == [] and (dc.get('counts') or {}).get('evidence_label') == 2
          and cc.get('deck_ghost_story_ok') is True, dc.get('summary') or dc.get('counts'))
    ev = r.get('evidence_map') or []
    total_claims = sum(len(m.get('claims') or []) for m in cm)
    check('en.evidence-map-all-verified',
          len(ev) == total_claims and (r.get('evidence_map_summary') or {}).get('all_verified') is True
          and (r.get('evidence_map_summary') or {}).get('points') == total_claims
          and all(e.get('status') == 'verified' and e.get('source_page') and e.get('quote')
                  for e in ev), (len(ev), total_claims, r.get('evidence_map_summary')))
    check('en.fit-actions-recorded',
          all(m.get('fit_action') and isinstance(m.get('fit'), dict) for m in cm)
          and len(cc.get('fit_actions') or []) == len(cm)
          and cc.get('fit_overflow_slides') == [], [m.get('fit_action') for m in cm])
    dc_file = os.path.join(out, 'deck_check.json')
    ev_file = os.path.join(out, 'evidence_map.json')
    check('en.sidecar-files',
          os.path.isfile(dc_file) and os.path.isfile(ev_file)
          and json.load(open(dc_file, encoding='utf-8')).get('story_ok') is True
          and json.load(open(ev_file, encoding='utf-8')).get('summary', {}).get('points') == total_claims,
          sorted(os.listdir(out)))
    vr = r.get('version_record') or {}
    check('en.version-record',
          vr.get('skill_version', '').startswith('R8')
          and vr.get('deck_sha256') == r.get('editable_source_sha256')
          and len((vr.get('scripts_sha256') or {}).get('deck_check.py', '')) == 64
          and (vr.get('inputs') or {}).get('pdf', {}).get('sha256') == sha256(pdf), vr)
    return d, pdf, tpl, wo, out, meta, r


def t_auto_zh(tmp):
    d = os.path.join(tmp, 'zh')
    os.makedirs(d)
    pdf, tpl, wo = os.path.join(d, 'paper.pdf'), os.path.join(d, 'template.pptx'), os.path.join(d, 'case.json')
    zh_pdf(pdf)
    template_pptx(tpl)
    workorder(wo, case_id='syn-case-zh', language='zh', slide_count=4, total_seconds=240,
              role_order=['opening', 'method', 'result', 'limit'],
              output_contract={'deck_file': '汇报幻灯片.pptx', 'export_pdf': '汇报.pdf', 'final_status': 'done'},
              success_status='done')
    out = os.path.join(d, 'out')
    p, r = build(d, pdf, tpl, wo, out, case_id='syn-case-zh')
    check('zh.exit0', p.returncode == 0, p.stderr[-300:])
    check('zh.status-done', r.get('status') == 'done', (r.get('status'), codes(r)))
    check('zh.contract-filename', r.get('editable_source') == '汇报幻灯片.pptx'
          and os.path.isfile(os.path.join(out, '汇报幻灯片.pptx')), r.get('editable_source'))
    check('zh.contract-values', r.get('final_status') == 'done' and r.get('export_pdf') == '', r.get('final_status'))
    cm = r.get('content_map') or []
    check('zh.4-slides-240s', len(cm) == 4 and sum(m['seconds'] for m in cm) == 240 and
          r['compliance_checks']['seconds_total'] == 240, [m['seconds'] for m in cm])
    tb = cm[2]
    check('zh.table-label-kept', tb.get('table_label') == '表 1' and tb.get('table_header') == ['样品', '去除率'],
          (tb.get('table_label'), tb.get('table_header')))
    check('zh.table-rows', tb.get('table_rows') == [['样品 S%d' % i, v] for i, v in enumerate(EN_TABLE[:4], 1)]
          and tb['checks'].get('table_cells_verified') is True, tb.get('table_rows'))
    pj = run([TO_JSON, os.path.join(out, '汇报幻灯片.pptx'), '--result', os.path.join(out, 'result.json')])
    try:
        deck = json.loads(pj.stdout)
    except Exception:
        deck = {}
    notes = [s.get('notes', '') for s in deck.get('slides', [])]
    check('zh.deck-to-json', pj.returncode == 0 and deck.get('slide_count') == 4 and deck.get('result_status') == 'done',
          pj.stdout[:200] or pj.stderr[:200])
    check('zh.chinese-notes', all(n.startswith('讲解（') and '来源：第 ' in n for n in notes), notes[:1])
    check('zh.ooxml-and-ghost-deck',
          (r.get('ooxml_check') or {}).get('ok') is True
          and (r.get('deck_check') or {}).get('story_ok') is True
          and (r.get('deck_check') or {}).get('counts', {}).get('evidence_label') == 1,
          ((r.get('ooxml_check') or {}).get('ok'), (r.get('deck_check') or {}).get('counts')))
    return d, out


def t_render(tmp, en_out):
    so = shutil.which('soffice') or shutil.which('libreoffice')
    if so:
        print('SKIP render-without-LibreOffice checks: soffice found at %s' % so)
        return
    before = set(os.listdir(en_out))
    with open(os.path.join(en_out, 'result.json'), encoding='utf-8') as f:
        pre = json.load(f)
    p = run([RENDER, '--pptx', os.path.join(en_out, 'presentation.pptx'), '--outdir', en_out,
             '--png-dir', os.path.join(en_out, 'png')], cwd=en_out)
    after = set(os.listdir(en_out))
    r = json.load(open(os.path.join(en_out, 'result.json'), encoding='utf-8'))
    rj = json.load(open(os.path.join(en_out, 'render.json'), encoding='utf-8'))
    check('render.exit1-no-soffice', p.returncode == 1, (p.returncode, p.stdout[:200]))
    check('render.render-json', rj.get('backend') == 'render_unavailable' and 'soffice' in str(rj.get('error')), rj)
    check('render.status-partial', pre.get('status') == 'success' and r.get('status') == 'partial',
          (pre.get('status'), r.get('status')))
    check('render.export-empty', r.get('export_artifact') == '' and 'RENDER_UNAVAILABLE' in codes(r), codes(r))
    check('render.no-pdf-no-png', not any(f.endswith(('.pdf', '.png')) for f in after)
          and not os.path.exists(os.path.join(en_out, 'png')), sorted(after))
    check('render.limitation-honest', any(str(x).startswith('PDF/PNG previews unavailable') for x in r.get('limitations', [])),
          r.get('limitations'))
    check('render.no-pdf-claims', not r['compliance_checks'].get('pdf_pages')
          and r['content_map'][0]['checks'].get('preview_present') is None, r['content_map'][0]['checks'])
    check('render.output-untouched-except-json', after - before == {'render.json'}, sorted(after - before))
    # missing deck still exits non-zero with a machine-readable line
    md = os.path.join(tmp, 'render_missing')
    pm = run([RENDER, '--pptx', os.path.join(tmp, 'nope.pptx'), '--outdir', md], cwd=tmp)
    try:
        line = json.loads(pm.stdout.strip().splitlines()[-1])
    except Exception:
        line = {}
    check('render.missing-deck-exit1', pm.returncode == 1 and line.get('backend') == 'render_unavailable', pm.stdout[:200])


def t_deck_to_json(tmp, en_out):
    p = run([TO_JSON, os.path.join(en_out, 'presentation.pptx'), '--result', os.path.join(en_out, 'result.json')],
            cwd=tmp)
    deck = json.loads(p.stdout) if p.returncode == 0 else {}
    slides = deck.get('slides', [])
    check('tojson.exit0', p.returncode == 0 and deck.get('slide_count') == 5, p.stderr[:200])
    check('tojson.notes-on-all', len(slides) == 5 and all(s.get('notes', '').strip() for s in slides))
    table_shapes = [sh for sh in slides[2].get('shapes', []) if sh.get('table')] if len(slides) > 2 else []
    check('tojson.native-table-readback', len(table_shapes) == 1 and len(table_shapes[0]['table']) == 9
          and table_shapes[0]['table'][1] == ['Run 1', '71.6 %'], table_shapes[:1])
    check('tojson.result-status', deck.get('result_status') == 'success', deck.get('result_status'))
    pb = run([TO_JSON, os.path.join(tmp, 'missing.pptx')], cwd=tmp)
    try:
        err = json.loads(pb.stdout)
    except Exception:
        err = {}
    check('tojson.bad-file-graceful', pb.returncode == 1 and err.get('error') == 'DECK_UNREADABLE', pb.stdout[:160])
    # standalone ghost-deck CLI (--check-deck alias)
    ck = run([PAPER_PPT, 'check-deck', '--pptx', os.path.join(en_out, 'presentation.pptx'),
              '--result', os.path.join(en_out, 'result.json'),
              '--out', os.path.join(tmp, 'deck_check_cli.json')], cwd=tmp)
    try:
        ck_json = json.loads(ck.stdout.strip().splitlines()[-1])
    except Exception:
        ck_json = {}
    check('checkdeck.cli-ok', ck.returncode == 0 and ck_json.get('status') == 'success'
          and (ck_json.get('deck_check') or {}).get('story_ok') is True
          and os.path.isfile(os.path.join(tmp, 'deck_check_cli.json')), ck.stdout[:200])
    ck2 = run([PAPER_PPT, '--check-deck', '--pptx', os.path.join(tmp, 'nope.pptx')], cwd=tmp)
    try:
        ck2_json = json.loads(ck2.stdout.strip().splitlines()[-1])
    except Exception:
        ck2_json = {}
    check('checkdeck.cli-missing-deck', ck2.returncode == 1
          and ck2_json.get('code') == 'DECK_UNREADABLE', ck2.stdout[:160])


def t_determinism(tmp, d, pdf, tpl, wo, out, r1):
    out2 = os.path.join(d, 'out2')
    p2, r2 = build(d, pdf, tpl, wo, out2, case_id='syn-case-001')
    check('det.rerun-exit0', p2.returncode == 0 and r2.get('status') == 'success', codes(r2))
    check('det.content-hash-equal', r1.get('editable_source_sha256') and
          r1.get('editable_source_sha256') == r2.get('editable_source_sha256'),
          (r1.get('editable_source_sha256'), r2.get('editable_source_sha256')))
    import zipfile

    def parts(p):
        with zipfile.ZipFile(p) as z:
            return {n: hashlib.sha256(z.read(n)).hexdigest() for n in sorted(z.namelist())}
    a, b = parts(os.path.join(out, 'presentation.pptx')), parts(os.path.join(out2, 'presentation.pptx'))
    check('det.all-parts-identical', a == b, [k for k in a if a[k] != b.get(k)])
    x, y = dict(r1), dict(r2)
    for k in ('elapsed_seconds', 'runtime', 'source_pdf', 'template'):
        x.pop(k, None)
        y.pop(k, None)
    check('det.result-equal-except-runtime', x == y,
          [k for k in x if x.get(k) != y.get(k)])
    check('det.result-only-time-keys-vary', r1['runtime'].pop('time', None) is not None
          and r2['runtime'].pop('time', None) is not None and r1['runtime'] == r2['runtime'], r1['runtime'])


def t_plan(tmp, meta):
    d = os.path.join(tmp, 'plan')
    os.makedirs(d)
    pdf, tpl, wo = os.path.join(tmp, 'en', 'paper.pdf'), os.path.join(tmp, 'en', 'template.pptx'), os.path.join(tmp, 'en', 'case.json')

    def go(name, mutate=None, wo_path=None, extra=()):
        plan = plan_base(meta['fig_bbox'])
        if mutate:
            mutate(plan)
        pp = write_json(os.path.join(d, 'plan_%s.json' % name), plan)
        out = os.path.join(d, 'out_' + name)
        p, r = build(d, pdf, tpl, wo_path or wo, out, case_id='plan-' + name, plan=pp,
                     extra=extra)
        return p, r, out

    p, r, out = go('good')
    check('plan.exit0', p.returncode == 0, p.stderr[-300:])
    check('plan.status-success', r.get('status') == 'success' and r.get('exceptions') == [],
          (r.get('status'), codes(r)))
    cm = r.get('content_map') or []
    check('plan.roles', [m['role'] for m in cm] == ['opening', 'findings', 'result_table', 'figure', 'closing'],
          [m['role'] for m in cm])
    check('plan.seconds-verbatim', [m['seconds'] for m in cm] == [40, 50, 80, 60, 70]
          and r['compliance_checks']['seconds_total'] == SECS, [m['seconds'] for m in cm])
    check('plan.picture-and-table', r['compliance_checks']['pictures'] == 1
          and r['compliance_checks']['native_tables'] == 1, r['compliance_checks'])
    check('plan.figure-kind', cm[3].get('figure_kind') == 'experimental' and cm[3].get('figure_page') == 2, cm[3].get('figure_kind'))
    check('plan.sources-on-all', all(m['sources'] and m['checks']['quote_on_cited_page'] for m in cm)
          and [m['sources'][0]['page'] for m in cm] == [1, 1, 2, 2, 2], [m['sources'][0]['page'] for m in cm])
    check('plan.table-cells-verified', cm[2]['checks'].get('table_cells_verified') is True
          and len(cm[2].get('table_rows', [])) == 8)
    plan_json_text = json.dumps(r, ensure_ascii=False)
    check('plan.no-overflow-flags', not r['compliance_checks']['text_overflow'] and not r['compliance_checks']['overflow'],
          (r['compliance_checks']['text_overflow'], r['compliance_checks']['overflow']))
    check('plan.template-identical', r['compliance_checks']['template_parts_identical'] is True)
    check('plan.ooxml-ok', (r.get('ooxml_check') or {}).get('ok') is True
          and r['compliance_checks'].get('ooxml_ok') is True, r.get('ooxml_check'))
    dc = r.get('deck_check') or {}
    check('plan.topic-titles-flagged',
          dc.get('story_ok') is False and any(t.get('title') == 'Limitations'
                                              for t in (dc.get('topic_titles') or []))
          and any(t.get('title', '').startswith('Methods:') for t in (dc.get('weak_titles') or []))
          and 'TOPIC_TITLE' in notice_codes(r),
          (dc.get('topic_titles'), dc.get('weak_titles'), notice_codes(r)))
    check('plan.evidence-map-all-verified',
          (r.get('evidence_map_summary') or {}).get('points') == 5
          and (r.get('evidence_map_summary') or {}).get('all_verified') is True,
          r.get('evidence_map_summary'))
    check('plan.fit-actions-recorded',
          all(m.get('fit_action') for m in cm)
          and r['compliance_checks'].get('fit_overflow_slides') == [],
          [m.get('fit_action') for m in cm])
    # --strict-titles turns the topic titles into an exception (default stays success)
    p, r_strict, _ = go('strict', extra=['--strict-titles'])
    check('plan.strict-titles-rejected', p.returncode == 0 and r_strict.get('status') == 'partial'
          and 'TITLE_NOT_ACTION' in codes(r_strict), codes(r_strict))
    # --verify replays the same inputs and compares deterministic outputs
    p, r_ver, _ = go('verify', extra=['--verify'])
    check('plan.verify-replay-ok', p.returncode == 0 and r_ver.get('status') == 'success'
          and (r_ver.get('verify') or {}).get('ok') is True
          and (r_ver.get('verify') or {}).get('mismatches') == []
          and (r_ver.get('verify') or {}).get('replay_sha256') == r_ver.get('editable_source_sha256'),
          r_ver.get('verify'))
    # geometry: lead-in bullets above the picture, caption below it, all inside the body box
    from pptx import Presentation
    prs = Presentation(os.path.join(out, 'presentation.pptx'))
    s4 = list(prs.slides)[3]
    pics = [sh for sh in s4.shapes if 'PICTURE' in str(sh.shape_type)]
    boxes = [sh for sh in s4.shapes if sh.has_text_frame and sh.text_frame.text.strip() and str(sh.shape_type).startswith('TEXT_BOX')]
    boxes.sort(key=lambda sh: sh.top)
    ok = len(pics) == 1 and len(boxes) == 2 and boxes[0].top + boxes[0].height <= pics[0].top \
        and pics[0].top + pics[0].height <= boxes[1].top and boxes[1].top + boxes[1].height <= prs.slide_height
    check('plan.figure-layout-no-overlap', ok, [(b.top, b.height) for b in boxes] + [(pics[0].top, pics[0].height)] if pics else 'no picture')
    # keep the rejected-page and caption checks readable in evidence
    check('plan.no-temp-path-in-result', tmp not in plan_json_text)

    def mutate_quote(pl):
        pl['slides'][1]['sources'] = [{'quote': 'Long-term stability of the films was not tested.', 'page': 1}]
    p, r, _ = go('badquote', mutate_quote)
    c = r['content_map'][1]['claims'][0]
    check('plan.wrong-page-quote', r['status'] == 'partial' and 'QUOTE_NOT_ON_CITED_PAGE' in codes(r)
          and c['quote_on_cited_page'] is False and c.get('found_on_page') == 2 and r['content_map'][1]['sources'][0]['quote_on_cited_page'] is False,
          (codes(r), c.get('found_on_page')))

    def mutate_cell(pl):
        pl['slides'][2]['table']['rows'][0][1] = '79.9 %'
    p, r, _ = go('badcell', mutate_cell)
    rv = r['content_map'][2]['claims'][0].get('rows_verified')
    check('plan.fabricated-cell', r['status'] == 'partial' and 'TABLE_VALUE_NOT_ON_CITED_PAGE' in codes(r)
          and rv[0] is False and all(rv[1:]) and r['content_map'][2]['checks']['table_cells_verified'] is False, (codes(r), rv))

    def mutate_sig(pl):
        pl['slides'][4]['bullets'] = ['Long-term stability was not tested', 'Doping significantly improves removal.']
    p, r, _ = go('sig', mutate_sig)
    check('plan.significance-blocked-even-after-not-bullet', r['status'] == 'partial'
          and 'SIGNIFICANCE_NOT_IN_SOURCE' in codes(r), codes(r))

    def mutate_causal(pl):
        pl['slides'][1]['bullets'] = ['This treatment caused a 30 % drop and proves the mechanism.']
    p, r, _ = go('causal', mutate_causal)
    causal = [e for e in r.get('exceptions', []) if e.get('code') == 'SIGNIFICANCE_NOT_IN_SOURCE']
    check('plan.causal-words-blocked', r['status'] == 'partial' and len(causal) == 2
          and codes(r) == ['SIGNIFICANCE_NOT_IN_SOURCE']
          and any('caused?' in e['detail'] for e in causal)
          and any('proves?' in e['detail'] for e in causal), r.get('exceptions'))

    def mutate_nosrc(pl):
        pl['slides'][3].pop('sources')
    p, r, _ = go('nosrc', mutate_nosrc)
    check('plan.missing-sources', r['status'] == 'partial' and 'NO_SOURCE_CLAIM' in codes(r)
          and r['content_map'][3]['sources'] == [], (codes(r), r['content_map'][3]['sources']))

    def mutate_crop(pl):
        pl['slides'][3]['figure_crop']['bbox'] = [900, 900, 950, 950]
    p, r, _ = go('badcrop', mutate_crop)
    check('plan.bad-crop', r['status'] == 'partial' and codes(r) == ['FIGURE_CROP_FAILED']
          and r['compliance_checks']['pictures'] == 0, (codes(r), r['compliance_checks']['pictures']))

    def mutate_short(pl):
        for s in pl['slides']:
            s['seconds'] = 20
    p, r, _ = go('secshort', mutate_short)
    secs = [m['seconds'] for m in r['content_map']]
    check('plan.short-seconds-rescaled', r['status'] == 'success' and secs == [60] * 5
          and r['compliance_checks']['seconds_total'] == SECS, (r['status'], secs, codes(r)))

    def mutate_over(pl):
        pl['slides'][0]['seconds'] = 400
        for s in pl['slides'][1:]:
            s.pop('seconds')
    p, r, _ = go('secover', mutate_over)
    secs = [m['seconds'] for m in r['content_map']]
    check('plan.over-seconds-no-negative', r['status'] == 'success' and sum(secs) == SECS and all(s >= 0 for s in secs)
          and r['compliance_checks']['seconds_total'] == SECS and 'SECONDS_TOTAL' not in codes(r), (secs, codes(r)))

    # --- overflow policy: shrink to floor -> flag; split only when a slide slot is free
    def mutate_overflow(pl):
        pl['slides'][1]['bullets'] = [
            ('Long sentence about film removal at 450 nm under visible light ' * 4)[:150]] * 12
    p, r, _ = go('overflow', mutate_overflow)
    check('plan.overflow-at-floor-flagged',
          p.returncode == 0 and r.get('status') == 'partial'
          and 'TEXT_OVERFLOW_AT_MIN_PT' in codes(r)
          and 2 in (r['compliance_checks'].get('fit_overflow_slides') or [])
          and r['content_map'][1]['fit_action'] == 'overflow_at_min_pt_needs_split',
          (codes(r), r['compliance_checks'].get('fit_overflow_slides'),
           r['content_map'][1].get('fit_action')))
    wo6 = workorder(os.path.join(d, 'wo6.json'), slide_count=6)
    p, r, _ = go('overflow_split', mutate_overflow, wo_path=wo6)
    splits = [e for e in (r.get('split_events') or []) if e.get('split_into', 1) > 1]
    check('plan.overflow-split-uses-free-slot',
          p.returncode == 0 and r.get('status') == 'success' and len(r.get('content_map') or []) == 6
          and splits and splits[0].get('fit_action') == 'split_into_2'
          and 'SLIDE_SPLIT_FOR_FIT' in notice_codes(r)
          and r['compliance_checks'].get('slide_count_ok') is True
          and r['compliance_checks'].get('seconds_total') == SECS,
          (r.get('status'), len(r.get('content_map') or []), codes(r),
           r.get('split_events'), notice_codes(r)))


def t_failures(tmp):
    d = os.path.join(tmp, 'fail')
    os.makedirs(d)
    good_pdf = os.path.join(tmp, 'en', 'paper.pdf')
    good_tpl = os.path.join(tmp, 'en', 'template.pptx')
    good_wo = os.path.join(tmp, 'en', 'case.json')
    empty = os.path.join(d, 'empty.pdf')
    open(empty, 'wb').close()
    garbage = os.path.join(d, 'garbage.pdf')
    with open(garbage, 'wb') as f:
        f.write(b'this is not a pdf at all')
    enc = os.path.join(d, 'enc.pdf')
    import pymupdf as fitz
    doc = fitz.open(good_pdf)
    doc.save(enc, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw='owner', user_pw='user')
    doc.close()
    bad_wo = os.path.join(d, 'bad.json')
    with open(bad_wo, 'w', encoding='utf-8') as f:
        f.write('{not json')

    p, r = build(d, good_pdf, good_tpl, os.path.join(d, 'nope.json'), os.path.join(d, 'o1'), case_id='C1')
    check('fail.missing-workorder', p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r)
          and r.get('case_id') == 'C1', (p.returncode, codes(r)))
    p, r = build(d, good_pdf, good_tpl, bad_wo, os.path.join(d, 'o2'), case_id='C2')
    check('fail.broken-workorder', p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r), codes(r))
    out3 = os.path.join(d, 'o3')
    p, r = build(d, good_pdf, os.path.join(d, 'nope.pptx'), good_wo, out3, case_id='C3')
    files3 = sorted(os.listdir(out3))
    check('fail.missing-template', p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r)
          and files3 == ['result.json'], files3)
    check('fail.contract-fields-still-present', r.get('deck_file') == '' and r.get('export_pdf') == ''
          and r.get('page_count') == 0 and r.get('editable_source') == '' and r.get('editable_source_sha256') == ''
          and r.get('case_id') == 'C3', {k: r.get(k) for k in ('deck_file', 'export_pdf', 'page_count', 'editable_source')})
    for name, pdf in (('empty-pdf', empty), ('garbage-pdf', garbage)):
        out = os.path.join(d, 'o_' + name)
        p, r = build(d, pdf, good_tpl, good_wo, out, case_id='C-' + name)
        check('fail.' + name, p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r)
              and sorted(os.listdir(out)) == ['result.json'], (p.returncode, codes(r)))
    out = os.path.join(d, 'o_enc')
    p, r = build(d, enc, good_tpl, good_wo, out, case_id='C-enc')
    check('fail.encrypted-pdf', p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r)
          and 'encrypted' in r['exceptions'][0]['detail'].lower(), r.get('exceptions'))
    badplan = os.path.join(d, 'badplan.json')
    with open(badplan, 'w', encoding='utf-8') as f:
        f.write('{not json')
    emptyplan = write_json(os.path.join(d, 'emptyplan.json'), {'slides': []})
    noslides = write_json(os.path.join(d, 'noslides.json'), {'case_id': 'x'})
    for name, pl in (('bad-plan-json', badplan), ('empty-plan', emptyplan), ('plan-without-slides', noslides)):
        out = os.path.join(d, 'o_' + name)
        p, r = build(d, good_pdf, good_tpl, good_wo, out, case_id='C-' + name, plan=pl)
        check('fail.' + name, p.returncode == 1 and r.get('status') == 'failed' and 'RUN_FAILED' in codes(r)
              and sorted(os.listdir(out)) == ['result.json'], (p.returncode, codes(r), sorted(os.listdir(out))))
    # --case reads the Harness case_id on the success path
    casef = write_json(os.path.join(d, 'case.json'), {'case_id': 'harness-77', 'task': {'case_id': 'inner'}})
    out = os.path.join(d, 'o_case')
    p, r = build(d, good_pdf, good_tpl, good_wo, out, case_id='fallback', extra=['--case', casef])
    check('case-id-from-case-file', p.returncode == 0 and r.get('case_id') == 'harness-77' and r.get('status') == 'success',
          (p.returncode, r.get('case_id')))
    # missing dependencies: shadow modules on PYTHONPATH that raise ImportError
    shadow = os.path.join(d, 'shadow')
    os.makedirs(shadow)
    for m in ('pymupdf', 'fitz', 'pptx', 'PIL', 'lxml'):
        with open(os.path.join(shadow, m + '.py'), 'w', encoding='utf-8') as f:
            f.write('raise ImportError("simulated missing package")\n')
    out = os.path.join(d, 'o_nodeps')
    env = dict(ENV, PYTHONPATH=shadow + os.pathsep + ENV.get('PYTHONPATH', ''))
    p, r = build(d, good_pdf, good_tpl, good_wo, out, case_id='ND1', env=env)
    det = (r.get('exceptions') or [{}])[0].get('detail', '')
    check('fail.missing-deps', p.returncode == 1 and r.get('status') == 'failed' and codes(r) == ['MISSING_DEPENDENCY']
          and 'python -m pip install' in det and p.stderr.strip() == '', (p.returncode, codes(r), p.stderr[-200:]))
    check('fail.missing-deps-contract', r.get('deck_file') == '' and r.get('page_count') == 0
          and r.get('dependency_report', {}).get('reported_by') == 'paper_ppt.py'
          and len(r['dependency_report']['missing']) == 4, r.get('dependency_report'))
    out = os.path.join(d, 'o_inspect_bad')
    p = run([PAPER_PPT, 'inspect', '--pdf', garbage, '--out', os.path.join(d, 'idx_garbage.json')], cwd=d)
    try:
        ij = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception:
        ij = {}
    check('fail.inspect-garbage-pdf', p.returncode == 1 and ij.get('status') == 'failed'
          and ij['exceptions'][0]['code'] == 'INSPECT_FAILED' and 'Traceback' not in p.stderr, (p.returncode, p.stdout[-160:], p.stderr[-160:]))
    pm = run([PAPER_PPT, 'inspect', '--pdf', os.path.join(d, 'nope.pdf'), '--out', os.path.join(d, 'idx_nope.json')], cwd=d)
    check('fail.inspect-missing-pdf', pm.returncode == 1 and 'INSPECT_FAILED' in pm.stdout and 'Traceback' not in pm.stderr, pm.stdout[-160:])


def t_variants(tmp):
    d = os.path.join(tmp, 'var')
    os.makedirs(d)
    tpl = os.path.join(d, 'template.pptx')
    template_pptx(tpl)
    # (a) supplementary items, an inline caption mention and a page with no text layer
    pdf = os.path.join(d, 'supp.pdf')
    en_pdf(pdf, extra_page=['Supplementary Table S1. Removal efficiency under dark conditions',
                            'Run 1 12.0 %', 'Run 2 11.4 %',
                            'Supplementary Figure S1. Photograph of the test chamber',
                            'As shown in Table 2. the control runs were repeated three times.'],
           blank_page=True)
    wo = workorder(os.path.join(d, 'wo_supp.json'))
    out = os.path.join(d, 'out_supp')
    p, r = build(d, pdf, tpl, wo, out, case_id='supp-1')
    kinds = [(s['page'], s['kind'], s['label']) for m in r.get('content_map', []) for s in m['sources']]
    check('var.supp-exit0-partial', p.returncode == 0 and r.get('status') == 'partial'
          and 'PDF_PAGE_EMPTY' in codes(r), (p.returncode, r.get('status'), codes(r)))
    check('var.supp-notice', 'SUPPLEMENTARY_EXCLUDED' in notice_codes(r) and 'CAPTION_INLINE_UNPARSED' in notice_codes(r),
          notice_codes(r))
    check('var.supp-not-on-slides', all(pg != 3 for pg, _, _ in kinds)
          and not any(k in ('table', 'figure') and pg == 3 for pg, k, _ in kinds), kinds)
    check('var.scanned-page-in-uncertainty', any('p4' in w for w in r['uncertainty']['scanned_pages']),
          r['uncertainty']['scanned_pages'])
    # (b) drawn grid table -> find_tables
    gpdf = os.path.join(d, 'grid.pdf')
    grid_pdf(gpdf)
    wo = workorder(os.path.join(d, 'wo_grid.json'), slide_count=4, total_seconds=240,
                   role_order=['opening', 'method', 'result', 'limit'])
    out = os.path.join(d, 'out_grid')
    p, r = build(d, gpdf, tpl, wo, out, case_id='grid-1')
    tb = r['content_map'][2] if r.get('content_map') else {}
    check('var.grid-table-success', p.returncode == 0 and r.get('status') == 'success' and r.get('exceptions') == [],
          (r.get('status'), codes(r)))
    check('var.grid-table-find_tables', tb.get('table_pair_method') == 'find_tables'
          and tb.get('table_header') == ['Loading', 'Conversion']
          and tb.get('table_rows') == GRID_ROWS[1:] and tb['checks'].get('table_cells_verified') is True,
          (tb.get('table_pair_method'), tb.get('table_header'), tb.get('table_rows')))
    # (c) tight budget: table kept, caption-pointer figure dropped and reported
    pdf_en = os.path.join(tmp, 'en', 'paper.pdf')
    tpl_en = os.path.join(tmp, 'en', 'template.pptx')
    wo3 = workorder(os.path.join(d, 'wo_3.json'), slide_count=3)
    out = os.path.join(d, 'out_3')
    p, r = build(d, pdf_en, tpl_en, wo3, out, case_id='sc3')
    cm = r.get('content_map') or []
    check('var.budget3-partial', p.returncode == 0 and r.get('status') == 'partial' and 'FIGURE_DROPPED' in codes(r),
          (r.get('status'), codes(r)))
    check('var.budget3-keeps-table-drops-figure', [m['role'] for m in cm] == ['opening', 'result_table', 'closing']
          and r['compliance_checks']['native_tables'] == 1 and r['compliance_checks']['slide_count'] == 3,
          [m['role'] for m in cm])
    check('var.budget3-dropped-items', {(x['type'], x.get('source_page')) for x in r['dropped_items']} == {('figure', 2), ('method', 1)},
          r['dropped_items'])
    check('var.budget3-seconds', sum(r['compliance_checks']['seconds']) == SECS and r['compliance_checks']['seconds_total'] == SECS,
          r['compliance_checks']['seconds'])
    # (d) more slides than the source supports: honest filler pages, flagged
    wo7 = workorder(os.path.join(d, 'wo_7.json'), slide_count=7)
    out = os.path.join(d, 'out_7')
    p, r = build(d, pdf_en, tpl_en, wo7, out, case_id='sc7')
    check('var.budget7-fillers-flagged', p.returncode == 0 and len(r['content_map']) == 7 and 'NO_SOURCE_CLAIM' in codes(r)
          and r['compliance_checks']['slide_count_ok'] is True and sum(r['compliance_checks']['seconds']) == SECS,
          (codes(r), r['compliance_checks']['seconds']))
    no_claim = [m for m in r['content_map'] if not m['claims']]
    check('var.budget7-filler-text-honest', no_claim and all('No source-backed claim' in m['title'] for m in no_claim)
          and all(m['seconds'] == 0 for m in no_claim), [(m['title'], m['seconds']) for m in no_claim])


def t_inspect(tmp):
    d = os.path.join(tmp, 'inspect')
    os.makedirs(d)
    idx = os.path.join(d, 'idx.json')
    p = run([PAPER_PPT, 'inspect', '--pdf', os.path.join(tmp, 'en', 'paper.pdf'), '--out', idx], cwd=d)
    j = json.load(open(idx, encoding='utf-8')) if os.path.exists(idx) else {}
    pages = j.get('pages', [])
    check('inspect.exit0', p.returncode == 0 and p.stdout.strip().startswith('{'), p.stderr[-200:])
    check('inspect.pages-lines-bbox', len(pages) == 2 and all(len(ln['bbox']) == 4 for pg in pages for ln in pg['lines'])
          and all({'tables', 'images', 'lines', 'text'} <= set(pg) for pg in pages), [len(pg.get('lines', [])) for pg in pages])


def t_skill_dir(tmp):
    files = []
    for dd, _, fs in os.walk(ROOT):
        for fn in fs:
            files.append(os.path.relpath(os.path.join(dd, fn), ROOT).replace('\\', '/'))
    files.sort()
    check('dir.no-pycache', not any('__pycache__' in f or f.endswith(('.pyc', '.pyo')) for f in files), files)
    sizes = {f: os.path.getsize(os.path.join(ROOT, f)) for f in files}
    total = sum(sizes.values())
    check('dir.max-50-files', len(files) <= 50, len(files))
    check('dir.max-500kb-each', all(v <= 500 * 1024 for v in sizes.values()), max(sizes.values()))
    check('dir.max-2mb-total', total <= 2 * 1024 * 1024, total)
    bad = []
    for f in files:
        if not f.endswith(('.md', '.py', '.txt', '.json')):
            bad.append(f)
            continue
        try:
            open(os.path.join(ROOT, f), 'rb').read().decode('utf-8')
        except Exception:
            bad.append(f)
    check('dir.utf8-text-only', not bad, bad)
    fm = open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8').read().split('---')[1]
    name = fm.split('name:')[1].splitlines()[0].strip()
    desc = fm.split('description:')[1].strip()
    check('dir.frontmatter-name', name == 'paper-to-academic-deck', name)
    check('dir.frontmatter-description', 260 <= len(desc) <= 420 and '\n' not in desc, len(desc))
    check('dir.frontmatter-description-yaml-safe', ': ' not in desc and not desc.startswith(('"', "'", '[', '{')),
          desc[:40])
    trig = ('paper', 'pdf', 'academic', 'editable', 'presentation.pptx', 'template', 'notes',
            'output_contract', 'result.json', '触发')
    check('dir.frontmatter-description-triggers',
          all(k in desc.lower() for k in trig if not k.startswith('\u89e6')) and '\u5b66\u672f ppt' in desc.lower()
          and '\u4f55\u65f6' not in desc and 'use when' in desc.lower(), desc)
    print('INFO files=%d total_bytes=%d' % (len(files), total))
    return files, sizes, total


def main():
    deps_ok, deps_err = True, ''
    try:
        import pymupdf  # noqa: F401
        import pptx  # noqa: F401
    except Exception as e:
        deps_ok, deps_err = False, str(e)
    print('INFO python=%s pymupdf=%s python-pptx=%s soffice=%s' % (
        sys.version.split()[0],
        getattr(globals().get('pymupdf'), '__version__', 'absent' if not deps_ok else '?'),
        getattr(globals().get('pptx'), '__version__', 'absent' if not deps_ok else '?'),
        shutil.which('soffice') or shutil.which('libreoffice') or 'absent'))
    if not deps_ok:
        print('SKIPPED integration groups: fixtures need PyMuPDF + python-pptx (%s); '
              'running dependency-free groups only' % deps_err)
    snap0 = tree_snapshot(ROOT)
    tmp = tempfile.mkdtemp(prefix='paper_ppt_selftest_')
    try:
        t_skill_dir(tmp)
        t_pure(tmp)
        if deps_ok:
            d, pdf, tpl, wo, out, meta, r1 = t_auto_en(tmp)
            t_auto_zh(tmp)
            t_deck_to_json(tmp, out)
            t_determinism(tmp, d, pdf, tpl, wo, out, r1)
            t_render(tmp, out)
            t_plan(tmp, meta)
            t_failures(tmp)
            t_variants(tmp)
            t_inspect(tmp)
        else:
            SKIPPED.extend(['auto-en', 'auto-zh', 'deck-to-json', 'determinism', 'render',
                            'plan', 'failures', 'variants', 'inspect'])
    finally:
        snap1 = tree_snapshot(ROOT)
        check('dir.skill-tree-unchanged-by-runs', snap0 == snap1,
              sorted(set(snap0) ^ set(snap1)) or [k for k in snap0 if snap0[k] != snap1.get(k)])
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok, _ in RESULTS if not ok]
    print('\nSUMMARY: %d checks, %d passed, %d failed, %d skipped-groups%s' % (
        len(RESULTS), len(RESULTS) - len(failed), len(failed), len(SKIPPED),
        (' (' + ', '.join(SKIPPED) + ')') if SKIPPED else ''))
    if failed:
        print('FAILED: ' + ', '.join(failed))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
