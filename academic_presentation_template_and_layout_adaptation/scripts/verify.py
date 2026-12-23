# -*- coding: utf-8 -*-
"""One-step adapt -> editable PPTX -> PDF/preview -> verified result.json. Shortest use: python -B verify.py --case /input/case.json --out /app/output..."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape as _xml_escape

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LXML_SPEC = 'lxml>=5,<7'
LXML_INSTALL = 'pip install "lxml>=5,<7"'
LXML_MISSING = 'Missing required dependency: lxml; install with pip install "lxml>=5,<7"'

# The OOXML layer needs lxml.  Import it defensively so that a missing package
# still produces a structured result.json instead of a bare traceback.
try:
    import pptxlib as P
    import tplmodel as T
    from adapt import adapt, sha256
    from export import export_pdf
    DEPENDENCY_ERROR = None
except ImportError as exc:  # missing lxml (or a sibling module) at import time
    P = None
    T = None
    adapt = None
    export_pdf = None
    sha256 = None
    DEPENDENCY_ERROR = str(exc) or exc.__class__.__name__

if P is not None:
    A_NS, R_NS, P_NS = P.A_NS, P.R_NS, P.P_NS
else:  # module import failed: keep constants so a structured result can still be written
    A_NS = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    R_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    P_NS = 'http://schemas.openxmlformats.org/presentationml/2006/main'

def read_json(path):
    return json.loads(Path(path).read_text('utf-8-sig'))

def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), 'utf8')
    os.replace(tmp, path)

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()

# Language-agnostic key vocabularies: a key matches a concept when its
# normalised form equals an exact alias or contains an unambiguous term.
PAGE_EXACT = {'page', 'pages', 'slide', 'slides', 'index', 'no', 'num', 'number', '页', '页码', '页序', '页面', '编号', '序号', '第几页'}
PAGE_CONTAINS = ('页', 'page', 'slide')
LAYOUT_EXACT = {'layout', 'layout_name', 'layoutname', 'master_layout', '版式', '母版版式', '版式名'}
LAYOUT_CONTAINS = ('版式', 'layout')
SECONDS_EXACT = {'seconds', 'second', 'secs', 'sec', 'duration', '时长', '秒', '秒数'}
SECONDS_CONTAINS = ('秒', 'duration', 'seconds', '时长')
TOTAL_EXACT = {'total_seconds', 'total_duration', '总时长', '总秒数', '总时长秒'}
TOTAL_CONTAINS = ('total_seconds', '总时长', '总秒数')
SOURCES_EXACT = {'sources', 'source', '材料', '来源', '素材', '引用', '参考'}
SOURCES_CONTAINS = ('source', '来源', '材料', '素材')
STATUS_EXACT = {'completion_status', 'required_status', 'success_status', 'status_on_completion', 'completion_state', 'required_state', 'expected_status', 'status', '成功状态值', '成功状态', '完成状态', '完成状态值', '状态值', '状态措辞', '状态'}
STATUS_CONTAINS = ('状态', 'status')
CASE_ID_EXACT = {'case_id', 'caseid', 'id', '案例id', '案例编号', '编号'}
CASE_ID_CONTAINS = ('case_id', '案例')
WORKORDER_EXACT = {'workorder', 'work_order', 'order', 'plan', '任务', '工单', '任务书', '任务单', '计划'}
WORKORDER_CONTAINS = ('工单', 'workorder', 'work_order', '任务书')
# Output-contract container keys, English and Chinese: the contract may sit
# under output_contract / 输出契约 / 评标 ... and list its fields under
# required / fields / 必填字段 / 字段列表 ... in either language.
CONTRACT_TOP_EXACT = {'output_contract', '输出契约', '交付契约', '契约', '评标'}
CONTRACT_INNER_EXACT = ('required', 'fields', 'properties', 'schema', '必填字段',
                        '字段', '输出字段', '字段列表', '验收字段', '必需字段', '契约字段')

def _norm_key(key):
    return re.sub(r'[\s_\-·・]+', '', str(key)).casefold()

def key_is(key, exact, contains=()):
    k = _norm_key(key)
    if k in {_norm_key(x) for x in exact}:
        return True
    return any(str(t).casefold() in k for t in contains)

def pick_value(item, exact, contains=()):
    """First (key, value) of a dict whose key matches the concept."""
    for k, v in item.items():
        if key_is(k, exact, contains):
            return k, v
    return None, None

def walk_keyed_strings(obj, depth=4, prefix=''):
    """Yield (keypath, string-value) for every nested string value."""
    if depth < 0 or obj is None:
        return
    if isinstance(obj, str):
        yield prefix, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            kp = (prefix + '.' + str(k)) if prefix else str(k)
            for pair in walk_keyed_strings(v, depth - 1, kp):
                yield pair
    elif isinstance(obj, list):
        for v in obj:
            for pair in walk_keyed_strings(v, depth - 1, prefix):
                yield pair

def page_layout_containers(obj, depth=4):
    """Every list-of-dict / numbered-dict container that maps pages to layouts."""
    out = []
    def scan(node, d):
        if d < 0 or not isinstance(node, dict):
            return
        for k, v in node.items():
            if isinstance(v, dict) and v:
                numbered = all(str(x).strip().lstrip('-').isdigit() for x in v)
                if numbered and all(isinstance(x, str) for x in v.values()):
                    out.append(('dict', v))
                else:
                    scan(v, d - 1)
            elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                if any(pick_value(x, LAYOUT_EXACT, LAYOUT_CONTAINS)[1] is not None
                       for x in v):
                    out.append(('list', v))
            elif isinstance(v, list) and v and all(isinstance(x, str) for x in v) \
                    and key_is(k, LAYOUT_EXACT, LAYOUT_CONTAINS):
                out.append(('list-str', v))
    scan(obj if isinstance(obj, dict) else {}, depth)
    return out

def case_id_of(case):
    if not isinstance(case, dict):
        return 'unknown'
    k, v = pick_value(case, CASE_ID_EXACT, CASE_ID_CONTAINS)
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, (int, float)):
        return str(v)
    return 'unknown'

def compact(s):
    return re.sub(r'\s+', '', s or '').casefold()

BULLET_CHARS = '•·▪●◦‣⁃*'
_NUM_TOKEN = r'\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?%?'
_NUM_FULL = re.compile(r'\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)?%?\Z')
_LATIN_TOKEN = r"[A-Za-z][A-Za-z0-9'’\-]*"
_CJK_TOKEN = r'[\u3400-\u9fff]+'
_CJK_FULL = re.compile(r'[\u3400-\u9fff]+\Z')
_TOKEN_RE = re.compile('%s|%s|%s' % (_NUM_TOKEN, _LATIN_TOKEN, _CJK_TOKEN))
_HAS_DIGIT = re.compile(r'\d')

def clean_render(s):
    """Bullet-free, single-space, casefolded text for render comparisons."""
    s = re.sub('[%s]' % BULLET_CHARS, '', s or '')
    s = re.sub(r'(?m)^\s*[-–—]\s+', '', s)
    return re.sub(r'\s+', ' ', s).strip().casefold()

def paragraph_segments(pkg, part):
    """Visible text per paragraph; table cells yield one segment per cell
    paragraph, so each semantic fragment is checked on its own."""
    root = pkg.load(part)
    if root is None:
        return []
    out = []
    for p in root.el.iter('{%s}p' % A_NS):
        text = ''.join(e.text or '' for e in p.iter()
                       if isinstance(e.tag, str) and e.tag == '{%s}t' % A_NS)
        if text and text.strip():
            out.append(text)
    return out

def render_tokens(segment):
    """Substantive tokens: full scientific number strings (1,204 / 0.25 / 98%),
    Latin words, and CJK runs."""
    return [m.group(0) for m in _TOKEN_RE.finditer(clean_render(segment))]

def _token_in(token, page_norm, page_compact):
    if _CJK_FULL.match(token):
        return token in page_compact or all(c in page_compact for c in token)
    esc = re.escape(token)
    if _NUM_FULL.match(token):
        return re.search(r'(?<![0-9.,])%s(?![0-9])(?![.,][0-9])' % esc,
                         page_norm) is not None
    return re.search(r'(?<![0-9A-Za-z])%s(?![0-9A-Za-z])' % esc,
                     page_norm) is not None

def rendered_text_ok(segments, page_text):
    """Reading-order-agnostic coverage check. Each paragraph first tries the
    contiguous substring fast path; if pdftotext/LibreOffice column layout
    interleaved the words, every token (numbers included) must still appear on
    the page. Genuinely missing text or numbers keep failing."""
    page_norm = clean_render(page_text)
    if not page_norm:
        return not segments
    page_compact = re.sub(r'\s+', '', page_norm)
    for seg in segments:
        segc = re.sub(r'\s+', '', clean_render(seg))
        if segc and segc in page_compact:
            continue
        toks = render_tokens(seg)
        if toks and not all(_token_in(t, page_norm, page_compact) for t in toks):
            return False
    return True

def strings(pkg, part):
    root = pkg.load(part)
    if root is None:
        return []
    return [e.text for e in root.el.iter()
            if isinstance(e.tag, str) and e.tag == '{%s}t' % A_NS and e.text]

def contract_fields(case):
    """Field names the case's output contract requires, in any spelling."""
    raw = None
    if isinstance(case, dict):
        for k, v in case.items():
            if key_is(k, CONTRACT_TOP_EXACT) and isinstance(v, (list, dict)):
                raw = v
                break
    if raw is None:
        # the contract may live under a differently named top-level key; find
        # a dict that carries a field-list container in any language
        for v in (case or {}).values() if isinstance(case, dict) else []:
            if isinstance(v, dict) and any(
                    isinstance(v.get(k), (list, dict)) for k in CONTRACT_INNER_EXACT):
                raw = v
                break
    if raw is None:
        return []
    if isinstance(raw, dict):
        picked = None
        for key in CONTRACT_INNER_EXACT:
            val = raw.get(key)
            if isinstance(val, list):
                picked = val
                break
            if isinstance(val, dict):
                picked = list(val.keys())
                break
        raw = picked if picked is not None else list(raw.keys())
    out = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for key in ('name', 'field', 'key'):
                    if isinstance(item.get(key), str):
                        out.append(item[key])
                        break
                else:
                    req = item.get('required')
                    if isinstance(req, list):
                        out.extend(x for x in req if isinstance(x, str))
    return list(dict.fromkeys(out))

