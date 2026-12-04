"""v21 사실 글 보강(규칙이 계산). 운행 기록(사건·자세·상태 요청)과 실제 VLM·YOLO 재료(real_pool.json)를 짝지어 줄을 더한다.
관제 요청마다:
  Seen now (YOLO): …            정지 중이거나 장애물이 보일 때. 사람 수·가장 가까운 거리는 사실 글 People nearby와 같게, 그 밖의 물체(팔레트잭·카트)는 실제 프레임에서, 등록 물체 이름은 Obstacle 줄에서.
  Camera description (VLM, N s ago): …   정지 4초 뒤부터(VLM이 정지 3초 뒤 돌았다고 둠). 실제 4B 막힘 설명 see + situation 영어 원문 그대로.
  Stops at this same spot: N in the last 10 min     정지 중이고 N≥2일 때(엔진 v8이 이미 내면 그 줄을 쓴다).
  Stopped time in the last 10 min: S s over N stops     정지 중이고 N≥3 또는 S≥60일 때.
  Battery trend: P0% M min ago, P1% now (about R% per min)     배터리 low·critical이고 대기·도착·경로 계산 중일 때.
  Recent events (last 60 s): a 41 s ago → b 30 s ago → …     60초 안 특별 사건(위치·모터·노드·배터리) 1개 이상 + 정지/재출발 포함 3개 이상일 때. 이 줄이 덮는 Event 줄은 뺀다.
요약마다:
  Repeated stops at one spot (within 2 m, last 10 min): N     N≥2
  Main blocking cause seen by camera (VLM): …      이 구간에서 VLM 설명이 있었던 가장 긴 정지.
"""
import json
import math
import os
import random
import re

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, '..', 'results', 'v21')
POOL = json.load(open(os.path.join(RES, 'real_pool.json'), encoding='utf-8'))
VLM_TAGS = {'person': ('person', 'person_objects'), 'person_objects': ('person_objects', 'person'), 'person_forklift': ('person_forklift',),
            'kiosk': ('kiosk',), 'chair': ('chair',), 'plants': ('plants',), 'equipment': ('equipment',), 'small_object': ('small_object', 'wall')}
NAMES = {'palletjack': 'pallet jack', 'cart': 'cart'}
SPECIAL_EV = ('loc_lost', 'loc_regained', 'motor_warning', 'node_down', 'node_up', 'battery')


def secs(s):
    m = re.match(r'(?:(\d+) min )?(\d+) s', s or '')
    return int(m.group(1) or 0) * 60 + int(m.group(2)) if m else 0


def stops_of(r, split, seed):
    rng = random.Random(seed)
    evs = r['events']
    st = [e for e in evs if e['kind'] == 'stop' and e['detail'].startswith('obstacle ahead')]
    assert len(st) == len(r['vis']), (r['id'], len(st), len(r['vis']))
    out = []
    for e, tag in zip(st, r['vis']):
        end = next((x['t'] for x in evs if x['kind'] == 'start' and x['t'] > e['t']), None)
        vl = [v for v in POOL['vlm'] if v['split'] == split and v['tag'] in VLM_TAGS[tag]]
        out.append({'t': e['t'], 'end': end, 'pose': (e['pose']['x'], e['pose']['y']), 'detail': e['detail'], 'tag': tag,
                    'vlm': rng.choice(vl) if vl else None, 'rng': rng.random()})
    return out


def yolo_frame(split, persons, tag, u):
    want = {}
    if persons:
        want['person'] = persons
    if tag == 'person_forklift':
        want['palletjack'] = 1
    fr = [y for y in POOL['yolo'] if y['split'] == split and y['counts'] == want]
    if not fr:
        fr = [y for y in POOL['yolo'] if y['split'] == split and y['counts'].get('person', 0) == persons]
    return fr[int(u * len(fr))] if fr else {'counts': want, 'frame': None}


def plural(n, w):
    return f"{n} {w if n == 1 else ('people' if w == 'person' else w + 's')}"


