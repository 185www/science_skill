#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deck_check.py - action-title / ghost-deck check (pure standard library).

A slide title should carry the page's claim (a full sentence with a verb or a
reported value), not a topic label such as "Methods", "Results" or "Limitations".
Ghost-deck test: read ONLY the title sequence and see whether it still tells the
story.  The check is heuristic and is reported as a structured record; it never
rewrites a title and never invents a claim.
"""
import re
import sys

sys.dont_write_bytecode = True

TOPIC_LABELS = {
    'introduction', 'background', 'methods', 'method', 'methodology', 'materials and methods',
    'materials & methods', 'results', 'result', 'findings', 'discussion', 'results and discussion',
    'conclusion', 'conclusions', 'limitation', 'limitations', 'scope', 'scope and limits',
    'outline', 'overview', 'summary', 'aim', 'aims', 'objective', 'objectives',
    'research question', 'study design', 'references', 'acknowledgements', 'acknowledgments',
    'supplementary', 'supplementary material', 'supplementary materials', 'keywords',
    '引言', '研究背景', '背景', '研究问题', '方法', '实验方法', '材料与方法', '结果', '讨论',
    '结论', '局限性', '局限', '总结', '概要', '目录', '参考文献', '致谢', '补充材料',
}

_CLAIM_VERBS = (
    r'\b(?:is|are|was|were|be|been|being|has|have|had|shows?|shown|reached|reaches|increased?|'
    r'increases?|decreased?|decreases?|improved?|improves?|reduced?|reduces?|remains?|requires?|'
    r'covers?|covered|tested|measured|used|uses|found|finds|reports?|reported|compared?|'
    r'outperforms?|exceeds?|limits?|limited|affects?|depends?|provides?|gives?|yields?|'
    r'keeps?|kept|supports?|bounded|no\s+more\s+than)\b'
)
_CJK_CLAIM = r'(?:表明|显示|达到|提升|提高|降低|减少|覆盖|测试|测量|采用|使用|未|仅|为|是|有|无|较|比|可|需|应|使|导致|说明)'
_LABEL_RE = re.compile(r'^(?P<kind>table|tab\.?|figure|fig\.?|scheme|equation|eq\.?|表|图)'
                       r'\s*(?P<num>S?\d+)(?:\s*[:：.\-–—]\s*|\s+)?(?P<rest>.*)$', re.I)
_PREFIX_RE = re.compile(r'^(?P<head>[^:：]{1,40}?)\s*[:：]\s*(?P<rest>.+)$')


def _norm(s):
    return re.sub(r'\s+', ' ', str(s or '')).strip()


def classify_title(title, role=''):
    """-> {'kind': ..., 'action_title': bool, 'reason': ...}.

    kinds: 'empty', 'topic' (pure topic label), 'topic_prefixed'
    ('Methods: ...' - a topic label with detail, still not a claim),
    'evidence_label' ('Table 1: ...' / '图 1 ...' - evidence pages keep the
    printed label + caption), 'action' (a claim sentence / reported value),
    'nominal' (a document title or noun phrase).
    """
    t = _norm(title)
    if not t:
        return {'kind': 'empty', 'action_title': False, 'reason': 'empty title'}
    low = t.strip(' .:：;；').casefold()
    if low in TOPIC_LABELS:
        return {'kind': 'topic', 'action_title': False, 'reason': 'pure topic label'}
    m = _LABEL_RE.match(t.strip())
    if m and not (m.group('rest') or '').strip():
        return {'kind': 'topic', 'action_title': False,
                'reason': 'figure/table label without its caption text'}
    m = _LABEL_RE.match(t.strip())
    if m:
        rest = (m.group('rest') or '').strip()
        return {'kind': 'evidence_label', 'action_title': False,
                'reason': 'printed %s label + caption text' % m.group('kind')} if rest else {
            'kind': 'topic', 'action_title': False, 'reason': 'bare evidence label'}
    pm = _PREFIX_RE.match(t)
    if pm and _norm(pm.group('head')).strip(' .:：').casefold() in TOPIC_LABELS:
        return {'kind': 'topic_prefixed', 'action_title': False,
                'reason': 'topic prefix "%s:" with detail but no claim' % _norm(pm.group('head'))}
    has_number = bool(re.search(r'\d', t))
    has_verb = bool(re.search(_CLAIM_VERBS, t, re.I)) or bool(re.search(_CJK_CLAIM, t))
    if has_number or has_verb:
        why = []
        if has_verb:
            why.append('finite verb')
        if has_number:
            why.append('reported value')
        return {'kind': 'action', 'action_title': True,
                'reason': 'claim-like title (' + ', '.join(why) + ')'}
    if role == 'opening':
        return {'kind': 'nominal', 'action_title': False,
                'reason': 'opening document title / noun phrase'}
    return {'kind': 'nominal', 'action_title': False,
            'reason': 'noun phrase without a verb or value'}


def ghost_deck(records, lang='en'):
    """Ghost-deck test over a title sequence.

    records: [{'slide': 1, 'title': '...', 'role': 'opening'} ...]
    story_ok  - titles present, no pure topic labels, enough claim/evidence titles.
    strict_ok - additionally no topic-prefixed or empty titles.
    """
    slides, topic, weak, empty, counts = [], [], [], [], {
        'action': 0, 'evidence_label': 0, 'topic': 0, 'topic_prefixed': 0,
        'nominal': 0, 'empty': 0}
    for i, rec in enumerate(records or []):
        title = _norm((rec or {}).get('title'))
        role = str((rec or {}).get('role') or '')
        c = classify_title(title, role)
        counts[c['kind']] = counts.get(c['kind'], 0) + 1
        row = {'slide': int((rec or {}).get('slide') or i + 1), 'role': role,
               'title': title, 'kind': c['kind'], 'action_title': c['action_title'],
               'reason': c['reason']}
        slides.append(row)
        if c['kind'] == 'topic':
            topic.append({'slide': row['slide'], 'title': title})
        elif c['kind'] == 'topic_prefixed':
            weak.append({'slide': row['slide'], 'title': title})
        elif c['kind'] == 'empty':
            empty.append(row['slide'])
    n = len(slides)
    claim_like = counts['action'] + counts['evidence_label']
    titles_present = bool(n) and not empty
    no_topic = not topic
    enough = n > 0 and claim_like >= max(1, (n + 1) // 2)
    story_ok = bool(titles_present and no_topic and enough)
    strict_ok = bool(story_ok and not weak)
    return {
        'schema': 'deck_check/1',
        'policy': 'Action titles: every content title is a claim sentence or a printed '
                  'evidence label with its caption; ghost-deck test reads only the title sequence.',
        'n_slides': n,
        'slides': slides,
        'title_sequence': [s['title'] for s in slides],
        'story_titles': ' -> '.join(s['title'] for s in slides),
        'topic_titles': topic,
        'weak_titles': weak,
        'empty_titles': empty,
        'counts': counts,
        'action_title_ratio': round(counts['action'] / n, 3) if n else 0.0,
        'checks': {'titles_present': titles_present, 'no_topic_titles': no_topic,
                   'enough_claim_or_evidence_titles': enough},
        'story_ok': story_ok,
        'strict_ok': strict_ok,
        'lang': 'zh' if lang == 'zh' else 'en',
    }


def summary(rep):
    """Small JSON-safe summary for logs / result.json."""
    return {'story_ok': rep.get('story_ok'), 'strict_ok': rep.get('strict_ok'),
            'n_slides': rep.get('n_slides'), 'action_title_ratio': rep.get('action_title_ratio'),
            'topic_titles': rep.get('topic_titles', []), 'weak_titles': rep.get('weak_titles', []),
            'counts': rep.get('counts', {})}
