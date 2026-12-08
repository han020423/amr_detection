"""12/08 사용자 지적 확인: 막힘 시작 → 4B 설명을 막힘마다 나눠 본다(개발 PC 기록만). python block_breakdown.py <노트북 결과 폴더>...
시계: block.jsonl stamp_ns·situation stamps_ns·block_stamp_ns = 노트북 카메라(재생기) 메시지 시각(노트북 시계, 같은 시계).
      queue_ms·inference_ms·jetson_total_ms = 젯슨에서 잰 길이(시계 섞임 없음). received_monotonic = 노트북 단조 시계.
나눔(막힘 id마다 첫 4B 결과):
  A 막힘 시작(block.jsonl 그 id 첫 기록) → 묶음 마지막 사진 시각(stamps_ns[-1])
  B 젯슨 대기(queue_ms: 사진이 젯슨에 온 뒤 돌던 4B 계산이 끝나 차례가 오기까지)
  C 추론(inference_ms)  D 그 밖의 젯슨 처리(jetson_total − queue − inference: PNG 풀기·번호 상자 등)
  E (2B가 켜진 판만) 결과 도착 − (사진 시각 + jetson_total): 사진 → 젯슨 전송 + 결과 → 노트북 전송. 같은 노트북 시계로
    2B 기록의 (captured_monotonic, stamp_ns) 쌍으로 단조 시계 → 노트북 시각 환산.
  막힘 직전 사진인지: 3장 중 막힘 시작보다 앞선 장 수.
"""
import json
import os
import statistics as st
import sys


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def run(ld):
    B = jl(os.path.join(ld, 'ipc', 'block.jsonl'))
    S = [s for s in jl(os.path.join(ld, 'ipc', 'situation.jsonl')) if s.get('success')]
    R = jl(os.path.join(ld, 'ipc', 'responses.jsonl'))
    off = st.median([r['stamp_ns'] / 1e9 - r['captured_monotonic'] for r in R if r.get('captured_monotonic')]) if R else None
    first = {}
    for b in B:
        if b.get('block_id') is not None and b.get('state') != 'clear':
            first.setdefault(b['block_id'], b['stamp_ns'])
    rows, seen = [], set()
    for s in S:
        bid = s.get('block_id')
        if bid is None or bid in seen or bid not in first:
            continue
        seen.add(bid)
        t0 = first[bid]
        A = (s['stamps_ns'][-1] - t0) / 1e6
        Bq, C = s.get('queue_ms') or 0, s['inference_ms']
        D = s['jetson_total_ms'] - Bq - C
        tot = A + s['jetson_total_ms']
        r = {'block': bid, 'A_block_to_last_photo_ms': round(A), 'B_wait_running_4b_ms': round(Bq), 'C_infer_ms': round(C), 'D_other_jetson_ms': round(D),
             'photos_before_block_start': sum(x < t0 for x in s['stamps_ns']), 'old_value_ms': round(tot)}
        if off is not None and s.get('received_monotonic'):
            arr = s['received_monotonic'] + off  # 노트북 시각(초)
            r['same_clock_block_to_arrival_ms'] = round((arr - t0 / 1e9) * 1e3)
            r['E_transfer_ms'] = round((arr - s['stamps_ns'][-1] / 1e9) * 1e3 - s['jetson_total_ms'])
        rows.append(r)
    # 막힘이 아닌 정기(3초) 4B 계산의 대기: 비교용
    plain_q = [s.get('queue_ms') or 0 for s in S if s.get('block_id') is None]
    return rows, plain_q


def main():
    for ld in sys.argv[1:]:
        rows, plain_q = run(ld)
        print('=====', os.path.basename(ld), '막힘', len(rows))
        keys = list(rows[0])
        print(' | '.join(keys))
        for r in rows:
            print(' | '.join(str(r.get(k, '')) for k in keys))
        med = {k: st.median([r[k] for r in rows if k in r]) for k in keys if k != 'block'}
        print('중앙', json.dumps(med, ensure_ascii=False))
        print('정기 4B 대기(queue_ms) 중앙', round(st.median(plain_q)) if plain_q else None, 'n', len(plain_q))
        json.dump({'rows': rows, 'median': med, 'plain_queue_med': st.median(plain_q) if plain_q else None},
                  open(os.path.join(ld, '..', f'block_breakdown_{os.path.basename(ld)}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
