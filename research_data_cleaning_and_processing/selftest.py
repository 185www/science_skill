#!/usr/bin/env python3
"""Self-test for the scientific-data-cleaning skill (standard library only).

Everything is built inside tempfile.TemporaryDirectory(); nothing is written
into the skill directory and no binary artifact is stored in the repository.
Run:  python -B selftest.py     (PYTHONDONTWRITEBYTECODE=1 is set for children)
Exit code 0 when every check passes, 1 otherwise.
"""
import sys
sys.dont_write_bytecode = True
import csv
import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
SCRIPT = SKILL_DIR / 'scripts' / 'clean.py'
ACTIONS = ['keep', 'duplicate', 'conflict', 'missing', 'censored', 'invalid', 'range']
FAILURES = []
PASSES = []


def check(cond, label):
    if cond:
        PASSES.append(label)
    else:
        FAILURES.append(label)
        print('FAIL: %s' % label)


def snapshot_tree(root):
    snap = {}
    for p in sorted(Path(root).rglob('*')):
        if p.is_file():
            snap[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def run_clean(args, cwd=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    return subprocess.run([sys.executable, '-B', str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding='utf-8', errors='replace',
                          env=env, cwd=str(cwd) if cwd else None)


def write(p, text, enc='utf-8'):
    Path(p).write_text(text, encoding=enc, newline='\n')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), parse_float=Decimal)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


STANDARD_UNITS = {
    'codes': {'<DL': 'below detection limit', 'N/M': 'not measured', 'Z': 'true zero', 'BAD': 'invalid'},
    'metrics': {
        'lead': {'canonical': 'mg/L', 'scale': {'mg/L': 1, 'µg/L': 0.001, 'ng/L': 0.000001}, 'inclusive': [0, 50]},
        'turbidity': {'canonical': 'NTU', 'scale': {'NTU': 1, 'FNU': 1}, 'inclusive': [0, 1000]},
        'temp': {'canonical': 'C', 'scale': {'C': 1, 'K': {'factor': 1, 'offset': -273.15}}, 'inclusive': [-5, 60]},
        'cond': {'canonical': 'µS/cm', 'scale': {'µS/cm': 1, 'mS/cm': 1000}, 'inclusive': [0, 50000]},
    },
}

STANDARD_ROWS = [
    (' 0049 ', 'lead', '4', 'mg/L'),          # 1 keep 4 mg/L
    ('0049', 'lead', '4000', 'µg/L'),          # 2 duplicate
    ('0052', 'turbidity', 'not detected', 'NTU'),  # 3 censored
    ('0052', 'turbidity', '12,5', 'NTU'),      # 4 keep 12.5 NTU
    ('0052', 'turbidity', '12,500', 'NTU'),    # 5 duplicate
    ('0053', 'temp', '284,15', 'K'),           # 6 keep 11.00 C (offset)
    ('0054', 'cond', '2,7', 'mS/cm'),          # 7 keep 2700 uS/cm
    ('0055', 'lead', '12500', 'µg/L'),         # 8 keep 12.5 mg/L
    ('0060', 'lead', '5', 'mg/L'),             # 9 conflict
    ('0060', 'lead', '7', 'mg/L'),             # 10 conflict
    ('AB-1', 'lead', '12,3', 'µg/L'),          # 11 keep 0.0123 mg/L
    ('ab-1', 'lead', '12300', 'ng/L'),         # 12 duplicate (case near-dup)
    ('ａｂ－１', 'turbidity', '5', 'FNU'),       # 13 keep 5 NTU (fullwidth station)
    ('0061', 'lead', '98760', 'µg/L'),         # 14 range 98.76 > 50
    ('0062', 'lead', 'N/M', 'mg/L'),           # 15 missing (dictionary)
    ('0063', 'lead', '<DL', 'mg/L'),           # 16 censored (dictionary)
    ('0064', 'lead', 'Z', 'mg/L'),             # 17 keep zero
    ('0064', 'lead', '0', 'mg/L'),             # 18 duplicate zero
    ('0065', 'lead', '???', 'mg/L'),           # 19 invalid
    ('0066', 'lead', 'NaN', 'mg/L'),           # 20 missing (default nan)
    ('0066', 'lead', '3', 'mg/L'),             # 21 keep 3
    ('0070', 'lead', '50', 'mg/L'),            # 22 keep 50 (closed boundary)
    ('0071', 'lead', 'bad', 'mg/L'),           # 23 invalid (default bad)
    ('0072', 'temp', '-2,5', 'C'),             # 24 keep -2.5
]
EXPECTED_ACTIONS = ['keep', 'duplicate', 'censored', 'keep', 'duplicate', 'keep', 'keep', 'keep',
                    'conflict', 'conflict', 'keep', 'duplicate', 'keep', 'range', 'missing',
                    'censored', 'keep', 'duplicate', 'invalid', 'missing', 'keep', 'keep',
                    'invalid', 'keep']
# independent oracle: row -> (Decimal canonical value, canonical unit) for kept rows
EXPECTED_KEEP = {
    1: ('4', 'mg/L'), 4: ('12.5', 'NTU'), 6: ('11.00', 'C'), 7: ('2700', 'µS/cm'),
    8: ('12.5', 'mg/L'), 11: ('0.0123', 'mg/L'), 13: ('5', 'NTU'), 17: ('0', 'mg/L'),
    21: ('3', 'mg/L'), 22: ('50', 'mg/L'), 24: ('-2.5', 'C'),
}


def standard_input(base, case=None):
    inp = Path(base) / 'input'
    out = Path(base) / 'output'
    inp.mkdir(parents=True, exist_ok=True)
    write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False, indent=1))
    write(inp / 'task.md', '# workorder\nsemicolon separated, decimal comma; no imputation.\nsuccess_status: ok\n')
    if case is not None:
        write(inp / 'case.json', json.dumps(case, ensure_ascii=False, indent=1))
    lines = ['station;indicator;value;unit'] + [';'.join(r) for r in STANDARD_ROWS]
    write(inp / 'registry.csv', '\n'.join(lines) + '\n')
    return inp, out


