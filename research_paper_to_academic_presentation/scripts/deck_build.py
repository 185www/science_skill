#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deck_build.py - template inspection and editable deck construction.
Slides go into the template's OWN layouts/placeholders; tables are native
a:tbl; figure crops are real PyMuPDF page crops; notes follow the language.
"""
import hashlib
import io
import math
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True

try:  # guarded so the pure-Python checks (text fit, OOXML structure) run without python-pptx
    from pptx import Presentation
    from pptx.util import Emu, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
except Exception as _pptx_error:  # reported by the caller as MISSING_DEPENDENCY
    Presentation = Emu = Pt = RGBColor = PP_ALIGN = MSO_ANCHOR = MSO_AUTO_SIZE = None
    PPTX_IMPORT_ERROR = '%s: %s' % (type(_pptx_error).__name__, _pptx_error)
from PIL import Image
from pdf_extract import is_caption_start, norm as norm_, split_row_line

def language_of(wo, plan=None):
    v = str((wo or {}).get('language') or (plan or {}).get('language') or '').strip().lower()
    return 'zh' if ('zh' in v or 'chinese' in v or '中文' in v) else 'en'

def _wants_no_significance(workorder):
    return bool(re.search(r'do\s+not\s+infer\s+significan|no\s+significance|without\s+significance|'
                          r'不.{0,4}推断.{0,4}显著性|不声称统计显著性',
                          (workorder or {}).get('request') or '', re.I))

def limit_sentences_from_claims(claims):
    out = [norm_(s) for c in claims or [] if c.get('kind') in ('limit', 'supp_limit')
           and not c.get('supplementary') for s in (c.get('sentences') or [c.get('quote', '')])]
    return list(dict.fromkeys([s for s in out if s]))

# --------------------------------------------------------------------------- template

ROLE_PATTERNS = [('opening', r'(^|[^a-z])(title|cover|opening|intro|start)'),
                 ('evidence', r'(evidence|two content|compare|comparison|chart)'),
                 ('findings', r'(finding|content|result|body|main)'), ('section', r'section'),
                 ('closing', r'(limit|closing|summary|end)')]

def classify_layout(name):
    n = (name or '').lower()
    return next((role for role, pat in ROLE_PATTERNS if re.search(pat, n)), 'generic')

def ph_kind(ph):
    ty = str(ph.get('type', ''))
    if 'CENTER_TITLE' in ty or ('TITLE' in ty and 'SUBTITLE' not in ty):
        return 'title'
    if 'SUBTITLE' in ty:
        return 'subtitle'
    return 'body' if ty.startswith(('OBJECT', 'BODY')) else 'meta'

class TemplateInfo:
    """Layouts are picked by placeholder SHAPE, never by name, so a template
    whose layouts are all renamed still works."""

    def __init__(self, path):
        self.path, self.prs = path, Presentation(path)
        self.width, self.height = int(self.prs.slide_width), int(self.prs.slide_height)
        self.layouts = []
        for i, lay in enumerate(self.prs.slide_layouts):
            rec = {'index': i, 'name': lay.name, 'role': classify_layout(lay.name),
                   'placeholders': [{'idx': ph.placeholder_format.idx,
                                     'type': str(ph.placeholder_format.type),
                                     'kind': ph_kind({'type': str(ph.placeholder_format.type)}),
                                     'x': int(ph.left), 'y': int(ph.top), 'w': int(ph.width),
                                     'h': int(ph.height)} for ph in lay.placeholders]}
            self.layouts.append(rec)
        self.theme = self._regex_part('ppt/theme/theme1.xml', (
            ('latin', r'<a:majorFont>\s*<a:latin[^>]*typeface="([^"]*)"'),
            ('accent', r'<a:accent1>\s*<a:srgbClr val="([0-9A-Fa-f]{6})"')))
        self.latin = self.theme.get('latin') or 'Calibri'
        self.accent = self.theme.get('accent') or '1F4E79'

    def _regex_part(self, part, patterns):
        out = {}
        try:
            with zipfile.ZipFile(self.path) as z:
                x = z.read(part).decode('utf-8', 'ignore')
            for key, pat in patterns:
                m = re.search(pat, x)
                if m:
                    out[key] = m.group(1)
        except Exception:
            pass
        return out

    def pick_layout(self, role):
        """opening needs title+subtitle; findings/closing need title+body; a
        table/figure page needs a title at the TOP with a free area - never
        an opening layout whose title sits mid-slide."""
        want = {'opening': ('title', 'subtitle'), 'findings': ('title', 'body'),
                'closing': ('title', 'body'), 'evidence': ('title', 'body')}.get(role, ('title',))
        best, best_key = None, None
        for idx, lay in enumerate(self.layouts):
            kinds = [p['kind'] for p in lay['placeholders']]
            n_body, n_sub = kinds.count('body'), kinds.count('subtitle')
            if role == 'table_only':
                titles = [p for p in lay['placeholders'] if p['kind'] == 'title']
                if not titles:
                    continue
                key = (1 if titles[0]['y'] < self.height * 0.2 else 0,
                       0 if (n_sub or n_body) else 2, 0 if lay['role'] == 'opening' else 1, -idx)
            else:
                key = (sum(1 for k in want if k in kinds),
                       1 if (role != 'generic' and lay['role'] == role) else 0,
                       -abs(n_body - (1 if 'body' in want else 0)), -idx)
            if best_key is None or key > best_key:
                best, best_key = lay, key
        if best is None:
            best = next((l for l in self.layouts if l['role'] != 'opening'), self.layouts[0])
        return best

def deck_content_sha256(path):
    """Declared determinism hash of an OOXML package: sha256 over the sorted
    'part name: sha256(part bytes)' lines.  Zip entry mtimes (which python-pptx
    stamps with wall-clock time) are excluded, so reruns of the same inputs
    compare equal even though the raw .pptx bytes differ in those timestamps."""
    h = hashlib.sha256()
    with zipfile.ZipFile(path) as z:
        for name in sorted(z.namelist()):
            h.update(('%s:%s\n' % (name, hashlib.sha256(z.read(name)).hexdigest())).encode('utf-8'))
    return h.hexdigest()


def template_parts_identity(template_path, deck_path):
    """Subset check: every master/layout/theme part that EXISTS in the
    template must stay byte-identical.  Parts python-pptx adds for the notes
    master (e.g. ppt/theme/theme2.xml) are 'added', never a modification."""
    prefixes = ('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/')

    def read_parts(path):
        with zipfile.ZipFile(path) as z:
            return {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()
                    if n.startswith(prefixes) and n.endswith('.xml')}

    try:
        a, b = read_parts(template_path), read_parts(deck_path)
        modified = sorted(k for k in a if a[k] != b.get(k))
        missing = sorted(k for k in a if k not in b)
        return not (modified or missing), modified + missing, sorted(k for k in b if k not in a)
    except Exception as e:
        return False, ['comparison unavailable: %s' % e], []

def _local(tag):
    return str(tag).rsplit('}', 1)[-1] if '}' in str(tag) else str(tag)


OOXML_REQUIRED = ('[Content_Types].xml', '_rels/.rels', 'ppt/presentation.xml',
                  'ppt/_rels/presentation.xml.rels')


def validate_ooxml(path):
    """Structural check of the saved OOXML package: zip integrity, required
    parts, XML well-formedness, content types, every internal relationship
    target present, shape ids unique per part, sldIdLst ids unique/ordered and
    matching the slide parts, and r:id references resolvable.  Runs right after
    every save so a broken package is reported instead of shipped."""
    rep = {'ok': False, 'errors': [], 'checks': {}, 'slide_count': 0, 'part_count': 0}
    check_names = ('zip_ok', 'required_parts_ok', 'xml_ok', 'content_types_ok', 'rels_ok',
                   'shape_ids_unique', 'sld_id_order_ok', 'rel_refs_ok')
    rep['checks'] = {k: False for k in check_names}
    try:
        if not zipfile.is_zipfile(path):
            rep['errors'].append({'code': 'ZIP_UNREADABLE', 'detail': 'not a zip package'})
            return rep
        with zipfile.ZipFile(path) as z:
            names = sorted(z.namelist())
            data = {n: z.read(n) for n in names}
    except Exception as e:
        rep['errors'].append({'code': 'ZIP_UNREADABLE', 'detail': '%s: %s' % (type(e).__name__, e)})
        return rep
    rep['part_count'] = len(names)
    rep['checks']['zip_ok'] = True
    names_set = set(names)
    missing = [p for p in OOXML_REQUIRED if p not in names_set]
    if missing:
        rep['errors'].append({'code': 'REQUIRED_PART_MISSING', 'detail': ', '.join(missing)})
    rep['checks']['required_parts_ok'] = not missing

    trees, xml_errors = {}, []
    for n in names:
        if n.endswith(('.xml', '.rels')):
            try:
                trees[n] = ET.fromstring(data[n])
            except Exception as e:
                xml_errors.append({'code': 'XML_UNPARSABLE', 'detail': '%s: %s' % (n, e)})
    rep['errors'].extend(xml_errors)
    rep['checks']['xml_ok'] = not xml_errors

    # --- content types: every part must have an Override or a Default for its extension
    ct_errors = []
    if '[Content_Types].xml' in trees:
        defaults, overrides = {}, set()
        for el in trees['[Content_Types].xml'].iter():
            ln = _local(el.tag)
            if ln == 'Default':
                defaults[(el.get('Extension') or '').lower()] = el.get('ContentType')
            elif ln == 'Override':
                overrides.add(el.get('PartName') or '')
        for n in names:
            if n == '[Content_Types].xml' or n.endswith('/'):
                continue
            ext = n.rsplit('.', 1)[-1].lower() if '.' in n else ''
            if '/' + n in overrides or ext in defaults:
                continue
            ct_errors.append({'code': 'CONTENT_TYPE_MISSING',
                              'detail': '%s has neither an Override nor a Default for .%s' % (n, ext)})
        for pn in overrides:
            if pn.startswith('/') and pn[1:] not in names_set:
                ct_errors.append({'code': 'CONTENT_TYPE_ORPHAN',
                                  'detail': 'Override for missing part %s' % pn})
    else:
        ct_errors.append({'code': 'CONTENT_TYPE_MISSING', 'detail': 'no [Content_Types].xml'})
    rep['errors'].extend(ct_errors)
    rep['checks']['content_types_ok'] = not ct_errors

    # --- relationship targets: every internal target must exist
    rel_errors, rel_maps = [], {}
    rel_ns = 'http://schemas.openxmlformats.org/package/2006/relationships'
    for n, root in trees.items():
        if not n.endswith('.rels'):
            continue
        if n == '_rels/.rels':
            source = ''
        else:
            d, fn = n.rsplit('/', 1) if '/' in n else ('', n)
            source = (d[:-len('_rels')] if d.endswith('_rels') else d) + fn[:-len('.rels')]
        rmap = {}
        for el in root.iter():
            if _local(el.tag) != 'Relationship':
                continue
            rid, target = el.get('Id') or '', el.get('Target') or ''
            if (el.get('TargetMode') or '').lower() == 'external':
                continue
            if target.startswith('/'):
                resolved = target.lstrip('/')
            else:
                base = source.rsplit('/', 1)[0] if '/' in source else ''
                resolved = (base + '/' + target) if base else target
            resolved = '/'.join(p for p in resolved.split('/') if p not in ('', '.'))
            while '/../' in resolved:
                resolved = re.sub(r'[^/]+/\.\./', '', resolved, count=1)
            rmap[rid] = resolved
            if resolved not in names_set:
                rel_errors.append({'code': 'REL_TARGET_MISSING',
                                   'detail': '%s %s -> %s (missing)' % (n, rid, resolved)})
        rel_maps[source] = rmap
    rep['errors'].extend(rel_errors)
    rep['checks']['rels_ok'] = not rel_errors

    # --- r:id / r:embed references in slide XML resolve through the slide rels
    ref_errors = []
    for n, root in trees.items():
        if not re.match(r'^ppt/slides/slide\d+\.xml$', n):
            continue
        rmap = rel_maps.get(n, {})
        for el in root.iter():
            for k, v in el.attrib.items():
                if k.startswith('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'):
                    if v and v not in rmap:
                        ref_errors.append({'code': 'REL_REF_MISSING',
                                           'detail': '%s references r:%s=%s with no relationship'
                                           % (n, _local(k), v)})
    rep['errors'].extend(ref_errors)
    rep['checks']['rel_refs_ok'] = not ref_errors

    # --- shape ids unique within each slide/layout/master part
    dup_errors = []
    for n in names:
        if not re.match(r'^ppt/(slides/slide|slideLayouts/slideLayout|slideMasters/slideMaster)\d+\.xml$', n):
            continue
        seen = {}
        for el in trees.get(n, ET.Element('x')).iter():
            if _local(el.tag) != 'cNvPr':
                continue
            sid = el.get('id')
            if sid is None:
                continue
            if not str(sid).isdigit():
                dup_errors.append({'code': 'SHAPE_ID_INVALID', 'detail': '%s cNvPr id=%r' % (n, sid)})
            elif sid in seen:
                dup_errors.append({'code': 'SHAPE_ID_DUPLICATE',
                                   'detail': '%s cNvPr id=%s used more than once' % (n, sid)})
            seen[sid] = True
    rep['errors'].extend(dup_errors)
    rep['checks']['shape_ids_unique'] = not dup_errors

    # --- sldIdLst: unique ids, references to slide parts, and slide order
    order_errors, slide_order = [], []
    sld_ids = []
    pres = trees.get('ppt/presentation.xml')
    if pres is not None:
        lst = next((el for el in pres.iter() if _local(el.tag) == 'sldIdLst'), None)
        if lst is not None:
            sld_ids = [el for el in lst if _local(el.tag) == 'sldId']
        prs_rels = rel_maps.get('ppt/presentation.xml', {})
        ids = [el.get('id') for el in sld_ids]
        if len(ids) != len(set(ids)):
            order_errors.append({'code': 'SLDID_DUPLICATE', 'detail': 'sldId ids %s' % ids})
        if ids and not all(str(x).isdigit() for x in ids):
            order_errors.append({'code': 'SLDID_INVALID', 'detail': 'non-integer sldId %s' % ids})
        elif [int(x) for x in ids] != sorted(int(x) for x in ids):
            order_errors.append({'code': 'SLDID_ORDER', 'detail': 'sldId ids not increasing: %s' % ids})
        for el in sld_ids:
            # sldId carries BOTH id="256" and r:id="rIdN"; the relationship id is
            # the namespaced one (local name alone would pick the numeric id)
            rid = next((v for k, v in el.attrib.items()
                        if k.startswith('{http://schemas.openxmlformats.org/officeDocument/2006/'
                                        'relationships}') and _local(k) == 'id'), '')
            tgt = prs_rels.get(rid)
            if not tgt:
                order_errors.append({'code': 'SLDID_REL_MISSING',
                                     'detail': 'sldId r:id=%s has no relationship' % rid})
            else:
                slide_order.append(tgt)
        slide_parts = sorted((n for n in names if re.match(r'^ppt/slides/slide\d+\.xml$', n)),
                             key=lambda s: int(re.search(r'(\d+)\.xml$', s).group(1)))
        if sorted(slide_order) != slide_parts:
            order_errors.append({'code': 'SLIDE_ORDER_MISMATCH',
                                 'detail': 'sldIdLst targets %s vs slide parts %s'
                                 % (slide_order, slide_parts)})
        elif slide_order != slide_parts:
            order_errors.append({'code': 'SLDID_ORDER',
                                 'detail': 'sldIdLst order %s != slide part order %s'
                                 % (slide_order, slide_parts)})
    else:
        order_errors.append({'code': 'REQUIRED_PART_MISSING', 'detail': 'ppt/presentation.xml absent'})
    rep['errors'].extend(order_errors)
    rep['checks']['sld_id_order_ok'] = not order_errors
    rep['slide_count'] = len(sld_ids)
    rep['ok'] = not rep['errors']
    return rep


# --------------------------------------------------------------------------- text helpers

def text_w(text, size_pt):
    w = 0.0
    for ch in text:
        if '\u4e00' <= ch <= '\u9fff' or ch in '（）：、，。；“”《》—…':
            w += 1.0
        elif ch in 'il.,:;|!\'()[] ':
            w += 0.28
        elif ch.isupper() or ch in 'mwMW@%&':
            w += 0.72
        else:
            w += 0.52
    return w * size_pt * 12700

def write_frame(shape, paragraphs, size_pt, color=None, bold=False, align=None,
                space_after_pt=None, line_spacing=None):
    """Write paragraphs into a placeholder/text frame; only size/weight/colour
    are set so the master's theme styles are inherited."""
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    for i, text in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.add_run().text = text
        if align is not None:
            p.alignment = align
        if space_after_pt is not None:
            p.space_after = Pt(space_after_pt)
        if line_spacing is not None:
            p.line_spacing = line_spacing
        for r in p.runs:
            r.font.size = Pt(size_pt)
            if bold:
                r.font.bold = bold
            if color is not None:
                r.font.color.rgb = color
    return tf

