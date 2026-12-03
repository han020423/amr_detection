"""v15 결과 빠른 보기(다듬기 판단용) + 재사용 흐름 시간.
    python ana15.py <이름>...            → 시간·토큰·검사 탈락·자동 표시(리프트·배터리·경유지·사람 0명 말투)
    python ana15.py --flow <이름>...      → 재사용 켠 흐름 시간(같은 호출 입력이면 LLM 안 부름, LRU 64)
흐름 시간: 표본을 운행·시각 순서대로 보내며, 호출 입력(지시문+예시+사실 글)이 앞서 본 것과 완전히 같으면 0ms(재사용), 아니면 그 호출의 실측 ms.
서버는 temperature 0·greedy(sv_llm_server.py)라 같은 입력이면 같은 글이 나온다(같은 입력 쌍에서 글이 같은지 함께 확인).
"""
import collections
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import prompts15 as P  # noqa: E402
sys.path.insert(0, os.path.join(HERE, '..', 'v12'))
import score12 as S12  # noqa: E402
M = S12.M
RES = os.path.join(HERE, '..', 'results', 'v12_fast')


def load(name):
    return [json.loads(l) for l in open(os.path.join(RES, f'{name}.jsonl'), encoding='utf-8')]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else None


def quick(name):
    rows = [r for r in load(name) if r['kind'] == 'status']
    tot = [r['ms_total'] for r in rows]
    ctl = [k for r in rows for k in r['calls'] if k['call'] in ('control', 'both')]
    pub = [k for r in rows for k in r['calls'] if k['call'] == 'public']
    c = collections.Counter()
    for r in rows:
        if not r['parsed']:
            c['json_fail'] += 1
            continue
        t, facts = r['control'], r['outs']
        c['check_fail'] += not r['check_control_ok']
        c['pub_fail'] += bool(r.get('purpose')) and not r['check_public_ok']
        c['time_expr'] += bool(re.search(r'\bago\b|after \d|\d+ s\b|seconds', t))
        c['people_label'] += bool(re.search(r'people nearby (0|none)|with people nearby', t, re.I))
        c['v15_lift_batt'] += any(w.startswith('v15:') for w in r.get('check_why', []))
        fx = all_facts().get((r['run'], r['t_run']))
        if fx:
            c['wp_flip'] += M.wp_flip(t, fx)  # v15 첫 시험 뒤 추가: 다듬기 때 이 칸을 안 봐서 경유지 뒤집힘을 놓침
            c['lift_nolift'] += 'Lift:' not in fx and bool(re.search(r'\blift', t, re.I))
            c['bat_miss'] += bool(M.bat_level(fx)) and not M.LOWWORD.search(t)
    print(name, 'n', len(rows), '합 중앙/90/최대', round(st.median(tot)), pct(tot, .9), max(tot),
          '관제호출', round(st.median([k['ms'] for k in ctl])), '입력', round(st.median([k['tin'] or 0 for k in ctl])), '출력', round(st.median([k['tout'] or 0 for k in ctl])),
          '주변호출', round(st.median([k['ms'] for k in pub])) if pub else '-', '출력', round(st.median([k['tout'] or 0 for k in pub])) if pub else '-', dict(c))


def flow(name, cap=64):
    rows = load(name)
    st_ = sorted([r for r in rows if r['kind'] == 'status'], key=lambda r: (r['run'], r['t_run']))
    lru = collections.OrderedDict()
    seen_out = {}
    hit = miss = same = diff = 0
    times, ann_times = [], []
    for r in st_:
        fake_purpose = r.get('purpose')
        calls = P.build(name_method(name), facts_of(r), fake_purpose)
        total = 0
        first = None
        for (cn, sys_, user, shots, mt), k in zip(calls, r['calls']):
            key = json.dumps([sys_, user, shots], ensure_ascii=False)
            out = r['outs'].get(cn)
            if key in lru:
                lru.move_to_end(key)
                hit += 1
                ms = 0
                if seen_out[key] == out:
                    same += 1
                else:
                    diff += 1
            else:
                miss += 1
                ms = k['ms']
                lru[key] = 1
                seen_out[key] = out
                if len(lru) > cap:
                    lru.popitem(last=False)
            total += ms
            if first is None:
                first = total
        times.append(total)
        if r.get('purpose'):
            ann_times.append(first)
    print(name, '흐름: 관제 중앙/90/최대', round(st.median(times)), pct(times, .9), max(times), '3초 넘음', sum(x > 3000 for x in times),
          '주변 중앙', round(st.median(ann_times)) if ann_times else '-', '재사용', hit, '/', hit + miss, '같은 입력 같은 글', same, '다른 글', diff)
    return {'flow_ms': [round(st.median(times)), pct(times, .9), max(times)], 'flow_over3s': sum(x > 3000 for x in times),
            'flow_announce_ms': round(st.median(ann_times)) if ann_times else None, 'reuse_hit': hit, 'calls': hit + miss,
            'reuse_same_text': same, 'reuse_diff_text': diff}


FACTS = {}
_ALL = {}


def all_facts():
    if not _ALL:
        import bench15 as B15
        st0, _ = B15.BF.B.samples(140, 60, 99)
        st1, _ = B15.tune_samples()
        for k, x in st0 + st1:
            _ALL[(k, x['t_start'])] = x['facts']
    return _ALL


def facts_of(r):
    return FACTS[(r['run'], r['t_run'])]


def name_method(name):
    return METHOD[name]


METHOD = {}

if __name__ == '__main__':
    args = sys.argv[1:]
    if args and args[0] == '--flow':
        import bench15 as B15  # noqa: E402
        st0, _ = B15.BF.B.samples(140, 60, 99)
        st1, _ = B15.tune_samples()
        for k, x in st0 + st1:
            FACTS[(k, x['t_start'])] = x['facts']
        out = {}
        for a in args[1:]:
            name, method = a.split('=')
            METHOD[name] = method
            out[name] = flow(name)
        json.dump(out, open(os.path.join(RES, 'flow15.json'), 'a', encoding='utf-8'), ensure_ascii=False)
    else:
        for a in args:
            quick(a)
