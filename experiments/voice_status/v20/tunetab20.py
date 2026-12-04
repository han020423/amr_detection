"""다듬기 표 한 줄씩: python tunetab20.py 파일..."""
import json
import subprocess
import sys
import io
import contextlib
import ana20 as A

ks = ['firstC', 'sent3+', 'x:number', 'x:state', 'x:v15:battery', 'x:v15:lift', 'x:waypoints', 'x:distance', 'x:says no people', 'bat_miss', 'wp_flip',
      'say_unknown', 'say_batnormal', 'say_tracking', 'pretend_loc', 'pretend_lift', 'words']
for n in sys.argv[1:]:
    with contextlib.redirect_stdout(io.StringIO()):
        d = A.quick('tune', n)
    f, m = d['full'], d['missing']
    print(n.split('/')[-1][:16].ljust(16), d['ms_med_90'], ' '.join(f"{k.replace('x:', '')}={f.get(k, 0)}/{m.get(k, 0)}" for k in ks))