def initial_result(case):
    result = {
        'case_id': case_id_of(case or {}),
        'status': 'partial',
        'editable_source': None,
        'export_artifact': None,
        'content_map': [],
        'compliance_checks': {},
        'exceptions': [],
        'limitations': ['Inspect rendered previews for visual overlap, line breaks and font substitution.'],
    }
    if result['case_id'] == 'unknown':
        result['limitations'].append(
            'case_id not found in case.json; reported as "unknown" because the '
            'case is empty, unreadable or carries no identifier key.')
    for field in contract_fields(case or {}):
        if field not in result:
            result[field] = None
    return result

# Aliases keep result.json readable when the case spells contract fields in a
# different language; values are mirrored from the canonical fields at save time.
FIELD_ALIASES = {
    'status': ('状态', '状态值', '完成状态'), 'editable_source': ('可编辑文件', '可编辑演示文件',
                                                                  'editable_pptx', 'editable_deck',
                                                                  'editable_presentation'),
    'export_artifact': ('导出文件', '导出件', 'export_pdf', 'rendered_pdf', 'export_file'),
    'content_map': ('页级映射', '页级证据映射', '逐页映射', 'page_map',
                    'page_evidence_map', 'evidence_map'),
    'compliance_checks': ('合规检查', '检查项', 'checks', 'compliance'),
    'exceptions': ('异常', '异常列表', 'errors', 'issues'),
    'case_id': ('案例ID', '案例编号', 'caseid'), 'required_status': ('要求状态', '成功状态值'),
    'export_log': ('导出日志',), 'export_engine': ('导出引擎',),
    'dependency_check': ('依赖检查',), 'sources': ('来源', 'evidence_sources', 'source_map'),
    'limitations': ('限制', '局限性'), 'template_spec': ('模板规格', 'template_contract'),
}
ALIAS_TO_CANON = {a: c for c, al in FIELD_ALIASES.items() for a in al}

# Fields this verifier fills itself; anything else named by a case contract is
# reported as unmapped rather than silently left null.
CANONICAL_RESULT_KEYS = {
    'case_id', 'status', 'editable_source', 'export_artifact', 'content_map',
    'compliance_checks', 'exceptions', 'limitations', 'sources', 'required_status',
    'required_status_source', 'hashes', 'plan', 'inputs', 'dependency_check',
    'scale', 'app_props_synced', 'export_engine', 'export_log', 'template_spec',
    'ooxml_validation', 'render_check', 'verify_replay', 'unmapped_contract_fields',
}

def sync_aliases(result):
    """Mirror canonical field values into language-variant contract aliases."""
    for canon, aliases in FIELD_ALIASES.items():
        for alias in aliases:
            if alias in result and canon in result:
                result[alias] = result[canon]
    return result

def json_active():
    return P is not None and adapt is not None and export_pdf is not None

def dependency_failure(out, case_path, error):
    """Write a structured result.json when a required module is unavailable. Reads --case for the case_id and output_contract names, then reports the fail..."""
    case = {}
    read_error = None
    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            case = {}
            read_error = 'case.json is not a JSON object'
    except Exception as exc:
        read_error = '%s: %s' % (type(exc).__name__, str(exc)[:200])
    result = initial_result(case)
    result['status'] = 'failed'
    hint = 'Missing required dependency: lxml; install with ' + LXML_INSTALL
    message = error or 'lxml is not importable'
    result['exceptions'] = [hint, 'Import error: ' + message]
    if read_error:
        result['exceptions'].append('case.json unreadable: ' + read_error)
    result['limitations'] = [
        'No PPTX/PDF was produced: the OOXML layer requires lxml and the import failed.',
        'Install the dependency (%s) and re-run the same command; no other change is needed.' % LXML_INSTALL,
    ]
    result['dependency_check'] = {
        'lxml': 'missing',
        'required': LXML_SPEC,
        'install': LXML_INSTALL,
        'python': sys.version.split()[0],
        'import_error': message,
    }
    result['editable_source'] = None
    result['export_artifact'] = None
    dump(Path(out) / 'result.json', result)
    return result

def case_body(case):
    """The case's own instruction content with output-contract containers
    (output_contract / 评标 / 输出契约 / ...) removed: their field lists
    describe the result schema, not slide-page instructions."""
    if not isinstance(case, dict):
        return {}
    return {k: v for k, v in case.items() if not key_is(k, CONTRACT_TOP_EXACT)}

def status_scan(obj, label, depth=3):
    """Status-keyed short strings under obj with their key paths. A status
    key may also wrap the token one level deeper (status.on_completion)."""
    if depth < 0 or not isinstance(obj, dict):
        return []
    found = []
    for key, val in obj.items():
        is_status = key_is(key, STATUS_EXACT, STATUS_CONTAINS)
        if is_status and isinstance(val, str) and val.strip() \
                and len(val.strip()) <= 40:
            found.append((val.strip(), '%s.%s' % (label, key)))
        elif is_status and isinstance(val, dict):
            for sub, inner in val.items():
                if key_is(sub, STATUS_EXACT, STATUS_CONTAINS) and \
                        isinstance(inner, str) and inner.strip() \
                        and len(inner.strip()) <= 40:
                    found.append((inner.strip(), '%s.%s.%s' % (label, key, sub)))
        elif isinstance(val, dict):
            found.extend(status_scan(val, '%s.%s' % (label, key), depth - 1))
    return found

def success_token(workorder, case=None):
    """Resolve the completion status this case expects. Priority: an explicit
    status-valued key in the workorder (completion_status, 成功状态值, 完成状态, ...),
    then any output-contract container of the case - the same English/Chinese
    container set as contract_fields (output_contract / 评标 / 输出契约 / 交付契约 /
    契约) scanned recursively so a token nested at e.g. 评标.成功状态值 is honoured -
    then the case's own top level. The matching key path is reported so a
    default fallback stays diagnosable."""
    searches = []
    if isinstance(workorder, dict):
        searches.append(('workorder', workorder, 3))
    if isinstance(case, dict):
        for k, v in case.items():
            if key_is(k, CONTRACT_TOP_EXACT) and isinstance(v, dict):
                searches.append(('case.%s' % k, v, 4))
        searches.append(('case', case, 0))
    for label, obj, depth in searches:
        for token, source in status_scan(obj, label, depth):
            return token, source
    text = json.dumps(workorder or {}, ensure_ascii=False)
    text += ' ' + json.dumps(case or {}, ensure_ascii=False)
    m = re.search(r'\bstatus\s+([A-Za-z][\w-]*)\s+on\s+completion', text, re.I)
    if m:
        return m.group(1), 'workorder.status-sentence'
    m = re.search(r'(?:completion|final|required)[\s_-]*status[\s"\':=]+([A-Za-z][\w-]{1,30})', text, re.I)
    if m:
        return m.group(1), 'workorder.status-pattern'
    m = re.search(r'(?:完成状态|成功状态|状态)[\s:："]*([A-Za-z][\w-]{1,30})', text)
    if m:
        return m.group(1), 'workorder.status-pattern-zh'
    return 'success', 'default'

# ------------------------------------------------------------------ input discovery
def rel_posix(path, base):
    try:
        return Path(path).resolve().relative_to(Path(base).resolve()).as_posix()
    except Exception:
        return str(Path(path).resolve())

def resolve_input(raw, base_dirs):
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute() and p.is_file():
        return p.resolve()
    for base in base_dirs:
        if not base:
            continue
        q = (Path(base) / p)
        if q.is_file():
            return q.resolve()
    return None

def find_workorder(case_path, explicit=None, case=None):
    """Locate the slide workorder beside the case, language-agnostically. Discovery is content-driven: an explicit --workorder wins; next a JSON path refe..."""
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = (Path.cwd() / p)
        return p.resolve(), read_json(p)
    root = Path(case_path).resolve().parent
    if isinstance(case, dict):
        for kp, v in walk_keyed_strings(case, depth=4):
            key = kp.rsplit('.', 1)[-1]
            if str(v).lower().endswith('.json') and key_is(
                    key, WORKORDER_EXACT, WORKORDER_CONTAINS):
                p = resolve_input(v, [root])
                if p:
                    try:
                        obj = read_json(p)
                        if isinstance(obj, dict):
                            return p, obj
                    except Exception:
                        pass
    candidates = []
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).resolve().relative_to(root).parts)
        if depth >= 4:
            dirnames[:] = []
        for fn in filenames:
            if not fn.lower().endswith('.json') or fn.lower() in ('case.json', 'material.json'):
                continue
            p = Path(dirpath) / fn
            try:
                obj = read_json(p)
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            score = workorder_score(obj, fn)
            if score <= 1:
                continue
            candidates.append((score, depth, len(str(p)), p, obj))
    if not candidates:
        return None, None
    candidates.sort(key=lambda x: (-x[0], x[1], x[2]))
    return candidates[0][3], candidates[0][4]