def check_no_abs_leak(out_dir, temp_root, label):
    for p in Path(out_dir).rglob('*'):
        if p.is_file() and p.suffix not in ('.sqlite',):
            text = p.read_text(encoding='utf-8', errors='replace')
            low = text.replace('\\', '/')
            if str(temp_root).replace('\\', '/') in low:
                check(False, '%s: temp dir path leaked in %s' % (label, p.name))
                return
            if 'C:/Users/' in low or '/Users/admin' in low:
                check(False, '%s: user home path leaked in %s' % (label, p.name))
                return
    check(True, '%s: no local absolute path leaked in any deliverable' % label)


def test_standard():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp, case={'case_id': 'std-001'})
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'standard: exit code 0 (got %d, stderr=%r)' % (p.returncode, p.stderr[:200]))
        audit = load(out / 'audit.json')
        quality = load(out / 'quality.json')
        result = load(out / 'result.json')
        rows = audit['rows']
        check(len(rows) == 24, 'standard: 24 audit rows (got %d)' % len(rows))
        check([r['action'] for r in rows] == EXPECTED_ACTIONS, 'standard: per-row actions match the independent oracle')
        check(all(r['row'] == i + 1 for i, r in enumerate(rows)), 'standard: audit rows are 1-based sequential')
        # raw preserved verbatim (row 1 station has surrounding spaces in source)
        check(rows[0]['raw']['station'] == ' 0049 ' and rows[0]['station_clean'] == '0049',
              'standard: raw keeps verbatim source, station_clean is trimmed with leading zeros kept')
        check(rows[0]['raw']['value'] == '4', 'standard: raw value kept verbatim')
        counts = quality['counts']
        expected_counts = {'keep': 11, 'duplicate': 4, 'conflict': 2, 'missing': 2,
                           'censored': 2, 'invalid': 2, 'range': 1}
        check(counts == expected_counts, 'standard: counts %r == oracle %r' % (counts, expected_counts))
        check(list(counts.keys()) == ACTIONS, 'standard: quality counts carry all seven actions in order')
        check(status_of(result, quality) == 'ok', 'standard: status ok in result.json and quality.json')
        # per-row oracle: actions and exact converted values
        for rownum, (exp_val, exp_unit) in EXPECTED_KEEP.items():
            rec = rows[rownum - 1]
            ok = rec['action'] == 'keep' and rec.get('clean_unit') == exp_unit and Decimal(rec.get('clean_value')) == Decimal(exp_val)
            check(ok, 'standard: row %d kept as %s %s (got %r %r %r)' % (rownum, exp_val, exp_unit, rec['action'], rec.get('clean_value'), rec.get('clean_unit')))
        # conversions computed independently with Decimal
        check(Decimal(rows[5]['clean_value']) == Decimal('284.15') - Decimal('273.15'), 'standard: K->C offset exact (284.15 K = 11.00 C)')
        check(Decimal(rows[6]['clean_value']) == Decimal('2.7') * Decimal(1000), 'standard: mS/cm->uS/cm exact')
        check(Decimal(rows[10]['clean_value']) == Decimal('12.3') * Decimal('0.001'), 'standard: ug/L->mg/L exact')
        check(Decimal(rows[11]['clean_value']) == Decimal('12300') * Decimal('0.000001'), 'standard: ng/L->mg/L exact')
        check(rows[11]['action'] == 'duplicate' and rows[12]['action'] == 'keep' and rows[11]['station_clean'] == 'ab-1',
              'standard: case near-duplicate grouped, first kept, later duplicate')
        check(rows[12]['station_clean'] == 'ａｂ－１' and rows[12]['indicator_clean'] == 'turbidity',
              'standard: fullwidth station spelling preserved on its own indicator key')
        check(rows[13]['action'] == 'range' and Decimal(rows[13]['clean_value']) == Decimal('98.76'),
              'standard: out-of-range row reported with converted value 98.76')
        check(rows[16]['action'] == 'keep' and rows[17]['action'] == 'duplicate' and Decimal(rows[16]['clean_value']) == 0,
              'standard: dictionary valid-zero kept then equal zero duplicate')
        check(rows[2]['action'] == 'censored' and rows[15]['action'] == 'censored', 'standard: not detected / <DL are censored, not missing')
        check(rows[14]['action'] == 'missing' and rows[19]['action'] == 'missing', 'standard: N/M and NaN are missing')
        # conflicts
        check(audit['conflicts'][0]['rows'] == [9, 10], 'standard: conflict group lists rows 9,10')
        # near duplicate reporting
        check(any(n['station_key'] == 'ab-1' and set(n['station_variants']) == {'AB-1', 'ab-1'} for n in audit['near_duplicate_keys']),
              'standard: near_duplicate_keys records AB-1/ab-1')
        dup = [d for d in audit['duplicates'] if d['station_key'] == 'ab-1' and d['indicator'] == 'lead']
        check(len(dup) == 1 and dup[0]['near_duplicate'] is True and dup[0]['rows'] == [11, 12],
              'standard: duplicates record near_duplicate station group rows 11,12')
        # clean.csv: keep rows only, in row order, >=10 significant digits
        with open(out / 'clean.csv', encoding='utf-8', newline='') as fh:
            clean = list(csv.DictReader(fh))
        check(len(clean) == 11, 'standard: clean.csv has 11 keep rows (got %d)' % len(clean))
        check(list(clean[0].keys()) == ['station', 'indicator', 'value', 'unit'], 'standard: clean.csv columns')
        check([c['station'] for c in clean][:6] == ['0049', '0052', '0053', '0054', '0055', 'AB-1'],
              'standard: clean.csv preserves leading zeros and first kept station spelling')
        check(all(Decimal(c['value']) == 0 or len(Decimal(c['value']).as_tuple().digits) >= 10 for c in clean),
              'standard: clean.csv values carry at least 10 significant digits (zero padded to 9 decimals)')
        check([c['value'] for c in clean if Decimal(c['value']) == 0] == ['0.000000000'], 'standard: zero rendered as 0.000000000')
        check([(c['station'], c['indicator'], Decimal(c['value']), c['unit']) for c in clean] ==
              [(rows[n - 1]['station_clean'], rows[n - 1]['indicator_clean'], Decimal(EXPECTED_KEEP[n][0]), EXPECTED_KEEP[n][1]) for n in sorted(EXPECTED_KEEP)],
              'standard: clean.csv equals the oracle keep rows')
        # result.json contract fields
        for key in ('clean_data', 'audit', 'qc', 'code', 'rules', 'report'):
            check(isinstance(result.get(key), str) and (out / result[key]).is_file(), 'standard: result field %r exists on disk' % key)
        check(result['case_id'] == 'std-001', 'standard: case_id echoed')
        check((out / 'clean.py').read_bytes() == SCRIPT.read_bytes(), 'standard: code copy is byte-identical to scripts/clean.py')
        check(result['status'] == quality['status'] == 'ok' and 'Status: **ok**' in (out / 'report.md').read_text(encoding='utf-8'),
              'standard: status agrees across result.json, quality.json and report.md')
        # quality self-checks
        check(all(quality['checks'].values()), 'standard: quality.checks all true')
        # rules.json
        rules = load(out / 'rules.json')
        check(rules['column_mapping']['station']['binding'] == 'alias' and rules['column_mapping']['value']['header'] == 'value',
              'standard: rules column_mapping recorded')
        check(rules['inputs']['data_sha256'] == sha(inp / 'registry.csv') and rules['inputs']['dictionary_sha256'] == sha(inp / 'units.json'),
              'standard: rules records input sha256 fingerprints')
        check(rules['metrics']['temp']['scale']['K'].get('formula', '').startswith('raw * factor + offset') or
              (rules['metrics']['temp']['scale']['K']['factor'] == 1 and rules['metrics']['temp']['scale']['K']['offset'] == Decimal('-273.15')),
              'standard: K->C factor/offset formula recorded in rules.json')
        check_no_abs_leak(out, tmp, 'standard')
        check(not any(Path(tmp).rglob('__pycache__')), 'standard: no __pycache__ created in input/output trees')
        return digest_dir(out)