def est_text_height(paragraphs, size, box_w, bullet=False, line_factor=1.35):
    """Estimated wrapped height (EMU) of paragraphs at a font size."""
    usable_w = max(1, box_w - 182880)
    return sum((max(1, math.ceil(text_w(('• ' if bullet else '') + t, size) / usable_w))
                * size * 12700 * line_factor + size * 12700 * 0.35) for t in paragraphs)


def fit_size(paragraphs, box_w, box_h, max_pt, min_pt=10, bullet=False, line_factor=1.35):
    """Largest font size (pt) whose estimated wrapped text fits the box."""
    usable_h = box_h - 91440
    size = max_pt
    while size >= min_pt:
        if est_text_height(paragraphs, size, box_w, bullet, line_factor) <= usable_h:
            return size
        size -= 1
    return min_pt


def fit_size_report(paragraphs, box_w, box_h, max_pt, min_pt=12, bullet=False,
                    line_factor=1.35):
    """Shrink to the readable floor, then say what happened.

    Returns size, estimated lines and fit_action:
      'fits'                       - already fits at max_pt
      'shrunk_to_<n>pt'            - shrunk within [min_pt, max_pt]
      'overflow_at_min_pt_needs_split' - still too tall at min_pt (never smaller)
    """
    size = fit_size(paragraphs, box_w, box_h, max_pt, min_pt, bullet, line_factor)
    usable_h = box_h - 91440
    est_h = est_text_height(paragraphs, size, box_w, bullet, line_factor)
    fits = est_h <= usable_h
    lines = sum(max(1, math.ceil(text_w(('• ' if bullet else '') + t, size)
                                 / max(1, box_w - 182880))) for t in paragraphs)
    if not fits:
        action = 'overflow_at_min_pt_needs_split'
    elif size >= max_pt:
        action = 'fits'
    else:
        action = 'shrunk_to_%dpt' % size
    return {'size': size, 'max_pt': max_pt, 'min_pt': min_pt, 'fits': fits,
            'overflow': not fits, 'estimated_lines': lines,
            'estimated_height': int(est_h), 'box_height': int(box_h), 'fit_action': action}


