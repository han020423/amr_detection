"""engine_v6/가 experiments/voice_status v6 엔진과 한 글자도 다르지 않은지(저장소 안에서만 의미 있음)."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.normpath(os.path.join(HERE, '..', '..', '..', '..', 'experiments', 'voice_status'))


@pytest.mark.skipif(not os.path.isdir(EXP), reason='experiments 폴더 없음(설치본)')
def test_engine_copy_same():
    r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'tools', 'sync_engine.py'), '--check'], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
