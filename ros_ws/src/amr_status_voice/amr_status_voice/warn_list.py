"""경고·오류 목록(12/24 사용자와 확정, AMR-02 config/warn_list_amr02.yaml).

엔진 이상 목록(facts6)의 장치 진단(/diagnostics level ≥ 1)과 우리 신호 끊김(카메라)을 표 항목으로 바꾼다.
- 바뀐 이상: {'kind': 'warn', 'what': 표의 LLM 말, 'id', 'row', 'stage', 'side', 'on_s', 'raw'}.
  'what'만 사실 글(LLM 입력)·상태 열쇠에 들어가고, 진단 원문(이름·글)은 'raw'에만 둔다(노드는 기록 파일 warn_log에만 씀).
- 켜짐 초: 경고 anomaly.warn_on_s(facts6 깜빡임 거르기, 3초), 오류 warn_list.error_on_s(1초). 꺼짐은 둘 다 anomaly.warn_off_s(5초).
- 문장(관제 켜짐·풀림·같은 쪽 정지 때 붙이는 말, 주변 오류 문장)은 표에 적은 영어·한국어 그대로(번역 모델 안 거침).
"""
import os

STAGES = ('warning', 'error')
SIDES = (None, 'front', 'rear')
LANGS = ('en', 'ko')
BANNED = ('오염', '창 닦', '먼지', 'contamina', 'dirt', 'dust', 'clean')  # 원인 단정 금지(사용자 12/24: 그 경고는 더러워서 나는 게 아님)


def _fmt(x, device):
    if isinstance(x, dict):
        return {k: _fmt(v, device) for k, v in x.items()}
    return x.replace('{device}', device) if isinstance(x, str) else x


def find_file(name, base=None):
    """설정의 파일 이름 → 경로. 절대 경로면 그대로, 아니면 설정 yaml 폴더·패키지 config(소스)·설치 share 순서로 찾음."""
    if os.path.isabs(name):
        return name
    cands = [os.path.join(base, name)] if base else []
    here = os.path.dirname(os.path.abspath(__file__))
    cands.append(os.path.join(here, '..', 'config', name))
    try:
        from ament_index_python.packages import get_package_share_directory
        cands.append(os.path.join(get_package_share_directory('amr_status_voice'), 'config', name))
    except Exception:
        pass
    for c in cands:
        if os.path.isfile(c):
            return os.path.normpath(c)
    raise FileNotFoundError(f'경고·오류 목록 파일 없음: {name} (찾은 곳: {cands})')


class WarnList:
    def __init__(self, rows, error_on_s=1.0):
        self.rows = rows
        self.error_on_s = float(error_on_s)
        self.check()

    @classmethod
    def load(cls, path, error_on_s=1.0):
        import yaml
        d = yaml.safe_load(open(path, encoding='utf-8'))
        return cls(d['rows'], error_on_s)

    def check(self):
        """표가 규칙에 맞는지(틀리면 켤 때 바로 알림): 단계·쪽, 영어·한국어 짝, 주변 문장은 오류만, 금지어 없음."""
        ids = set()
        for r in self.rows:
            assert r['id'] not in ids, f"같은 id: {r['id']}"
            ids.add(r['id'])
            assert r['stage'] in STAGES and r.get('side') in SIDES, r['id']
            assert r['llm'] and set(r['control']) >= {'appear', 'clear'}, r['id']
            assert not r.get('public') or r['stage'] == 'error', f"주변 문장은 오류만: {r['id']}"
            for part in list(r['control'].values()) + list((r.get('public') or {}).values()):
                assert set(part) == set(LANGS), r['id']
            for s in self.texts(r):
                assert not [b for b in BANNED if b in s.lower()], f"금지어: {r['id']} {s}"

    @staticmethod
    def texts(r):
        out = [r['llm'], r['item']]
        for part in list(r['control'].values()) + list((r.get('public') or {}).values()):
            out += [part[x] for x in LANGS]
        return out

    def match(self, a):
        """이상 하나 → (표 줄, 장치 이름) 또는 (None, None)."""
        if a['kind'] == 'diag' and a.get('src') is not None:
            d = a['src']
            name = str(d.get('name', ''))
            dev, _, rest = name.partition(':')
            dev = dev.strip()
            level = 'error' if int(d.get('level', 0)) >= 2 else 'warning'
            text = (rest + ' ' + str(d.get('message', ''))).lower()
            for r in self.rows:
                m = r['match']
                if m.get('kind', 'diag') != 'diag':
                    continue
                if m.get('device', '*') not in ('*', dev) or m.get('level', level) != level:
                    continue
                if m.get('text') and m['text'].lower() not in text:
                    continue
                return r, dev or name
            return None, None
        if a['kind'] == 'sensor_lost':
            for r in self.rows:
                m = r['match']
                if m.get('kind') == 'sensor_lost' and m.get('signal') == a['what']:
                    return r, a['what']
        return None, None

    def item(self, a):
        r, dev = self.match(a)
        if r is None:
            return None
        rr = _fmt(r, dev) if '*' == r['match'].get('device') else r
        out = {'kind': 'warn', 'what': rr['llm'], 'id': r['id'] + (':' + dev if r['match'].get('device') == '*' else ''),
               'row': rr, 'stage': r['stage'], 'side': r.get('side'), 'raw': a['what']}
        if r['stage'] == 'error':
            out['on_s'] = self.error_on_s
        return out

    def map(self, an):
        """facts6 warn_map: 표에 맞는 이상은 표 항목으로(LLM 말이 같은 항목 둘이면 하나, 예 앞 라이다 State 경고와 다른 앞 라이다 경고), 나머지는 그대로."""
        out, seen = [], set()
        for a in an:
            w = self.item(a)
            if w is None:
                out.append(a)
            elif w['what'] not in seen:
                seen.add(w['what'])
                out.append(w)
        return out

    def public_texts(self, lang='ko'):
        return sorted({p[lang] for r in self.rows for p in (r.get('public') or {}).values() if '{device}' not in p[lang]})