def split_text_chunks(paragraphs, box_w, box_h, max_pt, min_pt=12, bullet=False,
                      line_factor=1.35):
    """Split paragraphs into chunks that each fit at min_pt (used only when the
    slide budget has a free slot; the builder never squeezes below min_pt)."""
    chunks, cur = [], []
    for p in paragraphs:
        trial = cur + [p]
        if cur and not fit_size_report(trial, box_w, box_h, max_pt, min_pt,
                                       bullet, line_factor)['fits']:
            chunks.append(cur)
            cur = [p]
        else:
            cur = trial
    if cur:
        chunks.append(cur)
    return chunks or [list(paragraphs)]


def split_overflow_specs(plan_json, box_w, box_h, max_total, lang='en'):
    """Plan-mode overflow policy: shrink to the readable floor first, then use
    any free slide slot to split a text-only slide into continuation pages.
    Every decision is recorded as fit_action; a slide that still overflows at
    min_pt keeps its honest 'overflow_at_min_pt_needs_split' flag."""
    specs = list(plan_json.get('slides') or [])
    out, events, spare = [], [], max(0, int(max_total) - len(specs))
    cont = '（续）' if lang == 'zh' else ' (cont.)'
    for i, sp in enumerate(specs):
        sp = dict(sp)
        bullets = [str(b) for b in (sp.get('bullets') or []) if str(b).strip()]
        if not bullets or sp.get('table') or sp.get('figure_crop'):
            if bullets:
                events.append({'slide': i + 1, 'fit_action': 'fits_with_graphic',
                               'split_into': 1})
            out.append(sp)
            continue
        rep = fit_size_report(bullets, box_w, box_h, 22, 12, bullet=True)
        if rep['fit_action'] != 'overflow_at_min_pt_needs_split' or spare <= 0:
            events.append({'slide': i + 1, 'fit_action': rep['fit_action'],
                           'font_pt': rep['size'], 'estimated_lines': rep['estimated_lines'],
                           'split_into': 1})
            out.append(sp)
            continue
        chunks = split_text_chunks(bullets, box_w, box_h, 22, 12, bullet=True)
        if len(chunks) == 1:
            events.append({'slide': i + 1, 'fit_action': rep['fit_action'],
                           'font_pt': rep['size'], 'estimated_lines': rep['estimated_lines'],
                           'split_into': 1})
            out.append(sp)
            continue
        allowed = spare + 1
        if len(chunks) > allowed:          # merge the tail so the budget is respected
            head, tail = chunks[:allowed - 1], chunks[allowed - 1:]
            chunks = head + [[p for c in tail for p in c]]
        parts = len(chunks)
        spare -= parts - 1
        secs = sp.get('seconds')
        part_secs = None
        if isinstance(secs, int) and not isinstance(secs, bool) and secs >= 0:
            part_secs = split_seconds(secs, [max(1, sum(len(p) for p in c)) for c in chunks])
        for k, chunk in enumerate(chunks):
            part = dict(sp)
            part['bullets'] = chunk
            if k:
                part['title'] = str(sp.get('title') or '') + cont
                part['subtitle'] = ''
            if part_secs is not None:
                part['seconds'] = part_secs[k]
            out.append(part)
        events.append({'slide': i + 1, 'fit_action': 'split_into_%d' % parts,
                       'font_pt': 12, 'estimated_lines': rep['estimated_lines'],
                       'split_into': parts,
                       'chunks': [len(c) for c in chunks]})
    return {'plan': dict(plan_json, slides=out), 'events': events,
            'split_count': sum(e.get('split_into', 1) - 1 for e in events)}

