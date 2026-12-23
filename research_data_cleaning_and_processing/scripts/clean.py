#!/usr/bin/env python3
"""D1 dictionary-driven scientific data cleaning (multi-input, read-only).

Reads one or more delimited tables (CSV/TSV/PSV/TXT) or read-only SQLite
tables (``--table t1,t2``) plus a JSON dictionary of value codes and metric
unit/range rules, merges all sources into one cleaning pipeline and writes
clean.csv, audit.json, quality.json, quality_report.json, change_log.csv,
field_issues.csv, rules.json, report.md, result.json and a byte-identical
copy of this script. An early partial result.json skeleton is written before
cleaning starts and is replaced by the final result or by the structured
failed result; exit codes are 0 = cleaned table produced (ok/partial),
1 = nothing produced to verify, 2 = invalid input/structure or --verify
replay mismatch. --verify replays the same cleaning into a temporary
directory and compares SHA-256 of every deliverable plus every result.json
key; a mismatch rewrites result.json with status failed and stage verify.
Rows whose token, indicator or unit cannot be adjudicated from the dictionary
stay action invalid, keep their original value in audit.json raw, and are
listed in manual_review. output_contract values accept plain
strings and {"type": "path", "value": ...} objects (plus file/artifact type
aliases and {"path": ...}) with documented key aliases, name/extension-based
role fallback, extra-path copies and a configurable success status; non-path
contract values are preserved verbatim as literal metadata. Station keys are
grouped after whitespace-strip + NFKC + casefold by default
(--exact-station-case keeps the exact spelling); "not detected"/"nd" default
to censored while "not measured"/"NA" stay missing; unit scales accept
{"factor": f, "offset": o} computed as raw * factor + offset with exact
Decimal arithmetic (no 28-digit context rounding). Legacy encodings try
UTF-16 (BOM), UTF-8, then GB18030 vs Windows-1252/Latin-1 chosen by
dictionary-label coherence, so a Latin-1 micro sign is never silently decoded
as a CJK glyph. Unknown headers wider than four columns fall back to a
data-shape (id, metric, value, unit) probe that records per-column scores in
rules.json and refuses ambiguous value bindings (exit 2 with a per-column
diagnostic). URL contract values are treated as data, never as local path
leaks. Hard failures (and unexpected errors) write a structured result.json
before exit 2. Standard library only, no input modification, byte-
reproducible outputs.
"""
import sys
sys.dont_write_bytecode = True
import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
import urllib.parse
from collections import Counter, OrderedDict
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

try:
    csv.field_size_limit(2 ** 31 - 1)
except (OverflowError, ValueError):
    pass

VERSION = '3.4.0'
ACTIONS = ['keep', 'duplicate', 'conflict', 'missing', 'censored', 'invalid', 'range']
WS_CHARS = ' \t\r\n\x0b\x0c\xa0\u3000\ufeff\u200b\u200c\u200d'
TEXT_SUFFIXES = ('.csv', '.tsv', '.txt', '.psv')
SQLITE_SUFFIXES = ('.sqlite', '.db')
ZERO_TOKENS = ('true zero', 'truezero', 'valid zero', 'zero', '真值0', '真值 0', '有效零', '零值')
CENSORED_TOKENS = ('censored', 'left censored', '删失', 'blq', 'bql', 'below detection limit', 'below lod', 'below loq', 'below', '低于检出限', '检出限', 'lod', 'loq', 'dl', '未检出(<', '检出限以下', '<dl', '<lod', '<loq', 'not detected', 'undetected', 'nd', 'n.d.', '未检出')
MISSING_TOKENS = ('not measured', 'not tested', 'no result', 'no data', 'missing', '缺失', 'na', 'n/a', 'nan', 'null', 'none', '未检测', '未测', '未测定', '无数据', '未录入', '录入缺失')
INVALID_TOKENS = ('invalid', '非法', 'error', 'bad', '无效', '不可用')
MISSING_DEFAULT = {'', '.', 'na', 'n/a', 'nan', 'null', 'none', 'missing', 'not measured', 'not tested', 'no result', 'no data', '未检测', '未测', '未测定', '无数据', '未录入', '录入缺失'}
CENSORED_DEFAULT = {'nd', 'n.d.', 'censored', 'blq', 'bql', 'dl', 'lod', 'loq', 'below', '<dl', '<lod', '<loq', 'nd(<', '未检出(<', '低于检出限', '检出限', '删失', 'not detected', 'undetected', '未检出'}
ZERO_DEFAULT = {'true zero', 'truezero', 'valid zero', '真值0', '真值 0'}
URL_RE = re.compile('^[A-Za-z][A-Za-z0-9+.-]*://\\S+$')
SCHEME_RE = re.compile('(?i)\\b[A-Za-z][A-Za-z0-9+.-]*://\\S+')
WIN_DRIVE_RE = re.compile('(?<![A-Za-z0-9_])[A-Za-z]:[\\/](?!/)')
HEUR_VALUE_GAP = Decimal('0.15')
HEUR_VALUE_MIN = Decimal('0.65')
HEUR_UNIT_GAP = Decimal('0.30')
HEUR_METRIC_GAP = Decimal('0.15')
CONTRACT_ROLES = OrderedDict([('clean_data', ('clean_data', 'cleaned', 'cleaned_table', 'clean_csv', 'data', 'output_table')), ('audit', ('audit', 'row_audit', 'row_evidence', 'provenance', 'changes')), ('qc', ('qc', 'quality', 'quality_json', 'qc_json', 'summary', 'counts')), ('quality_report', ('quality_report', 'quality_report_json', 'quality_summary')), ('change_log', ('change_log', 'changelog', 'changes_log', 'cell_changes')), ('field_issues', ('field_issues', 'field_issue', 'field_issues_csv', 'issue_list')), ('code', ('code', 'script', 'clean_script', 'pipeline')), ('rules', ('rules', 'rules_json', 'config')), ('report', ('report', 'report_md', 'markdown_report'))])
DEFAULT_PATHS = OrderedDict([('clean_data', 'clean.csv'), ('audit', 'audit.json'), ('qc', 'quality.json'), ('quality_report', 'quality_report.json'), ('change_log', 'change_log.csv'), ('field_issues', 'field_issues.csv'), ('code', 'clean.py'), ('rules', 'rules.json'), ('report', 'report.md')])
_ALIAS_TO_ROLE = {}
for _role, _aliases in CONTRACT_ROLES.items():
    for _a in _aliases:
        _ALIAS_TO_ROLE[_a] = _role
        _ALIAS_TO_ROLE.setdefault(_a.casefold(), _role)
_FAILURE = {}


class HardFailure(Exception):
    """Unrecoverable input/contract problem: exit 2 after a failure result."""


def die(msg):
    raise HardFailure(str(msg))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    with open(path, 'rb') as fh:
        return sha256_bytes(fh.read())