def status_of(result, quality):
    return result.get('status') if result.get('status') == quality.get('status') else 'MISMATCH'


def digest_dir(out):
    return {p.relative_to(out).as_posix(): sha(p) for p in sorted(Path(out).rglob('*')) if p.is_file()}


def test_contract_url_and_aliases():
    with tempfile.TemporaryDirectory() as tmp:
        contract = {
            'clean_data': 'clean.csv', 'audit': 'audit.json', 'qc': 'quality.json',
            'code': 'clean.py', 'rules': 'rules.json', 'report': 'report.md',
            'source_url': {'type': 'url', 'value': 'https://example.com/data'},
            'cleaned_table_csv': 'tables/clean_out.csv',
            'data_quality_report': 'qa/qc_report.json',
            'repro_code': {'type': 'file', 'path': 'code/run.py'},
            'schema_version': 2,
            'status': 'ok',
        }
        inp, out = standard_input(tmp, case={'case_id': 'url-case', 'output_contract': contract})
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'contract: URL contract value exits 0 (got %d, stderr=%r)' % (p.returncode, p.stderr[:300]))
        check(not p.stderr.strip(), 'contract: no traceback on stderr (stderr=%r)' % p.stderr[:200])
        result = load(out / 'result.json')
        check(result['status'] == 'partial', 'contract: URL contract value downgrades status to partial (got %r)' % result.get('status'))
        check(result.get('source_url') is None, 'contract: URL field stays null (never treated as a local path)')
        check(any('https://example.com/data' in w and 'URL' in w for w in result['warnings']),
              'contract: warnings explain the URL is data, not a path leak')
        check(result.get('schema_version') == 2, 'contract: literal metadata preserved verbatim')
        check(result.get('cleaned_table_csv') == 'tables/clean_out.csv' and (out / 'tables/clean_out.csv').is_file()
              and sha(out / 'tables/clean_out.csv') == sha(out / 'clean.csv'),
              'contract: undocumented role key cleaned_table_csv mapped and copied identically')
        check((out / 'qa/qc_report.json').is_file() and sha(out / 'qa/qc_report.json') == sha(out / 'quality.json'),
              'contract: undocumented key data_quality_report mapped to quality.json copy')
        check((out / 'code/run.py').is_file() and sha(out / 'code/run.py') == sha(out / 'clean.py'),
              'contract: {"type":"file","path":...} object accepted and copied')
        check(result.get('repro_code') == 'code/run.py', 'contract: object-form field filled with the relative path')
        check(result['status'] == load(out / 'quality.json')['status'], 'contract: quality.json shares partial status')
        check_no_abs_leak(out, tmp, 'contract')