def line_get(facts, key):
    m = re.search(rf'^{key}: (.*)$', facts, re.M)
    return m.group(1) if m else None


def ev_phrase(e, prev_stop):
    k, d = e['kind'], e['detail']
    if k == 'stop':
        m = re.search(r'\((\w+)\)', d)
        return 'stopped for ' + (('a person' if m.group(1) == 'person' else 'a ' + m.group(1)) if m else 'an obstacle')
    if k == 'start':
        return 'started again' if prev_stop else 'started moving'
    return d.split(' (')[0] if k in ('loc_lost',) else d


def augment_status(r, x, stops, split, batt_hist):
    t, facts = x['t_start'], x['facts']
    add, kinds = [], []
    drive = line_get(facts, 'Drive state') or ''
    cur = next((s for s in stops if s['t'] <= t and (s['end'] is None or t < s['end'])), None)
    near = next((s for s in stops if 0 < s['t'] - t <= 3), None)
    ob = line_get(facts, 'Obstacle')
    vis = cur if (cur and drive.startswith('stopped')) else (near if ob else None)
    if vis is not None:
        pn = line_get(facts, 'People nearby') or '0'
        m = re.match(r'(\d+), nearest ([\d.]+) m', pn)
        persons = int(m.group(1)) if m else 0
        fr = yolo_frame(split, persons, vis['tag'], vis['rng'])
        parts = [f'{plural(persons, "person")} (nearest {m.group(2)} m)'] if persons else []
        parts += [plural(n, NAMES[c]) for c, n in sorted(fr['counts'].items()) if c != 'person']
        reg = re.search(r'type (\w+) \(registered object\)', ob or '')
        if reg:
            parts.append(f'{reg.group(1)} (registered object)')
        add.append('Seen now (YOLO): ' + (', '.join(parts) if parts else 'no person or known object'))
        kinds.append('yolo')
        x['yolo_frame'] = fr.get('frame')
    if cur and drive.startswith('stopped'):
        if cur['vlm'] and t - cur['t'] >= 4:
            v = cur['vlm']
            add.append(f"Camera description (VLM, {int(round(t - cur['t'] - 3))} s ago): {v['see'].rstrip('.')}. {v['situation'].rstrip('.')}.")
            kinds.append('vlm')
            x['vlm_src'] = {k: v[k] for k in ('src', 'scene', 'variant')}
        same = [s for s in stops if s['t'] <= cur['t'] and cur['t'] - s['t'] <= 600 and math.dist(s['pose'], cur['pose']) <= 2.0]
        if len(same) >= 2 or 'Stops at this same spot:' in facts:
            if 'Stops at this same spot:' not in facts:  # 엔진(v8)이 이미 같은 줄을 낼 때는 그 줄을 쓴다
                add.append(f'Stops at this same spot: {len(same)} in the last 10 min')
            kinds.append('repeat')
        recent = [s for s in stops if t - 600 <= s['t'] <= t]
        tot = sum(round((min(s['end'], t) if s['end'] else t) - s['t']) for s in recent)
        if len(recent) >= 3 or tot >= 60:
            add.append(f'Stopped time in the last 10 min: {tot} s over {len(recent)} stops')
            kinds.append('stoptime')
    bat = line_get(facts, 'Battery') or ''
    if re.match(r'(low|critical), \d+%', bat) and drive in ('idle', 'arrived', 'planning a path'):
        p1 = int(re.search(r'(\d+)%', bat).group(1))
        old = [(tt, p) for tt, p in batt_hist if t - 1200 <= tt <= t - 300]
        if old:
            t0, p0 = old[0]
            mins = max(1, round((t - t0) / 60))
            if p0 - p1 >= 2:
                add.append(f'Battery trend: {p0}% {mins} min ago, {p1}% now (about {round((p0 - p1) / mins, 1)}% per min)')
                kinds.append('battrend')
    evs = [e for e in r['events'] if t - 60 <= e['t'] <= t and (e['kind'] in SPECIAL_EV or e['kind'] == 'stop' or e['kind'] == 'start')]
    if any(e['kind'] in SPECIAL_EV for e in evs) and any(e['kind'] in ('stop', 'start') for e in evs) and len(evs) >= 3:
        seq, prev_stop = [], False
        for e in evs:
            if e['kind'] == 'start' and not prev_stop:
                continue
            seq.append(f"{ev_phrase(e, prev_stop)} {int(round(t - e['t']))} s ago")
            prev_stop = e['kind'] == 'stop'
        if len(seq) >= 3:
            add.append('Recent events (last 60 s): ' + ' → '.join(seq))
            kinds.append('chain')
            facts = '\n'.join(l for l in facts.split('\n') if not re.match(r'Event \d+ (s|min) ago: (localization|stopped:|motor warnings|collision_monitor|battery)', l))
    if add:
        lines = facts.split('\n')
        i = next((k for k, l in enumerate(lines) if l.startswith('Event ') or l.startswith('Announcement')), len(lines))
        facts = '\n'.join(lines[:i] + add + lines[i:])
    return facts, kinds