def remove_all_slides(prs):
    while len(prs.slides._sldIdLst) > 0:
        sld = prs.slides._sldIdLst[-1]
        rid = sld.rId
        prs.slides._sldIdLst.remove(sld)
        try:
            prs.part.drop_rel(rid)
        except Exception:
            pass

def body_placeholder(slide, lay):
    for ph in lay['placeholders']:
        if ph['kind'] == 'body':
            for sh in slide.placeholders:
                if sh.placeholder_format.idx == ph['idx']:
                    return sh, ph
    return None, None

def title_placeholder(slide):
    try:
        return slide.shapes.title
    except Exception:
        return None

def subtitle_placeholder(slide):
    return next((sh for sh in slide.placeholders if 'SUBTITLE' in str(sh.placeholder_format.type)), None)

def box_for(body_ph, tpl, slide=None):
    """Content box: the layout's own body placeholder box, else a default."""
    if body_ph:
        return {'x': body_ph['x'], 'y': body_ph['y'], 'w': body_ph['w'], 'h': body_ph['h']}
    return {'x': int(tpl.width * 0.05), 'y': int(tpl.height * 0.22),
            'w': int(tpl.width * 0.90), 'h': int(tpl.height * 0.66)}


def plan_text_box(tpl):
    """Body box a plan text slide will use (for pre-build overflow splitting)."""
    lay = tpl.pick_layout('findings')
    ph = next((p for p in lay['placeholders'] if p['kind'] == 'body'), None)
    return box_for(ph, tpl)

# --------------------------------------------------------------------------- tables / figures

def infer_table_headers(rows, title, ncols, header=None):
    """Explicit grid header wins; else the common label prefix (Probe / Run /
    样品) and the printed value unit.  Units are never invented."""
    if header and any(h.strip() for h in header):
        return [h or '' for h in header]
    if ncols != 2:
        return ['Item'] + ['Value %d' % i for i in range(1, ncols)]
    labels = [re.sub(r'\s*[Ss]?\s*\d+(?:[.,]\d+)?\s*$', '', r[0]).strip() or r[0]
              for r in rows if r and r[0]]
    label_head = 'Item'
    if labels and len(set(l.lower() for l in labels)) == 1 and labels[0] \
            and labels[0].lower() not in ('the', 'a', 'an', 'value', 'row'):
        label_head = labels[0]
    units = [m.group(1).strip(' .,;') for r in rows if len(r) > 1
             for m in [re.match(r'^\s*-?\d+(?:[.,]\d+)?\s*(.+?)\s*$', r[1].strip())] if m and m.group(1)]
    unit = units[0] if units and len(set(units)) == 1 else ''
    if not unit:
        m = re.search(r'\(([^()]{1,24})\)\s*\.?$', title or '') or \
            re.search(r'\bin\s+([A-Za-zµμ°%][A-Za-z0-9µμ°% \-−^/.]*?)\s*\.?$', title or '')
        if m:
            unit = m.group(1).strip(' .,')
    return [label_head, 'Value' + ((' (%s)' % unit) if unit else '')]

def add_native_table(slide, box, rows, label, title, tpl, header=None):
    """Native a:tbl table; the editable shape's name equals the caption label."""
    rows = [(split_row_line(' '.join(r)) or r) if len(r) == 2 and not r[0] else r for r in rows]
    nrows = len(rows) + 1
    ncols = max(2, max((len(r) for r in rows), default=2)) if rows else 2
    tbl_h = min(box['h'], int(380000 * nrows + 40000))
    gt = slide.shapes.add_table(nrows, ncols, Emu(box['x']), Emu(box['y']),
                                Emu(box['w']), Emu(tbl_h))
    gt.name = label or 'Table'
    try:
        gt._element.nvGraphicFramePr.cNvPr.set(
            'descr', norm_('%s. %s' % (label, title)) if title else label)
    except Exception:
        pass
    table = gt.table
    widths = [0.42, 0.58] if ncols == 2 else [0.30] + [0.70 / (ncols - 1)] * (ncols - 1)
    for ci in range(ncols):
        table.columns[ci].width = Emu(int(box['w'] * widths[ci]))
    head = infer_table_headers(rows, title, ncols, header)
    accent = RGBColor.from_string(tpl.accent)
    for ci, v in enumerate(head):
        cell = table.cell(0, ci)
        write_frame(cell, [v], 14, color=RGBColor(0xFF, 0xFF, 0xFF), bold=True)
        cell.fill.solid()
        cell.fill.fore_color.rgb = accent
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    for ri, row in enumerate(rows, start=1):
        for ci in range(ncols):
            cell = table.cell(ri, ci)
            write_frame(cell, [row[ci] if ci < len(row) else ''], 15)
            cell.fill.solid()
            cell.fill.fore_color.rgb = (RGBColor(0xF2, 0xF6, 0xF6) if ri % 2
                                        else RGBColor(0xFF, 0xFF, 0xFF))
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    for ri in range(nrows):
        table.rows[ri].height = Emu(int(tbl_h / nrows))
    return gt, tbl_h