def test_contract_objects_and_absolute():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp)
        out_abs = out.resolve()
        contract = {
            'clean_data': {'type': 'path', 'value': 'nested/out/clean.csv'},
            'audit': str(out_abs / 'evidence' / 'audit.json'),
            'qc': 'qa/qc.json', 'code': 'code/clean.py', 'rules': 'cfg/rules.json',
            'report': 'report.md',
            'result': 'result.json',
            'notes': 'see report.md',
        }
        write(inp / 'case.json', json.dumps({'case_id': 'obj-case', 'output_contract': contract}, ensure_ascii=False))
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'contract-objects: exit 0 (got %d, stderr=%r)' % (p.returncode, p.stderr[:300]))
        result = load(out / 'result.json')
        check(result['status'] == 'ok', 'contract-objects: status ok (path forms normalized, literal note not fatal)')
        check(result['clean_data'] == 'nested/out/clean.csv' and (out / 'nested/out/clean.csv').is_file(), 'contract-objects: {"type":"path"} value honored')
        check(result['audit'] == 'evidence/audit.json' and (out / 'evidence/audit.json').is_file(),
              'contract-objects: absolute path under --out normalized to relative')
        check(result['result'] == 'result.json' and (out / 'result.json').is_file(), 'contract-objects: result key points at result.json')
        check(result.get('notes') == 'see report.md', 'contract-objects: non-path text preserved verbatim')
        check_no_abs_leak(out, tmp, 'contract-objects')