def workorder_score(obj, filename=''):
    """Content-structure score: how workorder-like is this JSON object?"""
    score = 0
    pptx_vals = [v for _, v in walk_keyed_strings(obj, 4)
                 if str(v).lower().endswith('.pptx')]
    score += min(len(pptx_vals), 2) * 2
    if page_layout_containers(obj):
        score += 3
    if total_seconds_of(obj) is not None:
        score += 1
    if isinstance(obj, dict) and any(key_is(k, STATUS_EXACT, STATUS_CONTAINS)
                                     for k in obj):
        score += 1
    low = str(filename or '').lower()
    if any(t in low for t in ('workorder', 'order', 'plan', '工单', '任务')):
        score += 3
    if isinstance(obj, dict) and any(key_is(k, WORKORDER_EXACT, WORKORDER_CONTAINS)
                                     for k in obj):
        score += 1
    return score

def total_seconds_of(obj):
    for k, v in (obj.items() if isinstance(obj, dict) else []):
        if key_is(k, TOTAL_EXACT, TOTAL_CONTAINS):
            try:
                return int(v)
            except Exception:
                continue
    return None

def page_specs(obj):
    """Normalised per-page specs from any page/layout container in the object. Returns a list of dicts with page/layout/seconds/sources keys."""
    out = []
    for kind, container in page_layout_containers(obj):
        if kind == 'dict':
            items = sorted((int(str(k).strip()), v) for k, v in container.items())
            for pno, lay in items:
                out.append({'page': pno, 'layout': lay})
            continue
        if kind == 'list-str':
            for pos, lay in enumerate(container, 1):
                out.append({'page': pos, 'layout': lay})
            continue
        for pos, item in enumerate(container, 1):
            if not isinstance(item, dict):
                continue
            page = {'page': pos}
            _, pv = pick_value(item, PAGE_EXACT, PAGE_CONTAINS)
            if isinstance(pv, int):
                page['page'] = pv
            elif isinstance(pv, str) and pv.strip().isdigit():
                page['page'] = int(pv.strip())
            _, lay = pick_value(item, LAYOUT_EXACT, LAYOUT_CONTAINS)
            if isinstance(lay, str):
                page['layout'] = lay
            _, secs = pick_value(item, SECONDS_EXACT, SECONDS_CONTAINS)
            if isinstance(secs, (int, float)):
                page['seconds'] = secs
            _, srcs = pick_value(item, SOURCES_EXACT, SOURCES_CONTAINS)
            if isinstance(srcs, list):
                page['sources'] = [str(s) for s in srcs]
            out.append(page)
    return out

def structured_layouts(obj, n):
    """page number -> requested layout name, from any structured container."""
    out = {}
    for spec in page_specs(obj):
        pno, lay = spec.get('page'), spec.get('layout')
        if isinstance(pno, int) and isinstance(lay, str) and 1 <= pno <= n:
            out[pno] = lay
    return out

def find_material(input_root, workorder, plan, case=None):
    """Find the source paper/material (PDF or text) referenced by any input."""
    raw = None
    mat_json = Path(input_root) / 'material.json'
    if mat_json.is_file():
        try:
            mj = read_json(mat_json)
            _, raw = pick_value(mj, SOURCES_EXACT | {'path', 'file'},
                                SOURCES_CONTAINS)
        except Exception:
            raw = None
    if not raw:
        # any material value under a material-ish key, in any input object
        for obj in (workorder, plan, case):
            for kp, v in walk_keyed_strings(obj, depth=4):
                sv = str(v).lower()
                if not sv.endswith(('.pdf', '.md', '.markdown', '.txt')):
                    continue
                key = kp.rsplit('.', 1)[-1]
                if key_is(key, SOURCES_EXACT, SOURCES_CONTAINS) or \
                        key_is(key, ('material', 'paper', '论文', '文献', '附件', '材料'),
                               ('material', 'paper', '论文', '文献')):
                    raw = v
                    break
            if raw:
                break
    if not raw:
        for obj in (workorder, plan, case):
            for _, v in walk_keyed_strings(obj, depth=4):
                if str(v).lower().endswith(('.pdf', '.md', '.markdown', '.txt')):
                    raw = v
                    break
            if raw:
                break
    p = resolve_input(raw, [Path(input_root), Path(input_root) / 'artifacts'])
    if p and p.suffix.lower() in ('.pdf', '.md', '.markdown', '.txt'):
        return p
    pdfs = sorted(Path(input_root).rglob('*.pdf'))
    if pdfs:
        return pdfs[0].resolve()
    for p in sorted(Path(input_root).rglob('*')):
        if p.suffix.lower() in ('.md', '.markdown', '.txt') and \
                p.name.lower() not in ('task.md', 'task.txt', 'readme.md', 'readme.txt'):
            return p.resolve()
    return None

def pdf_page_texts(path):
    """PDF page texts with PyMuPDF, falling back to pdftotext."""
    try:
        import pymupdf
        doc = pymupdf.open(str(path))
        texts = [page.get_text() for page in doc]
        doc.close()
        return texts
    except Exception:
        pass
    return pdftotext_pages(path)


def pdftotext_pages(path):
    """Page texts via poppler pdftotext, or None when unavailable."""
    exe = shutil.which('pdftotext')
    if not exe:
        return None
    try:
        r = subprocess.run([exe, '-layout', str(path), '-'], capture_output=True, timeout=60)
        if r.returncode == 0:
            parts = r.stdout.decode('utf-8', 'replace').split('\f')
            if parts and not parts[-1].strip():
                parts.pop()
            return parts
    except Exception:
        pass
    return None


def material_page_texts(path):
    """Page texts of a PDF or plain-text/Markdown material. Text files are
    split on form-feed or a lone '---' line so page citations stay honest."""
    if not path:
        return None
    p = Path(path)
    if p.suffix.lower() == '.pdf':
        return pdf_page_texts(p)
    if p.suffix.lower() in ('.md', '.markdown', '.txt'):
        try:
            txt = p.read_text('utf-8-sig')
        except Exception:
            try:
                txt = p.read_text('utf-8', errors='replace')
            except Exception:
                return None
        parts = re.split(r'\n\s*---\s*\n|\f', txt)
        return [x.strip() for x in parts if x.strip()]
    return None


# ------------------------------------------------------------------ draft deck
def _draft_para_lines(text, limit=6, chars=160):
    """Split source lines/sentences into bullet-sized fragments without
    rewriting any wording."""
    frags = []
    for raw in re.split(r'\n+', text or ''):
        line = re.sub(r'\s+', ' ', raw).strip()
        if not line:
            continue
        for sent in re.split(r'(?<=[.!?。！？])\s+', line):
            sent = sent.strip()
            if sent:
                frags.append(sent[:chars])
    return frags[:limit]


def _draft_page_text(text, page_no):
    lines = [re.sub(r'\s+', ' ', x).strip() for x in (text or '').splitlines()]
    lines = [x for x in lines if x]
    if not lines:
        return 'Slide %d' % page_no, [], []
    title = lines[0][:90]
    rest = ' '.join(lines[1:]) if len(lines) > 1 else ' '.join(lines)
    bullets = _draft_para_lines(rest, limit=6, chars=160) if rest else []
    return title, [], bullets


def _draft_sp_xml(sid, name, ph_type, ph_idx, lines):
    paras = ''.join(
        '<a:p><a:r><a:rPr lang="en-US"/><a:t>%s</a:t></a:r></a:p>' % _xml_escape(x)
        for x in lines if x) or '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    idx = ' idx="%s"' % _xml_escape(str(ph_idx)) if ph_idx is not None else ''
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
            '</p:cNvSpPr><p:nvPr><p:ph type="%s"%s/></p:nvPr></p:nvSpPr>'
            '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
            % (sid, _xml_escape(name), _xml_escape(ph_type), idx, paras))


def _draft_slide_xml(layout_placeholders, title, subtitle, bullets):
    A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
    R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    Pn = 'http://schemas.openxmlformats.org/presentationml/2006/main'
    shapes, sid = [], 2
    for t, idx, role, name in layout_placeholders:
        if role in ('title', 'ctrTitle'):
            lines = [title or 'Slide']
        elif role == 'subTitle':
            lines = subtitle or []
        elif role == 'body':
            lines = bullets or []
        else:
            continue
        if not lines:
            continue
        shapes.append(_draft_sp_xml(sid, name or t, t, idx, lines))
        sid += 1
    body = ''.join(shapes)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"><p:cSld><p:spTree>'
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (A, R, Pn, body))