def dec_json(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def write_json(path, obj):
    p = Path(path)
    if p.parent:
        p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write('\n')


def read_json(path, decimal_floats=False):
    text = read_text_auto(path)[0]
    try:
        if decimal_floats:
            return json.loads(text, parse_float=Decimal)
        return json.loads(text)
    except Exception as exc:
        die('invalid JSON in %r: %s' % (Path(path).name, exc))


def _has_cjk(text):
    return any(('\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf') for ch in text)


def _probe_hits(text, probe_tokens):
    if not probe_tokens:
        return 0
    folded = text.casefold()
    return sum((folded.count(tok) for tok in probe_tokens))


def _high_bytes_embedded_in_ascii(raw):
    """True when non-ASCII bytes sit next to ASCII letters (Latin-1/1252 words)."""
    high = [i for i, b in enumerate(raw) if b >= 0x80]
    if not high:
        return False

    def ascii_alpha(b):
        return 65 <= b <= 90 or 97 <= b <= 122
    embedded = 0
    n = len(raw)
    for i in high:
        if (i > 0 and ascii_alpha(raw[i - 1])) or (i + 1 < n and ascii_alpha(raw[i + 1])):
            embedded += 1
    return embedded / len(high) >= 0.7


def decode_legacy_bytes(raw, name, probe_tokens=None):
    """Decode non-UTF-8 legacy bytes without letting GB18030 swallow Latin-1.

    GB18030 accepts almost any byte pair, so a Latin-1/Windows-1252 table
    containing 'µg/L' or '°C' would silently decode into CJK mojibake and every
    such row would turn invalid. Both candidate decodes are scored against the
    dictionary labels/units; ties fall back to a byte-context heuristic.
    """
    gb = None
    try:
        gb = raw.decode('gb18030')
    except UnicodeDecodeError:
        gb = None
    lat, lat_enc = (None, None)
    for enc in ('cp1252', 'latin-1'):
        try:
            lat, lat_enc = (raw.decode(enc), 'windows-1252' if enc == 'cp1252' else 'latin-1')
            break
        except UnicodeDecodeError:
            continue
    if gb is None:
        if lat is None:
            die('cannot decode text file: %r' % name)
        return (lat, lat_enc)
    if not _has_cjk(gb):
        if lat is not None and any((ord(ch) >= 128 for ch in lat)):
            return (lat, lat_enc)
        return (gb, 'gb18030')
    if lat is None:
        return (gb, 'gb18030')
    gb_hits = _probe_hits(gb, probe_tokens)
    lat_hits = _probe_hits(lat, probe_tokens)
    if lat_hits > gb_hits:
        return (lat, lat_enc)
    if gb_hits > lat_hits:
        return (gb, 'gb18030')
    if _high_bytes_embedded_in_ascii(raw):
        return (lat, lat_enc)
    return (gb, 'gb18030')


def read_text_auto(path, probe_tokens=None):
    name = Path(path).name
    raw = Path(path).read_bytes()
    if raw.startswith(b'\xff\xfe') or raw.startswith(b'\xfe\xff'):
        try:
            text = raw.decode('utf-16')
        except UnicodeDecodeError:
            die('cannot decode text file (malformed UTF-16 stream): %r' % name)
        head = text[:65536]
        nul = sum((1 for ch in head if ch == '\x00'))
        ctrl = sum((1 for ch in head if ord(ch) < 32 and ch not in '\t\n\r' or ord(ch) == 127))
        if nul or (ctrl and ctrl / max(1, len(head)) > 0.05):
            die('cannot decode text file (binary data with UTF-16-like BOM): %r' % name)
        return (text, 'utf-16')
    reason = binary_corruption_reason(raw)
    if reason:
        die('cannot decode text file (%s): %r' % (reason, name))
    try:
        return (raw.decode('utf-8-sig'), 'utf-8-sig')
    except UnicodeDecodeError:
        pass
    return decode_legacy_bytes(raw, name, probe_tokens)


def binary_corruption_reason(raw):
    """Reject binary/corrupted bytes before the latin-1 fallback can mask them."""
    if not raw:
        return 'file is empty (0 bytes)'
    if b'\x00' in raw:
        return 'binary data contains NUL byte (0x00)'
    sample = raw[:65536]
    bad = sum((1 for b in sample if b < 32 and b not in (9, 10, 13) or b == 127))
    if bad and bad / len(sample) > 0.05:
        return 'binary data contains %.1f%% non-text control bytes' % (100.0 * bad / len(sample))
    return None


def detect_delimiter(text):
    lines = [l for l in text.splitlines() if l.strip()][:30]
    if not lines:
        return (',', 'comma')
    names = {',': 'comma', ';': 'semicolon', '\t': 'tab', '|': 'pipe'}
    best, best_score = (',', (-1, -1))
    for cand in names:
        counts = [l.count(cand) for l in lines]
        if counts[0] <= 0:
            continue
        score = (sum((1 for c in counts if c == counts[0])), counts[0])
        if score > best_score:
            best, best_score = (cand, score)
    return (best, names[best])


def read_table(path, probe_tokens=None):
    text, enc = read_text_auto(path, probe_tokens)
    delim, delim_name = detect_delimiter(text)
    rows = list(csv.reader(io.StringIO(text, newline=''), delimiter=delim))
    if not rows:
        die('input table is empty: %r' % Path(path).name)
    header = [h.strip() for h in rows[0]]
    body = [r for r in rows[1:] if any(((c or '').strip() for c in r))]
    return (header, body, {'encoding': enc, 'delimiter': delim, 'delimiter_name': delim_name})


def read_sqlite_tables(path, table_args):
    """Read one or more tables read-only; the file must not change.

    Returns a list of per-table units (header, body) and file-level metadata;
    ``table_args`` is a list of requested table names (merged in that order).
    """
    name = Path(path).name
    sha_before = sha256_file(path)
    uri = 'file:' + urllib.parse.quote(str(Path(path).resolve())) + '?mode=ro'
    try:
        con = sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        die('cannot open sqlite input %r read-only: %s' % (name, exc))
    try:
        con.execute('PRAGMA query_only = ON')
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        wanted = list(table_args or [])
        if not wanted:
            if len(tables) == 1:
                wanted = tables
            else:
                die('sqlite input %r has %d tables %r; pass --table <name> for one table or --table t1,t2 to merge several' % (name, len(tables), tables))
        for t in wanted:
            if t not in tables:
                die('table %r not found in %r (tables: %r)' % (t, name, tables))
        wanted = list(dict.fromkeys(wanted))
        units = []
        for t in wanted:
            quoted = '"%s"' % t.replace('"', '""')
            cols = [r[1] for r in con.execute('PRAGMA table_info(%s)' % quoted)]
            if not cols:
                die('sqlite table %r has no columns' % t)
            try:
                cur = con.execute('SELECT * FROM %s ORDER BY rowid' % quoted)
            except sqlite3.Error:
                cur = con.execute('SELECT * FROM %s' % quoted)
            body = [['' if v is None else str(v) for v in row] for row in cur.fetchall()]
            units.append({'table': t, 'header': cols, 'body': body})
    finally:
        con.close()
    sha_after = sha256_file(path)
    if sha_after != sha_before:
        die('sqlite file %r changed during read-only access (sha256 mismatch)' % name)
    meta = {'encoding': 'n/a (sqlite)', 'delimiter': 'n/a (sqlite)', 'delimiter_name': 'none', 'input_format': 'sqlite', 'sqlite_file': name, 'sha256_before': sha_before, 'sha256_after': sha_after, 'tables': [u['table'] for u in units]}
    return (units, meta)


def strip_ws(s):
    if s is None:
        return ''
    return str(s).strip(WS_CHARS)


def station_group_key(station, exact_case):
    """Grouping key for (station, indicator) duplicate/conflict logic."""
    t = strip_ws(station)
    if exact_case:
        return t
    return unicodedata.normalize('NFKC', t).casefold()


def parse_decimal_text(text):
    """Parse decimal comma or decimal point exactly; return Decimal or None."""
    if text is None:
        return None
    t = unicodedata.normalize('NFKC', str(text)).strip(WS_CHARS)
    if not t:
        return None
    t = t.replace('−', '-').replace('–', '-')
    if ',' in t and '.' in t:
        if t.rfind(',') > t.rfind('.'):
            t = t.replace('.', '').replace(',', '.')
        else:
            t = t.replace(',', '')
    elif ',' in t:
        t = t.replace(',', '.')
    if not re.match('^[+-]?(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+-]?\\d+)?$', t):
        return None
    try:
        d = Decimal(t)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def to_decimal(v):
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return Decimal(v)
    if isinstance(v, float):
        return Decimal(str(v))
    return parse_decimal_text(str(v))


def fmt_value(d):
    """Plain decimal with at least 10 significant digits, never losing precision."""
    if d is None:
        return None
    d = Decimal(d)
    if d == 0:
        return '0.000000000'
    sig = max(10, len(d.as_tuple().digits))
    with localcontext() as ctx:
        ctx.prec = max(60, sig + 10)
        q = Decimal(1).scaleb(d.adjusted() - (sig - 1))
        try:
            dq = d.quantize(q)
        except InvalidOperation:
            dq = d
        return format(dq, 'f')


def convert_decimal(raw, factor, offset):
    """raw * factor + offset with enough local precision to stay exact."""
    digits = len(raw.as_tuple().digits) + len(factor.as_tuple().digits) + len(offset.as_tuple().digits)
    with localcontext() as ctx:
        ctx.prec = max(60, digits + 20)
        return raw * factor + offset


def normalize_label(s):
    """NFKC, casefold, collapse whitespace, strip decoration punctuation."""
    text = unicodedata.normalize('NFKC', str(s)).casefold()
    text = re.sub("[‐‑‒–—―−_'‘’“”]", ' ', text)
    text = re.sub('[()\\[\\]{}]+', ' ', text)
    text = re.sub('\\s+', ' ', text)
    return text.strip(WS_CHARS + ' ')


def label_tokens(label):
    """Normalised label plus a punctuation-free variant keeping < > for <dl."""
    base = normalize_label(label)
    compact = re.sub('[^0-9a-z\\u4e00-\\u9fff<>+\\-.]', '', base)
    return (base, compact)


def classify_dictionary_label(label):
    """Map a dictionary/default code label to an action; None if unmapped."""
    base, compact = label_tokens(label)
    if not base:
        return 'missing'
    hit = lambda toks: any((t in base or t.replace(' ', '') in compact for t in toks))
    if hit(ZERO_TOKENS):
        return 'zero'
    if hit(CENSORED_TOKENS):
        return 'censored'
    if hit(MISSING_TOKENS):
        return 'missing'
    if hit(INVALID_TOKENS):
        return 'invalid'
    return None


CODE_CLASS_ACTIONS = {
    'missing': 'missing', 'absent': 'missing', 'empty': 'missing', 'blank': 'missing',
    '未测': 'missing', '缺失': 'missing', '未检测': 'missing', '未录入': 'missing', '录入缺失': 'missing',
    'censored': 'censored', 'left_censored': 'censored', 'left-censored': 'censored', 'left censored': 'censored',
    'below_detection': 'censored', 'below_detection_limit': 'censored', 'below detection limit': 'censored',
    'not_detected': 'censored', 'non_detect': 'censored', '未检出': 'censored', '删失': 'censored',
    'invalid': 'invalid', 'error': 'invalid', 'bad': 'invalid', 'unusable': 'invalid', '非法': 'invalid', '无效': 'invalid',
    'zero': 'zero', 'valid_zero': 'zero', 'valid zero': 'zero', 'true_zero': 'zero', 'true zero': 'zero',
    '真值0': 'zero', '真值 0': 'zero', '有效零': 'zero', '零': 'zero', '零值': 'zero',
}


def _class_action(name):
    if not isinstance(name, str) or not name.strip():
        return None
    key = name.strip().casefold()
    if key in CODE_CLASS_ACTIONS:
        return CODE_CLASS_ACTIONS[key]
    return classify_dictionary_label(name)


def _iter_code_entries(codes):
    """Yield (code, action_or_None, label) from mapping/class-list/list forms."""
    if isinstance(codes, dict):
        for k, v in codes.items():
            if isinstance(v, (list, tuple)):
                cls_act = _class_action(str(k))
                for tok in v:
                    act = cls_act or _class_action(str(tok))
                    yield (str(tok), act, '%s token (class %s)' % (str(tok), str(k)))
            elif isinstance(v, dict):
                act = _class_action(v.get('action') or v.get('semantic') or v.get('class') or v.get('kind') or '')
                lbl = v.get('label') or v.get('meaning') or v.get('description') or v.get('text') or v.get('action') or ''
                yield (str(k), act, str(lbl))
            else:
                yield (str(k), None, str(v))
        return
    if isinstance(codes, list):
        for item in codes:
            if isinstance(item, dict):
                code = item.get('code', item.get('token', item.get('key')))
                if code is None:
                    continue
                act = _class_action(item.get('action') or item.get('semantic') or item.get('class') or '')
                lbl = item.get('label') or item.get('meaning') or item.get('description') or item.get('action') or ''
                yield (str(code), act, str(lbl))
                continue
            if isinstance(item, str):
                yield (item, None, item)
        return
    die("dictionary 'codes' must be an object (code -> label/semantic or class -> token list) or a list")


def _metric_items(metrics):
    if isinstance(metrics, dict):
        return list(metrics.items())
    if isinstance(metrics, list):
        out = []
        for i, item in enumerate(metrics):
            if isinstance(item, dict):
                nm = None
                for k in ('name', 'metric', 'indicator', 'field', 'analyte', 'id'):
                    if item.get(k) is not None:
                        nm = str(item[k])
                        break
                if nm:
                    out.append((nm, item))
                    continue
            die('metric entry %d must be an object with a name/metric/indicator/field field' % i)
        return out
    die("dictionary 'metrics' must be an object or a list of objects")


def _scale_items(scales, name):
    if isinstance(scales, dict):
        return list(scales.items())
    if isinstance(scales, list):
        out = []
        for item in scales:
            if isinstance(item, dict):
                u = item.get('unit', item.get('name', item.get('target')))
                if u is not None:
                    out.append((str(u), item))
                    continue
            die('metric %r scale entries must be objects with a unit field' % name)
        return out
    die('metric %r scale mapping must be an object or a list' % name)


def parse_dictionary(obj, source_name):
    """Parse a dictionary object; tolerant of common alternative layouts."""
    if not isinstance(obj, dict):
        die('dictionary JSON must be an object: %r' % source_name)
    for wrap in ('dictionary', 'data_dictionary', 'units_dictionary', 'cleaning_dictionary'):
        if isinstance(obj.get(wrap), dict) and any((k in obj[wrap] for k in ('codes', 'value_codes', 'missing_codes', 'metrics', 'metrics_rules', 'indicators', 'fields', 'variables', 'parameters'))):
            obj = obj[wrap]
            break
    codes = None
    for k in ('codes', 'value_codes', 'missing_codes', 'code_map', 'labels'):
        if obj.get(k) is not None:
            codes = obj[k]
            break
    if codes is None:
        codes = {}
    metrics = None
    for k in ('metrics', 'metrics_rules', 'metric_rules', 'indicators', 'fields', 'variables', 'parameters'):
        if obj.get(k) is not None:
            metrics = obj[k]
            break
    if metrics is None:
        metrics = {}
    code_map = OrderedDict()
    unmapped_codes = []
    for code, act, lbl in _iter_code_entries(codes):
        action = act if act is not None else classify_dictionary_label(lbl)
        if action is None:
            unmapped_codes.append({'code': code, 'label': lbl})
            action = 'invalid'
        code_map[code] = {'label': lbl, 'action': action}
    metric_map = OrderedDict()
    for name, cfg in _metric_items(metrics):
        name = str(name)
        if not isinstance(cfg, dict):
            die('metric %r config must be an object' % name)
        canonical = None
        for k in ('canonical', 'canonical_unit', 'target_unit', 'target', 'unit'):
            if cfg.get(k) is not None:
                canonical = str(cfg[k]).strip()
                break
        scales_raw = None
        for k in ('scale', 'scales', 'units', 'unit_scale', 'conversions', 'conversion'):
            if cfg.get(k) is not None:
                scales_raw = cfg[k]
                break
        scale_items = _scale_items(scales_raw, name) if scales_raw is not None else []
        if not scale_items:
            if canonical is None:
                die('metric %r needs a canonical unit or a scale mapping' % name)
            scale_items = [(canonical, 1)]
        if canonical is None:
            if len(scale_items) == 1:
                canonical = str(scale_items[0][0]).strip()
            else:
                die('metric %r needs a canonical unit (scale lists %r)' % (name, [str(u) for u, _ in scale_items]))
        metric_offset = cfg.get('offset')
        if metric_offset is not None:
            metric_offset = to_decimal(metric_offset)
            if metric_offset is None:
                die('metric %r has invalid offset %r' % (name, cfg.get('offset')))
        else:
            metric_offset = Decimal(0)
        scale_map = OrderedDict()
        for u, f in scale_items:
            factor, off = Decimal(1), Decimal(0)
            if isinstance(f, dict):
                if f.get('factor') is not None:
                    factor = to_decimal(f['factor'])
                if f.get('offset') is not None:
                    off = to_decimal(f['offset'])
                if factor is None or off is None:
                    die('metric %r unit %r has invalid factor/offset %r' % (name, u, f))
            else:
                factor = to_decimal(f)
                if factor is None:
                    die('metric %r unit %r has invalid scale %r' % (name, u, f))
            built = OrderedDict([('factor', factor), ('offset', off)])
            if off != 0:
                with localcontext() as ctx:
                    ctx.prec = max(60, len(off.as_tuple().digits) + len(metric_offset.as_tuple().digits) + 10)
                    built['offset'] = off + metric_offset
            elif metric_offset != 0:
                built['offset'] = metric_offset
            scale_map[str(u).strip()] = built
        inclusive = None
        if cfg.get('inclusive') is not None:
            inclusive = cfg.get('inclusive')
        else:
            for k in ('range', 'valid_range', 'qc_range', 'limits', 'allowed_range', 'accept_range', 'qc_limits'):
                if cfg.get(k) is not None:
                    inclusive = cfg[k]
                    break
        if inclusive is None:
            lo_raw = cfg.get('min', cfg.get('lower', cfg.get('minimum')))
            hi_raw = cfg.get('max', cfg.get('upper', cfg.get('maximum')))
            if lo_raw is not None or hi_raw is not None:
                inclusive = [lo_raw, hi_raw]
        if isinstance(inclusive, dict):
            lo_raw = inclusive.get('min', inclusive.get('low', inclusive.get('lower')))
            hi_raw = inclusive.get('max', inclusive.get('high', inclusive.get('upper')))
            inclusive = [lo_raw, hi_raw]
        bounds = None
        if isinstance(inclusive, (list, tuple)) and len(inclusive) == 2:
            lo_raw, hi_raw = inclusive
            lo = to_decimal(lo_raw) if lo_raw is not None else None
            hi = to_decimal(hi_raw) if hi_raw is not None else None
            if (lo_raw is not None and lo is None) or (hi_raw is not None and hi is None) or (lo is not None and hi is not None and lo > hi):
                die('metric %r has invalid inclusive range %r' % (name, inclusive))
            bounds = [lo, hi] if lo is not None or hi is not None else None
        elif inclusive is not None:
            die('metric %r inclusive range must be [low, high] or {"min": low, "max": high}' % name)
        metric_map[name] = {'canonical': canonical, 'scale': scale_map, 'inclusive': bounds}
    probe_tokens = set()

    def _add_probe(x):
        t = unicodedata.normalize('NFKC', str(x)).strip(WS_CHARS).casefold()
        if len(t) >= 2:
            probe_tokens.add(t)
    for k, v in code_map.items():
        _add_probe(k)
        _add_probe(v['label'])
    for k, cfg in metric_map.items():
        _add_probe(k)
        _add_probe(cfg['canonical'])
        for u in cfg['scale']:
            _add_probe(u)
    return (code_map, metric_map, obj, unmapped_codes, tuple(sorted(probe_tokens)))


def load_dictionary(path):
    obj = read_json(path, decimal_floats=True)
    return parse_dictionary(obj, Path(path).name)


def extract_embedded_dictionary(case_obj):
    """Dictionary embedded inside case.json (no separate dictionary file)."""
    if not isinstance(case_obj, dict):
        return None
    for k in ('dictionary', 'data_dictionary', 'units_dictionary', 'cleaning_dictionary', 'value_dictionary', 'units'):
        if isinstance(case_obj.get(k), dict):
            return case_obj[k]
    keys = ('codes', 'value_codes', 'missing_codes', 'metrics', 'metrics_rules', 'indicators', 'fields', 'variables', 'parameters')
    if any((k in case_obj for k in keys)):
        return case_obj
    return None


def lookup_code(token, code_map):
    """Return (action, reason) if the token matches dictionary codes or defaults."""
    t = unicodedata.normalize('NFKC', str(token)).strip(WS_CHARS)
    low = {normalize_label(k): v for k, v in code_map.items()}
    hit = code_map.get(token) or code_map.get(t) or low.get(normalize_label(t))
    if hit:
        return (hit['action'], 'dictionary code %r -> %s' % (t, hit['label']))
    if t == '' or normalize_label(t) in MISSING_DEFAULT:
        return ('missing', 'empty/missing token')
    if normalize_label(t) in CENSORED_DEFAULT:
        return ('censored', 'left-censored token')
    if normalize_label(t) in ZERO_DEFAULT:
        return ('zero', 'explicit valid-zero token')
    return (None, None)


def scan_task_md(input_dir):
    """Optional success-status declaration in a workorder task.md."""
    p = input_dir / 'task.md'
    if not p.is_file():
        return None
    try:
        text = read_text_auto(p)[0]
    except HardFailure:
        return None
    m = re.search(r"(?:success_status|completion_status)\s*[:=]\s*['\"]?([A-Za-z0-9_\-]+)", text)
    return m.group(1) if m else None


def find_data_files(input_arg, dir_warnings=None, probe_tokens=None):
    """Resolve one --input spec to file(s); same-header directory files merge."""
    p = Path(input_arg)
    if not p.exists():
        die('input path not found: %r' % p.name)
    if p.is_file():
        return [p]
    if not p.is_dir():
        die('input is neither a file nor a directory: %r' % p.name)
    candidates = [f for f in sorted(p.iterdir()) if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES + SQLITE_SUFFIXES and (f.name.lower() != 'task.md')]
    if not candidates:
        die('no tabular data file found in %r' % p.name)
    if len(candidates) == 1:
        return [candidates[0]]
    headers = []
    unreadable = {}
    same = True
    for f in candidates:
        if f.suffix.lower() not in TEXT_SUFFIXES:
            same = False
            continue
        try:
            h, _, _ = read_table(f, probe_tokens)
        except HardFailure as exc:
            same = False
            unreadable[f.name] = str(exc)
            continue
        headers.append(h)
    if same and headers and len(headers) == len(candidates) and all((h == headers[0] for h in headers)):
        return list(candidates)

    def _note_skipped(selected):
        if dir_warnings is None:
            return
        sel_names = {f.name for f in selected}
        skipped = [f.name for f in candidates if f.name not in sel_names]
        if skipped:
            bad = ['%s (%s)' % (n, unreadable[n]) for n in skipped if n in unreadable]
            msg = 'directory mode selected %r and skipped other candidate file(s) %r' % ([f.name for f in selected], skipped)
            if bad:
                msg += '; unreadable/corrupt skipped file(s): %s' % '; '.join(bad)
            dir_warnings.append(msg)

    preferred = [f for f in candidates if f.name.lower() in ('registry.csv', 'raw.csv', 'data.csv', 'input.csv')]
    if len(preferred) == 1:
        _note_skipped(preferred)
        return [preferred[0]]
    chosen = []
    for f in candidates:
        if f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            header, _, _ = read_table(f, probe_tokens)
        except HardFailure:
            continue
        low = {h.casefold() for h in header}
        if any((x in low for x in ('value', 'reading', 'unit', 'indicator', 'metric'))):
            chosen.append(f)
    if len(chosen) == 1:
        _note_skipped(chosen)
        return [chosen[0]]
    die('multiple data files in %r: %r; pass --input <file> (repeat the flag or use comma-separated paths to merge files that share one header)' % (p.name, [f.name for f in candidates]))


def find_dictionary(input_dir, dict_arg):
    dirname = input_dir.name or '.'
    if dict_arg:
        dp = Path(dict_arg)
        if not dp.is_file():
            die('dictionary file not found: %r' % dp.name)
        return dp
    cands = [input_dir / n for n in ('units.json', 'dictionary.json', 'data_dictionary.json', 'rules.json') if (input_dir / n).is_file()]
    parse_errors = []
    if not cands:
        dict_keys = ('metrics', 'metrics_rules', 'indicators', 'fields', 'codes', 'value_codes', 'missing_codes')
        for f in sorted(input_dir.glob('*.json')):
            if f.name.lower() == 'case.json':
                continue
            try:
                obj = read_json(f)
            except HardFailure as exc:
                parse_errors.append(str(exc))
                continue
            if isinstance(obj, dict) and any((k in obj for k in dict_keys)):
                cands.append(f)
                break
    if len(cands) != 1:
        if not cands and parse_errors:
            die('cannot determine dictionary JSON in %r; pass --dictionary. Unreadable JSON candidate(s) kept their original diagnosis: %s' % (dirname, '; '.join(parse_errors)))
        die('cannot determine dictionary JSON in %r; pass --dictionary' % dirname)
    return cands[0]


PATHISH_TYPES = {'path', 'file', 'artifact', 'output', 'output_path', 'out_path', 'relative_path', 'relpath', 'csv', 'tsv', 'json', 'md', 'markdown', 'txt', 'text', 'code', 'script', 'document', 'data', 'result'}
URLISH_TYPES = {'url', 'uri', 'link', 'hyperlink', 'http', 'https', 'web', 'remote', 'external'}
SPEC_VALUE_KEYS = ('value', 'path', 'target', 'file', 'filename', 'filepath', 'name', 'href')
CONTRACT_RESULT_KEYS = ('result', 'result_json', 'resultjson', 'result_file')
UNSAFE_PATH_RE = re.compile('[<>:"|?*\\x00-\\x1f]')


def looks_like_url(v):
    return isinstance(v, str) and bool(URL_RE.match(v.strip()))


def _spec_text(spec):
    if isinstance(spec, str):
        return spec.strip()
    if isinstance(spec, dict):
        for k in SPEC_VALUE_KEYS:
            v = spec.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return None


def _spec_type(spec):
    if isinstance(spec, dict) and spec.get('type') is not None:
        return str(spec.get('type')).strip().casefold()
    return ''


def classify_contract_value(spec):
    """Return ('url'|'path'|'literal', value)."""
    if isinstance(spec, str):
        s = spec.strip()
        if looks_like_url(s):
            return ('url', s)
        return ('path', s)
    if isinstance(spec, dict):
        t = _spec_type(spec)
        cand = _spec_text(spec)
        if t in URLISH_TYPES:
            return ('url', cand or str(spec.get('url', spec.get('value', ''))))
        if cand is not None and (t == '' or t in PATHISH_TYPES):
            if looks_like_url(cand):
                return ('url', cand)
            return ('path', cand)
        return ('literal', spec)
    return ('literal', spec)


def normalize_contract_path(v, out_dir=None):
    """Return (relative posix path, note) or (None, reason)."""
    if not isinstance(v, str) or not v.strip():
        return (None, 'is empty')
    s = v.strip().replace('\\', '/')
    if looks_like_url(s):
        return (None, 'is a URL (%r), which is data rather than a local output path' % s)
    abs_note = None
    is_abs = s.startswith('/') or bool(re.match('^[A-Za-z]:/', s)) or s.startswith('//')
    if is_abs:
        if out_dir is None:
            return (None, 'is an absolute path, not a relative path under --out (%r)' % v)
        if re.match('^[A-Za-z]:/', s) and os.name != 'nt':
            return (None, 'is an absolute path on another platform (%r)' % v)
        try:
            base = os.path.abspath(str(out_dir))
            if not os.path.isabs(s):
                return (None, 'is an absolute path outside --out (%r)' % v)
            rel = os.path.relpath(s, base).replace('\\', '/')
        except (OSError, ValueError):
            return (None, 'is an absolute path outside --out (%r)' % v)
        if rel == '.' or rel == '..' or rel.startswith('../'):
            return (None, 'is an absolute path outside --out (%r)' % v)
        abs_note = 'absolute path under --out was normalized to the relative path %r' % rel
        s = rel
    while s.startswith('./'):
        s = s[2:]
    if not s or s in ('.', '..') or s.endswith('/'):
        return (None, 'is not a file path (%r)' % v)
    parts = s.split('/')
    if any((p in ('', '.', '..') for p in parts)):
        return (None, 'is not a clean relative path (%r)' % v)
    if UNSAFE_PATH_RE.search(s):
        return (None, 'contains characters that are invalid in portable file names (%r)' % v)
    return (s, abs_note)


def guess_role_from_key(key, value):
    """Best-effort output role for an undocumented output_contract key."""
    k = re.sub('[^a-z0-9]+', '_', str(key).casefold()).strip('_')
    ext = Path(str(value)).suffix.casefold()
    if ext == '.md':
        return 'report'
    if ext == '.py':
        return 'code'
    if ext in ('.csv', '.tsv'):
        return 'clean_data'
    if 'quality' in k or k == 'qc' or k.startswith('qc_') or '_qc' in k or 'summary' in k or 'counts' in k or 'check' in k or 'validation' in k:
        return 'qc'
    if 'report' in k or 'markdown' in k or k.endswith('_md'):
        return 'report'
    if 'audit' in k or 'row' in k or 'provenance' in k or 'evidence' in k or 'trace' in k or 'change' in k or 'log' in k:
        return 'audit'
    if 'rule' in k or 'config' in k or 'dict' in k or 'spec' in k or 'param' in k:
        return 'rules'
    if 'code' in k or 'script' in k or 'pipeline' in k or 'program' in k or 'repro' in k:
        return 'code'
    if 'clean' in k or 'table' in k or 'data' in k or 'csv' in k or 'tsv' in k:
        return 'clean_data'
    if ext == '.txt':
        return 'report'
    return None


def looks_pathlike_string(s):
    if not isinstance(s, str):
        return False
    t = s.strip()
    if '/' in t or '\\' in t:
        return True
    return bool(re.search('\\.[A-Za-z0-9]{1,6}$', t))


def success_status_from_case(case, cli_status, taskmd_status):
    contract = case.get('output_contract') if isinstance(case.get('output_contract'), dict) else {}
    status = cli_status or case.get('success_status') or case.get('completion_status')
    if isinstance(status, dict):
        status = status.get('value') or status.get('status')
    cs = contract.get('status')
    if not status:
        if isinstance(cs, dict):
            allowed = cs.get('allowed')
            if isinstance(allowed, list) and allowed and isinstance(allowed[0], str):
                status = allowed[0]
            elif isinstance(cs.get('value'), str):
                status = cs['value']
        elif isinstance(cs, str):
            status = cs
    if not isinstance(status, str) or not status.strip() or status.strip() in ('partial', 'failed'):
        status = taskmd_status if isinstance(taskmd_status, str) and taskmd_status.strip() else 'ok'
    if not isinstance(status, str) or not status.strip() or status.strip() in ('partial', 'failed'):
        status = 'ok'
    return status.strip()


def resolve_contract(case, success_status, out_dir=None):
    """Resolve output paths, result.json keys, warnings, copies, unmaterialised keys.

    Returns (paths, result_fields, warnings, unmaterialized, extra_copies,
    materialized). extra_copies maps an extra relative path to the role whose
    primary output is copied there; materialized is the set of path fields
    that must exist on disk.
    """
    contract = case.get('output_contract')
    warnings = []
    if contract is not None and (not isinstance(contract, dict)):
        warnings.append('output_contract is not a JSON object and was not applied: %s' % json.dumps(contract, ensure_ascii=False))
        contract = {}
    paths = OrderedDict(((role, DEFAULT_PATHS[role]) for role in DEFAULT_PATHS))
    result_fields = OrderedDict()
    seen = {}
    unmaterialized = []
    extra_copies = OrderedDict()
    materialized = set()
    assigned = {}
    required_keys = []
    for src in (case.get('required_keys'), case.get('required_output_keys'), case.get('required_contract_keys'), case.get('required_outputs'), (contract or {}).get('required'), (contract or {}).get('required_keys')):
        if isinstance(src, str):
            required_keys.append(src)
        elif isinstance(src, (list, tuple)):
            required_keys.extend((str(x) for x in src if isinstance(x, str)))
    for key, spec in (contract or {}).items():
        if isinstance(spec, dict) and spec.get('required') is True:
            required_keys.append(str(key))
    for key, spec in (contract or {}).items():
        if key in ('status', 'required', 'required_keys'):
            continue
        key_s = str(key)
        role = _ALIAS_TO_ROLE.get(key) or _ALIAS_TO_ROLE.get(key_s.casefold())
        kind, val = classify_contract_value(spec)
        if role is None and key_s.casefold() in CONTRACT_RESULT_KEYS:
            role = 'result'
        if role == 'result':
            result_fields[key] = 'result.json'
            materialized.add('result.json')
            if kind == 'url':
                warnings.append('output_contract key %r points at a URL %r; result.json itself is written at result.json and the URL is recorded as data, not fetched' % (key, val))
            continue
        if kind == 'url':
            unmaterialized.append(key)
            result_fields[key] = None
            warnings.append('output_contract key %r requests the URL %r; a URL is not a local output path, so the field stays null (recorded as data, not treated as a path leak)' % (key, val))
            continue
        if kind == 'literal':
            if role is not None:
                unmaterialized.append(key)
                result_fields[key] = None
                warnings.append('output_contract key %r for role %r has an unusable non-path value %s; the role keeps default path %r and the field stays null' % (key, role, json.dumps(spec, ensure_ascii=False), paths[role]))
            else:
                result_fields[key] = spec
                warnings.append('output_contract key %r carries a non-path literal value %s; preserved verbatim in result.json (no file was written for it)' % (key, json.dumps(spec, ensure_ascii=False)))
            continue
        guessed = False
        if role is None:
            if not looks_pathlike_string(val):
                result_fields[key] = val
                warnings.append('output_contract key %r carries a non-path text value %r; preserved verbatim in result.json (no file was written for it)' % (key, val))
                continue
            role = guess_role_from_key(key, val)
            guessed = True
            if role is None:
                unmaterialized.append(key)
                result_fields[key] = None
                warnings.append('output_contract key %r is not a recognised output role and no role could be inferred from its name/extension for %r; no file was written, the field stays null' % (key, val))
                continue
        rel, note = normalize_contract_path(val, out_dir)
        if rel is None:
            unmaterialized.append(key)
            result_fields[key] = None
            warnings.append('output_contract key %r requests the path %r which %s; the field stays null' % (key, val, note))
            continue
        if note:
            warnings.append('output_contract key %r: %s' % (key, note))
        if role not in seen:
            if rel in assigned and assigned[rel] != role:
                die('output_contract paths collide: %r requested by keys %r and %r' % (rel, assigned[rel], key))
            seen[role] = key
            paths[role] = rel
            assigned[rel] = role
            materialized.add(rel)
            result_fields[key] = rel
            if guessed:
                warnings.append('output_contract key %r is not a documented role name; bound to role %r by its name/extension and written at %r' % (key, role, rel))
            continue
        primary = paths.get(role) or rel
        if rel == primary:
            result_fields[key] = rel
            materialized.add(rel)
        elif rel in paths.values() or rel in extra_copies or rel == 'result.json' or rel in assigned:
            unmaterialized.append(key)
            result_fields[key] = primary
            materialized.add(primary)
            warnings.append('output_contract keys %r and %r both map to role %r, and the second path %r collides with another output; it was not written (role file stays at %r)' % (seen[role], key, role, rel, primary))
        else:
            extra_copies[rel] = role
            assigned[rel] = role
            materialized.add(rel)
            result_fields[key] = rel
            warnings.append('output_contract keys %r and %r both map to role %r; the role file is written at %r and copied to %r so both fields resolve' % (seen[role], key, role, primary, rel))
    for role in DEFAULT_PATHS:
        if role not in result_fields:
            result_fields[role] = paths[role]
            materialized.add(paths[role])
    values = list(paths.values()) + list(extra_copies.keys()) + ['result.json']
    if len(set(values)) != len(values):
        die('output_contract paths collide: %r (extra copies %r)' % (dict(paths), dict(extra_copies)))
    unresolved_required = []
    for key in dict.fromkeys(required_keys):
        planned = result_fields.get(key)
        if not (isinstance(planned, str) and planned in materialized):
            unresolved_required.append(key)
    if unresolved_required:
        die('required output_contract key(s) could not be materialized: %s; give each required key a valid relative path (or a documented role alias) that resolves to a file written under --out, or remove it from the required list' % ', '.join((repr(k) for k in unresolved_required)))
    return (paths, result_fields, warnings, unmaterialized, extra_copies, materialized)


def _column_shape(body, header, code_map, metric_labels, unit_labels):
    """Per-column shape fractions from the first data rows (heuristic probe).

    metric_frac: dictionary metric names; value_frac: numeric, dictionary code
    or empty cells; unit_frac: known units; id_frac: identifier-like cells
    (non-empty, not metric/unit/numeric); nonempty_frac: non-empty cells.
    """
    sample = body[:200]
    stats = OrderedDict()
    if not sample:
        return stats
    n = Decimal(len(sample))
    for idx, name in enumerate(header):
        metric = unit = nonempty = numeric = 0
        for row in sample:
            cell = row[idx] if idx < len(row) else ''
            t = strip_ws(cell)
            if t:
                nonempty += 1
            if t and normalize_label(t) in metric_labels:
                metric += 1
            if t and unicodedata.normalize('NFKC', t).casefold() in unit_labels:
                unit += 1
            if t and (parse_decimal_text(t) is not None or lookup_code(t, code_map)[0] is not None):
                numeric += 1
        value = numeric + (len(sample) - nonempty)
        idish = max(0, nonempty - metric - unit - numeric)
        stats[name] = OrderedDict([('metric_frac', Decimal(metric) / n), ('value_frac', Decimal(value) / n), ('unit_frac', Decimal(unit) / n), ('id_frac', Decimal(idish) / n), ('nonempty_frac', Decimal(nonempty) / n)])
    return stats


def _top_two(scores):
    uniq = sorted(set(scores), reverse=True)
    top = uniq[0] if uniq else Decimal(0)
    second = uniq[1] if len(uniq) > 1 else Decimal(0)
    return (top, second)


def _probe_desc(stats):
    return '; '.join(('%s: metric=%s value=%s unit=%s id=%s nonempty=%s' % (h, s['metric_frac'], s['value_frac'], s['unit_frac'], s['id_frac'], s['nonempty_frac']) for h, s in stats.items()))


def resolve_columns(header, args, body, metric_labels, unit_labels, code_map):
    """Bind station/indicator/value/unit; refuse ambiguous heuristic guesses."""
    aliases = {'station': ('station', 'site', 'sample', 'sample_id', 'specimen', 'id', 'record_id'), 'indicator': ('indicator', 'metric', 'measure', 'analyte', 'variable', 'field'), 'value': ('value', 'reading', 'result', 'measurement', 'raw_value'), 'unit': ('unit', 'units', 'unit_name')}
    overrides = {'station': args.station_col, 'indicator': args.indicator_col, 'value': args.value_col, 'unit': args.unit_col}
    low = {h.casefold(): h for h in header}
    mapping = OrderedDict()
    binding = OrderedDict()
    missing = []
    for role, names in aliases.items():
        ov = overrides[role]
        if ov:
            if ov not in header:
                die('--%s-col %r not in header %r' % (role, ov, header))
            mapping[role] = ov
            binding[role] = 'override'
            continue
        found = next((low[n] for n in names if n in low), None)
        if found is None:
            safe_mods = {'id', 'name', 'code', 'raw', 'str', 'col', 'column', 'num', 'no', 'val', 'clean', 'orig', 'original'}
            name_set = set(names)
            for h in header:
                if h in mapping.values():
                    continue
                toks = [t for t in re.split(r'[\s_\-/()\[\].]+', h.casefold()) if t]
                if toks and any(t in name_set for t in toks) and all((t in name_set or t in safe_mods) for t in toks):
                    found = h
                    break
        else:
            binding[role] = 'alias'
        if found is None:
            missing.append(role)
        else:
            binding.setdefault(role, 'alias')
        mapping[role] = found
    if missing and len(header) == 4:
        others = [h for h in header if h not in [v for v in mapping.values() if v]]
        pos_roles = [r for r in ('station', 'indicator', 'value', 'unit') if r in missing]
        if len(others) == len(pos_roles):
            mapping.update(zip(pos_roles, others))
            for r in pos_roles:
                binding[r] = 'positional'
            missing = []
    shape_scores = OrderedDict()
    if missing and len(header) > 4:
        stats = _column_shape(body, header, code_map, metric_labels, unit_labels)
        if stats:
            _FAILURE['column_shape_scores'] = stats
        if not stats:
            die('cannot map column(s) %r in header %r: the table has no data rows to probe; pass --station-col/--indicator-col/--value-col/--unit-col' % (missing, header))
        shape_scores = OrderedDict(stats)
        unmapped = [h for h in header if h not in [v for v in mapping.values() if v]]
        available = OrderedDict(((h, stats[h]) for h in unmapped))
        picked = {}
        notes = []
        for role, key, gap in (('indicator', 'metric_frac', HEUR_METRIC_GAP), ('unit', 'unit_frac', HEUR_UNIT_GAP)):
            if role not in missing:
                continue
            cand = OrderedDict(((h, s[key]) for h, s in available.items() if h not in picked.values()))
            top, second = _top_two(list(cand.values()) or [Decimal(0)])
            best = [h for h, f in cand.items() if f == top]
            if top > 0 and len(best) == 1 and (top - second) >= gap:
                picked[role] = best[0]
                notes.append('%s bound to %r: %s=%s leads the runner-up by %s (>= %s)' % (role, best[0], key, top, top - second, gap))
            else:
                notes.append('%s not bound: no clear %s winner (top %s, runner-up %s)' % (role, key, top, second))
        if 'value' in missing:
            cand = OrderedDict(((h, s['value_frac']) for h, s in available.items() if h not in picked.values()))
            ordered = sorted(cand.items(), key=lambda kv: (-kv[1], kv[0]))
            top, second = _top_two(list(cand.values()) or [Decimal(0)])
            gap = top - second
            ambiguous_cols = [h for h, f in ordered if f >= HEUR_VALUE_MIN]
            if top < HEUR_VALUE_MIN:
                notes.append('value not bound: best value_frac %s is below the %s minimum' % (top, HEUR_VALUE_MIN))
            elif len(ambiguous_cols) >= 2:
                notes.append('value not bound: ambiguous value columns %r all have value_frac >= %s (top %s on %r, runner-up %s on %r); pass --value-col explicitly' % (ambiguous_cols, HEUR_VALUE_MIN, top, ordered[0][0], second, ordered[1][0]))
            elif gap < HEUR_VALUE_GAP:
                notes.append('value not bound: ambiguous value columns - value_frac %s on %r and %s on %r differ by only %s (< %s); pass --value-col explicitly' % (top, ordered[0][0] if ordered else '?', second, ordered[1][0] if len(ordered) > 1 else '?', gap, HEUR_VALUE_GAP))
            else:
                picked['value'] = ordered[0][0]
                notes.append('value bound to %r: value_frac %s leads the runner-up by %s (>= %s)' % (ordered[0][0], top, gap, HEUR_VALUE_GAP))
        if 'station' in missing and 'station' not in picked:
            rem = [h for h in unmapped if h not in picked.values()]
            idish = [h for h in rem if available[h]['id_frac'] >= Decimal('0.5')]
            if idish:
                picked['station'] = idish[0]
                notes.append('station bound to %r: first identifier-like column in header order (id_frac %s; candidates %r)' % (idish[0], available[idish[0]]['id_frac'], idish))
            elif len(rem) == 1:
                picked['station'] = rem[0]
                notes.append('station bound to %r: only remaining unmapped column' % rem[0])
            else:
                notes.append('station not bound: no identifier-like column (id_frac >= 0.5) among %r' % rem)
        if len(picked) == len(missing):
            mapping.update(picked)
            for r in picked:
                binding[r] = 'heuristic'
            missing = []
        else:
            unresolved = [r for r in missing if r not in picked]
            die('cannot map column(s) %r in header %r: the data-shape probe refused to guess. Per-column shape scores: %s. Binding notes: %s. Re-run with --value-col (and --station-col/--indicator-col/--unit-col where needed) to bind the columns explicitly.' % (unresolved, header, _probe_desc(stats), '; '.join(notes)))
    if missing:
        die('cannot map column(s) %r in header %r; pass --station-col/--indicator-col/--value-col/--unit-col.' % (missing, header))
    if len(set(mapping.values())) < 4:
        die('station/indicator/value/unit must map to distinct columns: %r' % dict(mapping))
    return (mapping, binding, shape_scores)


def build_counts(audit_rows):
    c = Counter((r['action'] for r in audit_rows))
    return OrderedDict(((a, c.get(a, 0)) for a in ACTIONS))


def token_is_ambiguous(tok):
    """True when a non-numeric value token has no explicit code semantics.

    Explicit invalid tokens ('bad', 'error', 'invalid', '非法', ...) are clear
    invalid values; anything else (e.g. '???', 'trace', '1,2,3') is recorded in
    manual_review instead of being silently rewritten.
    """
    base, compact = label_tokens(tok)
    if not base:
        return False
    if any((t in base or t.replace(' ', '') in compact for t in INVALID_TOKENS)):
        return False
    return True


ISSUE_SPECS = [
    ('station', 'missing', 'missing.station'),
    ('station', 'trimmed', 'normalize.station_trim'),
    ('station', 'near_duplicate_variant', 'dedupe.near_duplicate_key'),
    ('indicator', 'missing', 'missing.indicator'),
    ('indicator', 'unknown_metric', 'invalid.metric'),
    ('indicator', 'canonicalized', 'normalize.indicator'),
    ('value', 'missing', 'code.missing'),
    ('value', 'censored', 'code.censored'),
    ('value', 'unparsable', 'invalid.value'),
    ('value', 'dictionary_unmapped_code', 'code.dictionary.unmapped'),
    ('value', 'value_rewritten', 'convert.value'),
    ('value', 'out_of_range', 'range.closed'),
    ('value', 'duplicate', 'duplicate'),
    ('value', 'conflict', 'conflict'),
    ('value', 'manual_review', 'manual_review'),
    ('unit', 'missing', 'invalid.unit_missing'),
    ('unit', 'unknown_unit', 'invalid.unit'),
    ('unit', 'converted', 'convert.unit'),
    ('row', 'kept_in_clean', 'keep.first'),
    ('row', 'excluded_from_clean', 'exclude.*'),
]


def build_change_log(audit_rows):
    """Cell-level evidence: row, column, old value, new value, rule id, action."""
    entries = []
    for r in audit_rows:
        raw = r.get('raw') or {}
        action = r.get('action')
        if raw.get('station') != r.get('station_clean') and r.get('station_clean') is not None:
            entries.append(OrderedDict([('row', r['row']), ('column', 'station'), ('old_value', raw.get('station')), ('new_value', r.get('station_clean')), ('rule_id', 'normalize.station_trim'), ('action', action)]))
        if raw.get('indicator') is not None and strip_ws(raw.get('indicator')) != r.get('indicator_clean'):
            entries.append(OrderedDict([('row', r['row']), ('column', 'indicator'), ('old_value', raw.get('indicator')), ('new_value', r.get('indicator_clean')), ('rule_id', 'normalize.indicator'), ('action', action)]))
        if r.get('clean_value') is not None and raw.get('value') != r.get('clean_value'):
            entries.append(OrderedDict([('row', r['row']), ('column', 'value'), ('old_value', raw.get('value')), ('new_value', r.get('clean_value')), ('rule_id', 'convert.value'), ('action', action)]))
        if r.get('clean_unit') is not None and unicodedata.normalize('NFKC', str(raw.get('unit') or '')).strip(WS_CHARS).casefold() != unicodedata.normalize('NFKC', str(r.get('clean_unit'))).strip(WS_CHARS).casefold():
            entries.append(OrderedDict([('row', r['row']), ('column', 'unit'), ('old_value', raw.get('unit')), ('new_value', r.get('clean_unit')), ('rule_id', 'convert.unit'), ('action', action)]))
        if action != 'keep':
            entries.append(OrderedDict([('row', r['row']), ('column', 'row'), ('old_value', raw.get('value')), ('new_value', ''), ('rule_id', 'exclude.%s' % action), ('action', action)]))
    return entries


def build_field_issues(audit_rows, near_duplicate_keys, manual_review_rows):
    total = len(audit_rows)
    buckets = OrderedDict(((f, i, rid), []) for f, i, rid in ISSUE_SPECS)
    for r in audit_rows:
        raw = r.get('raw') or {}
        action = r.get('action')
        rule = r.get('rule_id') or ''
        if action == 'missing' and rule == 'missing.station':
            buckets[('station', 'missing', 'missing.station')].append(r['row'])
        if action == 'missing' and rule == 'missing.indicator':
            buckets[('indicator', 'missing', 'missing.indicator')].append(r['row'])
        if action == 'missing' and rule not in ('missing.station', 'missing.indicator'):
            buckets[('value', 'missing', 'code.missing')].append(r['row'])
        if raw.get('station') != r.get('station_clean') and r.get('station_clean') is not None:
            buckets[('station', 'trimmed', 'normalize.station_trim')].append(r['row'])
        if raw.get('indicator') is not None and strip_ws(raw.get('indicator')) != r.get('indicator_clean'):
            buckets[('indicator', 'canonicalized', 'normalize.indicator')].append(r['row'])
        if action == 'censored':
            buckets[('value', 'censored', 'code.censored')].append(r['row'])
        if rule == 'invalid.value':
            buckets[('value', 'unparsable', 'invalid.value')].append(r['row'])
        if rule == 'invalid.metric':
            buckets[('indicator', 'unknown_metric', 'invalid.metric')].append(r['row'])
        if 'unmapped' in str(r.get('reason') or '').casefold() or r.get('unmapped_code'):
            buckets[('value', 'dictionary_unmapped_code', 'code.dictionary.unmapped')].append(r['row'])
        if r.get('clean_value') is not None and raw.get('value') != r.get('clean_value'):
            buckets[('value', 'value_rewritten', 'convert.value')].append(r['row'])
        if action == 'range':
            buckets[('value', 'out_of_range', 'range.closed')].append(r['row'])
        if action == 'duplicate':
            buckets[('value', 'duplicate', 'duplicate')].append(r['row'])
        if action == 'conflict':
            buckets[('value', 'conflict', 'conflict')].append(r['row'])
        if r.get('needs_review'):
            buckets[('value', 'manual_review', 'manual_review')].append(r['row'])
        if rule == 'invalid.unit_missing':
            buckets[('unit', 'missing', 'invalid.unit_missing')].append(r['row'])
        if rule == 'invalid.unit':
            buckets[('unit', 'unknown_unit', 'invalid.unit')].append(r['row'])
        if r.get('clean_unit') is not None and unicodedata.normalize('NFKC', str(raw.get('unit') or '')).strip(WS_CHARS).casefold() != unicodedata.normalize('NFKC', str(r.get('clean_unit'))).strip(WS_CHARS).casefold():
            buckets[('unit', 'converted', 'convert.unit')].append(r['row'])
        if action == 'keep':
            buckets[('row', 'kept_in_clean', 'keep.first')].append(r['row'])
        else:
            buckets[('row', 'excluded_from_clean', 'exclude.*')].append(r['row'])
    by_row = {r['row']: r for r in audit_rows}
    for item in near_duplicate_keys or []:
        for rownum in item.get('rows', []):
            if rownum in by_row:
                buckets[('station', 'near_duplicate_variant', 'dedupe.near_duplicate_key')].append(rownum)
    rows = []
    for (field, issue, rid), rownums in buckets.items():
        rownums = sorted(set(rownums))
        frac = (Decimal(len(rownums)) / Decimal(total)) if total else Decimal(0)
        rows.append(OrderedDict([('field', field), ('issue', issue), ('count', len(rownums)), ('row_fraction', '%.4f' % frac), ('example_rows', ';'.join((str(x) for x in rownums[:10]))), ('rule_id', rid)]))
    return rows


def write_partial_skeleton(out_dir, case_id, result_fields, inputs=None):
    """Fail-open skeleton: a readable partial result.json before the cleaning run.

    It is overwritten by the final result.json (ok/partial) or by the structured
    failed result.json; it only exists so a truncated run leaves honest state.
    """
    result = OrderedDict()
    result['case_id'] = case_id
    result['status'] = 'partial'
    result['stage'] = 'starting'
    result['warnings'] = ['Early partial skeleton written before cleaning finished; contract path fields are null until the files exist.']
    result['limitations'] = ['Run in progress: this is the early partial result skeleton; a completed run rewrites result.json with the final status and written paths, and a hard failure rewrites it with status failed.']
    for key in result_fields or {}:
        result[key] = None
    result['inputs'] = inputs or OrderedDict([('data_file', None), ('data_sha256', None), ('dictionary_file', None), ('dictionary_sha256', None)])
    result['script_version'] = VERSION
    try:
        write_json(Path(out_dir) / 'result.json', result)
    except OSError:
        pass


def rows_consistent(audit_rows, clean_records):
    """True when every keep row and every clean.csv row agree one-to-one."""
    keep = [r for r in audit_rows if r.get('action') == 'keep']
    if len(keep) != len(clean_records):
        return False
    for k, c in zip(keep, clean_records):
        if 'row' in c and k.get('row') != c.get('row'):
            return False
        if k.get('station_clean') != c.get('station'):
            return False
        if k.get('indicator_clean') != c.get('indicator'):
            return False
        if k.get('clean_value') != c.get('value'):
            return False
        if k.get('clean_unit') != c.get('unit'):
            return False
    return True


def _absolute_path_leak_reason(text):
    """Detect local absolute paths in a JSON dump, ignoring URL schemes."""
    stripped = SCHEME_RE.sub(' ', text)
    m = WIN_DRIVE_RE.search(stripped)
    if m:
        return 'windows drive path %r' % m.group(0)
    if '/Users/' in stripped:
        return 'posix user path /Users/'
    if '/home/' in stripped:
        return 'posix home path /home/'
    return None


def verify_outputs(out_dir, paths, extra_copies, result_fields, materialized, case_id, status, success_status, extra_cols):
    """Post-write self-check: files exist, statuses agree, rows and counts match."""
    out_dir = Path(out_dir)
    for key, rel in paths.items():
        if not (out_dir / rel).is_file():
            die('verify failed: missing output %s (%s)' % (key, rel))
    for rel in extra_copies or {}:
        if not (out_dir / rel).is_file():
            die('verify failed: missing contract alias copy (%s)' % rel)
    if not (out_dir / 'result.json').is_file():
        die('verify failed: missing result.json')
    with open(out_dir / paths['clean_data'], encoding='utf-8', newline='') as fh:
        clean_rows = list(csv.DictReader(fh))
    audit_obj = read_json(out_dir / paths['audit'])
    quality = read_json(out_dir / paths['qc'])
    result = read_json(out_dir / 'result.json')
    rows = audit_obj.get('rows') or []
    counts = quality.get('counts') or {}
    if 'quality_report' in paths:
        try:
            qr = read_json(out_dir / paths['quality_report'])
        except HardFailure as exc:
            die('verify failed: quality_report.json unreadable (%s)' % exc)
        if not isinstance(qr, dict) or not all((isinstance(a, dict) and a.get('passed') is True for a in qr.get('assertions', []))):
            die('verify failed: quality_report.json assertions missing or not all passed')
        if qr.get('counts') != counts:
            die('verify failed: quality_report.json counts differ from quality.json counts')
        if qr.get('status') != status:
            die('verify failed: quality_report.json status %r != %r' % (qr.get('status'), status))
    for role, header in (('change_log', ['row', 'column', 'old_value', 'new_value', 'rule_id', 'action']), ('field_issues', ['field', 'issue', 'count', 'row_fraction', 'example_rows', 'rule_id'])):
        if role in paths:
            with open(out_dir / paths[role], encoding='utf-8', newline='') as fh:
                got = next(csv.reader(fh), None)
            if got != header:
                die('verify failed: %s header %r != %r' % (role, got, header))
    if result.get('case_id') != case_id:
        die('verify failed: case_id mismatch')
    if result.get('status') != status or quality.get('status') not in (None, status):
        die('verify failed: result.json/quality.json status %r/%r != expected %r' % (result.get('status'), quality.get('status'), status))
    if status not in (success_status, 'partial'):
        die('verify failed: unknown status %r' % (status,))
    if len(rows) != sum((counts.get(a, 0) for a in ACTIONS)):
        die('verify failed: audit row total != quality counts total')
    if any((r.get('action') not in ACTIONS or 'row' not in r or 'raw' not in r) for r in rows):
        die('verify failed: bad audit row')
    expected_header = {'station', 'indicator', 'value', 'unit'} | set(extra_cols)
    if any((set(c.keys()) != expected_header) for c in clean_rows):
        die('verify failed: clean.csv header mismatch')
    csv_records = [{'station': c.get('station'), 'indicator': c.get('indicator'), 'value': c.get('value'), 'unit': c.get('unit')} for c in clean_rows]
    if not rows_consistent(rows, csv_records):
        die('verify failed: clean.csv rows do not match audit.json keep rows')
    for key in ('audit', 'qc', 'rules', 'result'):
        rel = 'result.json' if key == 'result' else paths[key]
        text = (out_dir / rel).read_text(encoding='utf-8')
        reason = _absolute_path_leak_reason(text)
        if reason:
            die('verify failed: absolute local path leaked in %s (%s); URL values such as https://... are not treated as path leaks' % (rel, reason))
    for key, planned in result_fields.items():
        if key not in result:
            die('verify failed: result.json field %r declared by output_contract is missing' % (key,))
        if result.get(key) != planned:
            die('verify failed: result.json field %r is %r but the contract resolution recorded %r' % (key, result.get(key), planned))
        if isinstance(planned, str) and planned in materialized:
            if os.path.isabs(planned) or re.match('^[A-Za-z]:[\\\\/]', planned):
                die('verify failed: result.json field %r declares an absolute path %r' % (key, planned))
            if not (out_dir / planned).is_file():
                die('verify failed: result.json field %r points to missing file %r' % (key, planned))
    if 'Status: **%s**' % status not in (out_dir / paths['report']).read_text(encoding='utf-8'):
        die('verify failed: report.md status does not match result.json status')


def write_failure_result(message):
    """Write the structured failure result.json before exit 2.

    Only fields for files written by THIS run (the ``written`` set) are
    non-null, so stale files from an earlier run are never claimed. If a
    completed (possibly partial) run already wrote an honest result.json, it
    is never overwritten by a later verify failure: the error is appended as
    verify_error and reported on stderr instead.
    """
    ctx = _FAILURE
    args = ctx.get('args')
    out_dir = Path(ctx.get('out_dir') or (args.out if args else '.'))
    result_fields = ctx.get('result_fields')
    if result_fields is None:
        result_fields = OrderedDict(((role, DEFAULT_PATHS[role]) for role in DEFAULT_PATHS))
    written = set(ctx.get('written') or ())
    result_path = out_dir / 'result.json'
    if result_path.is_file() and 'result.json' in written:
        try:
            previous = read_json(result_path)
        except HardFailure:
            previous = None
        if isinstance(previous, dict) and previous.get('status') != 'failed':
            existing = previous.get('verify_error')
            previous['verify_error'] = (list(existing) if isinstance(existing, list) else []) + [str(message)]
            try:
                write_json(result_path, previous)
                print('ERROR: %s (result.json of the completed run was kept: status %r)' % (message, previous.get('status')), file=sys.stderr)
            except OSError as exc:
                print('ERROR: %s (could not update result.json: %s)' % (message, exc), file=sys.stderr)
            return
    result = OrderedDict()
    result['case_id'] = ctx.get('case_id')
    result['status'] = 'failed'
    result['stage'] = 'failed'
    result['error'] = str(message)
    result['warnings'] = list(ctx.get('warnings') or [])
    result['limitations'] = ['Hard failure: the cleaning pipeline could not complete; no cleaned outputs were produced for this case.', 'No input file was modified.']
    if written:
        result['limitations'].append('Outputs already written by this run before the failure (kept on disk, status failed): %s.' % ', '.join(sorted(written)))
    for key, planned in result_fields.items():
        if isinstance(planned, str):
            result[key] = planned if (planned in written and (out_dir / planned).is_file()) else None
        else:
            result[key] = planned
    if ctx.get('column_shape_scores'):
        result['column_shape_scores'] = OrderedDict(((h, OrderedDict(((k, dec_json(v)) for k, v in s.items()))) for h, s in ctx['column_shape_scores'].items()))
    result['inputs'] = ctx.get('inputs') or OrderedDict([('data_file', None), ('data_sha256', None), ('dictionary_file', None), ('dictionary_sha256', None)])
    result['script_version'] = VERSION
    try:
        write_json(result_path, result)
    except OSError as exc:
        print('ERROR: could not write failure result.json (%s)' % exc, file=sys.stderr)


def clean_case(input_arg, out_arg, dict_arg=None, case_arg=None, args=None):
    """Clean one case; input_arg may be one path or a list of comma-groups."""
    args = args or argparse.Namespace(station_col=None, indicator_col=None, value_col=None, unit_col=None, table=None, keep_extra_cols=False, success_status=None, exact_station_case=False)
    out_dir = Path(out_arg)
    out_dir.mkdir(parents=True, exist_ok=True)
    specs = []
    for group in (input_arg if isinstance(input_arg, (list, tuple)) else [input_arg]):
        specs.extend([s.strip() for s in str(group).split(',') if s.strip()])
    if not specs:
        die('no input path given')
    first_p = Path(specs[0])
    written = set()
    _FAILURE.update(out_dir=str(out_dir), args=args, case_id=first_p.stem or 'unknown', warnings=[], result_fields=None, column_shape_scores=None, written=written, extra_copies={}, materialized=set(), inputs=OrderedDict([('data_file', None), ('data_sha256', None), ('data_files', []), ('data_sha256_all', []), ('dictionary_file', None), ('dictionary_sha256', None)]))
    input_dir = first_p if first_p.is_dir() else first_p.parent
    if case_arg:
        case_path = Path(case_arg)
        if not case_path.is_file():
            die('case file not found: %r' % case_path.name)
    else:
        case_path = None
        if input_dir.is_dir() and (input_dir / 'case.json').is_file():
            case_path = input_dir / 'case.json'
    case = read_json(case_path) if case_path else {}
    if not isinstance(case, dict):
        die('case.json must contain a JSON object')
    if case.get('case_id') is not None and str(case.get('case_id')).strip():
        _FAILURE['case_id'] = str(case.get('case_id')).strip()
    taskmd_status = scan_task_md(input_dir)
    success_status = success_status_from_case(case, getattr(args, 'success_status', None), taskmd_status)
    paths, result_fields, contract_warnings, unmaterialized, extra_copies, materialized = resolve_contract(case, success_status, out_dir)
    _FAILURE.update(paths=dict(paths), result_fields=dict(result_fields), warnings=list(contract_warnings), extra_copies=dict(extra_copies), materialized=set(materialized))
    write_partial_skeleton(out_dir, _FAILURE.get('case_id'), result_fields, _FAILURE.get('inputs'))
    for spec in specs:
        sp = Path(spec)
        if not sp.exists():
            die('input path not found: %r' % sp.name)
        if not (sp.is_file() or sp.is_dir()):
            die('input is neither a file nor a directory: %r' % sp.name)
    dict_path = None
    dict_name = None
    dict_obj = None
    try:
        dict_path = find_dictionary(input_dir, dict_arg)
    except HardFailure:
        embedded = None
        if not dict_arg and case_path is not None:
            try:
                case_dec = read_json(case_path, decimal_floats=True)
            except HardFailure:
                case_dec = None
            embedded = extract_embedded_dictionary(case_dec)
        if embedded is None:
            raise
        dict_path = case_path
        dict_name = 'case.json#dictionary'
        dict_obj = embedded
    if dict_obj is None:
        dict_name = dict_path.name
        dict_obj = read_json(dict_path, decimal_floats=True)
    dict_hash = sha256_file(dict_path)
    _FAILURE['inputs']['dictionary_file'] = dict_name
    _FAILURE['inputs']['dictionary_sha256'] = dict_hash
    code_map, metric_map, _dict_raw, unmapped_codes, probe_tokens = parse_dictionary(dict_obj, dict_name)
    unmapped_code_tokens = {normalize_label(u['code']) for u in unmapped_codes if u.get('code') is not None}
    data_paths = []
    dir_warnings = []
    for spec in specs:
        for f in find_data_files(spec, dir_warnings, probe_tokens):
            if f not in data_paths:
                data_paths.append(f)
    if dir_warnings:
        contract_warnings = list(contract_warnings) + dir_warnings
        _FAILURE['warnings'] = list(contract_warnings)
    if not data_paths:
        die('no data file found')
    data_path = data_paths[0]
    file_hashes = OrderedDict(((f, sha256_file(f)) for f in data_paths))
    data_hash = file_hashes[data_path]
    _FAILURE['inputs'].update(data_file=data_path.name, data_sha256=data_hash, data_files=[f.name for f in data_paths], data_sha256_all=list(file_hashes.values()))
    case_id = str(case.get('case_id') or data_path.stem)
    if str(_FAILURE.get('case_id')) != case_id:
        _FAILURE['case_id'] = case_id
        write_partial_skeleton(out_dir, case_id, result_fields, _FAILURE.get('inputs'))
    table_args = [t.strip() for t in str(getattr(args, 'table', '') or '').split(',') if t.strip()]
    units = []
    source_meta = OrderedDict()
    for fp in data_paths:
        fhash = file_hashes[fp]
        if fp.suffix.lower() in SQLITE_SUFFIXES:
            table_units, meta = read_sqlite_tables(fp, table_args)
            for u in table_units:
                units.append({'header': u['header'], 'rows': u['body'], 'origin': {'kind': 'sqlite', 'file': fp.name, 'table': u['table']}})
                source_meta['%s#%s' % (fp.name, u['table'])] = OrderedDict([('file', fp.name), ('table', u['table']), ('format', 'sqlite'), ('sha256', fhash), ('sha256_before', meta['sha256_before']), ('sha256_after', meta['sha256_after']), ('read_only_verified', meta['sha256_before'] == meta['sha256_after']), ('rows', len(u['body']))])
        else:
            header, body, meta = read_table(fp, probe_tokens)
            units.append({'header': header, 'rows': body, 'origin': {'kind': 'text', 'file': fp.name}})
            source_meta[fp.name] = OrderedDict([('file', fp.name), ('format', 'delimited_text'), ('encoding', meta['encoding']), ('delimiter', meta['delimiter_name']), ('sha256', fhash), ('rows', len(body))])
    merged_header = list(units[0]['header'])
    merged_rows = []
    for u in units:
        if list(u['header']) == merged_header:
            rows = u['rows']
        elif len(u['header']) == len(merged_header) and len(set(u['header'])) == len(u['header']) and set(u['header']) == set(merged_header):
            idx = [u['header'].index(h) for h in merged_header]
            rows = [[(r[i] if i < len(r) else '') for i in idx] for r in u['rows']]
        else:
            where = 'table %r of %r' % (u['origin'].get('table'), u['origin']['file']) if u['origin']['kind'] == 'sqlite' else 'file %r' % u['origin']['file']
            die('cannot merge inputs: columns of %s (%r) do not align with the first input columns %r; use identical column names or run one cleaning per file/table' % (where, u['header'], merged_header))
        for r in rows:
            merged_rows.append((u['origin'], r))
    if len(units) == 1 and units[0]['origin']['kind'] == 'text':
        sm = source_meta[units[0]['origin']['file']]
        csv_meta = {'encoding': sm['encoding'], 'delimiter': 'n/a', 'delimiter_name': sm['delimiter'], 'input_format': 'delimited_text'}
    elif len(units) == 1 and units[0]['origin']['kind'] == 'sqlite':
        csv_meta = {'encoding': 'n/a (sqlite)', 'delimiter': 'n/a (sqlite)', 'delimiter_name': 'none', 'input_format': 'sqlite'}
    else:
        csv_meta = {'encoding': 'mixed', 'delimiter': 'n/a', 'delimiter_name': 'mixed', 'input_format': 'multi_input'}
    metric_lookup = {normalize_label(k): k for k in metric_map}
    metric_labels = set(metric_lookup)
    unit_labels = {unicodedata.normalize('NFKC', str(u)).strip(WS_CHARS).casefold() for cfg in metric_map.values() for u in cfg['scale']}
    mapping, binding, shape_scores = resolve_columns(merged_header, args, [r for (_o, r) in merged_rows], metric_labels, unit_labels, code_map)
    exact_case = bool(getattr(args, 'exact_station_case', False))
    raw_keys = [mapping[r] for r in ('station', 'indicator', 'value', 'unit')]
    raw_idx = [merged_header.index(k) for k in raw_keys]
    keep_extra = bool(getattr(args, 'keep_extra_cols', False))
    extra_cols = [h for h in merged_header if h not in mapping.values()] if keep_extra else []
    extra_idx = [merged_header.index(h) for h in extra_cols]

    def cell(row, i):
        return row[i] if i < len(row) else ''
    audit_rows = []
    candidates = []
    manual_review = []
    for row_no, (origin, row) in enumerate(merged_rows, start=1):
        rownum = row_no
        raw_vals = OrderedDict(((k, cell(row, j)) for k, j in zip(raw_keys, raw_idx)))
        value_raw = raw_vals[mapping['value']]
        unit_raw = raw_vals[mapping['unit']]
        station = strip_ws(raw_vals[mapping['station']])
        ind_clean = strip_ws(raw_vals[mapping['indicator']])
        canon_ind = metric_lookup.get(normalize_label(ind_clean), ind_clean)
        rec = OrderedDict(row=rownum, raw=raw_vals, action='', reason='', station_clean=station, indicator_clean=canon_ind, source_file=origin['file'])
        if origin['kind'] == 'sqlite':
            rec['source_table'] = origin['table']
        if keep_extra:
            rec['extras'] = [cell(row, j) for j in extra_idx]
        if not station:
            rec['action'], rec['reason'], rec['rule_id'] = 'missing', 'missing station identifier', 'missing.station'
        elif not ind_clean:
            rec['action'], rec['reason'], rec['rule_id'] = 'missing', 'missing indicator', 'missing.indicator'
        else:
            action, reason = lookup_code(value_raw, code_map)
            zero_label_reason = None
            if action is not None and action != 'zero':
                rec['action'] = action
                rec['reason'] = reason
                rec['rule_id'] = ('code.dictionary.unmapped' if normalize_label(value_raw) in unmapped_code_tokens else 'code.dictionary.%s' % action) if str(reason or '').startswith('dictionary code') else 'code.default.%s' % action
                if action == 'invalid' and normalize_label(value_raw) in unmapped_code_tokens:
                    rec['needs_review'] = True
                    rec['unmapped_code'] = True
                    manual_review.append(OrderedDict([('row', rownum), ('column', 'value'), ('raw_value', value_raw), ('rule_id', 'code.dictionary.unmapped'), ('action', action), ('reason', 'value token matches a dictionary code whose label could not be mapped to missing/censored/invalid/zero semantics; original value preserved in audit.json raw, row excluded from clean.csv')]))
            else:
                dec_raw = Decimal(0) if action == 'zero' else parse_decimal_text(value_raw)
                zero_label_reason = reason if action == 'zero' else None
                if dec_raw is None:
                    rec['action'], rec['reason'], rec['rule_id'] = 'invalid', 'unparseable numeric value: %r' % value_raw, 'invalid.value'
                    if token_is_ambiguous(value_raw) and normalize_label(value_raw) not in unmapped_code_tokens:
                        rec['needs_review'] = True
                        manual_review.append(OrderedDict([('row', rownum), ('column', 'value'), ('raw_value', value_raw), ('rule_id', 'invalid.value'), ('action', 'invalid'), ('reason', 'value token is neither numeric nor a recognised missing/censored/invalid code; original value preserved in audit.json raw, row excluded from clean.csv (manual confirmation required)')]))
                elif normalize_label(ind_clean) not in metric_lookup:
                    rec['action'], rec['reason'], rec['rule_id'] = 'invalid', 'indicator %r not defined in units.json metrics' % ind_clean, 'invalid.metric'
                    rec['needs_review'] = True
                    manual_review.append(OrderedDict([('row', rownum), ('column', 'indicator'), ('raw_value', raw_vals[mapping['indicator']]), ('rule_id', 'invalid.metric'), ('action', 'invalid'), ('reason', 'indicator is not defined in the dictionary metrics; original value preserved, row excluded from clean.csv (manual confirmation required)')]))
                else:
                    cfg = metric_map[canon_ind]
                    unit_tok = strip_ws(unit_raw)
                    unit_tok_n = unicodedata.normalize('NFKC', unit_tok).casefold() if unit_tok else ''
                    unit_key = unit_tok if unit_tok in cfg['scale'] else next((u for u in cfg['scale'] if unicodedata.normalize('NFKC', u).strip(WS_CHARS).casefold() == unit_tok_n), None)
                    if not unit_tok:
                        rec['action'], rec['reason'], rec['rule_id'] = 'invalid', 'missing unit', 'invalid.unit_missing'
                        rec['needs_review'] = True
                        manual_review.append(OrderedDict([('row', rownum), ('column', 'unit'), ('raw_value', unit_raw), ('rule_id', 'invalid.unit_missing'), ('action', 'invalid'), ('reason', 'unit is empty; original value preserved, row excluded from clean.csv (manual confirmation required)')]))
                    elif unit_key is None:
                        rec['action'], rec['reason'], rec['rule_id'] = 'invalid', 'unit %r not in scale table for %s (%r)' % (unit_tok, canon_ind, list(cfg['scale'])), 'invalid.unit'
                        rec['needs_review'] = True
                        manual_review.append(OrderedDict([('row', rownum), ('column', 'unit'), ('raw_value', unit_raw), ('rule_id', 'invalid.unit'), ('action', 'invalid'), ('reason', 'unit is not in the dictionary scale table; original value preserved, row excluded from clean.csv (manual confirmation required)')]))
                    else:
                        sc = cfg['scale'][unit_key]
                        converted = convert_decimal(dec_raw, sc['factor'], sc['offset'])
                        canonical = cfg['canonical']
                        bounds = cfg['inclusive']
                        if bounds is None:
                            in_range = True
                        else:
                            in_range = (bounds[0] is None or bounds[0] <= converted) and (bounds[1] is None or converted <= bounds[1])
                        rec['clean_unit'] = canonical
                        rec['clean_value'] = fmt_value(converted)
                        if not in_range:
                            rec['action'], rec['reason'], rec['rule_id'] = 'range', 'converted value %s %s outside inclusive range [%s, %s]' % (fmt_value(converted), canonical, fmt_value(bounds[0]) if bounds[0] is not None else '-inf', fmt_value(bounds[1]) if bounds[1] is not None else '+inf'), 'range.closed'
                        else:
                            rec['action'], rec['reason'], rec['rule_id'] = 'candidate', ('valid candidate (%s)' % zero_label_reason if zero_label_reason else 'valid candidate'), 'keep.first'
                            candidates.append({'row': rownum, 'rec': rec, 'key': (station_group_key(station, exact_case), canon_ind), 'value': converted, 'unit': canonical})
        audit_rows.append(rec)
    by_key = OrderedDict()
    for c in candidates:
        by_key.setdefault(c['key'], []).append(c)
    clean_records = []
    conflicts = []
    duplicate_keys = []
    for key, items in by_key.items():
        distinct = list(dict.fromkeys((it['value'] for it in items)))
        variants = list(dict.fromkeys((it['rec']['station_clean'] for it in items)))
        if len(distinct) == 1:
            first = items[0]
            first['rec']['action'], first['rec']['reason'], first['rec']['rule_id'] = 'keep', 'first valid value for key (station, indicator)', 'keep.first'
            clean_records.append({'row': first['row'], 'station': first['rec']['station_clean'], 'indicator': key[1], 'value': first['rec']['clean_value'], 'unit': first['unit'], 'extras': list(first['rec'].get('extras', []))})
            if len(items) > 1:
                duplicate_keys.append({'station': first['rec']['station_clean'], 'station_key': key[0], 'station_variants': variants, 'near_duplicate': len(variants) > 1, 'indicator': key[1], 'rows': [it['row'] for it in items], 'value': first['rec']['clean_value'], 'unit': first['unit']})
            for it in items[1:]:
                it['rec']['action'], it['rec']['reason'], it['rec']['rule_id'] = 'duplicate', 'numerically equal valid value for same key; first kept at row %d' % first['row'], 'duplicate'
        else:
            conflicts.append({'station': items[0]['rec']['station_clean'], 'station_key': key[0], 'station_variants': variants, 'indicator': key[1], 'rows': [it['row'] for it in items], 'values': [it['rec']['clean_value'] for it in items], 'units': [it['unit'] for it in items]})
            for it in items:
                it['rec']['action'], it['rec']['reason'], it['rec']['rule_id'] = 'conflict', 'same key has %d distinct valid canonical values; all valid rows marked conflict' % len(distinct), 'conflict'
    near_dup_keys = []
    if not exact_case:
        for key, items in by_key.items():
            variants = list(dict.fromkeys((it['rec']['station_clean'] for it in items)))
            if len(variants) > 1:
                near_dup_keys.append({'station_key': key[0], 'indicator': key[1], 'station_variants': variants, 'rows': [it['row'] for it in items]})
    for rec in audit_rows:
        if rec['action'] == 'candidate':
            die('internal error: unresolved candidate row %s' % rec['row'])
    clean_records.sort(key=lambda r: r['row'])
    counts = build_counts(audit_rows)
    if sum(counts.values()) != len(audit_rows):
        die('internal error: action counts do not sum to rows')
    limitations = ['No imputation: only rows with action keep enter clean.csv; missing, censored, invalid, range, duplicate and conflict rows are documented in audit.json and excluded from clean.csv.', 'Canonical values are exact Decimal conversions (raw * factor + offset) using the dictionary scales; source strings are preserved verbatim in audit.json raw.']
    if len(units) > 1:
        limitations.append('%d input source(s) were merged into one cleaning pipeline (%s): rows are numbered globally in input order, audit.json records source_file and source_table per row, and cross-file/cross-table duplicate and conflict detection uses the same (station key, canonical indicator) rules as single-table runs.' % (len(units), ', '.join(('%s%s' % (k, '') for k in source_meta.keys()))))
    if not audit_rows:
        limitations.append('Input table has a header but zero data rows.')
    if conflicts:
        limitations.append('%d key(s) had conflicting valid canonical values and were wholly excluded from clean.csv (see conflicts in audit.json).' % len(conflicts))
    if any((b == 'heuristic' for b in binding.values())):
        limitations.append('Column binding for role(s) %s fell back to the (id, metric, value, unit) data-shape heuristic over the first %d data row(s) because the header names matched no alias; per-column shape scores are recorded in rules.json column_shape_scores and the value column was only bound because its value_frac leads the runner-up by at least %s (ambiguous high-numeric columns fail with exit 2 instead of guessing); re-run with --station-col/--indicator-col/--value-col/--unit-col if the binding is wrong.' % (', '.join((r for r in binding if binding[r] == 'heuristic')), min(len(merged_rows), 200), HEUR_VALUE_GAP))
    if near_dup_keys:
        limitations.append('%d key group(s) merged station spellings that differ only by whitespace, width or letter case under the default station key normalisation (see near_duplicate_keys and duplicates in audit.json): %s.' % (len(near_dup_keys), '; '.join(('%s [%s]' % (n['station_key'], ', '.join(n['station_variants'])) for n in near_dup_keys))))
    if unmapped_codes:
        limitations.append('%d dictionary code label(s) could not be mapped to a missing/censored/invalid/zero semantics and were treated as invalid; see unmapped_codes in rules.json and quality.json and the per-row reasons in audit.json: %s' % (len(unmapped_codes), ', '.join(('%s=%r' % (u['code'], u['label']) for u in unmapped_codes))))
    limitations.extend(contract_warnings)
    if unmaterialized:
        limitations.append('%d output_contract key(s) could not be materialized (%s); those result.json fields are null and the run is downgraded to partial.' % (len(unmaterialized), ', '.join(map(repr, unmaterialized))))
    all_invalid = bool(audit_rows) and all((r['action'] == 'invalid' for r in audit_rows))
    status = 'partial' if all_invalid or unmapped_codes or unmaterialized else success_status
    if all_invalid:
        limitations.append('All %d data row(s) were classified invalid and clean.csv is empty: the column mapping (%s) or the dictionary metrics/units most likely do not match this table. Review rules.json column_mapping and the per-row reasons in audit.json, then re-run with --station-col/--indicator-col/--value-col/--unit-col if the binding is wrong.' % (len(audit_rows), json.dumps({k: v for k, v in mapping.items()}, ensure_ascii=False)))
    codes_rule = OrderedDict((k, {'label': v['label'], 'action': v['action']}) for k, v in code_map.items())

    def scale_entry(sc):
        if sc['offset'] == 0:
            return dec_json(sc['factor'])
        return OrderedDict([('factor', dec_json(sc['factor'])), ('offset', dec_json(sc['offset'])), ('formula', 'raw * factor + offset (exact Decimal)')])
    metrics_rule = OrderedDict((k, {'canonical_unit': cfg['canonical'], 'scale': OrderedDict(((u, scale_entry(sc)) for u, sc in cfg['scale'].items())), 'inclusive': cfg['inclusive'] and [dec_json(cfg['inclusive'][0]), dec_json(cfg['inclusive'][1])]}) for k, cfg in metric_map.items())
    rules_obj = OrderedDict()
    rules_obj['skill'] = 'scientific-data-cleaning'
    rules_obj['version'] = VERSION
    rules_obj['inputs'] = OrderedDict([('data_file', data_path.name), ('data_sha256', data_hash), ('data_files', [f.name for f in data_paths]), ('data_sha256_all', list(file_hashes.values())), ('input_format', csv_meta.get('input_format', 'delimited_text')), ('dictionary_file', dict_name), ('dictionary_sha256', dict_hash), ('data_rows', len(merged_rows)), ('columns', merged_header), ('sources', source_meta)])
    if any((v.get('format') == 'sqlite' for v in source_meta.values())):
        sqlite_entries = [v for v in source_meta.values() if v.get('format') == 'sqlite']
        rules_obj['inputs']['sqlite_tables'] = [v['table'] for v in sqlite_entries]
        rules_obj['inputs']['sqlite_sha256_before'] = sqlite_entries[0]['sha256_before']
        rules_obj['inputs']['sqlite_sha256_after'] = sqlite_entries[0]['sha256_after']
        rules_obj['inputs']['sqlite_read_only_verified'] = all((v['read_only_verified'] for v in sqlite_entries))
    rules_obj['column_mapping'] = OrderedDict(((role, {'header': mapping[role], 'index': merged_header.index(mapping[role]), 'binding': binding.get(role, 'alias')}) for role in ('station', 'indicator', 'value', 'unit')))
    if shape_scores:
        rules_obj['column_shape_scores'] = OrderedDict(((h, OrderedDict(((k, dec_json(v)) for k, v in s.items()))) for h, s in shape_scores.items()))
    rules_obj['key_normalization'] = OrderedDict([('station_key', 'strip leading/trailing whitespace (incl. full-width/zero-width) + NFKC + casefold (default; --exact-station-case keeps the exact stripped spelling instead)' if not exact_case else 'strip leading/trailing whitespace (incl. full-width/zero-width) only (exact-station-case mode); spelling, width and letter case differences create distinct keys'), ('clean_csv_station', "the first kept row's original trimmed station spelling is written to clean.csv; leading zeros are never numeric-cast"), ('near_duplicates', 'keys whose original spellings differ after normalisation are reported in audit.json duplicates (station_key/station_variants/near_duplicate) and near_duplicate_keys')])
    rules_obj['unit_conversion'] = 'value = raw * factor + offset per unit with exact Decimal arithmetic; a scale entry may be a plain factor number or {"factor": f, "offset": o}, and a metric-level "offset" is added to every unit (e.g. K -> degC: {"factor": 1, "offset": -273.15})'
    rules_obj['input_parsing'] = OrderedDict([('encoding', csv_meta['encoding']), ('delimiter', csv_meta['delimiter_name']), ('encoding_probe_order', ['utf-16 (BOM)', 'utf-8-sig', 'gb18030 vs windows-1252/latin-1 (chosen by dictionary label/unit coherence, then byte-context heuristic)']), ('binary_corruption_policy', 'NUL byte or >5% non-text control bytes -> undecodable, exit code 2 (latin-1 fallback is never applied to binary/corrupted data)'), ('sqlite_policy', 'sqlite inputs are opened read-only (mode=ro, PRAGMA query_only=ON); the file sha256 must be identical before and after reading'), ('multi_input_policy', 'several files (repeated or comma-separated --input) or sqlite tables (--table t1,t2) are concatenated in input order, numbered globally and deduplicated in one (station key, canonical indicator) key space; headers (or identical column sets, reordered to the first input) must align'), ('station', 'strip leading/trailing whitespace (incl. full-width space/zero-width); preserve inner characters and leading zeros'), ('numeric', 'decimal comma or point accepted; exact Decimal arithmetic; no float rounding'), ('dictionary_policy', 'dictionary JSON may be a separate file (auto-discovered units.json/dictionary.json/... or --dictionary) or embedded in case.json; codes accept code->label/semantic mappings, class->token lists and lists of code objects; metrics accept a mapping or a list of metric objects, scale entries as numbers or {"factor", "offset"} objects, ranges via inclusive/range/min/max or {"min", "max"}'), ('missing_tokens_default', sorted(MISSING_DEFAULT)), ('censored_tokens_default', sorted(CENSORED_DEFAULT)), ('zero_tokens_default', sorted(ZERO_DEFAULT)), ('dictionary_codes', codes_rule), ('unmapped_codes', unmapped_codes)])
    rules_obj['metrics'] = metrics_rule
    rules_obj['precedence'] = ['1. strip station and indicator; missing station/indicator -> missing', "2. dictionary/default value code -> missing, censored or invalid (or, for an explicit valid-zero label such as 'true zero', continue as measurement 0)", '3. unparseable numeric -> invalid', '4. unknown indicator/unit -> invalid', '5. convert to canonical unit as raw * factor + offset (exact Decimal; offset defaults to 0)', '6. converted value outside closed inclusive range -> range', '7. valid rows grouped by (normalised station key, canonical indicator) across all merged inputs: equal canonical values keep first and mark later duplicate; distinct canonical values mark all valid rows conflict']
    rules_obj['code_semantics'] = OrderedDict([('missing', sorted(MISSING_TOKENS)), ('censored', sorted(CENSORED_TOKENS)), ('zero_valid', sorted(ZERO_TOKENS)), ('invalid', sorted(INVALID_TOKENS)), ('note', 'labels are NFKC-normalised, casefolded and stripped of decoration punctuation before matching; an unmatched label is reported in unmapped_codes and treated as invalid rather than silently downgraded')])
    rules_obj['duplicate_conflict'] = 'Only valid (parsed, known unit/metric, in-range) rows participate. Rows are grouped by (station key, canonical indicator); the station key strips whitespace (incl. full-width/zero-width), NFKC-normalises and casefolds by default, so case/width/whitespace near-duplicate stations share one key (--exact-station-case disables this). Numerically equal canonical values for the same key keep the first row; later rows are duplicate. Multiple distinct canonical values for the same key mark every valid row of that key conflict. Non-valid rows keep their own action. With multiple input files/tables every row shares one global key space, so cross-file duplicates and conflicts are detected exactly as within one table.'
    rules_obj['range_policy'] = 'Closed inclusive interval after conversion; out-of-range values are action range and excluded from clean.csv.'
    rules_obj['imputation'] = 'none'
    rules_obj['status_policy'] = "the success value (default 'ok', configurable via case.json success_status / completion_status / output_contract.status or --success-status) when the run completed normally; 'partial' when every data row was invalid, when dictionary code labels could not be mapped, or when path-valued output_contract keys could not be materialized (including URL values, which are data rather than local paths). Non-path literal output_contract values are preserved verbatim in result.json. result.json status, report.md status and quality.json status share one value. Hard failures write result.json with status 'failed', stage 'failed' and exit 2; a post-write self-check failure after a completed run appends verify_error and never overwrites the honest status. The optional --verify replay mode is separate: on SHA-256 mismatch it rewrites result.json with status 'failed' and stage 'verify' (exit 2)."
    rules_obj['action_definition'] = OrderedDict([('keep', 'first valid canonical value for a key with no conflicting valid value'), ('duplicate', 'additional valid row whose canonical value equals the first kept value'), ('conflict', 'valid row whose key has more than one distinct valid canonical value'), ('missing', 'empty/dictionary-mapped missing value or missing required identifier'), ('censored', 'left-censored code such as <DL; excluded, not imputed'), ('invalid', 'unparseable numeric, unknown indicator/unit, or invalid code mapping'), ('range', "converted value outside the metric's closed inclusive interval")])
    rules_obj['audit_trail'] = OrderedDict([('change_log', 'change_log.csv: one row per changed cell (row, column, old_value, new_value, rule_id, action) plus one exclusion row (column=row, rule_id=exclude.<action>) for every row not written to clean.csv'), ('field_issues', 'field_issues.csv: per-field issue counts (missing, censored, unparsable, out_of_range, duplicate, conflict, unit/metric problems, manual_review, converted, kept/excluded) with row_fraction, example rows and rule id; zero-count issues are still listed'), ('quality_report', 'quality_report.json: rule hit counts, retained/changed/excluded counts recomputed from the written clean.csv and audit rows, explicit assertions and a manifest (input/script SHA-256, version, options, no random seed)'), ('manual_review', 'rows whose value token, indicator or unit cannot be adjudicated from the dictionary stay action invalid with the original value preserved in audit.json raw and are listed in manual_review (result.json, audit.json, quality_report.json); no value is rewritten or imputed silently'), ('single_source', 'quality.json, quality_report.json and report.md take their counts from the same final audit rows; quality_report.json re-reads the written clean.csv and asserts equality instead of copying numbers')])
    rules_obj['exit_codes'] = OrderedDict([('0', 'primary cleaned table produced (status ok or partial; limits are stated in limitations)'), ('1', 'nothing was produced to verify/deliver (e.g. --verify on an --out without a prior result.json): a structured result.json with status failed, stage verify is still written'), ('2', 'invalid input, ambiguous columns, unmapped required output_contract key, contract path collision, undecodable binary input or --verify replay mismatch; a structured result.json is always written first')])
    rules_obj['verify_policy'] = '--verify replays the same cleaning from the same inputs into a temporary directory, compares the SHA-256 of every deliverable file and every result.json key; on mismatch result.json is rewritten with status failed, stage verify and verify.mismatches (exit 2), on success --out is left untouched (exit 0).'
    outputs_rule = OrderedDict((('clean_csv', {'file': paths['clean_data'], 'encoding': 'utf-8', 'delimiter': 'comma', 'decimal': 'point', 'columns': ['station', 'indicator', 'value', 'unit'] + extra_cols, 'rows': counts['keep'], 'significant_digits': 'at least 10 or exact input precision'}), ('audit_json', {'file': paths['audit'], 'root_rows': 'rows', 'row_fields': ['row', 'raw', 'action', 'reason', 'rule_id']}), ('quality_json', {'file': paths['qc'], 'root_counts': 'counts', 'actions': ACTIONS}), ('quality_report_json', {'file': paths['quality_report'], 'root_assertions': 'assertions'}), ('change_log_csv', {'file': paths['change_log'], 'columns': ['row', 'column', 'old_value', 'new_value', 'rule_id', 'action']}), ('field_issues_csv', {'file': paths['field_issues'], 'columns': ['field', 'issue', 'count', 'row_fraction', 'example_rows', 'rule_id']}), ('rules_json', {'file': paths['rules']}), ('code', {'file': paths['code']}), ('report_md', {'file': paths['report']})))
    if extra_copies:
        outputs_rule['contract_alias_copies'] = OrderedDict(extra_copies)
    rules_obj['outputs'] = outputs_rule
    change_log_entries = build_change_log(audit_rows)
    field_issue_rows = build_field_issues(audit_rows, near_dup_keys, manual_review)
    audit_obj = OrderedDict()
    audit_obj['case_id'] = case_id
    audit_obj['source_snapshot'] = rules_obj['inputs']
    audit_obj['rules'] = ['row = global 1-based data row across all merged inputs (first data row is 1)', 'raw preserves the four source field strings exactly as read', 'action is one of: ' + ', '.join(ACTIONS), 'rule_id names the rule that decided the action (see rules.json outputs and quality_report.json rules_hit)', 'valid rows deduplicated/conflict-checked by (station key, canonical indicator) after unit conversion (raw * factor + offset) and inclusive range check', 'station key = stripped whitespace + NFKC + casefold by default (--exact-station-case keeps exact spelling); station_clean keeps the original spelling of the row', 'source_file (and source_table for sqlite rows) records which merged input the row came from', 'rows with needs_review=true are listed in manual_review; their original values stay untouched and they are excluded from clean.csv']
    audit_obj.update(rows=audit_rows, counts=counts, conflicts=conflicts, duplicates=duplicate_keys, near_duplicate_keys=near_dup_keys, manual_review=manual_review)
    quality = OrderedDict()
    quality.update(case_id=case_id, total_rows=len(audit_rows), clean_rows=counts['keep'], counts=counts, action_order=ACTIONS, conflict_count=len(conflicts), duplicate_group_count=len(duplicate_keys), near_duplicate_key_count=len(near_dup_keys), change_log_rows=len(change_log_entries), field_issue_rows=len(field_issue_rows), manual_review_count=len(manual_review), source_snapshot=audit_obj['source_snapshot'])
    quality['checks'] = OrderedDict([('counts_sum_to_total_rows', sum(counts.values()) == len(audit_rows)), ('clean_rows_equal_keep_count', len(clean_records) == counts['keep']), ('no_imputation', True), ('clean_csv_matches_audit_keep_rows', rows_consistent(audit_rows, clean_records))])
    quality.update(status=status, unmapped_codes=unmapped_codes, column_mapping=rules_obj['column_mapping'])
    clean_path = out_dir / paths['clean_data']
    clean_path.parent.mkdir(parents=True, exist_ok=True)
    with open(clean_path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter=',', lineterminator='\n')
        w.writerow(['station', 'indicator', 'value', 'unit'] + extra_cols)
        for r in clean_records:
            w.writerow([r['station'], r['indicator'], r['value'], r['unit']] + r['extras'])
    written.add(paths['clean_data'])
    with open(clean_path, encoding='utf-8', newline='') as fh:
        reader = csv.DictReader(fh)
        clean_header_disk = list(reader.fieldnames or [])
        clean_rows_disk = list(reader)
    rec_counts = build_counts(audit_rows)
    clean_csv_records = [{'station': c.get('station'), 'indicator': c.get('indicator'), 'value': c.get('value'), 'unit': c.get('unit')} for c in clean_rows_disk]
    keep_audit = [r for r in audit_rows if r['action'] == 'keep']
    clean_matches_audit = (len(clean_csv_records) == len(keep_audit)) and rows_consistent(audit_rows, clean_csv_records)
    rules_hit = OrderedDict()
    for r in audit_rows:
        rid = r.get('rule_id') or 'unknown'
        rules_hit[rid] = rules_hit.get(rid, 0) + 1
    rules_hit = OrderedDict(sorted(rules_hit.items()))
    per_metric_keep = OrderedDict()
    for c in clean_rows_disk:
        per_metric_keep[c.get('indicator')] = per_metric_keep.get(c.get('indicator'), 0) + 1
    per_metric_keep = OrderedDict(sorted(per_metric_keep.items()))
    changed_cells = sum((1 for e in change_log_entries if e['column'] != 'row'))
    excluded_logged = sorted((e['row'] for e in change_log_entries if str(e['rule_id']).startswith('exclude.')))
    nonkeep_rows = sorted((r['row'] for r in audit_rows if r['action'] != 'keep'))
    assertions_raw = [
        ('counts_sum_to_total_rows', sum(rec_counts.values()) == len(audit_rows), 'sum(counts)=%d, total_rows=%d' % (sum(rec_counts.values()), len(audit_rows))),
        ('quality_counts_equal_recomputed', dict(counts) == dict(rec_counts), 'quality.json counts=%s, recomputed=%s' % (json.dumps(dict(counts), sort_keys=True), json.dumps(dict(rec_counts), sort_keys=True))),
        ('clean_csv_row_count_equals_keep_count', len(clean_rows_disk) == rec_counts.get('keep', 0), 'clean.csv rows=%d, keep=%d' % (len(clean_rows_disk), rec_counts.get('keep', 0))),
        ('clean_csv_header_matches', clean_header_disk == ['station', 'indicator', 'value', 'unit'] + extra_cols, 'header=%r' % (clean_header_disk,)),
        ('clean_csv_matches_audit_keep_rows', clean_matches_audit, 'clean.csv rows match audit.json keep rows one-to-one'),
        ('rules_hit_sum_equals_total_rows', sum(rules_hit.values()) == len(audit_rows), 'sum(rules_hit)=%d, total_rows=%d' % (sum(rules_hit.values()), len(audit_rows))),
        ('every_excluded_row_has_change_log_entry', excluded_logged == nonkeep_rows, 'logged=%d, non-keep=%d' % (len(excluded_logged), len(nonkeep_rows))),
        ('manual_review_rows_are_invalid_and_excluded', all(((r.get('needs_review') and r['action'] == 'invalid') for r in audit_rows if r.get('needs_review'))) and (not any((r.get('needs_review') for r in keep_audit))), 'manual_review=%d rows, all action invalid and outside clean.csv' % len(manual_review)),
    ]
    checks = OrderedDict(((n, bool(p)) for n, p, _d in assertions_raw))
    if not all(checks.values()):
        die('quality_report self-check failed: %s' % ', '.join((n for n, v in checks.items() if not v)))
    quality_report = OrderedDict()
    quality_report['case_id'] = case_id
    quality_report['status'] = status
    quality_report['version'] = VERSION
    quality_report['single_source'] = 'every number in this file is recomputed from the written clean.csv and the final audit rows; result.json and report.md carry no independent counts'
    quality_report['counts'] = counts
    quality_report['change_log_rows'] = len(change_log_entries)
    quality_report['field_issue_rows'] = len(field_issue_rows)
    quality_report['recomputed'] = OrderedDict([('total_rows', len(audit_rows)), ('retained_keep_rows', rec_counts.get('keep', 0)), ('excluded_rows', len(audit_rows) - rec_counts.get('keep', 0)), ('per_action', rec_counts), ('per_metric_keep_rows', per_metric_keep), ('changed_cells_logged', changed_cells), ('change_log_rows', len(change_log_entries)), ('field_issue_rows', len(field_issue_rows)), ('manual_review_rows', len(manual_review))])
    quality_report['rules_hit'] = rules_hit
    quality_report['assertions'] = [OrderedDict([('name', n), ('passed', bool(p)), ('detail', d)]) for n, p, d in assertions_raw]
    quality_report['checks'] = checks
    quality_report['manual_review'] = manual_review
    quality_report['manifest'] = OrderedDict([('skill', 'scientific-data-cleaning'), ('version', VERSION), ('script_sha256', sha256_file(os.path.abspath(__file__))), ('data_sha256', data_hash), ('data_files', [f.name for f in data_paths]), ('input_format', csv_meta.get('input_format', 'delimited_text')), ('dictionary_file', dict_name), ('dictionary_sha256', dict_hash), ('random_seed', None), ('deterministic', True), ('invocation', OrderedDict([('tables', table_args), ('keep_extra_cols', keep_extra), ('exact_station_case', exact_case), ('success_status', success_status), ('multi_input', len(units) > 1)]))])
    quality_report['files'] = OrderedDict([('clean_data', paths['clean_data']), ('audit', paths['audit']), ('qc', paths['qc']), ('quality_report', paths['quality_report']), ('change_log', paths['change_log']), ('field_issues', paths['field_issues']), ('rules', paths['rules']), ('report', paths['report']), ('code', paths['code']), ('result', 'result.json')])
    for role, obj in (('audit', audit_obj), ('qc', quality), ('rules', rules_obj), ('quality_report', quality_report)):
        write_json(out_dir / paths[role], obj)
        written.add(paths[role])
    change_log_path = out_dir / paths['change_log']
    change_log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(change_log_path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter=',', lineterminator='\n')
        w.writerow(['row', 'column', 'old_value', 'new_value', 'rule_id', 'action'])
        for e in change_log_entries:
            w.writerow([e['row'], e['column'], e['old_value'], e['new_value'], e['rule_id'], e['action']])
    written.add(paths['change_log'])
    field_issues_path = out_dir / paths['field_issues']
    field_issues_path.parent.mkdir(parents=True, exist_ok=True)
    with open(field_issues_path, 'w', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter=',', lineterminator='\n')
        w.writerow(['field', 'issue', 'count', 'row_fraction', 'example_rows', 'rule_id'])
        for e in field_issue_rows:
            w.writerow([e['field'], e['issue'], e['count'], e['row_fraction'], e['example_rows'], e['rule_id']])
    written.add(paths['field_issues'])

    def md_cell(x):
        return str(x).replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')
    report_lines = ['# Cleaning report (case %s)' % case_id, '', 'Status: **%s**' % status, '', '## Input', '- Data: `%s` (sha256 `%s`, %d data rows, encoding %s, delimiter %s)' % (data_path.name, data_hash, len(merged_rows), csv_meta['encoding'], csv_meta['delimiter_name']), '- Dictionary: `%s` (sha256 `%s`)' % (dict_name, dict_hash), '- Inputs merged: %s' % (', '.join(list(source_meta.keys())) if len(source_meta) > 1 else data_path.name), '', '## Action counts', '| action | count |', '|-|-|']
    for a in ACTIONS:
        report_lines.append('| %s | %d |' % (a, counts[a]))
    report_lines += ['', 'Total rows: %d; clean.csv rows (keep): %d.' % (len(audit_rows), counts['keep']), '', '## Cleaned rows', '| station | indicator | value | unit |', '|-|-|-|-|']
    for r in clean_records:
        report_lines.append('| %s | %s | %s | %s |' % (md_cell(r['station']), md_cell(r['indicator']), md_cell(r['value']), md_cell(r['unit'])))
    nonkeep = [r for r in audit_rows if r['action'] != 'keep']
    if nonkeep:
        report_lines += ['', '## Non-keep rows (action and reason)', '| row | action | reason |', '|-|-|-|']
        for r in nonkeep[:50]:
            report_lines.append('| %d | %s | %s |' % (r['row'], r['action'], md_cell(r.get('reason') or '')))
        if len(nonkeep) > 50:
            report_lines.append('(| %d further non-keep rows omitted here; see audit.json for the full row-level evidence. |)' % (len(nonkeep) - 50))
    if conflicts:
        report_lines += ['', '## Conflicts (all valid rows excluded)', '| station | indicator | rows | values | units |', '|-|-|-|-|-|']
        for c in conflicts:
            report_lines.append('| %s | %s | %s | %s | %s |' % (md_cell(c['station']), md_cell(c['indicator']), ', '.join((str(x) for x in c['rows'])), ', '.join((md_cell(x) for x in c['values'])), ', '.join((md_cell(x) for x in c['units']))))
    if near_dup_keys:
        report_lines += ['', '## Near-duplicate station spellings (merged by key normalisation)', '| station_key | indicator | variants | rows |', '|-|-|-|-|']
        for n in near_dup_keys:
            report_lines.append('| %s | %s | %s | %s |' % (md_cell(n['station_key']), md_cell(n['indicator']), ', '.join((md_cell(x) for x in n['station_variants'])), ', '.join((str(x) for x in n['rows']))))
    report_lines += ['', '## Audit trail', '- Cell-level changes/exclusions: `%s` (%d entries)' % (paths['change_log'], len(change_log_entries)), '- Field issue counts: `%s` (%d issue rows)' % (paths['field_issues'], len(field_issue_rows)), '- Recomputed numbers, assertions and manifest: `%s` (%d/%d assertions passed)' % (paths['quality_report'], sum((1 for v in checks.values() if v)), len(checks)), '- Manual review rows: %d (original values preserved in audit.json raw; never rewritten or imputed)' % len(manual_review)]
    for item in manual_review[:20]:
        report_lines.append('  - row %d %s: %r (%s)' % (item['row'], item['column'], item.get('raw_value'), item.get('rule_id')))
    if len(manual_review) > 20:
        report_lines.append('  - (%d further manual_review rows in result.json/audit.json/quality_report.json)' % (len(manual_review) - 20))
    report_lines += ['', '## Limitations']
    report_lines += ['- ' + x for x in limitations]
    report_lines += ['', 'Full row-level evidence: `%s`; counts: `%s`; rules: `%s`; changes: `%s`; field issues: `%s`; recomputation: `%s`.' % (paths['audit'], paths['qc'], paths['rules'], paths['change_log'], paths['field_issues'], paths['quality_report']), '']
    report_path = out_dir / paths['report']
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text('\n'.join(report_lines), encoding='utf-8')
    written.add(paths['report'])
    code_target = out_dir / paths['code']
    code_target.parent.mkdir(parents=True, exist_ok=True)
    src_script = os.path.abspath(__file__)
    if os.path.abspath(code_target) != src_script:
        shutil.copyfile(src_script, code_target)
    written.add(paths['code'])
    for rel, role in extra_copies.items():
        src = out_dir / paths[role]
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        written.add(rel)
    result = OrderedDict()
    result.update(case_id=case_id, status=status, stage='complete', warnings=contract_warnings, limitations=limitations, column_mapping=rules_obj['column_mapping'], unmapped_codes=unmapped_codes, manual_review=manual_review)
    result.update(result_fields)
    result.update(inputs=OrderedDict([('data_file', data_path.name), ('data_sha256', data_hash), ('data_files', [f.name for f in data_paths]), ('input_format', csv_meta.get('input_format', 'delimited_text')), ('dictionary_file', dict_name), ('dictionary_sha256', dict_hash)]), script_version=VERSION)
    write_json(out_dir / 'result.json', result)
    written.add('result.json')
    verify_outputs(out_dir, paths, extra_copies, result_fields, materialized, case_id, status, success_status, extra_cols)
    return (result, paths, counts, out_dir)


def _rebase_contract(case_obj, out_dir, new_out):
    """Rebase absolute contract paths under --out into the replay directory.

    The path stays absolute so the replay emits the same normalization warning
    and the same relative result.json fields as the original run.
    """
    contract = case_obj.get('output_contract')
    if not isinstance(contract, dict):
        return False
    changed = False
    for key, spec in contract.items():
        if isinstance(spec, str):
            rel, note = normalize_contract_path(spec, out_dir)
            if rel and note:
                contract[key] = str(Path(new_out) / rel).replace('\\', '/')
                changed = True
        elif isinstance(spec, dict):
            for vk in ('value', 'path'):
                if isinstance(spec.get(vk), str):
                    rel, note = normalize_contract_path(spec[vk], out_dir)
                    if rel and note:
                        spec[vk] = str(Path(new_out) / rel).replace('\\', '/')
                        changed = True
    return changed


def verify_run(args):
    """Replay the cleaning into a temp dir and compare every deliverable.

    Exit codes: 0 all files/keys match; 1 nothing prior to verify (nothing was
    produced); 2 replay failure or mismatch (result.json is then rewritten with
    status failed, stage verify, verify.mismatches).
    """
    out_dir = Path(args.out)
    result_path = out_dir / 'result.json'
    input_dir = None
    for group in (args.input if isinstance(args.input, (list, tuple)) else [args.input]):
        specs = [s.strip() for s in str(group).split(',') if s.strip()]
        if specs:
            p0 = Path(specs[0])
            input_dir = p0 if p0.is_dir() else p0.parent
            break
    if not result_path.is_file():
        case_id = None
        try:
            cp = Path(args.case) if args.case else (input_dir / 'case.json' if input_dir else None)
            if cp is not None and cp.is_file():
                obj = read_json(cp)
                if isinstance(obj, dict) and obj.get('case_id') is not None:
                    case_id = str(obj.get('case_id')).strip()
        except HardFailure:
            case_id = None
        res = OrderedDict([('case_id', case_id or (out_dir.name or 'unknown')), ('status', 'failed'), ('stage', 'verify'), ('error', 'verify: no prior result.json in --out; nothing was produced to verify'), ('warnings', []), ('limitations', ['Nothing was verified: --out holds no result.json or cleaned table from a previous run.']), ('script_version', VERSION)])
        try:
            write_json(result_path, res)
        except OSError as exc:
            print('ERROR: verify: no prior result.json and it could not be written (%s)' % exc, file=sys.stderr)
            return 1
        print('ERROR: verify: no prior result.json in %r; nothing was produced to verify' % str(out_dir), file=sys.stderr)
        return 1
    try:
        original = read_json(result_path)
    except HardFailure as exc:
        res = OrderedDict([('case_id', 'unknown'), ('status', 'failed'), ('stage', 'verify'), ('error', 'verify: prior result.json is unreadable (%s)' % exc), ('warnings', []), ('limitations', ['The prior result.json could not be parsed; the replay could not be compared.']), ('script_version', VERSION)])
        try:
            write_json(result_path, res)
        except OSError:
            pass
        print('ERROR: verify: prior result.json is unreadable (%s)' % exc, file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        tmp_out = Path(tmp) / 'out'
        replay_case_arg = args.case
        try:
            cp = Path(args.case) if args.case else (input_dir / 'case.json' if input_dir else None)
            if cp is not None and cp.is_file():
                case_obj = read_json(cp)
                if isinstance(case_obj, dict) and _rebase_contract(case_obj, out_dir, tmp_out):
                    replay_case_arg = str(Path(tmp) / 'case_verify.json')
                    write_json(replay_case_arg, case_obj)
        except HardFailure:
            pass
        replay_args = argparse.Namespace(station_col=args.station_col, indicator_col=args.indicator_col, value_col=args.value_col, unit_col=args.unit_col, table=args.table, keep_extra_cols=args.keep_extra_cols, success_status=args.success_status, exact_station_case=args.exact_station_case)
        replay_files = []
        mismatch = []
        try:
            clean_case(args.input, tmp_out, args.dictionary, replay_case_arg, replay_args)
        except HardFailure as exc:
            mismatch.append('replay failed: %s' % exc)
        except (OSError, ValueError, sqlite3.Error, UnicodeError) as exc:
            mismatch.append('replay raised %s: %s' % (type(exc).__name__, exc))
        if not mismatch:
            replay_files = sorted((p.relative_to(tmp_out).as_posix() for p in tmp_out.rglob('*') if p.is_file()))
            for rel in replay_files:
                if rel == 'result.json':
                    continue
                target = out_dir / rel
                if not target.is_file():
                    mismatch.append('missing in --out: %s' % rel)
                elif sha256_file(target) != sha256_file(tmp_out / rel):
                    mismatch.append('sha256 differs: %s' % rel)
            try:
                replay_result = read_json(tmp_out / 'result.json')
            except HardFailure as exc:
                replay_result = None
                mismatch.append('replay result.json unreadable: %s' % exc)
            if isinstance(replay_result, dict) and isinstance(original, dict):
                for key in sorted(set(original) | set(replay_result)):
                    if key in ('verify', 'verify_error'):
                        continue
                    if original.get(key) != replay_result.get(key):
                        mismatch.append('result.json key %r differs: %r != %r' % (key, original.get(key), replay_result.get(key)))
        if mismatch:
            updated = OrderedDict(original) if isinstance(original, dict) else OrderedDict()
            updated['status'] = 'failed'
            updated['stage'] = 'verify'
            prev = updated.get('verify_error')
            updated['verify_error'] = (list(prev) if isinstance(prev, list) else ([prev] if prev else [])) + mismatch
            updated['verify'] = OrderedDict([('passed', False), ('checked_files', [f for f in replay_files if f != 'result.json']), ('mismatches', mismatch)])
            try:
                write_json(result_path, updated)
            except OSError as exc:
                print('ERROR: verify: could not rewrite result.json (%s)' % exc, file=sys.stderr)
            print('ERROR: verify replay mismatch: %s' % '; '.join(mismatch), file=sys.stderr)
            return 2
        print('VERIFY OK: %d deliverable file(s) match SHA-256 and result.json keys' % len([f for f in replay_files if f != 'result.json']))
        return 0


def _sanitize_error(message, out_arg):
    """Keep machine-local absolute paths out of structured error text."""
    text = str(message)
    cands = set()
    try:
        cands.add(str(out_arg))
        cands.add(os.path.abspath(str(out_arg)))
        cands.add(str(Path(out_arg).resolve()))
    except (OSError, ValueError):
        pass
    for c in sorted(cands, key=len, reverse=True):
        if c:
            text = text.replace(c.replace('\\', '/'), '<out>').replace(c, '<out>')
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input', required=True, action='append', help='input directory, table file or sqlite file; repeat the flag or comma-separate several paths to merge them into one cleaning')
    ap.add_argument('--out', required=True, help='output directory')
    ap.add_argument('--dictionary', default=None, help='dictionary JSON (default: auto-discover in the input dir)')
    ap.add_argument('--case', default=None, help='case.json (default: <input_dir>/case.json)')
    ap.add_argument('--table', default=None, help='sqlite table name(s); comma-separate several tables to merge them (default: single-table auto-discovery)')
    ap.add_argument('--station-col', default=None)
    ap.add_argument('--indicator-col', default=None)
    ap.add_argument('--value-col', default=None)
    ap.add_argument('--unit-col', default=None)
    ap.add_argument('--keep-extra-cols', action='store_true', help='pass non-core columns through verbatim as extra clean.csv columns')
    ap.add_argument('--success-status', default=None, help="success status value (default: case.json declaration or 'ok')")
    ap.add_argument('--exact-station-case', action='store_true', help='group duplicate/conflict keys by the exact stripped station spelling (no NFKC/casefold near-duplicate merging)')
    ap.add_argument('--verify', action='store_true', help='replay the same cleaning into a temporary directory and compare SHA-256 of every deliverable and every result.json key; mismatch rewrites result.json with status failed, stage verify and exits 2')
    args = ap.parse_args(argv)
    if getattr(args, 'verify', False):
        sys.exit(verify_run(args))
    try:
        result, paths, counts, out_dir = clean_case(args.input, args.out, args.dictionary, args.case, args)
    except HardFailure as exc:
        message = _sanitize_error(exc, args.out)
        write_failure_result(message)
        print('ERROR: %s' % message, file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, sqlite3.Error, UnicodeError) as exc:
        message = _sanitize_error('unexpected %s: %s' % (type(exc).__name__, exc), args.out)
        write_failure_result(message)
        print('ERROR: %s' % message, file=sys.stderr)
        sys.exit(2)
    print('OK case=%s status=%s rows=%d keep=%d -> %s' % (result['case_id'], result['status'], sum(counts.values()), counts['keep'], out_dir))


if __name__ == '__main__':
    main()
