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
        for key in ('clean_data', 'audit', 'qc', 'quality_report', 'change_log', 'field_issues', 'code', 'rules', 'report'):
            check(isinstance(result.get(key), str) and (out / result[key]).is_file(), 'standard: result field %r exists on disk' % key)
        check(result['case_id'] == 'std-001', 'standard: case_id echoed')
        check(result.get('stage') == 'complete', 'standard: result.json stage is complete')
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


def read_csv_with_header(path):
    with open(path, encoding='utf-8', newline='') as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def test_audit_trio_and_manual_review():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp, case={'case_id': 'audit-001'})
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 0, 'audit-trio: exit 0 (got %d, stderr=%r)' % (p.returncode, p.stderr[:200]))
        audit = load(out / 'audit.json')
        quality = load(out / 'quality.json')
        result = load(out / 'result.json')
        qr = load(out / 'quality_report.json')
        rows = audit['rows']
        cl_header, cl = read_csv_with_header(out / 'change_log.csv')
        fi_header, fi = read_csv_with_header(out / 'field_issues.csv')
        check(cl_header == ['row', 'column', 'old_value', 'new_value', 'rule_id', 'action'],
              'audit-trio: change_log.csv header (%r)' % (cl_header,))
        check(fi_header == ['field', 'issue', 'count', 'row_fraction', 'example_rows', 'rule_id'],
              'audit-trio: field_issues.csv header (%r)' % (fi_header,))
        # cell-level change log: station trim, value conversion, unit conversion, exclusion rows
        check(any(e['row'] == '1' and e['column'] == 'station' and e['old_value'] == ' 0049 ' and e['new_value'] == '0049'
                  and e['rule_id'] == 'normalize.station_trim' and e['action'] == 'keep' for e in cl),
              'audit-trio: change_log records station trim row 1 with rule id')
        row6_val = rows[5]['clean_value']
        check(any(e['row'] == '6' and e['column'] == 'value' and e['old_value'] == '284,15' and e['new_value'] == row6_val
                  and e['rule_id'] == 'convert.value' for e in cl),
              'audit-trio: change_log records K->C value conversion for row 6')
        check(any(e['row'] == '6' and e['column'] == 'unit' and e['old_value'] == 'K' and e['new_value'] == 'C'
                  and e['rule_id'] == 'convert.unit' for e in cl),
              'audit-trio: change_log records unit conversion K->C for row 6')
        nonkeep = sorted(r['row'] for r in rows if r['action'] != 'keep')
        excl = sorted(int(e['row']) for e in cl if e['rule_id'].startswith('exclude.'))
        check(excl == nonkeep and len(excl) == 13,
              'audit-trio: every non-keep row has an exclusion entry in change_log (%d vs %d)' % (len(excl), len(nonkeep)))
        check(all(e['rule_id'] for e in cl), 'audit-trio: every change_log row carries a rule id')
        check(all(e['action'] in ACTIONS for e in cl), 'audit-trio: change_log action vocabulary is the 7-action set')
        # field-level issue counts
        fi_map = {(r['field'], r['issue']): r for r in fi}
        expected_issue = {('value', 'missing'): 2, ('value', 'censored'): 2, ('value', 'unparsable'): 1,
                          ('value', 'manual_review'): 1, ('value', 'out_of_range'): 1, ('value', 'duplicate'): 4,
                          ('value', 'conflict'): 2, ('station', 'trimmed'): 1, ('station', 'near_duplicate_variant'): 2,
                          ('unit', 'converted'): 8, ('row', 'kept_in_clean'): 11, ('row', 'excluded_from_clean'): 13}
        for key, exp in expected_issue.items():
            got = int(fi_map.get(key, {}).get('count', -1))
            check(got == exp, 'audit-trio: field_issues %s/%s count %d == %d' % (key[0], key[1], exp, got))
        check(('value', 'dictionary_unmapped_code') in fi_map and int(fi_map[('value', 'dictionary_unmapped_code')]['count']) == 0,
              'audit-trio: zero-count issues are listed (dictionary_unmapped_code)')
        check(fi_map[('row', 'kept_in_clean')]['row_fraction'] == '0.4583',
              'audit-trio: field_issues row_fraction is computed against total rows (%r)' % fi_map[('row', 'kept_in_clean')]['row_fraction'])
        check(fi_map[('value', 'manual_review')]['example_rows'] == '19', 'audit-trio: manual_review example row is 19')
        # single-source quality_report recomputed from the written clean.csv / audit rows
        check(qr['counts'] == quality['counts'], 'audit-trio: quality_report counts equal quality.json counts')
        check(qr['recomputed']['total_rows'] == 24 and qr['recomputed']['retained_keep_rows'] == 11
              and qr['recomputed']['excluded_rows'] == 13,
              'audit-trio: quality_report recomputes total/keep/excluded rows from outputs')
        check(qr['recomputed']['per_metric_keep_rows'] == {'cond': 1, 'lead': 6, 'temp': 2, 'turbidity': 2},
              'audit-trio: quality_report recomputes per-metric keep rows from clean.csv (%r)' % qr['recomputed'].get('per_metric_keep_rows'))
        check(len(qr['assertions']) == 8 and all(a['passed'] for a in qr['assertions']) and all(qr['checks'].values()),
              'audit-trio: quality_report has 8 explicit assertions, all passed')
        check(sum(qr['rules_hit'].values()) == 24 and qr['rules_hit'].get('keep.first') == 11
              and qr['rules_hit'].get('range.closed') == 1 and qr['rules_hit'].get('duplicate') == 4,
              'audit-trio: rules_hit sums to total rows and keeps the per-rule hits (%r)' % qr['rules_hit'])
        check(qr['change_log_rows'] == len(cl) and qr['recomputed']['change_log_rows'] == len(cl)
              and qr['field_issue_rows'] == len(fi) and qr['recomputed']['manual_review_rows'] == 1,
              'audit-trio: quality_report counts its change_log/field_issues/manual_review rows')
        check(qr['manifest']['script_sha256'] == sha(SCRIPT) and qr['manifest']['data_sha256'] == sha(inp / 'registry.csv')
              and qr['manifest']['dictionary_sha256'] == sha(inp / 'units.json') and qr['manifest']['version'] == '3.4.0',
              'audit-trio: manifest records script/input SHA-256 and version')
        check(qr['manifest']['deterministic'] is True and qr['manifest']['random_seed'] is None,
              'audit-trio: manifest declares deterministic run with no random seed')
        check(qr['files']['change_log'] == result['change_log'] and qr['files']['quality_report'] == result['quality_report']
              and qr['files']['result'] == 'result.json',
              'audit-trio: quality_report file map matches result.json role fields')
        # manual review: row 19 ('???') listed, row 23 ('bad', explicit invalid token) not listed
        mr = result.get('manual_review') or []
        check(len(mr) == 1 and mr[0]['row'] == 19 and mr[0]['column'] == 'value' and mr[0]['raw_value'] == '???',
              'manual-review: unexplained token ??? is listed (got %r)' % mr)
        check(rows[18].get('needs_review') is True and not rows[22].get('needs_review'),
              'manual-review: needs_review marks row 19 but not the explicit invalid token row 23')
        check(audit.get('manual_review') == mr and qr.get('manual_review') == mr,
              'manual-review: same list appears in audit.json and quality_report.json')
        check(any(m['reason'].count('original value preserved') for m in mr),
              'manual-review: entry states the original value is preserved and the row excluded')
        check(not any(c['station'] == '0065' for c in read_csv_with_header(out / 'clean.csv')[1]),
              'manual-review: row 19 stays out of clean.csv')
        # unknown unit / metric / token are all routed to manual_review
        inp2 = Path(tmp) / 'mrinput'
        out2 = Path(tmp) / 'mroutput'
        inp2.mkdir()
        write(inp2 / 'units.json', json.dumps({'metrics': {'lead': {'canonical': 'mg/L', 'scale': {'mg/L': 1}, 'inclusive': [0, 50]}}}))
        write(inp2 / 'case.json', json.dumps({'case_id': 'mr-002'}))
        write(inp2 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\nS2,lead,5,Bq\nS3,zinc,5,mg/L\nS4,lead,trace,mg/L\n')
        p2 = run_clean(['--input', inp2, '--out', out2], cwd=tmp)
        r2 = load(out2 / 'result.json')
        a2 = load(out2 / 'audit.json')
        mr2 = r2.get('manual_review') or []
        check(p2.returncode == 0 and [(x['row'], x['column'], x['raw_value']) for x in mr2] ==
              [(2, 'unit', 'Bq'), (3, 'indicator', 'zinc'), (4, 'value', 'trace')],
              'manual-review: unknown unit, unknown metric and unexplained token each listed (got %r)' % [(x['row'], x['column']) for x in mr2])
        check([r['action'] for r in a2['rows']] == ['keep', 'invalid', 'invalid', 'invalid']
              and [r['rule_id'] for r in a2['rows']] == ['keep.first', 'invalid.unit', 'invalid.metric', 'invalid.value'],
              'manual-review: unknown unit/metric/token stay action invalid with rule ids')
        check(a2['rows'][1]['raw']['unit'] == 'Bq' and a2['rows'][2]['raw']['indicator'] == 'zinc'
              and a2['rows'][3]['raw']['value'] == 'trace',
              'manual-review: original raw cells are preserved verbatim')
        check(len(read_csv_with_header(out2 / 'clean.csv')[1]) == 1,
              'manual-review: only the valid row enters clean.csv')
        _, fi2 = read_csv_with_header(out2 / 'field_issues.csv')
        fi2_map = {(r['field'], r['issue']): int(r['count']) for r in fi2}
        check(fi2_map.get(('unit', 'unknown_unit')) == 1 and fi2_map.get(('indicator', 'unknown_metric')) == 1
              and fi2_map.get(('value', 'unparsable')) == 1 and fi2_map.get(('value', 'manual_review')) == 3,
              'manual-review: field_issues counts unknown unit/metric/unparsable/manual_review (%r)' % fi2_map)
        # unmapped dictionary code label
        inp3 = Path(tmp) / 'unmapped'
        out3 = Path(tmp) / 'unmappedout'
        inp3.mkdir()
        write(inp3 / 'units.json', json.dumps({'codes': {'MYSTERY': 'some unmapped wording'},
                                               'metrics': {'lead': {'canonical': 'mg/L', 'scale': {'mg/L': 1}}}}))
        write(inp3 / 'case.json', json.dumps({'case_id': 'unmapped-1'}))
        write(inp3 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,MYSTERY,mg/L\n')
        p3 = run_clean(['--input', inp3, '--out', out3], cwd=tmp)
        r3 = load(out3 / 'result.json')
        a3 = load(out3 / 'audit.json')
        mr3 = r3.get('manual_review') or []
        check(p3.returncode == 0 and r3['status'] == 'partial' and a3['rows'][0]['action'] == 'invalid',
              'manual-review: unmapped dictionary code keeps partial status and invalid action')
        check(len(mr3) == 1 and mr3[0]['rule_id'] == 'code.dictionary.unmapped' and mr3[0]['raw_value'] == 'MYSTERY',
              'manual-review: unmapped dictionary code listed with rule code.dictionary.unmapped')
        check(r3.get('unmapped_codes') and a3['rows'][0].get('unmapped_code') is True,
              'manual-review: unmapped code is flagged both at dictionary level and on the row')
        check((out3 / 'clean.csv').is_file() and read_csv_with_header(out3 / 'clean.csv')[1] == [],
              'manual-review: unmapped-code row is excluded from clean.csv (header only)')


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
        check(set(d1) == {'clean.csv', 'audit.json', 'quality.json', 'quality_report.json', 'change_log.csv',
                          'field_issues.csv', 'rules.json', 'report.md', 'result.json', 'clean.py'},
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


def test_verify_replay():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp, case={'case_id': 'verify-1'})
        p0 = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p0.returncode == 0, 'verify: baseline run exits 0')
        before = digest_dir(out)
        p1 = run_clean(['--input', inp, '--out', out, '--verify'], cwd=tmp)
        check(p1.returncode == 0 and 'VERIFY OK' in p1.stdout,
              'verify: clean replay exits 0 and prints VERIFY OK (got %d, out=%r, err=%r)' % (p1.returncode, p1.stdout[:120], p1.stderr[:200]))
        check(digest_dir(out) == before, 'verify: a successful verify leaves --out byte-identical')
        check(not p1.stderr.strip(), 'verify: no stderr noise on success (stderr=%r)' % p1.stderr[:160])
        # tamper with the primary cleaned table -> replay mismatch must rewrite status failed
        clean_text = (out / 'clean.csv').read_text(encoding='utf-8')
        tampered = clean_text.replace('4.000000000', '5.000000000', 1)
        check(tampered != clean_text, 'verify: test setup changed one value in clean.csv')
        write(out / 'clean.csv', tampered)
        p2 = run_clean(['--input', inp, '--out', out, '--verify'], cwd=tmp)
        check(p2.returncode == 2, 'verify: tampered clean.csv makes verify exit 2 (got %d)' % p2.returncode)
        check('sha256 differs: clean.csv' in p2.stderr and 'ERROR:' in p2.stderr,
              'verify: stderr names the mismatching file (stderr=%r)' % p2.stderr[:250])
        r2 = load(out / 'result.json')
        check(r2['status'] == 'failed' and r2.get('stage') == 'verify',
              'verify: result.json is rewritten to status failed / stage verify (got %r/%r)' % (r2.get('status'), r2.get('stage')))
        check(isinstance(r2.get('verify'), dict) and r2['verify'].get('passed') is False
              and any('clean.csv' in m for m in r2['verify'].get('mismatches', [])),
              'verify: verify.mismatches names clean.csv')
        check(bool(r2.get('verify_error')) and any('clean.csv' in m for m in r2['verify_error']),
              'verify: verify_error carries the mismatch list')
        check(len(r2.get('verify', {}).get('checked_files', [])) >= 9,
              'verify: checked_files lists the replayed deliverables')
        # verifying a directory that never produced anything exits 1 (nothing produced)
        out_empty = Path(tmp) / 'emptyout'
        out_empty.mkdir()
        p3 = run_clean(['--input', inp, '--out', out_empty, '--verify'], cwd=tmp)
        check(p3.returncode == 1, 'verify: empty --out exits 1 (nothing produced, got %d)' % p3.returncode)
        r3 = load(out_empty / 'result.json')
        check(r3['status'] == 'failed' and r3.get('stage') == 'verify' and 'no prior result.json' in r3.get('error', ''),
              'verify: empty --out still gets a structured failed result.json')
        # absolute contract path under --out is normalized for replay and still verifies
        inp4, out4 = standard_input(Path(tmp) / 'abs_case')
        out4_abs = out4.resolve()
        write(inp4 / 'case.json', json.dumps({'case_id': 'verify-abs',
                                              'output_contract': {'clean_data': str(out4_abs / 'nested' / 'clean.csv'),
                                                                  'audit': 'audit.json'}}))
        p4 = run_clean(['--input', inp4, '--out', out4], cwd=tmp)
        check(p4.returncode == 0 and load(out4 / 'result.json')['clean_data'] == 'nested/clean.csv',
              'verify: absolute contract path normalized on the first run')
        p5 = run_clean(['--input', inp4, '--out', out4, '--verify'], cwd=tmp)
        check(p5.returncode == 0 and 'VERIFY OK' in p5.stdout,
              'verify: absolute-contract output replays cleanly (got %d, err=%r)' % (p5.returncode, p5.stderr[:200]))


def test_required_contract_keys_and_aliases():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp)
        write(inp / 'case.json', json.dumps({'case_id': 'req-1', 'output_contract': {
            'clean_data': 'clean.csv', 'obscure_output': 'blobs/x.bin', 'required_keys': ['obscure_output']}}))
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        r = load(out / 'result.json')
        check(p.returncode == 2, 'required: unmapped required key exits 2 (got %d)' % p.returncode)
        check(r['status'] == 'failed' and 'required' in r.get('error', '') and 'obscure_output' in r.get('error', ''),
              'required: failed result names the unmapped required key (%r)' % r.get('error', '')[:200])
        check(r.get('clean_data') is None and not (out / 'clean.csv').exists(),
              'required: required failure does not claim files that were not written')
        # per-entry required flag on a resolvable documented role alias
        inp2 = Path(tmp) / 'in2'
        out2 = Path(tmp) / 'out2'
        out_plain = Path(tmp) / 'out_plain'
        inp2.mkdir()
        write(inp2 / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp2 / 'case.json', json.dumps({'case_id': 'req-2', 'output_contract': {
            'change_log': {'path': 'logs/change_log.csv', 'required': True},
            'quality_report': {'path': 'qa/quality_report.json', 'required': True}}}))
        write(inp2 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p2 = run_clean(['--input', inp2, '--out', out2], cwd=tmp)
        r2 = load(out2 / 'result.json')
        check(p2.returncode == 0 and r2['status'] == 'ok',
              'required: resolvable required alias keys succeed (got %d, err=%r)' % (p2.returncode, p2.stderr[:200]))
        check(r2.get('change_log') == 'logs/change_log.csv' and r2.get('quality_report') == 'qa/quality_report.json'
              and (out2 / 'logs/change_log.csv').is_file() and (out2 / 'qa/quality_report.json').is_file(),
              'required: alias contract paths are materialized and reported in result.json')
        inp_plain = Path(tmp) / 'in_plain'
        inp_plain.mkdir()
        write(inp_plain / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp_plain / 'case.json', json.dumps({'case_id': 'req-2'}))
        write(inp_plain / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p_plain = run_clean(['--input', inp_plain, '--out', out_plain], cwd=tmp)
        q2 = load(out2 / 'qa/quality_report.json')
        q_plain = load(out_plain / 'quality_report.json')
        q2_files = q2.pop('files')
        q_plain_files = q_plain.pop('files')
        check(p_plain.returncode == 0 and sha(out2 / 'logs/change_log.csv') == sha(out_plain / 'change_log.csv')
              and q2 == q_plain and q2_files.get('change_log') == 'logs/change_log.csv'
              and q2_files.get('quality_report') == 'qa/quality_report.json'
              and q_plain_files.get('change_log') == 'change_log.csv',
              'required: alias change_log byte-identical; quality_report identical except its own file map')
        # required_keys pointing at documented defaults
        inp3 = Path(tmp) / 'in3'
        out3 = Path(tmp) / 'out3'
        inp3.mkdir()
        write(inp3 / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp3 / 'case.json', json.dumps({'case_id': 'req-3', 'required_keys': ['clean_data', 'audit'],
                                              'required_output_keys': ['clean_data', 'audit', 'quality_report']}))
        write(inp3 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p3 = run_clean(['--input', inp3, '--out', out3], cwd=tmp)
        r3 = load(out3 / 'result.json')
        check(p3.returncode == 0 and r3['status'] == 'ok' and r3['clean_data'] == 'clean.csv'
              and r3['audit'] == 'audit.json' and r3['quality_report'] == 'quality_report.json',
              'required: required_output_keys on documented defaults succeeds')
        # a required key with a literal (non-path) value cannot be materialized
        inp4 = Path(tmp) / 'in4'
        out4 = Path(tmp) / 'out4'
        inp4.mkdir()
        write(inp4 / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp4 / 'case.json', json.dumps({'case_id': 'req-4', 'output_contract': {'notes': 'hello', 'required': ['notes']}}))
        write(inp4 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p4 = run_clean(['--input', inp4, '--out', out4], cwd=tmp)
        r4 = load(out4 / 'result.json')
        check(p4.returncode == 2 and r4['status'] == 'failed' and 'notes' in r4.get('error', ''),
              'required: required literal key exits 2 and names the key')
        # url required key also fails honestly
        inp5 = Path(tmp) / 'in5'
        out5 = Path(tmp) / 'out5'
        inp5.mkdir()
        write(inp5 / 'units.json', json.dumps(STANDARD_UNITS, ensure_ascii=False))
        write(inp5 / 'case.json', json.dumps({'case_id': 'req-5', 'output_contract': {
            'source_url': {'type': 'url', 'value': 'https://example.com/x.csv'}, 'required_keys': ['source_url']}}))
        write(inp5 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p5 = run_clean(['--input', inp5, '--out', out5], cwd=tmp)
        r5 = load(out5 / 'result.json')
        check(p5.returncode == 2 and r5['status'] == 'failed' and 'source_url' in r5.get('error', ''),
              'required: a required URL key exits 2 instead of silently staying null')


def test_failure_paths_extended():
    with tempfile.TemporaryDirectory() as tmp:
        inp, out = standard_input(tmp, case={'case_id': 'blocked-1', 'output_contract': {'clean_data': 'blocked'}})
        out.mkdir(parents=True, exist_ok=True)
        (out / 'blocked').mkdir()
        p = run_clean(['--input', inp, '--out', out], cwd=tmp)
        check(p.returncode == 2 and 'Traceback' not in p.stderr and 'ERROR:' in p.stderr,
              'failure-ext: blocked output path exits 2 with structured diagnostic, no traceback')
        r = load(out / 'result.json')
        check(r['status'] == 'failed' and r.get('stage') == 'failed',
              'failure-ext: early partial skeleton is replaced by failed/failed (got %r/%r)' % (r.get('status'), r.get('stage')))
        check(r.get('clean_data') is None, 'failure-ext: blocked clean_data field is null (not written)')
        raw_result = (out / 'result.json').read_text(encoding='utf-8')
        check(str(tmp) not in raw_result and str(tmp) not in p.stderr,
              'failure-ext: unexpected OSError message is sanitized (no local absolute --out path)')
        # a hard failure after the skeleton still leaves exactly one readable result.json
        inp2 = Path(tmp) / 'bad'
        out2 = Path(tmp) / 'badout'
        inp2.mkdir()
        write(inp2 / 'units.json', '{broken json')
        write(inp2 / 'case.json', json.dumps({'case_id': 'skeleton-1'}))
        write(inp2 / 'registry.csv', 'station,indicator,value,unit\nS1,lead,5,mg/L\n')
        p2 = run_clean(['--input', inp2, '--out', out2], cwd=tmp)
        r2 = load(out2 / 'result.json')
        check(p2.returncode == 2 and r2['status'] == 'failed' and r2.get('stage') == 'failed'
              and 'invalid JSON' in r2.get('error', ''),
              'failure-ext: hard failure overwrites the partial skeleton with failed/failed + diagnosis')
        check(not (out2 / 'clean.csv').exists() and r2.get('clean_data') is None,
              'failure-ext: no partial output is claimed after an early hard failure')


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
    test_audit_trio_and_manual_review()
    test_verify_replay()
    test_required_contract_keys_and_aliases()
    test_failure_paths_extended()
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