FIGURE_KIND_NOTE = {'experimental': ('Experimental data figure, cropped from the source PDF.',
                                     '实验数据图（自源 PDF 原图裁切）。'),
                    'schematic': ('Schematic - not measured data.', '示意图，非实测数据。')}

def add_figure_picture(slide, box, png_bytes, caption, kind, lang='en'):
    """Embed a real PDF page crop as a picture with its caption and an
    experimental/schematic marker (a schematic is never shown as data)."""
    im = Image.open(io.BytesIO(png_bytes))
    iw, ih = im.size
    cap_text = '%s  %s' % (caption, FIGURE_KIND_NOTE.get(kind,
                          FIGURE_KIND_NOTE['experimental'])[1 if lang == 'zh' else 0])
    cap_lines = max(1, math.ceil(text_w(cap_text, 12) / max(1, box['w'] - 182880)))
    cap_h = min(int(box['h'] * 0.45), max(340000, int(cap_lines * 12 * 12700 * 1.5) + 80000))
    cap_box_h = max(200000, cap_h - 40000)
    scale = min(box['w'] / iw, max(100000, box['h'] - cap_h) / ih)
    w, h = int(iw * scale), int(ih * scale)
    x, y = box['x'] + (box['w'] - w) // 2, box['y'] + max(0, (box['h'] - cap_h - h) // 2)
    pic = slide.shapes.add_picture(io.BytesIO(png_bytes), Emu(x), Emu(y), Emu(w), Emu(h))
    cap = slide.shapes.add_textbox(Emu(box['x']), Emu(y + h + 60000), Emu(box['w']), Emu(cap_box_h))
    write_frame(cap, [cap_text], fit_size([cap_text], box['w'], cap_box_h, 12, 9),
                color=RGBColor(0x55, 0x55, 0x55))
    return pic


def lead_strip(slide, box, texts, max_pt=18, min_pt=12):
    """Slim textbox at the top of a plan-mode content box: lead-in bullets
    that share a slide with a table or figure crop stay above the graphic
    instead of being written into the same area or dropped."""
    w = max(1, box['w'] - 182880)
    lines = sum(max(1, math.ceil(text_w(t, 18) / w)) for t in texts)
    h = int(min(box['h'] * 0.35, max(360000, lines * 18 * 12700 * 2.2 + 80000)))
    rep = fit_size_report(texts, box['w'], h, max_pt, min_pt, bullet=True)
    tb = slide.shapes.add_textbox(Emu(box['x']), Emu(box['y']), Emu(box['w']), Emu(h))
    write_frame(tb, texts, rep['size'], space_after_pt=6, line_spacing=1.05)
    return h, rep

# --------------------------------------------------------------------------- notes / titles / timing

CUES = {
    'question': ('Open by naming the comparison the source asks about and the conditions attached to it.', '开场点名论文要回答的问题与附带条件。'),
    'method': ('Explain how the comparison was run: what was held fixed and what was measured.', '说明实验如何开展：固定了什么、测量了什么。'),
    'result': ('Point at the table and name what it reports; keep the qualifier as printed.', '指向结果并说明其报告内容；保留原文限定语。'),
    'table': ('Read the table rows in order, keep every unit as printed, and say which group each value belongs to.', '逐行读表，保留每个单位，说明每组数值的归属。'),
    'figure': ('Describe what the figure encodes and what it does not show; do not read it as measured data unless the caption says so.', '描述该图表达什么、不表达什么；除非题注说明，不当作实测数据。'),
    'limit': ('Name the limits and close on what the evidence supports.', '逐条说明限制，并收束在证据支持的结论上。'),
    'text': ('State the claim and tie it to the page it came from.', '陈述该页主张，并回到其来源页。')}

def extract_numbers(text):
    return re.findall(r'-?\d+(?:\.\d+)?(?:\s?(?:%|°C|°F|lux|nm|µm|um|mm|cm|km|m|s|ms|min|h|g|mg|kg|ml|mL|L|M|mM|µM|μM|Hz|kHz|MHz|eV|V|mV|A|mA|Ω|Pa|kPa|MPa|J|kJ|W|mW|K|dB|ppm|ppb))?', text)

def make_notes(c, next_hint, secs, lang='en', context_claim=None, limit_sentences=None,
               no_significance=False, extra_cue=''):
    """Speaker notes in the workorder language: cue + verbatim numbers +
    transition + source page; never a copy of the slide's sentences."""
    zh = (lang == 'zh')
    parts = [('要点：' if zh else 'Cue: ') + (extra_cue or
             CUES.get(c.get('kind', 'text'), CUES['text'])[1 if zh else 0])]
    if c.get('rows'):
        parts.append(('逐行：' if zh else 'Rows: ') + '; '.join(
            '%s = %s' % (r[0], r[1]) for r in c['rows'][:8]) + '.')
    else:
        nums = [n.strip() for n in extract_numbers(c.get('quote', '')) if re.search(r'\d', n)]
        if nums:
            parts.append(('精确保留数值：' if zh else 'Keep exactly: ')
                         + ', '.join(dict.fromkeys(nums[:8])) + '.')
    if c.get('kind') == 'method' and context_claim:
        ctx = norm_(context_claim.get('quote') or '')
        if ctx:
            parts.append(('问题页上下文：' if zh else 'Context from the question: ') + ctx)
    if c.get('kind') == 'limit':
        for s in (limit_sentences or []):
            parts.append(('“%s”限定结论的适用范围。' if zh else '"%s" bounds the stated scope.')
                         % s.rstrip('.'))
        if no_significance:
            parts.append('明确声明：不声称统计显著性。' if zh
                         else 'State plainly that no statistical significance is claimed.')
    if next_hint:
        parts.append(next_hint)
    if zh:
        txt = '讲解（%d 秒）：' % secs + '｜'.join(parts)
        return txt + ('｜来源：第 %d 页。' % c['page'] if c.get('page') else '')
    txt = 'Talk (%d s): ' % secs + ' '.join(parts)
    return txt + (' Source: p%d.' % c['page'] if c.get('page') else '')

def next_hint_for(role, next_role, lang='en'):
    zh = (lang == 'zh')
    if not next_role:
        return ''
    if role == 'opening':
        return '过渡：下一页介绍实验如何开展。' if zh else 'Next: how the comparison was run.'
    if role == 'findings' and next_role in ('result_table', 'table', 'figure'):
        return '过渡：下一页给出报告数值。' if zh else 'Next: the reported values.'
    return '过渡：下一页说明证据未覆盖的范围。' if zh else 'Next: what the evidence does not cover.'

def short_title(t, limit=70):
    t = norm_(t)
    if len(t) <= limit:
        return t
    cut = t[:limit - 3]
    return (cut.rsplit(' ', 1)[0] if ' ' in cut else cut).rstrip(' ,;:') + '...'

