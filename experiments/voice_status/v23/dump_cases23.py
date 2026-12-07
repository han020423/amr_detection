"""노드 오프라인 비교용 사례 꺼내기(12/07). v23 시험 기록(bench23) 한 파일에서 (스냅샷 f, 사실 글, 안내 종류, LLM 원문, 시험 결과)를 pickle로 저장.
노드 쪽 tools/compare_v23.py가 이것을 읽어 Writer23.write_facts에 같은 사실 글·같은 LLM 원문을 넣고 글자까지 비교한다.
    python dump_cases23.py <표본 nn|nm> <기록 이름(nn_P 등)> <출력 pkl>
(엔진 모듈 이름이 노드 복사본과 같아 한 프로세스에서 둘 다 부르지 않으려고 둘로 나눔)
"""
import json
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench23 as B  # noqa: E402


def main():
    smp, name, out = sys.argv[1], sys.argv[2], sys.argv[3]
    status, _ = B.samples(smp)
    if smp in ('nn', 'nm'):
        import scen23  # noqa: F401
    snaps = B.BF.snapshots('test', status)
    X = {(k, x['t_start']): x for k, x in status}
    cases = []
    for line in open(os.path.join(B.RES, name + '.jsonl'), encoding='utf-8'):
        r = json.loads(line)
        if r['kind'] != 'status' or r.get('dup'):
            continue
        k = (r['run'], r['t_run'])
        x = X[k]
        cases.append({'key': k, 'f': snaps[k[0]][round(x['t_start'], 2)], 'facts': x['facts'], 'purpose': x.get('purpose'),
                      'outs': r['outs'], 'user_control': r['user_control'], 'control': r.get('control'), 'public': r.get('public'),
                      'okC': r.get('okC'), 'whyC': r.get('whyC'), 'public_ok': r.get('check_public_ok'), 'outC': r.get('outC'),
                      'control_tmpl': r.get('control_tmpl')})
    pickle.dump(cases, open(out, 'wb'))
    print(name, '사례', len(cases))


if __name__ == '__main__':
    main()