def test_ambiguous_columns():
    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / 'input'
        out = Path(tmp) / 'output'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'ambig-1'}))
        rows = ['code;material;reading_a;reading_b;uom;note']
        for i in range(1, 9):
            rows.append('S%d;lead;%d,5;%d;mg/L;note%d' % (i, i, 100 + i, i))
        write(inp / 'registry.csv', '\n'.join(rows) + '\n')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 2, 'ambiguous: exits 2 (got %d)' % p.returncode)
        check('ERROR:' in p.stderr and 'Traceback' not in p.stderr, 'ambiguous: stderr has ERROR diagnostic, no traceback')
        check((out / 'result.json').is_file(), 'ambiguous: result.json written on hard failure')
        result = load(out / 'result.json')
        check(result['status'] == 'failed', 'ambiguous: result status failed')
        check('--value-col' in result.get('error', '') and 'ambiguous' in result.get('error', ''),
              'ambiguous: error suggests --value-col and names the ambiguity')
        scores = result.get('column_shape_scores') or {}
        check(scores.get('reading_a', {}).get('value_frac') == 1 and scores.get('reading_b', {}).get('value_frac') == 1,
              'ambiguous: per-column value_frac=1 recorded for both high-numeric columns')
        check(scores.get('material', {}).get('metric_frac') == 1 and scores.get('uom', {}).get('unit_frac') == 1,
              'ambiguous: per-column metric/unit fractions recorded')
        check(result['clean_data'] is None and result['audit'] is None and not (out / 'clean.csv').exists(),
              'ambiguous: no output path is declared when nothing was written')
        check(result['case_id'] == 'ambig-1', 'ambiguous: case_id comes from case.json even on failure')
        # explicit --value-col resolves the same table
        out2 = Path(tmp) / 'output2'
        p2 = run_clean(['--input', inp, '--out', out2, '--value-col', 'reading_a'], cwd=tmp)
        check(p2.returncode == 0, 'ambiguous: explicit --value-col succeeds (got %d, stderr=%r)' % (p2.returncode, p2.stderr[:200]))
        r2 = load(out2 / 'result.json')
        check(r2['status'] == 'ok' and load(out2 / 'quality.json')['counts']['keep'] == 8, 'ambiguous: 8 keep rows after explicit binding')
        rules2 = load(out2 / 'rules.json')
        check(rules2['column_mapping']['value']['binding'] == 'override' and rules2['column_mapping']['value']['header'] == 'reading_a',
              'ambiguous: rules records override binding')


def test_determinism(first_digests):
    with tempfile.TemporaryDirectory() as tmp:
        inp, out1 = standard_input(tmp, case={'case_id': 'std-001'})
        out2 = Path(tmp) / 'output_second'
        out3 = Path(tmp) / 'output_third'
        p1 = run_clean(['--input', inp, '--out', out1], cwd=tmp)
        p2 = run_clean(['--input', inp, '--out', out2], cwd=tmp)
        p3 = run_clean(['--input', inp, '--out', out3], cwd=tmp)
        check(p1.returncode == p2.returncode == p3.returncode == 0, 'determinism: three runs exit 0')
        d1, d2, d3 = digest_dir(out1), digest_dir(out2), digest_dir(out3)
        check(d1 == d2 == d3, 'determinism: all deliverable files byte-identical across separate output dirs')
        check(d1 == first_digests, 'determinism: identical to the first standard-scenario run')
        check(set(d1) == {'clean.csv', 'audit.json', 'quality.json', 'rules.json', 'report.md', 'result.json', 'clean.py'},
              'determinism: exact deliverable file set (%r)' % sorted(d1))
        # rerun into the SAME directory must also converge byte-for-byte
        p4 = run_clean(['--input', inp, '--out', out1], cwd=tmp)
        check(p4.returncode == 0 and digest_dir(out1) == d1, 'determinism: rerun into same --out yields identical bytes')


