"""v13 측정: v12 bench_fast를 prompts13으로 돌린다.
    python bench13.py --method split13 --sample tune|test --name <이름> [--only-purpose] [--no-summary]
--only-purpose: 주변 안내가 있는 요청만(다듬기 때 주변 호출만 보려고).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v12'))
import prompts13  # noqa: E402
import bench_fast as BF  # noqa: E402

BF.P = prompts13
if '--only-purpose' in sys.argv:
    sys.argv.remove('--only-purpose')
    _tune, _samples = BF.tune_samples, BF.B.samples
    BF.tune_samples = lambda: ([s for s in _tune()[0] if s[1].get('purpose')], _tune()[1])
    BF.B.samples = lambda *a: ([s for s in _samples(*a)[0] if s[1].get('purpose')], _samples(*a)[1])

if __name__ == '__main__':
    BF.main()
