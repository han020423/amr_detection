"""12/08 모델 문서용 입력·출력 예시 만들기(실제 측정 기록에서).
  python examples.py pick <결과 폴더>      : 예시로 쓸 기록을 고르고 필요한 녹화 프레임 목록(need_frames.json)을 씀
  python examples.py build <결과 폴더>     : 받아 온 프레임(frames/)으로 입력 사진 png를 만들고 examples.json을 씀
입력 사진은 녹화 재생(replay_camera, 기록 1장을 1초씩)에서 그 시각에 나가던 프레임을 다시 찾아 만든다:
  프레임 번호 = int(사진 시각 − 그 재생 시작 시각 − 1.0초(재생기 준비)) — 1장 어긋날 수 있다(근사, 문서에 적음).
  2B 입력 = 512×384로 줄인 장면에서 물체 상자(가운데 x,y·너비·높이) 둘레 20% 여유로 자른 사진(src/vlm_amr_queries.crop_png와 같은 계산).
  4B 입력 = 3장(오래된 것부터, gap_s 간격), 512×384. 대상이 있으면 마지막 장에 번호 상자.
"""
import json
import os
import sys

NAME_PROMPT = """Look at the object in the center of this image.
What kind of thing is it? Choose ONE word:
person: a person or part of a person, such as legs, arms, hands or clothing.
vehicle: a mobile robot (AMR), forklift, cart or other machine on wheels.
item: boxes, pallets, racks, desks, chairs, monitors, machines or anything else placed in the space, including their legs, stands and frames.
structure: part of the building, such as a wall, door, pillar or fence.
{FACTS}Use only visible evidence. No other words."""  # ~/Desktop/vlm/src/vlm_amr_queries.py NAME_PROMPT(12/08 읽기만)


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def cams(ld):
    out = []
    for l in open(os.path.join(ld, 'runs.log')):
        p = l.split()
        if len(p) >= 4 and p[1] == 'CAM':
            out.append((float(p[0]), p[3]))
    return out


def frame_of(ld, stamp_ns):
    t = stamp_ns / 1e9
    c = [x for x in cams(ld) if x[0] <= t]
    if not c:
        return None
    w, sess = c[-1]
    return sess, max(0, int(t - w - 1.0))


def pick(R):
    ex, need = {}, set()
    R1 = jl(os.path.join(R, 'lap_c1_vlm2b', 'ipc', 'responses.jsonl'))
    cands = []
    for r in R1:
        for c, o in zip(r.get('raw_calls') or [], [o for o in (r.get('amr_queries') or {}).get('named', []) if o.get('asked')]):
            if (c.get('margin') or 0) > (0.6 if c['response'] == 'person' else 0.8) and o.get('facts'):
                cands.append((c['response'], r, c, o))
    for want in ('person', 'item'):
        xs = [x for x in cands if x[0] == want]
        x = max(xs, key=lambda x: x[3]['bbox'][2] * x[3]['bbox'][3]) if xs else None  # 큰 상자(프레임 1장 어긋나도 맞게 보이게)
        if x:
            _, r, c, o = x
            f = frame_of(os.path.join(R, 'lap_c1_vlm2b'), r['stamp_ns'])
            ex['vlm2b_' + want] = {'stamp_ns': r['stamp_ns'], 'frame': f, 'bbox_512': o['bbox'], 'facts': o['facts'],
                                   'question': NAME_PROMPT.replace('{FACTS}', o['facts'] + '\n'), 'answer': c['response'],
                                   'probs': c.get('probs'), 'margin': c.get('margin'), 'call_ms': round(c['inference_ms'], 1),
                                   'prompt_tokens': c.get('prompt_tokens')}
            need.add(tuple(f))
    S = [s for s in jl(os.path.join(R, 'lap_c2_vlm4b', 'ipc', 'situation.jsonl')) if s.get('success')]
    for variant, key in (('photo', 'vlm4b_photo'), ('hints', 'vlm4b_block')):
        s = next((s for s in S if s.get('prompt_variant') == variant and (variant == 'photo' or s.get('block_id'))), None)
        if not s:
            continue
        fr = [frame_of(os.path.join(R, 'lap_c2_vlm4b'), x) for x in s['stamps_ns']]
        ex[key] = {k: s.get(k) for k in ('stamps_ns', 'gap_s', 'marked', 'target', 'answer', 'raw', 'status', 'prompt_variant', 'size_hint',
                                         'prompt_tokens', 'generated_tokens', 'inference_ms', 'block_id')}
        ex[key]['frames'] = fr
        need |= {tuple(f) for f in fr if f}
    json.dump(ex, open(os.path.join(R, 'examples_pick.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(sorted(need), open(os.path.join(R, 'need_frames.json'), 'w'), indent=0)
    print(json.dumps({k: (v.get('frame') or v.get('frames')) for k, v in ex.items()}, ensure_ascii=False))


def build(R):
    import cv2
    ex = json.load(open(os.path.join(R, 'examples_pick.json'), encoding='utf-8'))
    out = os.path.join(R, 'io_examples')
    os.makedirs(out, exist_ok=True)

    def scene(f):
        img = cv2.imread(os.path.join(R, 'frames', f'{f[0]}_{f[1]:03d}.png'))
        return cv2.resize(img, (512, 384), interpolation=cv2.INTER_AREA)
    for k, v in ex.items():
        if k.startswith('vlm2b'):
            s = scene(v['frame'])
            cx, cy, bw, bh = v['bbox_512']
            px, py = bw * .2, bh * .2
            crop = s[max(0, int(round(cy - bh / 2 - py))):int(round(cy + bh / 2 + py)), max(0, int(round(cx - bw / 2 - px))):int(round(cx + bw / 2 + px))]
            cv2.imwrite(os.path.join(out, f'{k}_input_crop.png'), crop)
            box = s.copy()
            cv2.rectangle(box, (int(cx - bw / 2), int(cy - bh / 2)), (int(cx + bw / 2), int(cy + bh / 2)), (0, 0, 255), 2)
            cv2.imwrite(os.path.join(out, f'{k}_scene_with_box.png'), box)
            v['files'] = [f'{k}_input_crop.png', f'{k}_scene_with_box.png']
        else:
            files = []
            for i, f in enumerate(v['frames']):
                s = scene(f)
                if i == len(v['frames']) - 1 and v.get('marked'):
                    for m in v['marked']:
                        cx, cy, bw, bh = m['bbox']
                        p1, p2 = (int(cx - bw / 2), int(cy - bh / 2)), (int(cx + bw / 2), int(cy + bh / 2))
                        cv2.rectangle(s, p1, p2, (0, 0, 255), 2)
                        cv2.putText(s, str(m['n']), (p1[0] + 3, p1[1] + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                name = f'{k}_input_{i + 1}.png'
                cv2.imwrite(os.path.join(out, name), s)
                files.append(name)
            v['files'] = files
    json.dump(ex, open(os.path.join(out, 'vlm_examples.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ok', sorted(os.listdir(out)))


if __name__ == '__main__':
    {'pick': pick, 'build': build}[sys.argv[1]](sys.argv[2])