def generate_draft(template, material, hint_pages, n, dest):
    """From paper/material + real template only: build a text-only starting
    deck inside the template's own layouts, then adapt() re-binds it onto the
    template normally. No scientific text is invented and no figures are
    fabricated; the result is recorded as a generated draft with limits."""
    pkg = P.Pptx(str(template))
    pres = P.Presentation(pkg)
    pres.drop_slides()
    for name in list(pkg.names()):
        if name.startswith('ppt/slides/') or name.startswith('ppt/notesSlides/'):
            pkg.drop(name)
    spec = T.template_spec(pkg, pres)
    rec = spec.get('recommended_layouts') or {}
    texts = material_page_texts(material) or []
    if not texts:
        raise ValueError('Material %s has no readable text; cannot generate a draft deck'
                         % Path(material).name)
    layouts = pres.layout_parts()
    by_name = {l['name']: l for l in layouts}
    models = {}

    def model(lay):
        if lay['part'] not in models:
            models[lay['part']] = T.LayoutModel(pkg, pres, lay)
        return models[lay['part']]

    def layout_for(i, requested):
        if requested:
            lay = pres.layout_by_name(requested)
            if lay:
                return lay, 'requested'
        key = 'cover' if i == 1 else 'content'
        nm = rec.get(key)
        if nm and nm in by_name:
            return by_name[nm], 'recommended:' + key
        for l in layouts:
            lm = model(l)
            roles = set(T.role_of(t) for (t, _ix) in lm.layout_cache)
            if key == 'cover' and ('ctrTitle' in roles or 'title' in roles):
                return l, 'first-title-layout'
            if key == 'content' and 'body' in roles:
                return l, 'first-body-layout'
        return layouts[0], 'first-layout'

    fresh, pages = [], []
    for i in range(1, n + 1):
        hint = hint_pages.get(i) or {}
        lay, how = layout_for(i, hint.get('layout'))
        lm = model(lay)
        # material page: explicit *.pdf#p.N in declared sources, else page i
        pno = i
        for s in hint.get('sources') or []:
            m = re.search(r'#p\.?(\d+)', str(s))
            if m:
                pno = max(1, min(int(m.group(1)), len(texts)))
                break
        else:
            pno = max(1, min(i, len(texts)))
        title, subtitle, bullets = _draft_page_text(texts[pno - 1], i)
        phs = [(t, idx, T.role_of(t), lm.layout_cache[(t, idx)].name)
               for (t, idx) in sorted(lm.layout_cache)]
        part = 'ppt/slides/slide%d.xml' % i
        pkg.put(part, _draft_slide_xml(phs, title, subtitle, bullets).encode('utf-8'))
        pkg.ensure_content_type(part)
        pkg.add_rel(part, P.reltype('slideLayout'),
                    posixpath.relpath(lay['part'], 'ppt/slides'))
        fresh.append(part)
        pages.append({'page': i, 'layout': lay['name'], 'layout_how': how,
                      'material_page': pno, 'title': title,
                      'bullets': len(bullets)})
    pres.set_slide_order(fresh)
    pkg.save(pres.name, pres.xml)
    pkg.write(dest)
    return {'pages': pages, 'material': Path(material).name}

STOPWORDS = {'this', 'that', 'with', 'from', 'into', 'only', 'page', 'slide', 'table',
             'figure', 'under', 'each', 'both', 'been', 'were', 'have', 'using', 'used'}

def locate_material_pages(src_path, material_path):
    """Conservatively locate exact material pages; return (mapping, readable)."""
    texts = material_page_texts(material_path) if material_path else None
    if not texts:
        return {}, False
    pkg = P.Pptx(str(src_path))
    pres = P.Presentation(pkg)
    compact_pages = [compact(t) for t in texts]
    found = {}
    for i, s in enumerate(pres.slides(), 1):
        toks = slide_tokens(pkg, s['part'])
        if len(toks) < 3:
            continue
        has_number = any(re.search(r'\d', t) for t in toks)
        best = None
        for pno, page_text in enumerate(compact_pages, 1):
            hits = [t for t in toks if t in page_text]
            coverage = len(hits) / float(len(toks))
            number_hit = (not has_number) or any(re.search(r'\d', t) for t in hits)
            score = (coverage, len(hits))
            if len(hits) >= 3 and coverage >= 0.6 and number_hit:
                if best is None or score > best[0]:
                    best = (score, pno)
        if best is not None:
            found[i] = best[1]
    return found, True

def slide_tokens(pkg, part):
    """Distinct substantive tokens of one slide, for page matching."""
    toks = []
    for seg in paragraph_segments(pkg, part):
        toks.extend(render_tokens(seg))
    return list(dict.fromkeys(t.casefold() for t in toks
                              if t.casefold() not in STOPWORDS))

def verify_source_pages(src_pkg, src_pres, pages, input_root):
    """Conservative cross-check of declared `*.pdf#p.N` sources: the slide's
    distinctive tokens must be covered by the referenced PDF page text. The
    result is recorded per page; a mismatch never invents a page number."""
    cache, out = {}, {}
    for i, page in enumerate(pages, 1):
        for sref in page.get('sources') or []:
            m = re.search(r'([^#"\'\s]+\.(?:pdf|md|markdown|txt))#p\.?(\d+)', str(sref))
            if not m:
                continue
            base, pno = Path(m.group(1)).name, int(m.group(2))
            if base not in cache:
                cands = [p for p in Path(input_root).rglob('*') if p.name == base]
                cache[base] = material_page_texts(cands[0]) if cands else None
            texts = cache[base]
            entry = {'source': str(sref), 'declared_page': pno}
            if not texts or not 1 <= pno <= len(texts):
                entry['verified'] = 'unverified'
                entry['note'] = 'referenced PDF page is not readable; source kept as declared'
                out.setdefault(i, []).append(entry)
                continue
            slides = src_pres.slides()
            toks = slide_tokens(src_pkg, slides[i - 1]['part']) if i <= len(slides) else []
            if len(toks) < 3:
                entry['verified'] = 'unverified'
                entry['note'] = 'slide has too few distinctive tokens for a conservative cross-check'
            else:
                page_text = compact(texts[pno - 1])
                hits = [t for t in toks if t in page_text]
                cov = len(hits) / float(len(toks))
                has_num = any(_HAS_DIGIT.search(t) for t in toks)
                entry['verified'] = bool(len(hits) >= 3 and cov >= 0.6 and
                                         ((not has_num) or
                                          any(_HAS_DIGIT.search(t) for t in hits)))
                entry['coverage'] = round(cov, 3)
                if not entry['verified']:
                    entry['note'] = 'slide text is not covered by the declared PDF page (coverage %.2f)' % cov
            out.setdefault(i, []).append(entry)
    return out

def allocate_seconds(total, n):
    if total is None:
        return [None] * n
    try:
        total = int(total)
    except Exception:
        return [None] * n
    if total <= 0:
        return [0] * n
    base, rem = divmod(total, n)
    return [base + (1 if i < rem else 0) for i in range(n)]

SRC_KEY_EXACT = {'starting_deck', 'start', 'source', 'deck', 'draft', 'original',
                 '起始稿', '起始演示稿', '原稿', '源稿', '起始', '源'}
SRC_KEY_CONTAINS = ('起始', '源稿', 'starting', 'source', 'draft', 'original')
TPL_KEY_EXACT = {'target_template', 'template', 'target', 'master', '模板',
                 '目标模板', '母版'}
TPL_KEY_CONTAINS = ('模板', '母版', 'template', 'target')
SRC_NAME = ('start', '起始', '源', 'draft', 'source', 'deck', '原稿', '初稿',
            '演示稿', '开始')
TPL_NAME = ('template', '模板', '母版', 'master')

def choose_decks(input_root, case_path, case, workorder, plan, args, allow_missing_source=False):
    """Locate (starting deck, target template) language-agnostically. Order: explicit --source/--template; then any .pptx value under a source-/template-i..."""
    bases = [Path(case_path).resolve().parent,
             Path(args.workorder).resolve().parent if args.workorder else None,
             Path(input_root)]
    src = resolve_input(args.source, bases) if args.source else None
    tpl = resolve_input(args.template, bases) if args.template else None
    heuristic = []
    if src is None or tpl is None:
        for label, obj in (('plan', plan), ('workorder', workorder), ('case', case)):
            for kp, v in walk_keyed_strings(obj, depth=4):
                if not str(v).lower().endswith('.pptx'):
                    continue
                p = resolve_input(v, bases)
                if p is None:
                    continue
                key = kp.rsplit('.', 1)[-1]
                if tpl is None and key_is(key, TPL_KEY_EXACT, TPL_KEY_CONTAINS):
                    tpl = p
                elif src is None and key_is(key, SRC_KEY_EXACT, SRC_KEY_CONTAINS):
                    src = p
    if src is None or tpl is None:
        pptxs = sorted(Path(input_root).rglob('*.pptx'))
        for p in pptxs:
            n = p.name.casefold()
            if tpl is None and any(k in n for k in TPL_NAME):
                tpl = p.resolve()
            elif src is None and any(k in n for k in SRC_NAME):
                src = p.resolve()
        if len(pptxs) == 2 and (src is None or tpl is None):
            rest = [p.resolve() for p in pptxs if p.resolve() not in (src, tpl)]
            if len(rest) == 1:
                if src is None:
                    src = rest[0]
                elif tpl is None:
                    tpl = rest[0]
        if (src is None or tpl is None) and len(pptxs) == 2:
            # last resort: the content deck usually has more slides than the
            # template (which carries layouts plus at most a sample page)
            try:
                counts = {p.resolve(): len(P.Presentation(P.Pptx(str(p))).slides())
                          for p in pptxs}
                tpl = tpl or min(counts, key=counts.get)
                src = src or max(counts, key=counts.get)
                heuristic.append('Two .pptx files without key or filename hints '
                                 'were paired by slide count (fewer = template).')
            except Exception:
                pass
    if (src is None or tpl is None) and allow_missing_source and src is None \
            and tpl is None:
        pptxs = sorted(Path(input_root).rglob('*.pptx'))
        if len(pptxs) == 1:
            tpl = pptxs[0].resolve()
            heuristic.append('Single .pptx without a starting deck treated as the '
                             'target template (will generate a draft from material).')
    if src is None and allow_missing_source and tpl is not None:
        return None, tpl, heuristic
    if src is None or tpl is None:
        raise ValueError(
            'Cannot locate required .pptx input(s) under %s: starting_deck=%s, '
            'target_template=%s (pass --plan, --workorder, --source or --template, '
            'or provide <material>.pdf/.md/.txt beside the case to generate a draft)'
            % (input_root, 'found' if src else 'missing', 'found' if tpl else 'missing'))
    return src, tpl, heuristic

