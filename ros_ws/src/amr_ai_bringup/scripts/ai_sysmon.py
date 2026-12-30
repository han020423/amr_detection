#!/usr/bin/env python3
"""AI 시험 중 IPC 상태 기록(읽기만). 묶음 실행 record:=true가 실행 폴더의 sysmon.jsonl로 켠다(12/30).

  python3 ai_sysmon.py --out sysmon.jsonl [--period 2] [--top 12] [--once]

2초마다 한 줄(JSON): 시각, 부하, 전체 CPU 사용률(user·nice·sys·idle), CPU·메모리 대기 압력(PSI avg10),
메모리, 온도 최고값, CPU를 많이 쓴 프로세스(그 2초 동안의 순간값 %, nice, 메모리, 명령 앞부분), 새 커널 메시지(읽을 수 있으면).
ps의 %CPU는 켜진 뒤 평균이라 순간 부하를 가리므로 /proc/<pid>/stat의 utime+stime 차이로 직접 잰다.
매 줄 flush·fsync해서 IPC가 갑자기 멈춰도 직전까지 남는다.
"""
import argparse
import glob
import json
import os
import subprocess
import time

CLK = os.sysconf('SC_CLK_TCK')


def cpu_total():
    v = [int(x) for x in open('/proc/stat').readline().split()[1:8]]
    return dict(user=v[0], nice=v[1], sys=v[2], idle=v[3] + v[4], irq=v[5] + v[6])


def procs():
    out = {}
    for d in glob.glob('/proc/[0-9]*'):
        try:
            raw = open(d + '/stat').read()
            rest = raw[raw.rindex(')') + 2:].split()
            out[int(d[6:])] = (int(rest[11]) + int(rest[12]), int(rest[16]), int(rest[21]) * os.sysconf('SC_PAGE_SIZE'))
        except (OSError, ValueError, IndexError):
            pass
    return out


def cmdline(pid):
    try:
        return open(f'/proc/{pid}/cmdline', 'rb').read().replace(b'\0', b' ').decode(errors='replace').strip()[:140]
    except OSError:
        return ''


def psi(name):
    try:
        line = open(f'/proc/pressure/{name}').readline()
        return float(line.split('avg10=')[1].split()[0])
    except (OSError, IndexError, ValueError):
        return None


def mem():
    m = {}
    for line in open('/proc/meminfo'):
        k, v = line.split(':')
        m[k] = int(v.split()[0]) // 1024
    return dict(total_mb=m['MemTotal'], avail_mb=m['MemAvailable'], swap_used_mb=m['SwapTotal'] - m['SwapFree'])


def temp_max():
    vals = []
    for f in glob.glob('/sys/class/thermal/thermal_zone*/temp'):
        try:
            vals.append(int(open(f).read()) / 1000)
        except (OSError, ValueError):
            pass
    return max(vals) if vals else None


class Kernel:
    """dmesg가 읽히면(kernel.dmesg_restrict=0) 새 줄만. 안 읽히면 한 번 알리고 끔."""

    def __init__(self):
        self.seen, self.ok = None, True

    def new(self):
        if not self.ok:
            return []
        try:
            lines = subprocess.run(['dmesg', '-T'], capture_output=True, text=True, timeout=3).stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            lines = []
        if not lines:
            self.ok = False
            return ['(dmesg를 읽을 수 없음: kernel.dmesg_restrict=1이면 sudo sysctl -w kernel.dmesg_restrict=0)']
        if self.seen is None:
            self.seen = len(lines)
            return []
        fresh, self.seen = lines[self.seen:], len(lines)
        return fresh[-20:]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', required=True)
    p.add_argument('--period', type=float, default=2.0)
    p.add_argument('--top', type=int, default=12)
    p.add_argument('--once', action='store_true', help='한 줄만 쓰고 끝(시험용)')
    a = p.parse_args()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or '.', exist_ok=True)
    kern = Kernel()
    c0, p0, t0 = cpu_total(), procs(), time.monotonic()
    with open(a.out, 'a', encoding='utf-8') as fo:
        while True:
            time.sleep(a.period)
            c1, p1, t1 = cpu_total(), procs(), time.monotonic()
            d = {k: c1[k] - c0[k] for k in c1}
            total = sum(d.values()) or 1
            wall = (t1 - t0) * CLK
            top = sorted(((pid, (v[0] - p0[pid][0]) / wall * 100, v[1], v[2]) for pid, v in p1.items() if pid in p0),
                         key=lambda x: -x[1])[:a.top]
            row = dict(t=time.strftime('%H:%M:%S'), load=os.getloadavg()[0],
                       cpu={k: round(100 * v / total, 1) for k, v in d.items()},
                       psi_cpu=psi('cpu'), psi_mem=psi('memory'), mem=mem(), temp_max=temp_max(),
                       top=[dict(pid=pid, pct=round(pct, 1), nice=ni, rss_mb=rss // 1048576, cmd=cmdline(pid))
                            for pid, pct, ni, rss in top if pct >= 0.5],
                       kernel=kern.new())
            fo.write(json.dumps(row, ensure_ascii=False) + '\n')
            fo.flush()
            os.fsync(fo.fileno())
            if a.once:
                return
            c0, p0, t0 = c1, p1, t1


if __name__ == '__main__':
    main()