def slide_bullets(c, role, context_claim=None):
    """Concise bullets copied from source sentences; method sentences split
    before their numeric design clause; question conditions kept as context."""
    sents = c.get('sentences') or ([c.get('quote')] if c.get('quote') else [])
    sents = [norm_(s) for s in sents if norm_(s) and not is_caption_start(s)]
    out = []
    for s in sents:
        if role == 'findings' and c.get('kind') == 'method':
            parts = re.split(r'\s+(?:on|across)\s+(?=\d)', s, maxsplit=1, flags=re.I)
            if len(parts) == 2:
                out.extend([parts[0].strip(' ;,:') + '.', parts[1].strip(' ;,:') + '.'])
                continue
        out.append(s)
    if role == 'findings' and c.get('kind') == 'method' and context_claim:
        m = re.search(r'\b(?:under|with|in)\s+([^?.!]+)', context_claim.get('quote') or '')
        if m and norm_(m.group(1)).strip(' .,;'):
            out.append(norm_(m.group(1)).strip(' .,;')[:1].upper()
                       + norm_(m.group(1)).strip(' .,;')[1:] + '.')
    return list(dict.fromkeys(out))[:4]

REFRAME = {'question': ('Research question', '研究问题'),
           'method': ('How the study was run', '实验如何开展'),
           'result': ('What the measurements show', '测量结果'),
           'limit': ('Scope and limits of the evidence', '证据的适用范围与限制')}

def claim_title(c, lang='en'):
    """Slide title: the source's own conclusion sentence where one exists
    (question/method/result/limit); table/figure pages keep the printed label
    plus caption.  Topic-only labels ('Methods', 'Limitations') are only a
    fallback when the claim has no sentence at all."""
    if not c:
        return ''
    k = c.get('kind', '')
    limit = 60 if lang == 'zh' else 90
    if k in ('question', 'method', 'result', 'limit'):
        q = short_title(c.get('quote') or '', limit)
        if q:
            return q
        return REFRAME[k][1 if lang == 'zh' else 0]
    if k in ('table', 'figure'):
        return short_title('%s: %s' % (c.get('label', k.title()), c.get('title') or 'reported values'))
    return short_title(c.get('title') or 'Claim')