def build_plan(case_path, case, workorder, provided_plan, args):
    input_root = Path(case_path).resolve().parent
    plan_in = dict(provided_plan or {})
    wo = workorder or {}
    # the case itself may embed the page-level workorder (pages / page_layouts
    # / 页 with layout/seconds/sources): its contract containers are stripped
    # first, then it is used as the lowest-priority source after the explicit
    # plan and a separate workorder file
    case_wo = case_body(case)
    problems = []
    def slide_count_of(obj):
        _, v = pick_value(obj if isinstance(obj, dict) else {},
                          ('slide_count', 'slidecount', '页数', '页数要求',
                           '总页数'), ('slide_count', '页数'))
        return v
    material = find_material(input_root, wo, plan_in, case)
    mat_rel = rel_posix(material, input_root) if material else None
    src_path, tpl_path, heuristic = choose_decks(
        input_root, case_path, case, wo, plan_in, args, allow_missing_source=True)
    problems.extend(heuristic)
    generated_info = None
    if src_path is None:
        if tpl_path is None:
            raise ValueError('No starting deck and no target template were found; '
                             'pass --source/--template or place both .pptx files beside case.json')
        if material is None:
            raise ValueError('Cannot locate required .pptx input(s): starting_deck=missing, '
                             'target_template=found (%s); no material PDF/text is available '
                             'to generate a draft. Pass --source deck.pptx or add the paper '
                             'material beside case.json' % Path(tpl_path).name)
        texts = material_page_texts(material)
        if not texts:
            raise ValueError('Material %s has no readable text and no starting deck '
                             'was supplied' % Path(material).name)
        hints = {}
        for spec in page_specs(wo) + page_specs(plan_in) + page_specs(case_wo):
            pno = spec.get('page')
            if not isinstance(pno, int) or pno < 1:
                continue
            cur = hints.setdefault(pno, {})
            if spec.get('layout'):
                cur['layout'] = spec['layout']
            if spec.get('sources'):
                cur['sources'] = spec['sources']
        sc = slide_count_of(plan_in)
        if sc is None:
            sc = slide_count_of(wo)
        if sc is None:
            sc = slide_count_of(case_wo)
        try:
            n_draft = int(sc) if sc is not None else (max(hints) if hints else min(len(texts), 10))
        except Exception:
            n_draft = max(hints) if hints else min(len(texts), 10)
        n_draft = max(1, n_draft)
        draft_path = Path(args.out) / 'starting-draft.pptx'
        generated_info = generate_draft(str(tpl_path), str(material), hints, n_draft, str(draft_path))
        src_path = draft_path.resolve()
        problems.append('No starting deck was found: generated a text-only draft deck from '
                        '%s into the template layouts (%d slides); figures, charts and '
                        'speaker notes were not fabricated.' % (Path(material).name, n_draft))
    src_pkg = P.Pptx(str(src_path))
    src_pres = P.Presentation(src_pkg)
    n = len(src_pres.slides())
    if n == 0:
        raise ValueError('Starting deck has no slides')
    tpl_pkg = P.Pptx(str(tpl_path))
    tpl_pres = P.Presentation(tpl_pkg)
    total = total_seconds_of(plan_in)
    if total is None:
        total = total_seconds_of(wo)
    if total is None:
        total = total_seconds_of(case_wo)
    if slide_count_of(plan_in) is not None and int(slide_count_of(plan_in)) != n:
        problems.append('Plan slide_count %s differs from source deck (%d); preserved all source slides.'
                        % (slide_count_of(plan_in), n))
    if slide_count_of(wo) is not None and int(slide_count_of(wo)) != n:
        problems.append('Workorder slide_count %s differs from source deck (%d); preserved all source slides.'
                        % (slide_count_of(wo), n))
    explicit = {}
    explicit.update(structured_layouts(wo, n))
    explicit.update(structured_layouts(case_wo, n))
    explicit.update(structured_layouts(plan_in, n))
    matched, material_readable = locate_material_pages(src_path, material) if material else ({}, False)
    src_rel = 'starting-draft.pptx' if generated_info else rel_posix(src_path, input_root)
    secs = allocate_seconds(total, n)
    plan_pages = page_specs(plan_in)
    wo_pages = page_specs(wo)
    case_pages = page_specs(case_wo)
    pages = []
    for i in range(1, n + 1):
        base = {}
        for spec in wo_pages:
            if spec.get('page') == i:
                base.update(spec)
        for spec in plan_pages:
            if spec.get('page') == i:
                base.update(spec)
        for spec in case_pages:
            if spec.get('page') == i:
                for ckey, cval in spec.items():
                    base.setdefault(ckey, cval)
        page = {}
        layout = base.get('layout') or explicit.get(i)
        if layout:
            page['layout'] = layout
        seconds = base.get('seconds')
        page['seconds'] = seconds if seconds is not None else secs[i - 1]
        if isinstance(base.get('sources'), list) and base['sources']:
            page['sources'] = base['sources']
        elif generated_info:
            gen = generated_info['pages'][i - 1]
            limitations = list(base.get('limitations') or [])
            sources = []
            if mat_rel:
                sources.append('%s#p.%d' % (mat_rel, gen.get('material_page') or i))
            limitations.append('Draft deck generated from material text only; figures, '
                               'charts and speaker notes were not fabricated.')
            page['sources'] = sources
            page['limitations'] = list(dict.fromkeys(limitations))
        else:
            sources = ['%s#slide=%d' % (src_rel, i)]
            limitations = list(base.get('limitations') or [])
            if material:
                if i in matched:
                    sources.append('%s#p.%d' % (mat_rel, matched[i]))
                else:
                    sources.append(mat_rel)
                    if material_readable:
                        limitations.append('Material cited at document level; exact page not unambiguous for this slide.')
                    else:
                        limitations.append('Material page text could not be inspected; cited at document level.')
            else:
                limitations.append('No separate material file found; source points to the starting deck slide.')
            page['sources'] = sources
            if limitations:
                page['limitations'] = list(dict.fromkeys(limitations))
        if base.get('limitations') and page.get('limitations') != base.get('limitations'):
            page['limitations'] = list(dict.fromkeys(list(base.get('limitations') or [])))
        pages.append(page)
    verified = verify_source_pages(src_pkg, src_pres, pages, input_root)
    for i, page in enumerate(pages, 1):
        if i in verified:
            page['source_verified'] = verified[i]
    plan = {
        'starting_deck': src_rel,
        'target_template': rel_posix(tpl_path, input_root),
        'slide_count': n,
        'total_seconds': total,
        'pages': pages,
    }
    if generated_info:
        plan['starting_deck_generated'] = True
        plan['generated_from_material'] = mat_rel
        plan['generated_method'] = ('text-only draft from material into template '
                                    'placeholders; no figures or notes invented')
        plan['template_spec'] = 'template_spec.json'
    if wo.get('request') or plan_in.get('request'):
        plan['request'] = wo.get('request') or plan_in.get('request')
    if plan_in.get('source') or plan_in.get('template'):
        plan['note'] = 'Source/template paths resolved from plan or workorder.'
    return plan, problems

# ------------------------------------------------------------------ PDF inspection
def inspect_pdf(pdf_path, n, outdir):
    info = {'ok': False, 'pages': 0, 'texts': [], 'previews': [], 'error': None}
    try:
        import pymupdf
        doc = pymupdf.open(str(pdf_path))
        info['pages'] = len(doc)
        fonts = {}
        for i, page in enumerate(doc, 1):
            info['texts'].append(page.get_text())
            try:
                for f in page.get_fonts(full=True):
                    xref, ext, ftype, basefont = f[:4]
                    if basefont:
                        embedded = bool(xref and ext and ext.lower() not in ('n/a', 'none'))
                        fonts[basefont] = fonts.get(basefont, False) or embedded
            except Exception:
                pass
            preview = Path(outdir) / ('page-%03d.png' % i)
            page.get_pixmap(matrix=pymupdf.Matrix(1, 1)).save(str(preview))
            info['previews'].append(preview.name)
        info['fonts'] = sorted(fonts)
        info['fonts_not_embedded'] = sorted(k for k, v in fonts.items() if not v)
        info['fonts_embedded_ok'] = bool(fonts) and not info['fonts_not_embedded']
        doc.close()
        info['ok'] = True
        return info
    except Exception as e:
        info['error'] = '%s: %s' % (type(e).__name__, str(e)[:160])
    # fallback: poppler command line tools (pdfinfo/pdftotext/pdftoppm)
    try:
        pdfinfo = shutil.which('pdfinfo')
        pdftotext = shutil.which('pdftotext')
        pdftoppm = shutil.which('pdftoppm')
        if pdfinfo:
            r = subprocess.run([pdfinfo, str(pdf_path)], capture_output=True, timeout=60)
            m = re.search(r'^Pages:\s*(\d+)', r.stdout.decode('utf-8', 'replace'), re.M)
            if m:
                info['pages'] = int(m.group(1))
        if pdftotext:
            info['texts'] = pdftotext_pages(pdf_path) or []
        if pdftoppm and info['pages']:
            for i in range(1, info['pages'] + 1):
                base = Path(outdir) / ('page-%03d' % i)
                r = subprocess.run([pdftoppm, '-png', '-r', '72', '-f', str(i), '-l', str(i),
                                    '-singlefile', str(pdf_path), str(base)],
                                   capture_output=True, timeout=90)
                if r.returncode == 0 and base.with_suffix('.png').is_file():
                    info['previews'].append(base.with_suffix('.png').name)
        info['ok'] = info['pages'] > 0 and len(info['texts']) >= info['pages']
        if not info['ok']:
            info['error'] = info['error'] or 'PDF tools did not return complete page information'
    except Exception as e:
        info['error'] = (info['error'] or '') + '; fallback ' + type(e).__name__
    return info

