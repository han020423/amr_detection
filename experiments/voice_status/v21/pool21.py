"""실제 VLM·YOLO 기록을 읽어(읽기만) 재료 묶음을 만든다 → results/v21/real_pool.json
- VLM: C:/Users/RND-001/prj/vlm/results/block_prompt_20261126/*.jsonl — 11/26 4B 막힘 설명(see·implication·situation, 영어 원문 그대로).
  장면 id마다 원인 꼬리표(키오스크·의자·화분·장비·사람·사람+지게차·가구·벽·작은 물체)를 see 글에서 규칙으로 붙인다.
  다듬기/최종 나누기: 장면 id로 나눈다(같은 장면은 한쪽에만).
- YOLO: C:/Users/RND-001/prj/vlm/data/conveyor_replay_20261125/amr/*/*_scene.json — 11/25 컨베이어 녹화 프레임의 yolo 결과(class_name, depth_z_m).
  프레임 번호 홀수=다듬기, 짝수=최종.
"""
import collections
import glob
import json
import os
import re

VLM_DIR = r'C:/Users/RND-001/prj/vlm/results/block_prompt_20261126'
YOLO_GLOB = r'C:/Users/RND-001/prj/vlm/data/conveyor_replay_20261125/amr/*/*_scene.json'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'results', 'v21', 'real_pool.json')
TUNE_SCENES = {'t15', 't28', 'x01', 'x04', 'x06', 'x09', 'x12', 'x15', 'x19', 'x05', 'b06', 'b10', 'b12', 'b05', 'x07', 'x13', 'L2'}


def tag(see):
    s = see.lower()
    if 'forklift' in s:
        return 'person_forklift'
    if 'kiosk' in s:
        return 'kiosk'
    if re.search(r'\bperson|\bman\b|people', s) and not re.search(r'chair|table|desk|box', s):
        return 'person'
    if re.search(r'\bperson|\bman\b', s):
        return 'person_objects'
    if 'chair' in s:
        return 'chair'
    if 'plant' in s or 'pots' in s:
        return 'plants'
    if re.search(r'metal|equipment|machine|gray object|wires', s):
        return 'equipment'
    if re.search(r'table|furniture|desk', s):
        return 'table'
    if 'wall' in s:
        return 'wall'
    return 'small_object'


def main():
    vlm, seen = [], set()
    for f in sorted(glob.glob(os.path.join(VLM_DIR, '*.jsonl'))):
        for l in open(f, encoding='utf-8'):
            r = json.loads(l)
            a = r.get('answer') or {}
            if not a.get('see'):
                continue
            key = (r['id'], a['see'], a.get('situation'))
            if key in seen:
                continue
            seen.add(key)
            vlm.append({'src': os.path.basename(f), 'scene': r['id'], 'variant': r['variant'], 'see': a['see'].strip(), 'implication': (a.get('implication') or '').strip(),
                        'situation': (a.get('situation') or '').strip(), 'tag': tag(a['see']), 'split': 'tune' if r['id'] in TUNE_SCENES else 'final'})
    yolo = []
    for i, f in enumerate(sorted(glob.glob(YOLO_GLOB))):
        d = json.load(open(f, encoding='utf-8'))
        ys = d.get('yolo') or []
        cnt = collections.Counter(y['class_name'] for y in ys)
        near = min([y.get('depth_z_m') for y in ys if y['class_name'] == 'person' and y.get('depth_z_m')] or [None]) if ys else None
        yolo.append({'frame': os.path.basename(f).split('_')[0], 'counts': dict(cnt), 'nearest_person_m': round(near, 1) if near else None,
                     'split': 'tune' if i % 2 else 'final'})
    json.dump({'vlm': vlm, 'yolo': yolo}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('VLM', len(vlm), collections.Counter((v['split'], v['tag']) for v in vlm))
    print('YOLO', len(yolo), collections.Counter((y['split'], tuple(sorted(y['counts'].items()))) for y in yolo))


if __name__ == '__main__':
    main()
