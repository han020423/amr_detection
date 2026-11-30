"""지난 녹화 재생 기록(11/27 name_replay neg40)의 실제 탐지 결과에서 시험에 쓸 장면을 골라 data/yolo_samples.json으로 둔다.

읽기만 한다. position은 카메라 좌표(x 오른쪽, z 앞, m). 거리 = sqrt(x²+z²).
"""
import glob
import json
import math
import os

SRC = 'C:/Users/RND-001/prj/vlm/results/name_replay_20261127/neg40'
HERE = os.path.dirname(os.path.abspath(__file__))


def conv(o):
    x, _, z = o['position']
    c = o['class_id']
    if not (math.isfinite(x) and math.isfinite(z)):
        x = z = None  # 깊이 없음 → 거리 모름
    cls, name = (c.split(':', 1) if c.startswith('registered:') else (c, None))
    d = None if x is None else round(math.hypot(x, z), 2)
    return {'cls': cls, 'name': name, 'dist_m': d, 'x_m': None if x is None else round(x, 2), 'score': round(o['score'], 2)}


def main():
    frames = []
    for f in sorted(glob.glob(f'{SRC}/*/ipc/record/*_meta.json')):
        d = json.load(open(f, encoding='utf-8'))
        if d.get('detections') is None:
            continue
        frames.append((os.path.relpath(f, SRC).replace('\\', '/'), d['stamp_ns'], [conv(o) for o in d['detections']]))

    def inpath(o, lim):
        return o['dist_m'] is not None and o['dist_m'] <= lim and abs(o['x_m']) < 0.6

    def pick(test, key=None):
        c = [fr for fr in frames if test(fr[2])]
        return min(c, key=lambda fr: key(fr[2])) if key and c else (c[len(c) // 2] if c else None)

    persons = lambda ds: [o for o in ds if o['cls'] == 'person']
    nearp = lambda ds: min(o['dist_m'] for o in persons(ds) if o['dist_m'] is not None)
    near08 = lambda ds: abs(nearp(ds) - 0.8)
    known = lambda ds: all(o['dist_m'] is not None for o in ds)
    want = {
        'person_near': (lambda ds: known(ds) and len(persons(ds)) == 1 and inpath(persons(ds)[0], 1.0) and persons(ds)[0]['score'] >= 0.5, near08),
        'person_mid': (lambda ds: known(ds) and len(persons(ds)) == 1 and 1.5 <= persons(ds)[0]['dist_m'] <= 3.0 and persons(ds)[0]['score'] >= 0.5, None),
        'persons2': (lambda ds: known(ds) and len(persons(ds)) == 2, nearp),
        'persons3': (lambda ds: known(ds) and len(persons(ds)) == 3, nearp),
        'person_nodepth': (lambda ds: any(o['cls'] == 'person' and o['dist_m'] is None for o in ds), None),
        'empty': (lambda ds: ds == [], None),
    }
    for reg in ('kiosk', 'black_chair', 'our_amr'):
        want['reg_' + reg] = (lambda ds, reg=reg: any(o['name'] == reg and inpath(o, 1.2) for o in ds) and known(ds) and not any(o['cls'] == 'person' and o['dist_m'] < 2.0 for o in ds),
                              lambda ds, reg=reg: abs(min(o['dist_m'] for o in ds if o['name'] == reg) - 0.7))
    for c in ('forklift', 'cart', 'palletjack'):
        want[c] = (lambda ds, c=c: any(o['cls'] == c and inpath(o, 1.5) for o in ds) and known(ds) and not any(o['cls'] == 'person' and o['dist_m'] < 2.0 for o in ds),
                   lambda ds, c=c: abs(min(o['dist_m'] for o in ds if o['cls'] == c) - 0.7))
    want['obstacle_only'] = (lambda ds: any(o['cls'] == 'obstacle' and inpath(o, 1.0) for o in ds)
                             and known(ds) and not any(o['cls'] != 'obstacle' and o['dist_m'] < 2.0 for o in ds),
                             lambda ds: abs(min(o['dist_m'] for o in ds if o['cls'] == 'obstacle' and inpath(o, 1.0)) - 0.7))
    out = {}
    for k, (test, key) in want.items():
        fr = pick(test, key)
        if fr is None:
            print('없음', k)
            continue
        out[k] = {'source': fr[0], 'stamp_ns': fr[1], 'dets': fr[2]}
        print(k, fr[0], [(o['cls'], o['name'], o['dist_m'], o['x_m']) for o in fr[2] if o['cls'] != 'obstacle' or (o['dist_m'] or 9) < 1.5])
    os.makedirs(os.path.join(HERE, 'data'), exist_ok=True)
    json.dump({'_note': f'{SRC} 의 실제 탐지(읽기만). 개수 {len(frames)}장 중 고름.', 'samples': out},
              open(os.path.join(HERE, 'data', 'yolo_samples.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