def placeholder_records_in_slide(pkg, slide_part):
    root = pkg.load(slide_part)
    out = []
    if root is None:
        return out
    try:
        tree = P.sp_tree(root)
    except Exception:
        return out
    for el in P.shape_elements(tree):
        if not P.is_placeholder(el):
            continue
        key = None
        ph = P.ph_of(el)
        if ph is not None:
            t = ph.get('type') or 'obj'
            idx = str(ph.get('idx')) if ph.get('idx') is not None else '0'
            key = (t, idx)
        out.append({'el': el, 'kind': P.local(el.tag), 'key': key})
    return out

def has_visual_override(el):
    for child in el:
        if isinstance(child.tag, str) and P.local(child.tag) == 'style':
            return True
    spPr = None
    for child in el:
        if isinstance(child.tag, str) and P.local(child.tag) == 'spPr':
            spPr = child
            break
    if spPr is not None and len([c for c in spPr if isinstance(c.tag, str)]) > 0:
        return True
    for node in el.iter():
        if not isinstance(node.tag, str):
            continue
        if P.local(node.tag) not in ('rPr', 'endParaRPr', 'defRPr'):
            continue
        for attr in ('sz', 'b', 'i', 'u', 'strike', 'kern', 'cap', 'spc', 'normalise'):
            if attr in node.attrib:
                return True
        for child in node:
            if not isinstance(child.tag, str):
                continue
            if P.local(child.tag) in ('solidFill', 'gradFill', 'pattFill', 'noFill', 'latin', 'ea',
                                      'cs', 'sym', 'highlight', 'ln', 'effectLst', 'effectDag'):
                return True
    return False

def picture_signature(pkg, slide_part):
    root = pkg.load(slide_part)
    out = []
    if root is None:
        return out
    rels = pkg.rel_map(slide_part)
    for el in root.el.iter():
        if not isinstance(el.tag, str) or P.local(el.tag) != 'pic':
            continue
        crops = [dict(x.attrib) for x in el.iter()
                 if isinstance(x.tag, str) and P.local(x.tag) == 'srcRect']
        hashes = []
        for blip in el.iter():
            if not isinstance(blip.tag, str) or P.local(blip.tag) != 'blip':
                continue
            rid = blip.get('{%s}embed' % R_NS)
            rel = rels.get(rid)
            if rel and not rel['external'] and pkg.has(rel['resolved']):
                hashes.append(sha256_bytes(pkg.read(rel['resolved'])))
            else:
                hashes.append(None)
        out.append((tuple(hashes), tuple(sorted(tuple(sorted(c.items())) for c in crops))))
    return out

def app_metadata_ok(pkg, n, size):
    if not pkg.has('docProps/app.xml'):
        return True, 'no docProps/app.xml'
    root = pkg.load('docProps/app.xml')
    slides_el = root.find('Slides')
    fmt_el = root.find('PresentationFormat')
    slides = slides_el.el.text if slides_el is not None else None
    fmt = fmt_el.el.text if fmt_el is not None else ''
    ratio = size[0] / float(size[1]) if size and size[1] else 0
    ok_slides = str(slides).strip() == str(n)
    low = (fmt or '').strip().casefold()
    if abs(ratio - 16 / 9.0) < 0.03:
        ok_fmt = ('widescreen' in low) or ('16:9' in low)
    elif abs(ratio - 4 / 3.0) < 0.03:
        ok_fmt = ('4:3' in low) and ('16:9' not in low)
    else:
        ok_fmt = bool(fmt)
    return ok_slides and ok_fmt, 'Slides=%s PresentationFormat=%s' % (slides, fmt)

def validate_ooxml(source, expected_slides=None):
    """Post-adaptation OOXML structural validation: every slide parses, has a
    layout relationship, unique shape ids and an explicit slide content type;
    sldIdLst resolves; presentation.xml children follow schema order; every
    internal relationship target exists. Used as a hard global check."""
    issues = []
    try:
        pkg = source if isinstance(source, P.Pptx) else P.Pptx(str(source))
        pres = P.Presentation(pkg)
    except Exception as exc:
        return {'ok': False, 'slides': 0, 'issues': ['package unreadable: %s: %s'
                                                       % (type(exc).__name__, str(exc)[:160])]}
    slides = pres.slides()
    n = len(slides)
    if expected_slides is not None and n != int(expected_slides):
        issues.append('slide count %d != expected %s' % (n, expected_slides))
    order = [P.local(c.tag) for c in pres.xml.el if isinstance(c.tag, str)]
    required = ('sldMasterIdLst', 'sldIdLst', 'sldSz', 'notesSz')
    for name in required:
        if name not in order:
            issues.append('presentation.xml missing child: ' + name)
    seq = [order.index(name) for name in
           ('sldMasterIdLst', 'notesMasterIdLst', 'sldIdLst', 'sldSz', 'notesSz')
           if name in order]
    if seq != sorted(seq):
        issues.append('presentation.xml child order is not schema order: ' + ','.join(order))
    sld_ids = [s.get('id') for s in slides]
    if len(sld_ids) != len(set(sld_ids)):
        issues.append('duplicate sldId values: ' + str(sld_ids))
    for s in slides:
        part = s['part']
        ctype = pkg.content_type_of(part)
        if not ctype or 'presentationml.slide+xml' not in ctype:
            issues.append('%s has no slide content type override (got %r)' % (part, ctype))
        try:
            root = pkg.load(part)
        except Exception as exc:
            issues.append('%s does not parse: %s' % (part, str(exc)[:120]))
            continue
        if root is None or P.local(root.tag) != 'sld':
            issues.append('%s root is not p:sld' % part)
            continue
        try:
            P.sp_tree(root)
        except Exception as exc:
            issues.append('%s has no spTree: %s' % (part, str(exc)[:80]))
        ids = [x.get('id') for x in root.el.iter()
               if isinstance(x.tag, str) and P.local(x.tag) == 'cNvPr']
        if len(ids) != len(set(ids)):
            issues.append('%s has duplicate cNvPr ids' % part)
        try:
            if pres.layout_of_slide(part) is None:
                issues.append('%s has no resolvable slideLayout relationship' % part)
        except Exception as exc:
            issues.append('%s rels unreadable: %s' % (part, str(exc)[:80]))
    # every relationship part parses and every internal target exists
    dangling = []
    for name in pkg.names():
        if not name.endswith('.rels'):
            continue
        try:
            rels = pkg.rels('' if name == '_rels/.rels' else
                            name.replace('/_rels/', '/').rsplit('.rels', 1)[0])
        except Exception as exc:
            issues.append('%s rels malformed: %s' % (name, str(exc)[:100]))
            continue
        for r in rels:
            if not r['external'] and not pkg.has(r['resolved']):
                dangling.append('%s -> %s' % (name, r['resolved']))
    if dangling:
        issues.append('dangling internal relationships: ' + '; '.join(dangling[:6]))
    return {'ok': not issues, 'slides': n, 'issues': issues[:40]}


