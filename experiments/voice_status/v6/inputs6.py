"""v6 입력 층(v5 + 바뀔 때만 오는 토픽 설정).

route_status·velocity_status는 AMR 쪽 발행 방식(주기 / 바뀔 때만)을 아직 모른다. 두 가지 중 고를 수 있게 한다.
- stream : 계속 오는 값으로 본다. stale_s(3초) 넘게 안 오면 모름.
- latched: 바뀔 때만 오는 값으로 본다. 마지막 값을 유지하고, max_age_s(60초) 넘으면 모름. 끊김(이상)으로 세지 않는다.
기본은 latched. run6.py가 MODE·MAX_AGE_S를 바꿔 시험한다.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v5'))
import inputs5  # noqa: E402
from inputs5 import TOPICS, KIND, WATCH, SLOW_STALE_S, CONVERT  # noqa: E402,F401

CHANGE_ONLY = ('route_status', 'velocity_status')
MODE = 'latched'
MAX_AGE_S = 60.0


class Inputs(inputs5.Inputs):
    def get(self, key, now):
        if key in CHANGE_ONLY and key in self.at and key not in self.kind_over:
            limit = self.stale_s if MODE == 'stream' else MAX_AGE_S
            return self.val[key] if now - self.at[key] <= limit else None
        return super().get(key, now)

    def missing(self, now):
        out = super().missing(now)
        return [k for k in out if not (MODE == 'latched' and k in CHANGE_ONLY and k not in self.kind_over)]