def test_encodings():
    with tempfile.TemporaryDirectory() as tmp:
        # 1. Latin-1 micro sign must not be swallowed by GB18030
        inp = Path(tmp) / 'in1'
        out = Path(tmp) / 'out1'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'enc-latin1'}))
        (inp / 'registry.csv').write_bytes('station;indicator;value;unit\nS1;lead;12,5;µg/L\nS2;lead;3;mg/L\n'.encode('latin-1'))
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'enc-latin1: exit 0')
        audit = load(out / 'audit.json')
        rules = load(out / 'rules.json')
        check(rules['input_parsing']['encoding'] in ('windows-1252', 'latin-1'),
              'enc-latin1: detected as windows-1252/latin-1 (got %r)' % rules['input_parsing']['encoding'])
        check([r['action'] for r in audit['rows']] == ['keep', 'keep'], 'enc-latin1: both rows valid, no mojibake unit')
        check(Decimal(audit['rows'][0]['clean_value']) == Decimal('12.5') * Decimal('0.001'), 'enc-latin1: 12,5 ug/L -> 0.0125 mg/L')
        # 2. genuine GBK table stays GB18030
        inp = Path(tmp) / 'in2'
        out = Path(tmp) / 'out2'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'enc-gbk'}))
        (inp / 'registry.csv').write_bytes('站号;指标;数值;单位\nS1;lead;未检出;mg/L\nS2;lead;5;mg/L\n'.encode('gbk'))
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        audit = load(out / 'audit.json')
        rules = load(out / 'rules.json')
        check(p.returncode == 0 and rules['input_parsing']['encoding'] == 'gb18030', 'enc-gbk: detected as gb18030')
        check(audit['rows'][0]['action'] == 'censored' and audit['rows'][0]['raw']['数值'] == '未检出' and audit['rows'][1]['action'] == 'keep',
              'enc-gbk: Chinese header/cells decoded, 未检出 censored')
        # 3. UTF-16 with BOM
        inp = Path(tmp) / 'in3'
        out = Path(tmp) / 'out3'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        (inp / 'registry.csv').write_bytes('station;indicator;value;unit\nS1;lead;5;mg/L\nS2;lead;<DL;mg/L\n'.encode('utf-16'))
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        audit = load(out / 'audit.json')
        check(p.returncode == 0 and [r['action'] for r in audit['rows']] == ['keep', 'censored'], 'enc-utf16: BOM file decoded, keep + censored')
        # 4. binary file rejected with structured failure
        inp = Path(tmp) / 'in4'
        out = Path(tmp) / 'out4'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        (inp / 'registry.csv').write_bytes(b'\x00\x01\x02\x03binary\x00data')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        result = load(out / 'result.json')
        check(p.returncode == 2 and result['status'] == 'failed' and 'NUL' in result['error'],
              'enc-binary: NUL bytes rejected honestly (exit 2, error=%r)' % result.get('error', '')[:120])


def test_precision_and_dictionary_tolerance():
    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / 'input'
        out = Path(tmp) / 'output'
        inp.mkdir()
        units = {
            'codes': {'missing': ['NA', 'N/M'], 'censored': ['<DL', 'ND'], 'zero': ['Z']},
            'metrics': [
                {'name': 'lead', 'unit': 'mg/L', 'scale': {'mg/L': 1}, 'max': 50},
                {'name': 'dose', 'canonical_unit': 'u', 'units': [{'unit': 'u', 'factor': 1}, {'unit': 'ku', 'factor': '1000'}], 'inclusive': {'min': 0, 'max': '1e40'}},
                {'name': 'ph', 'canonical': 'pH', 'inclusive': [0, 14]},
            ],
        }
        case = {'case_id': 'dict-tol', 'dictionary': units}
        write(inp / 'case.json', json.dumps(case, ensure_ascii=False))
        rows = [
            'station,indicator,value,unit',
            'S1,lead,NA,mg/L',                     # missing (class list)
            'S2,lead,ND,mg/L',                     # censored (class list)
            'S3,lead,Z,mg/L',                      # zero -> keep
            'S4,lead,60,mg/L',                     # range (max only)
            'S5,lead,5,mg/L',                      # keep
            'S6,dose,1234567890123456789012345678901,u',   # 31-digit exact keep
            'S7,dose,1.5,ku',                      # 1500 u keep
            'S8,ph,7.2,pH',                        # metric without scale -> identity keep
        ]
        write(inp / 'registry.csv', '\n'.join(rows) + '\n')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'dict-tol: exit 0 (stderr=%r)' % p.stderr[:250])
        audit = load(out / 'audit.json')
        acts = [r['action'] for r in audit['rows']]
        check(acts == ['missing', 'censored', 'keep', 'range', 'keep', 'keep', 'keep', 'keep'],
              'dict-tol: class-list codes, max-only range, list metrics all applied: %r' % acts)
        check(audit['rows'][5]['clean_value'] == '1234567890123456789012345678901',
              'dict-tol: 31-digit value preserved exactly (got %r)' % audit['rows'][5].get('clean_value'))
        check(Decimal(audit['rows'][6]['clean_value']) == Decimal('1500'), 'dict-tol: string factor on list scale entry applied')
        check(Decimal(audit['rows'][7]['clean_value']) == Decimal('7.2') and audit['rows'][7]['clean_unit'] == 'pH',
              'dict-tol: metric without scale defaults to canonical identity')
        result = load(out / 'result.json')
        rules = load(out / 'rules.json')
        check(result['status'] == 'ok', 'dict-tol: status ok (no unmapped codes)')
        check(result['inputs']['dictionary_file'] == 'case.json#dictionary', 'dict-tol: embedded dictionary recorded as case.json#dictionary')
        check(rules['metrics']['lead']['inclusive'] == [None, 50], 'dict-tol: max-only range recorded as [null, 50] (got %r)' % (rules['metrics']['lead']['inclusive'],))