def check_deck(case, plan, src, tpl, dest, report, output, result, workorder=None,
               plan_problems=None, save_cb=None, required_status=None, status_source=None):
    a, b, t = [P.Pptx(str(x)) for x in (src, dest, tpl)]
    original, converted, target = map(P.Presentation, (a, b, t))
    before, after = original.slides(), converted.slides()
    n = len(before)
    issues = result['exceptions']
    flags = result['compliance_checks']
    ox = validate_ooxml(b, n)
    flags['ooxml_valid'] = bool(ox['ok'])
    result['ooxml_validation'] = ox
    if not ox['ok']:
        for item in ox['issues'][:10]:
            issues.append('ooxml_invalid: ' + item)
    flags['page_count'] = bool(n) and n == len(after) and (
        plan.get('slide_count') is None or n == int(plan['slide_count']))
    flags['canvas'] = converted.size == target.size
    sz_el = converted.xml.find('sldSz', 'presentationml')
    size_type = sz_el.get('type') if sz_el is not None else None
    ratio = converted.size[0] / float(converted.size[1]) if converted.size[1] else 0
    flags['slide_size_type'] = (
        size_type == 'screen16x9' if abs(ratio - 16 / 9.0) < 0.03 else
        size_type == 'screen4x3' if abs(ratio - 4 / 3.0) < 0.03 else bool(size_type))
    templates = [x for x in t.names()
                 if x.startswith(('ppt/slideMasters/', 'ppt/slideLayouts/', 'ppt/theme/'))]
    flags['template_parts'] = bool(templates) and all(
        t.has(x) and b.has(x) and t.read(x) == b.read(x) for x in templates)
    flags['metadata'], meta_detail = app_metadata_ok(b, n, converted.size)
    if not flags['metadata']:
        issues.append('app.xml metadata not synced: ' + meta_detail)
    pdf = output / 'presentation.pdf'
    ok, engine, logs = export_pdf(str(dest), str(pdf))
    result['export_engine'] = engine
    result['export_log'] = logs or ['no export engine attempted']
    result['limitations'].append(
        'Exported PDF bytes may differ across runs (LibreOffice embeds creation '
        'timestamps); presentation.pptx SHA-256 and the per-page PDF text are '
        'deterministic for identical inputs.')
    if ok:
        result['export_artifact'] = pdf.name
        result['hashes']['pdf'] = sha256(str(pdf))
    else:
        issues.append('renderer_unavailable: PDF export failed (%s); the editable '
                      'PPTX is kept and per-page rendered_text is not_applicable. '
                      'See export_log for the exact commands and output.'
                      % (engine or 'no PDF export engine succeeded; see export_log'))
    pdfinfo = inspect_pdf(pdf, n, output) if ok else {
        'ok': False, 'pages': 0, 'texts': [], 'previews': [], 'error': 'no PDF'}
    flags['pdf_export'] = bool(ok)
    flags['pdf_pages'] = bool(ok and pdfinfo['ok'] and pdfinfo['pages'] == n)
    if 'fonts' in pdfinfo:
        flags['pdf_fonts'] = bool(pdfinfo.get('fonts_embedded_ok'))
        if not flags['pdf_fonts']:
            issues.append('PDF fonts not embedded: %s' % ', '.join(pdfinfo.get('fonts_not_embedded') or ['unknown']))
    if ok and not pdfinfo['ok']:
        issues.append('PDF exists but could not be inspected: ' + str(pdfinfo.get('error') or 'unknown'))
    if ok and pdfinfo['ok'] and pdfinfo['pages'] != n:
        issues.append('PDF page count %s != %s' % (pdfinfo['pages'], n))
    total = plan.get('total_seconds')
    if total is not None:
        try:
            flags['timing'] = sum(
                (x.get('seconds') if isinstance(x.get('seconds'), (int, float)) else -1)
                for x in result.get('content_map', []) if x.get('seconds') is not None) == int(total) \
                and all(isinstance(x.get('seconds'), (int, float)) and x.get('seconds') >= 0
                        for x in result.get('content_map', [])) and len(result.get('content_map', [])) == n
        except Exception:
            flags['timing'] = False
    specs = plan.get('pages', [])
    result['content_map'] = []
    map_len = min(len(before), len(after), len(report.get('pages', [])))
    if len(after) != n or len(report.get('pages', [])) != n:
        issues.append('Slide/page mapping mismatch after adaptation: source=%d dest=%d report=%d'
                      % (n, len(after), len(report.get('pages', []))))
    for i in range(map_len):
        x, y, rec = before[i], after[i], report['pages'][i]
        srcpart, outpart = x['part'], y['part']
        layout = converted.layout_of_slide(outpart)
        spec = specs[i] if i < len(specs) and isinstance(specs[i], dict) else {}
        # compare requested vs applied layout name case/whitespace-insensitively,
        # the same normalisation choose_layout uses for its exact-name lookup
        norm_lay = lambda s: re.sub(r'\s+', ' ', s or '').strip().casefold()
        checks = {
            'layout': bool(layout and layout['part'] == rec['layout_part'] and
                           layout['name'] == rec['layout'] and
                           (not spec.get('layout') or
                            norm_lay(layout['name']) == norm_lay(spec.get('layout')))),
            'notes': P.notes_text_of(a, srcpart) == P.notes_text_of(b, outpart),
            'source_text': strings(a, srcpart) == strings(b, outpart),
            'unique_ids': False,
            'slide_relationships': False,
            'object_types': False,
            'placeholder_inheritance': True,
            'no_crop': True,
            'media_bytes': True,
            'text_fit': bool(rec.get('text_fit', True)),
        }
        body = b.load(outpart).el
        ids = [e.get('id') for e in body.iter()
               if isinstance(e.tag, str) and P.local(e.tag) == 'cNvPr']
        checks['unique_ids'] = len(set(ids)) == len(ids)
        refs = {v for el in body.iter() for k, v in el.attrib.items()
                if k.startswith('{' + R_NS + '}')}
        checks['slide_relationships'] = refs <= {
            r['id'] for r in b.rels(outpart) if r['external'] or b.has(r['resolved'])}
        def kinds(pkg, name):
            root = pkg.load(name)
            if root is None:
                return []
            return [P.local(e.tag) for e in root.el.iter()
                    if isinstance(e.tag, str) and P.local(e.tag) in
                    ('graphicFrame', 'pic', 'grpSp', 'cxnSp', 'tbl', 'chart')]
        checks['object_types'] = kinds(a, srcpart) == kinds(b, outpart)
        out_ph = placeholder_records_in_slide(b, outpart)
        out_by_key = {}
        for phrec in out_ph:
            if phrec['key'] is not None:
                out_by_key.setdefault(phrec['key'], []).append(phrec)
        mapped_ok = True
        for obj in rec.get('objects', []):
            dest_info = obj.get('destination') or {}
            if dest_info.get('kind') != 'placeholder':
                continue
            key = (dest_info.get('type'), str(dest_info.get('idx')))
            matches = out_by_key.get(key) or []
            if not matches:
                mapped_ok = False
                continue
            if obj.get('kind') == 'sp':
                el = matches[0]['el']
                if has_visual_override(el):
                    mapped_ok = False
        checks['placeholder_inheritance'] = mapped_ok
        src_sig = picture_signature(a, srcpart)
        dst_sig = picture_signature(b, outpart)
        checks['media_bytes'] = [s[0] for s in src_sig] == [s[0] for s in dst_sig]
        checks['no_crop'] = [s[1] for s in src_sig] == [s[1] for s in dst_sig]
        warnings = list(rec.get('warnings') or []) + list(spec.get('limitations') or [])
        if pdfinfo['ok'] and i < len(pdfinfo['texts']):
            # reading-order-agnostic coverage: table/column interleaving in the
            # extracted page text cannot cause a false negative
            checks['rendered_text'] = rendered_text_ok(
                paragraph_segments(a, srcpart), pdfinfo['texts'][i])
        else:
            # export-layer failure must not pollute content-layer checks:
            # mark the render check as not applicable instead of failed
            checks['rendered_text'] = 'not_applicable'
        changes = ['Rebound to ' + rec['layout']]
        if rec.get('stripped_styles'):
            changes.append('Inherited template styling on %s placeholder(s); removed direct visual overrides'
                           % rec.get('stripped_styles'))
        if any((o.get('destination') or {}).get('kind') == 'demoted_shape' for o in rec.get('objects', [])):
            changes.append('Unmatched placeholder(s) demoted to free shape with recorded geometry')
        page = {
            'page': i + 1,
            'sources': spec.get('sources') or ['%s#slide=%d' % (Path(src).name, i + 1)],
            'seconds': spec.get('seconds'),
            'changes': changes,
            'checks': checks,
            'limitations': list(dict.fromkeys(warnings)),
            'objects': rec.get('objects', []),
            'fit_actions': rec.get('fit_actions', []),
            'fit_summary': rec.get('fit_summary', {}),
            'layout': rec.get('layout'),
            'layout_part': rec.get('layout_part'),
            'master': rec.get('layout_master'),
            'layout_selection': rec.get('layout_selection'),
        }
        if spec.get('source_verified'):
            page['source_verified'] = spec['source_verified']
            for entry in spec['source_verified']:
                if entry.get('verified') is False:
                    page['limitations'] = list(page.get('limitations') or []) + [
                        'Declared source page not confirmed: ' + str(entry.get('note') or '')]
        if i < len(pdfinfo.get('previews', [])):
            page['preview'] = pdfinfo['previews'][i]
        result['content_map'].append(page)
        bad = [k for k, v in checks.items() if not v]
        if bad:
            detail = ''
            if 'layout' in bad:
                detail = ' (requested=%s fallback=%s)' % (spec.get('layout'), rec.get('layout'))
            issues.append('Check page %d: %s%s' % (i + 1, ','.join(bad), detail))
        unresolved_fit = [a for a in rec.get('fit_actions', [])
                          if a.get('overflow_remains')]
        if unresolved_fit:
            issues.append('text_overflow_unresolved: page %d: %s (shrink stopped at the '
                          'readability floor; shorten text or split the page)'
                          % (i + 1, ', '.join(str(a.get('shape')) for a in unresolved_fit[:4])))
        demoted = [o for o in rec.get('objects', [])
                   if (o.get('destination') or {}).get('kind') == 'demoted_shape']
        if demoted:
            issues.append('placeholder_demoted: page %d: %d unmatched placeholder(s) '
                          'demoted to free shapes with recorded geometry'
                          % (i + 1, len(demoted)))
    # top-level traceability field: every page's sources, also usable by a
    # contract that names `sources` (or its language variant via sync_aliases)
    result['sources'] = [{'page': p.get('page'), 'layout': p.get('layout'),
                          'sources': p.get('sources')}
                         for p in result.get('content_map', [])]
    # renderer cross-check summary: page count + per-page rendered text
    rendered_ok = [p for p in result.get('content_map', [])
                   if p.get('checks', {}).get('rendered_text') is True]
    result['render_check'] = {
        'pdf_exported': bool(ok),
        'pdf_pages': pdfinfo.get('pages') if ok else 0,
        'expected_pages': n,
        'text_pages_verified': len(rendered_ok),
        'text_coverage_complete': bool(ok and pdfinfo.get('ok') and
                                       pdfinfo.get('pages') == n and len(rendered_ok) == n),
        'fonts_not_embedded': pdfinfo.get('fonts_not_embedded') or [],
    }
    flags['render_text'] = bool(result['render_check']['text_coverage_complete'])
    # add missing contract fields and fill timing if plan/result mismatch
    unmapped = []
    for field in contract_fields(case):
        if field not in result:
            result[field] = None
            unmapped.append(field)
        elif field not in CANONICAL_RESULT_KEYS and field not in ALIAS_TO_CANON:
            # required by the case but unknown to this verifier: stays null and
            # is reported honestly; an unmapped REQUIRED key is a structural
            # contract failure (status=failed, exit 2), not a quality partial
            unmapped.append(field)
    for field in unmapped:
        issues.append('Additional contract field requires explicit mapping: ' + field)
    if unmapped:
        result['unmapped_contract_fields'] = sorted(set(unmapped))
    failed_global = [k for k, v in flags.items() if v is False]
    if failed_global:
        issues.append('Global checks failed: ' + ','.join(failed_global))
    for p in plan_problems or []:
        result['limitations'].append(p)
    if required_status:
        result['required_status'] = required_status
        result['required_status_source'] = status_source
    if unmapped:
        result['status'] = 'failed'
    else:
        result['status'] = required_status if not issues else 'partial'
    sync_aliases(result)
    if save_cb:
        save_cb()