def split_seconds(total, weights, min_sec=0):
    """Integer split by weight; the total always equals the budget exactly.
    With min_sec>0 every page keeps at least min_sec seconds (the remainder is
    redistributed from the largest pages) - a content page is never left at 0."""
    n = len(weights)
    if n == 0:
        return []
    if total <= 0:
        return [0] * n
    if min_sec > 0 and total < min_sec * n:
        min_sec = max(0, total // n)
    if min_sec > 0:
        rest = total - min_sec * n
        sub = split_seconds(rest, list(weights), min_sec=0)
        return [min_sec + s for s in sub]
    tot = sum(weights) or 1.0
    raw = [total * w / tot for w in weights]
    base = [int(math.floor(x)) for x in raw]
    order = sorted(range(n), key=lambda j: raw[j] - base[j], reverse=True)
    for i in range(total - sum(base)):
        base[order[i % n]] += 1
    return base

def _seconds_for(plan_secs, total, weights):
    """Integer seconds per slide summing EXACTLY to total.  A complete plan
    whose integer seconds already sum to total is kept verbatim.  Otherwise
    the given seconds act as relative weights (missing / non-integer slots
    fall back to the content weights) and are scaled to the budget: a plan
    that over- or under-spends never pushes a page negative or dumps the
    whole difference on the last page."""
    n = len(weights)
    if n == 0:
        return []
    total = max(0, int(total or 0))
    if total == 0:
        return [0] * n
    given = list(plan_secs or [])[:n] + [None] * max(0, n - len(plan_secs or []))
    clean = [s if (isinstance(s, int) and not isinstance(s, bool) and s >= 0) else None
             for s in given]
    if all(s is not None for s in clean) and sum(clean) == total:
        return clean
    w = [(float(clean[i]) if clean[i] is not None else float(max(0.01, weights[i])))
         for i in range(n)]
    if sum(w) <= 0:
        w = [1.0] * n
    return split_seconds(total, w)

# --------------------------------------------------------------------------- deck build (auto + plan)

def _open_slide(prs, tpl, lay_role):
    lay = tpl.pick_layout(lay_role)
    slide = prs.slides.add_slide(prs.slide_layouts[lay['index']])
    if not hasattr(tpl, '_used'):
        tpl._used = set()
    tpl._used.add(lay['name'])
    return slide, lay

def _set_title(title_ph, text, size=24, center=False, max_pt=None, min_pt=20):
    if title_ph is None or not text:
        return None
    size = fit_size([text], int(title_ph.width), int(title_ph.height),
                    max_pt or size, min_pt) if max_pt else size
    write_frame(title_ph, [text], size, bold=True,
                align=PP_ALIGN.CENTER if center else None, line_spacing=1.0)
    return size

def _textbox(slide, x, y, w, h, texts, size, color=None):
    tb = slide.shapes.add_textbox(Emu(x), Emu(y), Emu(w), Emu(h))
    write_frame(tb, texts, size, color=color)
    return tb

def _no_claim_slide(slide, lay, tpl, title, msg, notes):
    _set_title(title_placeholder(slide), title)
    box = box_for(body_placeholder(slide, lay)[1], tpl, slide)
    if msg:
        _textbox(slide, box['x'], box['y'], box['w'], 400000, [msg], 16,
                 color=RGBColor(0x55, 0x55, 0x55))
    slide.notes_slide.notes_text_frame.text = notes


def _no_claim_notes(sec, zh, msg_zh, msg_en):
    return (('讲解（%d 秒）：' if zh else 'Talk (%d s): ') % sec) + (msg_zh if zh else msg_en)

def build_deck(plan, claims, workorder, tpl, out_pptx, pdf, title_front, lang='en'):
    """Auto mode: role plan -> slides in the template's own layouts."""
    prs = tpl.prs
    remove_all_slides(prs)
    total = int(workorder.get('total_seconds', 120) or 120)
    weights = []
    for role, cs in plan:
        w = max(12.0, len(' '.join(((c.get('full') or c.get('title') or '') if c else '')
                                    for c in cs)) / 6.5)
        if any(c.get('kind') == 'table' for c in cs):
            w += 18.0
        weights.append(w * 1.15 if role == 'closing' else w)
    n_pages = len(plan)
    min_sec = 10 if total >= 10 * n_pages else 0
    secs = split_seconds(total, weights, min_sec=min_sec)
    empty = [i for i, (_, cs) in enumerate(plan) if not cs or all(c is None for c in cs)]
    if empty and total > 0:
        spare = sum(secs[i] for i in empty)
        for i in empty:
            secs[i] = 0
        wide = [i for i in range(len(secs)) if i not in empty] or [0]
        if wide:
            floor_wide = 10 if spare >= 10 * len(wide) else 0
            for i, a in zip(wide, split_seconds(spare, [weights[i] for i in wide],
                                                 min_sec=floor_wide)):
                secs[i] += a
            if all(s == 0 for s in secs):
                secs = split_seconds(total, weights, min_sec=0)
    slides_info, n = [], len(plan)
    limit_sents = limit_sentences_from_claims(claims)
    no_sig = _wants_no_significance(workorder)
    zh = (lang == 'zh')
    for pi, ((role, cs), sec) in enumerate(zip(plan, secs)):
        lay_role = 'opening' if pi == 0 else ('closing' if role == 'closing' else
                    ('table_only' if role in ('result_table', 'table', 'figure', 'supp_excluded')
                     else 'findings'))
        slide, lay = _open_slide(prs, tpl, lay_role)
        title_ph, (body_sh, body_ph) = title_placeholder(slide), body_placeholder(slide, lay)
        box = box_for(body_ph, tpl, slide)
        nh = next_hint_for(role, plan[pi + 1][0] if pi + 1 < n else None, lang)
        title_text, notes, c = '', '', cs[0] if cs else None
        fit_info = {'fit_action': 'fits', 'font_pt': None, 'fit_overflow': False,
                    'estimated_lines': 0, 'title_pt': None}
        if role == 'opening':
            if c is None and title_front:
                c = {'kind': 'doc_title', 'title': title_front[0], 'quote': title_front[0],
                     'page': title_front[1]}
            if c is not None:
                title_text = short_title((title_front or [None])[0] or c.get('title') or 'Talk', 60)
                _set_title(title_ph, title_text, max_pt=34, min_pt=24, center=True)
                sub = subtitle_placeholder(slide)
                if sub is not None:
                    sub_text = c.get('quote') or c.get('title') or ''
                    write_frame(sub, [sub_text], fit_size([sub_text], int(sub.width),
                                int(sub.height), 20, 12), align=PP_ALIGN.CENTER, line_spacing=1.05)
                notes = make_notes(c, nh, sec, lang)
            else:
                title_text = 'No source-backed opening'
                _no_claim_slide(slide, lay, tpl, title_text, '', _no_claim_notes(
                    sec, zh, '未在 PDF 中找到有来源支撑的开场主张。',
                    'no source-backed opening claim found in the PDF.'))
                notes = slide.notes_slide.notes_text_frame.text
        elif role in ('result_table', 'table') and any(x.get('kind') == 'table' for x in cs):
            tbl_c = next((x for x in cs if x.get('kind') == 'table'), cs[-1])
            title_text = claim_title(tbl_c, lang)
            _set_title(title_ph, title_text)
            y = box['y']
            if role == 'result_table':
                res_c = next((x for x in cs if x.get('kind') != 'table'), None)
                rpars = [s for s in (res_c.get('sentences') or [res_c.get('quote', '')])
                         if s and not is_caption_start(s)] if res_c else []
                if rpars:
                    _textbox(slide, box['x'], y, box['w'], 600000, rpars,
                             fit_size(rpars, box['w'], 620000, 16, 11))
                    y += 620000
            tbox = {'x': box['x'], 'y': y, 'w': box['w'],
                    'h': max(500000, box['y'] + box['h'] - y - 330000)}
            _, tbl_h = add_native_table(slide, tbox, tbl_c.get('rows', []),
                                        tbl_c.get('label', 'Table'), tbl_c.get('title', ''), tpl,
                                        header=tbl_c.get('header'))
            _textbox(slide, box['x'], y + tbl_h + 60000, box['w'], 300000,
                     ['%s. %s' % (tbl_c.get('label', 'Table'), tbl_c.get('title', ''))], 11,
                     color=RGBColor(0x55, 0x55, 0x55))
            notes = make_notes(tbl_c, nh, sec, lang)
        elif role in ('table', 'figure', 'supp_excluded'):
            if c is None:
                title_text = '支撑材料未进入主线' if zh else 'Supporting material kept out of the main talk'
                note = ('源文中的补充材料被有意排除在主线证据页之外；排除项见 result.json（SUPPLEMENTARY_EXCLUDED）。'
                        if zh else 'Supplementary material was deliberately kept off the main '
                        'evidence slides; see result.json (SUPPLEMENTARY_EXCLUDED).')
                _no_claim_slide(slide, lay, tpl, title_text, note, _no_claim_notes(
                    sec, zh, '该支撑项不是主线证据，明确说明其被排除。',
                    'supporting item is not main evidence; say it is kept off the main slides.'))
                notes = slide.notes_slide.notes_text_frame.text
            else:
                title_text = claim_title(c, lang)
                _set_title(title_ph, title_text, 22)
                cap_text = '%s. %s' % (c.get('label', 'Figure'), c.get('title', ''))
                _textbox(slide, box['x'], box['y'], box['w'], 700000, [cap_text],
                         fit_size([cap_text], box['w'], 700000, 18, 12),
                         color=RGBColor(0x55, 0x55, 0x55))
                hint = ('本页为题注指针；放映前请用 --plan 的 figure_crop 嵌入源 PDF 裁图。' if zh
                        else 'This slide is a caption pointer; crop and embed the figure from the '
                             'PDF page (plan mode figure_crop) before presenting it.')
                _textbox(slide, box['x'], box['y'] + 760000, box['w'], 500000, [hint], 12,
                         color=RGBColor(0x77, 0x77, 0x77))
                notes = make_notes(c, nh, sec, lang)
        else:
            context_c = cs[1] if (c is not None and c.get('kind') == 'method' and len(cs) > 1) else None
            if c is not None:
                title_text = claim_title(c, lang)
                _set_title(title_ph, title_text)
                texts = slide_bullets(c, role, context_c)
                if role == 'closing' and no_sig:
                    disclaimer = '不声称统计显著性。' if zh else 'No statistical significance is claimed.'
                    if disclaimer not in texts:
                        texts.append(disclaimer)
                if texts:
                    rep = fit_size_report(texts, box['w'], box['h'], 22, 12, bullet=True)
                    fit_info.update({'fit_action': rep['fit_action'], 'font_pt': rep['size'],
                                     'fit_overflow': rep['overflow'],
                                     'estimated_lines': rep['estimated_lines']})
                    if body_sh is not None:
                        write_frame(body_sh, texts, rep['size'], space_after_pt=8,
                                    line_spacing=1.05)
                    else:
                        _textbox(slide, box['x'], box['y'], box['w'], box['h'], texts,
                                 rep['size'])
                notes = make_notes(c, nh, sec, lang, context_claim=context_c,
                                   limit_sentences=(limit_sents if role == 'closing' else None),
                                   no_significance=(role == 'closing' and no_sig))
            else:
                title_text = '无来源支撑的主张' if zh else 'No source-backed claim'
                _no_claim_slide(slide, lay, tpl, title_text,
                                '本页没有有来源支撑的内容，见 result.json。' if zh
                                else 'No source-backed content for this page - see result.json.',
                                _no_claim_notes(sec, zh, '本页未找到有来源支撑的主张，如实说明。',
                                                'no source-backed claim found in the PDF for this page; say so.'))
                notes = slide.notes_slide.notes_text_frame.text
        for sh in list(slide.placeholders):
            if sh.has_text_frame and not sh.text_frame.text.strip() and sh is not title_ph \
                    and ph_kind({'type': str(sh.placeholder_format.type)}) in ('body', 'subtitle'):
                sh._element.getparent().remove(sh._element)
        if not slide.has_notes_slide or not slide.notes_slide.notes_text_frame.text.strip():
            slide.notes_slide.notes_text_frame.text = notes
        slides_info.append({'slide': pi + 1, 'role': role, 'layout': lay['name'],
                            'title': title_text, 'seconds': sec, 'notes': notes, 'bullets': [],
                            'fit_action': fit_info['fit_action'],
                            'font_pt': fit_info['font_pt'],
                            'fit_overflow': fit_info['fit_overflow'],
                            'estimated_lines': fit_info['estimated_lines']})
    prs.save(out_pptx)
    ooxml = validate_ooxml(out_pptx)
    return secs, slides_info, ooxml

def build_deck_from_plan(plan, workorder, tpl, out_pptx, pdf):
    """Agent co-authoring mode: plan.json drives every slide (title, bullets,
    multi-column native table, real PDF figure crop, notes, seconds,
    sources); the deck is still built from the template's own layouts."""
    prs = tpl.prs
    remove_all_slides(prs)
    specs = plan.get('slides') or []
    if not specs:
        raise ValueError('plan.json has no slides[] entries; no deck was built')
    lang = language_of(workorder, plan)
    weights = [max(12.0, len(str(s.get('title', '')) + ' '.join(s.get('bullets') or [])) / 6.5
                  + (18.0 if s.get('table') else 0)) for s in specs] or [1.0]
    secs = _seconds_for([s.get('seconds') for s in specs],
                        int(workorder.get('total_seconds', 0) or 0), weights)
    slides_info, figure_errors = [], []
    for pi, sp in enumerate(specs):
        role = 'opening' if pi == 0 and not (sp.get('table') or sp.get('figure_crop')) else (
            'result_table' if sp.get('table') else ('figure' if sp.get('figure_crop') else 'findings'))
        if pi == len(specs) - 1 and role == 'findings':
            role = 'closing'
        lay_role = 'table_only' if (sp.get('table') or sp.get('figure_crop')) else (
            'closing' if role == 'closing' else role)
        slide, lay = _open_slide(prs, tpl, lay_role)
        title_text = str(sp.get('title') or '')
        title_ph, (body_sh, body_ph) = title_placeholder(slide), body_placeholder(slide, lay)
        box = box_for(body_ph, tpl, slide)
        _set_title(title_ph, title_text, max_pt=34, center=(pi == 0))
        if pi == 0 and sp.get('subtitle'):
            sub = subtitle_placeholder(slide)
            if sub is not None:
                write_frame(sub, [str(sp['subtitle'])], 20, align=PP_ALIGN.CENTER, line_spacing=1.05)
        bullets = [str(b) for b in (sp.get('bullets') or []) if str(b).strip()]
        tbl = sp.get('table') or {}
        crop = sp.get('figure_crop') or {}
        content = dict(box)
        fit = {'fit_action': 'fits', 'font_pt': None, 'fit_overflow': False,
               'estimated_lines': 0, 'max_pt': None, 'min_pt': 12}
        table_fit = None
        if bullets:
            if tbl or crop:
                # bullets share the slide with a table/figure: give them a strip
                # above it; never write them into the graphic's own area
                strip_h, strip_rep = lead_strip(slide, box, bullets)
                fit.update({'fit_action': strip_rep['fit_action'],
                            'font_pt': strip_rep['size'],
                            'fit_overflow': strip_rep['overflow'],
                            'estimated_lines': strip_rep['estimated_lines'],
                            'max_pt': strip_rep['max_pt'], 'min_pt': strip_rep['min_pt']})
                content = {'x': box['x'], 'y': box['y'] + strip_h + 60000, 'w': box['w'],
                           'h': max(200000, box['h'] - strip_h - 60000)}
            elif body_sh is not None:
                rep = fit_size_report(bullets, box['w'], box['h'], 22, 12, bullet=True)
                fit.update({'fit_action': rep['fit_action'], 'font_pt': rep['size'],
                            'fit_overflow': rep['overflow'],
                            'estimated_lines': rep['estimated_lines'],
                            'max_pt': rep['max_pt'], 'min_pt': rep['min_pt']})
                write_frame(body_sh, bullets, rep['size'], space_after_pt=8, line_spacing=1.05)
            else:
                rep = fit_size_report(bullets, box['w'], box['h'], 22, 12, bullet=True)
                fit.update({'fit_action': rep['fit_action'], 'font_pt': rep['size'],
                            'fit_overflow': rep['overflow'],
                            'estimated_lines': rep['estimated_lines'],
                            'max_pt': rep['max_pt'], 'min_pt': rep['min_pt']})
                _textbox(slide, box['x'], box['y'], box['w'], box['h'], bullets, rep['size'])
        if tbl:
            rows_in = [[str(c) for c in r] for r in (tbl.get('rows') or [])]
            _, tbl_h = add_native_table(slide, content, rows_in,
                                        str(tbl.get('label') or 'Table'), str(tbl.get('title') or ''), tpl,
                                        header=[str(h) for h in (tbl.get('header') or [])])
            needed = 380000 * (len(rows_in) + 1) + 40000
            table_fit = {'rows_including_header': len(rows_in) + 1, 'needed_height': needed,
                         'box_height': content['h'],
                         'fit_action': 'fits' if needed <= content['h'] else 'table_height_clipped'}
        if crop:
            try:
                add_figure_picture(slide, content, pdf.crop_png(int(crop.get('page', 1)), crop.get('bbox')),
                                   str(crop.get('caption') or ''),
                                   str(crop.get('kind') or 'experimental'), lang)
            except Exception as e:
                figure_errors.append({'slide': pi + 1, 'error': str(e)})
        src = (sp.get('sources') or [{}])[0]
        c = {'kind': 'table' if tbl else ('figure' if crop else 'text'),
             'rows': [[str(x) for x in r] for r in (tbl.get('rows') or [])],
             'quote': str(src.get('quote') or ' '.join(bullets)),
             'page': int(src.get('page') or 0) or None}
        notes = make_notes(c, '', secs[pi], lang, extra_cue=str(sp.get('notes') or ''))
        slide.notes_slide.notes_text_frame.text = notes
        slides_info.append({'slide': pi + 1, 'role': role, 'layout': lay['name'],
                            'title': title_text, 'seconds': secs[pi], 'notes': notes,
                            'bullets': [{'text': b} for b in bullets],
                            'fit_action': fit['fit_action'], 'font_pt': fit['font_pt'],
                            'fit_overflow': fit['fit_overflow'],
                            'estimated_lines': fit['estimated_lines'],
                            'fit_max_pt': fit['max_pt'], 'fit_min_pt': fit['min_pt'],
                            'table_fit': table_fit})
    prs.save(out_pptx)
    ooxml = validate_ooxml(out_pptx)
    return secs, slides_info, figure_errors, ooxml
