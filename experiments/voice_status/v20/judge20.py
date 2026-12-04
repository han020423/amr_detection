"""v20 판정 도구. 판정은 (사실 글, 문장)마다 한 번: 같은 사실 글에 같은 문장이면 어느 판이든 같은 판정을 이어 쓴다.
판정 저장: review20.json {id: [코드, 근거]} — 코드 o 맞음 / u 애매 / w 틀림 / f 지어냄. id = sha1(사실 글 || 문장)[:10].
단순 문장(v15 자동 맞음 규칙: 복잡한 말 없음 + 숫자 모두 사실 글에 있음)은 자동 맞음.
    python judge20.py need <표본 nn|nm|o5|ot> <출력 txt> <파일[:재요청]>...   → 아직 판정 없는 것 목록
읽을 범위: nn·ot는 전부. nm·o5는 처음 보는 줄이 든 사실 글 전부 + 나머지 무작위 60(nm 씨앗 20, o5는 v19와 같은 140).
"""
import collections
import hashlib
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import bench20 as B  # noqa: E402
import score15 as S15  # noqa: E402
P15 = B.P.P15
SPECIAL_STRICT = re.compile(r'Drive state: unknown|assumed|motor warnings|Blocked for|type kiosk|localization (lost|regained)|node|^Faults: (?!none)', re.M)
RV = os.path.join(HERE, 'review20.json')


def jid(facts, text):
    return hashlib.sha1((facts + '||' + (text or '')).encode('utf-8')).hexdigest()[:10]


def rv():
    """review20 + 기존 표본 앞 판정(legacy20.py, 같은 사실 글·같은 문장일 때만)"""
    R = json.load(open(RV, encoding='utf-8')) if os.path.exists(RV) else {}
    lp = os.path.join(B.RES, 'legacy_j.json')
    if os.path.exists(lp):
        for k, v in json.load(open(lp, encoding='utf-8')).items():
            R.setdefault(k, [v, '앞 판정'])
    return R


def judge(facts, text, R=None):
    R = rv() if R is None else R
    if not text:
        return None
    k = jid(facts, text)
    if k in R:
        return R[k][0]
    return 'o' if S15.auto(text, facts) == 'auto_ok' else None


def read_set(sample):
    """읽을 (사실 글, 안내 종류) 목록과 첫 요청 키."""
    st, _ = B.samples(sample)
    byf = collections.OrderedDict()
    for k, x in st:
        byf.setdefault((x['facts'], x.get('purpose')), []).append((k, x['t_start']))
    keys = list(byf)
    if sample in ('nn', 'ot'):
        return keys, byf
    special = [fk for fk in keys if SPECIAL_STRICT.search(fk[0])]
    rest = [fk for fk in keys if fk not in special]
    seed = 20 if sample == 'nm' else 19
    return special + random.Random(seed).sample(rest, 60), byf


HIDE = ('Location: no place name', 'Localization: TRACKING', 'Faults: none', 'People nearby: no one', 'Sensors: asleep')


def compact(facts):
    """읽기용: 평소 값(위치 이름 없음·TRACKING·고장 없음·주변 사람 없음·센서 잠듦)은 숨긴다(안 보이면 그 값)."""
    return ' | '.join(l.replace('(no place name), ', '').replace(' (follow_path feedback)', '') for l in P15.P12.no_ann(P15.facts15(facts)).split('\n')
                      if l.strip() and not l.startswith(HIDE))


def texts_of(row, retry=False):
    return row.get('retry') if retry else row.get('control')


def need(sample, out, specs):
    pick, byf = read_set(sample)
    R = rv()
    files = []
    for s in specs:
        name, retry = (s.split(':') + [''])[:2]
        rows = {(r['run'], r['t_run']): r for r in (json.loads(l) for l in open(name if os.path.exists(name) else os.path.join(B.RES, name + '.jsonl'), encoding='utf-8')) if r['kind'] == 'status'}
        files.append((os.path.basename(name).replace('.jsonl', '') + (':r' if retry else ''), rows, bool(retry)))
    n, seen = 0, set()
    with open(out, 'w', encoding='utf-8') as fo:
        for i, fk in enumerate(pick):
            k = byf[fk][0]
            lines = []
            for label, rows, retry in files:
                r = rows.get(k)
                if not r:
                    continue
                t = texts_of(r, retry)
                if not t or judge(fk[0], t, R) is not None:
                    continue
                jj = jid(fk[0], t)
                if jj in seen:
                    continue
                seen.add(jj)
                ok = r.get('retry_ok') if retry else (r.get('okC', r.get('ok19')))
                lines.append(f"  {jj} [{label}{'' if ok else ' 막힘'}] {t}")
            if lines:
                fo.write(f"[{i}] {k[0]} t={k[1]}\n  F: {compact(fk[0])}\n" + '\n'.join(lines) + '\n')
                n += len(lines)
    print('읽을 것', n)


if __name__ == '__main__':
    if sys.argv[1] == 'need':
        need(sys.argv[2], sys.argv[3], sys.argv[4:])