def replay_compare(expected_sha, actual_sha, plan_equal=None):
    """Pure comparison used by --verify: adaptation must be byte-identical."""
    out = {'equal': bool(expected_sha and actual_sha and expected_sha == actual_sha),
           'expected_sha256': expected_sha, 'replay_sha256': actual_sha,
           'stage': 'adapt', 'plan_equal': plan_equal}
    if plan_equal is False:
        out['equal'] = False
        out['stage'] = 'plan'
    return out


def replay_verify(src, tpl, plan, expected_sha, out):
    """Re-adapt the same inputs into a scratch directory and compare the
    presentation.pptx hash (and plan serialisation). Leaves the real output
    untouched; a mismatch is escalated by the caller to status=failed."""
    tmp = tempfile.mkdtemp(prefix='verify-replay-')
    try:
        rep = adapt(str(src), str(tpl), os.path.join(tmp, 'presentation.pptx'),
                    recipe=plan)
        plan_path = Path(out) / 'plan.json'
        plan_now = json.loads(plan_path.read_text('utf-8')) if plan_path.is_file() else None
        plan_equal = (plan_now == plan)
        return replay_compare(expected_sha, rep.get('output_sha256'), plan_equal)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Adapt a research deck to a real PPTX template and verify it.')
    ap.add_argument('--case', required=True, type=Path)
    ap.add_argument('--plan', type=Path, default=None, help='optional explicit plan; auto-read from workorder otherwise')
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--workorder', type=Path, default=None)
    ap.add_argument('--source', default=None, help='override starting deck path')
    ap.add_argument('--template', default=None, help='override target template path')
    ap.add_argument('--verify', action='store_true',
                    help='replay adaptation into a scratch dir and require the same '
                         'presentation.pptx SHA-256 (mismatch => status=failed, exit 2)')
    ns = ap.parse_args(argv)
    out = ns.out
    out.mkdir(parents=True, exist_ok=True)
    # clear stale artifacts from an earlier run so failures cannot look current
    for name in ('presentation.pptx', 'presentation.pdf', 'plan.json',
                 'template_spec.json', 'starting-draft.pptx'):
        p = out / name
        if p.is_file():
            p.unlink()
    for p in out.glob('page-*.png'):
        if p.is_file():
            p.unlink()
    if not json_active():
        # A missing lxml must not crash: report it in a machine-readable result.
        result = dependency_failure(out, ns.case, DEPENDENCY_ERROR)
        print('failed [dependency]: ' + LXML_MISSING)
        for item in result.get('exceptions', []):
            print('  ' + item)
        return 2
    case = {}
    result = initial_result(case)
    save = lambda: dump(out / 'result.json', result)
    save()
    plan_problems = []
    fatal = None
    try:
        case = read_json(ns.case)
        result = initial_result(case)
        wo_path, workorder = find_workorder(ns.case, ns.workorder, case)
        required_status, status_source = success_token(workorder, case)
        result['required_status'] = required_status
        result['required_status_source'] = status_source
        plan_in = read_json(ns.plan) if ns.plan else None
        if plan_in is None and workorder is None:
            # no structured workorder: decks may still be discoverable from the
            # case itself (any .pptx values / files beside the case)
            pptx_vals = [v for _, v in walk_keyed_strings(case, 4)
                         if str(v).lower().endswith('.pptx')]
            if not pptx_vals and not list(Path(ns.case).resolve().parent.rglob('*.pptx')):
                raise ValueError('No plan supplied and no slide workorder or '
                                 'deck pair found beside case.json')
        plan, plan_problems = build_plan(ns.case, case, workorder, plan_in, ns)
        dump(out / 'plan.json', plan)
        result['hashes'] = {}
        result['plan'] = plan
        result['inputs'] = {
            'case': rel_posix(ns.case, Path(ns.case).resolve().parent),
            'workorder': rel_posix(wo_path, Path(ns.case).resolve().parent) if wo_path else None,
            'starting_deck': plan['starting_deck'],
            'starting_deck_generated': bool(plan.get('starting_deck_generated')),
            'generated_from_material': plan.get('generated_from_material'),
            'target_template': plan['target_template'],
        }
        tpl_for_spec = resolve_input(plan['target_template'], [Path(ns.case).resolve().parent])
        if tpl_for_spec is not None:
            spec_pkg = P.Pptx(str(tpl_for_spec))
            spec_pres = P.Presentation(spec_pkg)
            spec = T.template_spec(spec_pkg, spec_pres)
            dump(out / 'template_spec.json', spec)
            result['template_spec'] = {
                'file': 'template_spec.json',
                'schema': spec.get('schema'),
                'layouts': [l['name'] for l in spec.get('layouts', [])],
                'recommended_layouts': spec.get('recommended_layouts'),
            }
        save()
        src = resolve_input(plan['starting_deck'], [Path(ns.case).resolve().parent, out])
        tpl = resolve_input(plan['target_template'], [Path(ns.case).resolve().parent])
        if src is None or tpl is None:
            raise FileNotFoundError('Resolved plan paths are missing')
        dest = out / 'presentation.pptx'
        if dest.resolve() in (src.resolve(), tpl.resolve()):
            raise ValueError('Output overlaps input')
        lx, libxml = P.lxml_versions()
        if not P.lxml_available():
            raise P.PptxError(LXML_MISSING)
        result['dependency_check'] = {
            'lxml': lx or 'present',
            'required': LXML_SPEC,
            'libxml2': libxml,
            'python': sys.version.split()[0],
            'import_error': None,
        }
        report = adapt(str(src), str(tpl), str(dest), recipe=plan)
        result.update(editable_source=dest.name,
                      hashes={'source': report['source_sha256'],
                              'template': report['template_sha256'],
                              'output': report['output_sha256']},
                      scale=report.get('scale'), app_props_synced=report.get('app_props_synced'))
        # provisional page map is persisted before PDF export, preserving early value
        specs = plan.get('pages', [])
        result['content_map'] = [
            {'page': i + 1, 'sources': s.get('sources'), 'seconds': s.get('seconds'),
             'checks': {}, 'layout': rec.get('layout'),
             'limitations': list(dict.fromkeys(list(rec.get('warnings') or []) +
                                               list(s.get('limitations') or [])))}
            for i, (rec, s) in enumerate(zip(report.get('pages', []), specs))]
        save()
        check_deck(case, plan, src, tpl, dest, report, out, result,
                   workorder=workorder, plan_problems=plan_problems, save_cb=save,
                   required_status=required_status, status_source=status_source)
        if ns.verify:
            rep = replay_verify(src, tpl, plan, result.get('hashes', {}).get('output'), out)
            result['verify_replay'] = rep
            if not rep['equal']:
                result['status'] = 'failed'
                result['exceptions'].append(
                    'verify_replay_mismatch: replayed presentation.pptx hash %s differs '
                    'from first run %s' % (rep.get('replay_sha256'),
                                           rep.get('expected_sha256')))
            sync_aliases(result)
            save()
    except P.PptxError as e:
        if 'lxml' in str(e):
            result['exceptions'] = [LXML_MISSING, 'Details: ' + str(e)[:200]]
            result['status'] = 'failed'
            result['dependency_check'] = {
                'lxml': 'missing',
                'required': LXML_SPEC,
                'install': LXML_INSTALL,
                'python': sys.version.split()[0],
                'import_error': str(e)[:200],
            }
            result['limitations'] = list(dict.fromkeys(
                list(result.get('limitations') or []) +
                ['No editable deck was produced; install lxml and re-run.']))
        else:
            fatal = e
    except Exception as e:
        fatal = e
    if fatal is not None:
        result.setdefault('exceptions', []).append(type(fatal).__name__ + ': ' + str(fatal)[:300])
        # fatal only when no editable presentation.pptx exists: missing inputs,
        # corrupt PPTX, empty case without discoverable decks. Once the deck is
        # on disk the failure is partial and the artifact is kept.
        if (out / 'presentation.pptx').is_file():
            result['status'] = 'partial'
            result.setdefault('limitations', []).append(
                'An editable presentation.pptx was produced; fix the reported '
                'exception to reach full compliance.')
        else:
            result['status'] = 'failed'
            result['editable_source'] = None
            result['export_artifact'] = None
            result.setdefault('limitations', []).append(
                'Fatal input or environment error: no editable presentation.pptx '
                'was produced; fix the reported cause and re-run the same command.')
        result.setdefault('limitations', [])
        if plan_problems:
            result['limitations'].extend(plan_problems)
    try:
        sync_aliases(result)
        save()
    except Exception:
        pass
    status = result.get('status')
    print(status, result.get('exceptions', []))
    if status in ('failed', 'error'):
        return 2
    return 0 if status != 'partial' else 3

if __name__ == '__main__':
    sys.exit(main())
