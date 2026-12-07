"""v23 판별 표(v20 score20 바탕). python score20.py <표본 nn|nm|o5|ot> 라벨=파일[:b15|:C|:R]...
 :b15 = 방법 b를 v15 검사로(판 1), :C = C 검사로(판 2·3~6, 첫 답), :R = 재요청 포함(판 7).
칸: 요청 수, LLM 문장 나감, (읽은 것 중) 나간 틀린 말·지어냄 / 나간 LLM, 지어냄(나감), 애매(나감), 검사 오탐(맞음인데 막힘),
    세 문장 이상 탈락, 숫자 탈락, 시간 중앙/90%, v15b와 다른 글(평소 표본), 판정 없음(읽기 남음).
"""
import collections
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import judge23 as J  # noqa: E402

BAD = ('w', 'f')


def load(name):
    p = name if os.path.exists(name) else os.path.join(J.B.RES, name + '.jsonl')
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def sent_text(r, mode):
    """(첫 답 글, 첫 답 통과, 나간 LLM 글 또는 None, 출처)"""
    first = r.get('control')
    if mode == 'b15':
        ok = bool(r.get('parsed') and r.get('ok15'))
        return first, ok, (first if ok else None), ('llm' if ok else 'tmpl')
    ok = bool(r.get('parsed') and r.get('okC', r.get('ok19')))
    if ok:
        return first, ok, first, 'llm'
    if mode == 'R' and r.get('retry_ok'):
        return first, ok, r['retry'], 'retry'
    return first, ok, None, 'tmpl'


def row(sample, spec, base=None):
    name, mode = (spec.split(':') + ['C'])[:2]
    rows = [r for r in load(name) if r['kind'] == 'status']
    pick, byf = J.read_set(sample)
    inread = {byf[fk][0] for fk in pick} if sample in ('nm', 'o5') else None
    F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sample)[0]}
    R = J.rv()
    c = collections.Counter()
    for r in rows:
        k = (r['run'], r['t_run'])
        first, ok, out, src = sent_text(r, mode)
        c['n'] += 1
        c['llm_out'] += out is not None
        c['retry_out'] += src == 'retry'
        c['retried'] += 'retry' in r and mode == 'R'
        why = r.get('whyC') or r.get('why19') or []
        if mode == 'b15':
            why = [w for w in why if not w.startswith('v19:')] if r.get('whyC') or r.get('why19') else ([] if r.get('ok15') else ['?'])
        c['x_len'] += any(w.startswith('length') for w in why) and not ok
        c['x_num'] += any(w.startswith('number') for w in why) and not ok
        if base is not None:
            c['changed'] += base.get(k) != first
        if inread is not None and k not in inread:
            continue
        fx = F[k]
        c['read'] += 1
        jf = J.judge(fx, first, R)
        if out is not None:
            jo = J.judge(fx, out, R)
            c['read_out'] += 1
            c['pending'] += jo is None
            c['bad_out'] += jo in BAD
            c['fab_out'] += jo == 'f'
            c['unc_out'] += jo == 'u'
        if not ok and first:
            c['pending'] += jf is None
            nonlen = [w for w in why if not w.startswith('length')]
            c['blocked_read'] += 1
            c['blocked_nonlen'] += bool(nonlen)
            c['false_block'] += jf == 'o' and bool(nonlen)  # 길이(세 문장 이상)는 규칙 위반이라 오탐에서 뺌
            c['ok_but_long'] += jf == 'o' and not nonlen
    ms = [r['ms_total'] for r in rows if not r.get('dup')]
    if mode != 'R':
        ms = [sum(x['ms'] or 0 for x in r['calls'] if x['call'] != 'retry') for r in rows if not r.get('dup')]
    c['ms'] = f"{st.median(ms) / 1000:.2f} / {sorted(ms)[int(len(ms) * .9)] / 1000:.2f}"
    return c


def base_texts(spec):
    return {(r['run'], r['t_run']): r.get('control') for r in load(spec.split(':')[0]) if r['kind'] == 'status'}


if __name__ == '__main__':
    sample = sys.argv[1]
    specs = [a.split('=', 1) for a in sys.argv[2:]]
    base = base_texts(specs[0][1])
    for lab, spec in specs:
        c = row(sample, spec, base)
        ro = c['read_out']
        print(f"{lab:10s} n={c['n']} LLM나감={c['llm_out']}({c['llm_out'] / c['n']:.0%}) 재요청나감={c['retry_out']} "
              f"읽은것 나간틀림={c['bad_out']}/{ro}({(c['bad_out'] / ro if ro else 0):.1%}) 지어냄={c['fab_out']} 애매={c['unc_out']} "
              f"오탐={c['false_block']}/{c['blocked_nonlen']}(길이만 막힘 중 맞음 {c['ok_but_long']}) 세문장={c['x_len']} 숫자={c['x_num']} 시간={c['ms']} 바뀜={c['changed']} 남음={c['pending']}")