def test_failures_and_sqlite():
    with tempfile.TemporaryDirectory() as tmp:
        # bad dictionary JSON keeps its diagnostic
        inp = Path(tmp) / 'bad1'
        out = Path(tmp) / 'outbad1'
        inp.mkdir()
        write(inp / 'units.json', '{not json')
        write(inp / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        result = load(out / 'result.json')
        check(p.returncode == 2 and result['status'] == 'failed' and 'invalid JSON' in result['error'],
              'fail-baddict: exit 2 with invalid JSON diagnosis')
        check(all(result.get(k) is None for k in ('clean_data', 'audit', 'qc', 'code', 'rules', 'report')),
              'fail-baddict: contract fields null when nothing was written')
        # missing input path
        out = Path(tmp) / 'outbad2'
        p = run_clean(['--input', Path(tmp) / 'does-not-exist', '--out', out], cwd=tmp)
        result = load(out / 'result.json')
        check(p.returncode == 2 and result['status'] == 'failed' and 'input path not found' in result['error'],
              'fail-missing: exit 2 with input path not found')
        # all rows invalid -> partial, exit 0
        inp = Path(tmp) / 'allinv'
        out = Path(tmp) / 'outallinv'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'all-invalid'}))
        write(inp / 'registry.csv', 'station,indicator,value,unit\nS1,lead,oops,mg/L\nS2,unknownmetric,5,mg/L\n')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        result = load(out / 'result.json')
        quality = load(out / 'quality.json')
        check(p.returncode == 0 and result['status'] == 'partial' and quality['counts']['invalid'] == 2 and quality['counts']['keep'] == 0,
              'all-invalid: exit 0, status partial, counts invalid=2 keep=0')
        check((out / 'clean.csv').read_text(encoding='utf-8').strip() == 'station,indicator,value,unit', 'all-invalid: clean.csv header only')
        # colliding contract paths -> exit 2 failed
        inp = Path(tmp) / 'collide'
        out = Path(tmp) / 'outcollide'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'collide-1', 'output_contract': {'clean_data': 'x.csv', 'audit': 'x.csv'}}))
        write(inp / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        result = load(out / 'result.json')
        check(p.returncode == 2 and result['status'] == 'failed' and 'collide' in result['error'] and result['case_id'] == 'collide-1',
              'fail-collide: exit 2, failed result with case_id from case.json')
        # sqlite: read-only, multi-table merge, cross-table duplicate + conflict
        inp = Path(tmp) / 'sq'
        out = Path(tmp) / 'outsq'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'case.json', json.dumps({'case_id': 'sqlite-1'}))
        db = inp / 'lab.sqlite'
        con = sqlite3.connect(str(db))
        con.execute('CREATE TABLE t1 (station TEXT, indicator TEXT, value TEXT, unit TEXT)')
        con.execute('CREATE TABLE t2 (station TEXT, indicator TEXT, value TEXT, unit TEXT)')
        con.executemany('INSERT INTO t1 VALUES (?,?,?,?)', [('S1', 'lead', '5', 'mg/L'), ('S2', 'lead', '7', 'mg/L')])
        con.executemany('INSERT INTO t2 VALUES (?,?,?,?)', [('s1', 'lead', '5000', 'µg/L'), ('S2', 'lead', '8', 'mg/L'), ('S3', 'lead', '1', 'mg/L')])
        con.commit()
        con.close()
        before = sha(db)
        p = run_clean(['--input', db, '--table', 't1,t2', '--out', out], cwd=tmp)
        after = sha(db)
        check(p.returncode == 0 and before == after, 'sqlite: exit 0 and database sha256 unchanged (read-only)')
        audit = load(out / 'audit.json')
        acts = [r['action'] for r in audit['rows']]
        check(acts == ['keep', 'conflict', 'duplicate', 'conflict', 'keep'], 'sqlite: cross-table duplicate/conflict actions %r' % acts)
        check([r.get('source_table') for r in audit['rows']] == ['t1', 't1', 't2', 't2', 't2'], 'sqlite: source_table recorded per row')
        rules = load(out / 'rules.json')
        check(rules['inputs'].get('sqlite_read_only_verified') is True and rules['inputs']['sqlite_tables'] == ['t1', 't2'],
              'sqlite: read-only verification and table list recorded')