def augment_summary(m, stops):
    lines = list(m['facts'])
    t = m['t']
    leg_s = secs(next((l.split(': ', 1)[1] for l in lines if l.startswith('Time since this leg started')), '0 s'))
    leg = [s for s in stops if t - leg_s <= s['t'] <= t]
    add, kinds = [], []
    best = 0
    for s in leg:
        same = [z for z in stops if z['t'] <= s['t'] and s['t'] - z['t'] <= 600 and math.dist(z['pose'], s['pose']) <= 2.0]
        best = max(best, len(same))
    if best >= 2:
        add.append(f'Repeated stops at one spot (within 2 m, last 10 min): {best}')
        kinds.append('repeat')
    withv = [s for s in leg if s['vlm'] and s['end'] and s['end'] - s['t'] >= 4]
    if withv:
        s = max(withv, key=lambda z: z['end'] - z['t'])
        add.append(f"Main blocking cause seen by camera (VLM): {s['vlm']['see'].rstrip('.')}.")
        kinds.append('vlm')
    i = next((k for k, l in enumerate(lines) if l.startswith('Battery') or l.startswith('Replans')), len(lines))
    return lines[:i] + add + lines[i:], kinds


def build(kind):
    split = 'tune' if kind == 'tune' else 'final'
    out_st, out_su, stopsA = [], [], {}
    for l in open(os.path.join(RES, f'{kind}.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        key = r['id'] + ':' + r['stage']
        if r['stage'] == 'A':
            stopsA[r['id']] = stops_of(r, split, sum(map(ord, r['id'])) + 21)
        stops = stopsA[r['id']]  # 위치 토픽이 빠진 단계(E)도 같은 운행이라 A 단계의 정지 자리·VLM 짝을 쓴다
        hist = []
        for x in r['llm']:
            b = re.search(r'^Battery: \w+, (\d+)%', x['facts'], re.M)
            if b:
                hist.append((x['t_start'], int(b.group(1))))
        for x in r['llm']:
            fa, kinds = augment_status(r, dict(x), stops, split, hist)
            out_st.append((key, dict(x, facts_aug=fa, new=kinds)))
        for m in r['summaries']:
            fl, kinds = augment_summary(m, stops)
            out_su.append((key, dict(m, facts_aug=fl, new=kinds)))
    return out_st, out_su


if __name__ == '__main__':
    import collections
    for k in ('tune', 'final'):
        st, su = build(k)
        c = collections.Counter(n for key, x in st if key.endswith(':A') for n in x['new'])
        print(k, len(st), dict(c), '요약', len(su), dict(collections.Counter(n for _, m in su for n in m['new'])))
    st, su = build('tune')
    shown = set()
    for key, x in st:
        sig = tuple(x['new'])
        if x['new'] and sig not in shown:
            shown.add(sig)
            print('==', key, x['t_start'], sig)
            print(x['facts_aug'])
    for key, m in su:
        if m['new']:
            print('== SUM', key, m['t']); print('\n'.join(m['facts_aug']))
            break