def test_multi_file_and_success_status():
    with tempfile.TemporaryDirectory() as tmp:
        inp = Path(tmp) / 'input'
        out = Path(tmp) / 'output'
        inp.mkdir()
        write(inp / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp / 'task.md', '# workorder\nsuccess_status: complete\n')
        write(inp / 'case.json', json.dumps({'case_id': 'multi-1'}))
        write(inp / 'a.csv', 'station,indicator,value,unit,note\nS1,lead,5,mg/L,a\nS2,lead,7,mg/L,b\nS3,lead,1,mg/L,x\nS3,lead,2,mg/L,y\n')
        write(inp / 'b.csv', 'note,unit,station,value,indicator\nc,mg/L,S1,5,lead\nd,mg/L,S2,8,lead\n')
        p = run_clean(['--input', inp / 'a.csv', '--input', inp / 'b.csv', '--out', out, '--keep-extra-cols'], cwd=tmp)
        check(p.returncode == 0, 'multi: exit 0 (stderr=%r)' % p.stderr[:200])
        audit = load(out / 'audit.json')
        acts = [r['action'] for r in audit['rows']]
        check(acts == ['keep', 'conflict', 'conflict', 'conflict', 'duplicate', 'conflict'],
              'multi: cross-file dedup/conflict with reordered columns %r' % acts)
        check([r['source_file'] for r in audit['rows']] == ['a.csv', 'a.csv', 'a.csv', 'a.csv', 'b.csv', 'b.csv'],
              'multi: source_file recorded per row')
        check([r.get('extras') for r in audit['rows']] == [['a'], ['b'], ['x'], ['y'], ['c'], ['d']],
              'multi: --keep-extra-cols realigns and carries the extra column')
        with open(out / 'clean.csv', encoding='utf-8', newline='') as fh:
            clean = list(csv.DictReader(fh))
        check(list(clean[0].keys()) == ['station', 'indicator', 'value', 'unit', 'note'] and len(clean) == 1,
              'multi: clean.csv includes extra column and one keep row')
        result = load(out / 'result.json')
        quality = load(out / 'quality.json')
        check(result['status'] == 'complete' and quality['status'] == 'complete' and 'Status: **complete**' in (out / 'report.md').read_text(encoding='utf-8'),
              'multi: task.md success_status: complete propagated to result/quality/report')


def main():
    before = snapshot_tree(SKILL_DIR)
    check(not any('__pycache__' in k or k.endswith('.pyc') for k in before), 'skill: no __pycache__/.pyc present before tests')
    digs = test_standard()
    test_contract_url_and_aliases()
    test_contract_objects_and_absolute()
    test_ambiguous_columns()
    test_determinism(digs)
    test_encodings()
    test_precision_and_dictionary_tolerance()
    test_failures_and_sqlite()
    test_multi_file_and_success_status()
    after = snapshot_tree(SKILL_DIR)
    check(before == after, 'skill: directory content and hashes unchanged by every run (zero writes)')
    check(not any('__pycache__' in k or k.endswith('.pyc') for k in after), 'skill: no __pycache__/.pyc created')
    print('selftest: %d checks passed, %d failed' % (len(PASSES), len(FAILURES)))
    if FAILURES:
        for f in FAILURES:
            print('  FAILED: %s' % f)
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
