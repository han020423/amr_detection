"""장면 기능 넣기 전후 부하 기록: CPU 사용률, YOLO(/objects)·detections Hz, 처리 시간, 온도.

예: ros2 run amr_vision measure_load --seconds 60 --label before --output ~/load_before.json
    (detections_enable:=true로 다시 실행한 뒤) --label after --output ~/load_after.json
Linux /proc·/sys만 읽는다. 실제 수신한 메시지 수로 Hz를 계산한다. 노드는 실행 중이어야 한다.
"""
import argparse
import json
import os
from pathlib import Path
import time

import rclpy
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from diagnostic_msgs.msg import DiagnosticArray
from vision_msgs.msg import Detection2DArray
from amr_vision_msgs.msg import TrackedObjectArray


def system_cpu():
    fields = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
    idle = fields[3] + fields[4]
    return sum(fields), idle


def find_vision_pids():
    """측정 대상 vision_node: 이 터미널과 같은 ROS_DOMAIN_ID이고 멈춰 있지 않은(Ctrl+Z 등) 프로세스.

    다른 domain의 시험 노드나 일시정지된 예전 노드까지 CPU에 합치지 않기 위해서다.
    반환: (대상 pid 목록, 제외한 [(pid, 이유)])
    """
    domain = os.environ.get("ROS_DOMAIN_ID", "0")
    pids, skipped = [], []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")
            if "amr_vision/vision_node" not in command:
                continue
            state = (entry / "stat").read_text().rsplit(")", 1)[1].split()[0]
            env = dict(line.split("=", 1) for line in
                       (entry / "environ").read_bytes().decode(errors="ignore").split("\0") if "=" in line)
        except OSError:
            continue
        pid = int(entry.name)
        if state in ("T", "t", "Z"):
            skipped.append((pid, f"멈춤/종료 상태({state})"))
        elif env.get("ROS_DOMAIN_ID", "0") != domain:
            skipped.append((pid, f"다른 domain({env.get('ROS_DOMAIN_ID', '0')})"))
        else:
            pids.append(pid)
    return pids, skipped


def process_ticks(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return int(fields[11]) + int(fields[12])
    except OSError:
        return None


def temperatures():
    values = {}
    for zone in Path("/sys/class/thermal").glob("thermal_zone*"):
        try:
            values[f"{zone.name}:{(zone / 'type').read_text().strip()}"] = int((zone / "temp").read_text()) / 1000.
        except (OSError, ValueError):
            continue
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=float, default=60.)
    parser.add_argument("--label", default="")
    parser.add_argument("--output", type=Path)
    args, ros_args = parser.parse_known_args()
    pids, skipped = find_vision_pids()
    for pid, reason in skipped:
        print(f"제외: vision_node pid {pid} — {reason}")
    if not pids:
        raise SystemExit("이 ROS_DOMAIN_ID에서 실행 중인 vision_node를 찾지 못했습니다. 노드를 먼저 실행하세요.")
    if len(pids) > 1:
        print(f"주의: 같은 domain에 vision_node가 {len(pids)}개입니다({pids}). CPU는 합산됩니다. 하나만 실행하세요.")
    rclpy.init(args=ros_args)
    node = rclpy.create_node("amr_vision_measure_load")
    reliable = QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE)
    counts = dict(objects=0, detections=0)
    status = {}
    node.create_subscription(TrackedObjectArray, "/amr/vision/objects", lambda m: counts.__setitem__("objects", counts["objects"] + 1), reliable)
    node.create_subscription(Detection2DArray, "/amr/vision/detections", lambda m: counts.__setitem__("detections", counts["detections"] + 1), reliable)
    def status_received(msg):
        for item in msg.status:
            status.update({kv.key: kv.value for kv in item.values})
    node.create_subscription(DiagnosticArray, "/amr/vision/status", status_received, reliable)
    ticks_per_second, cores = os.sysconf("SC_CLK_TCK"), os.cpu_count()
    samples, temps = [], []
    total0, idle0 = system_cpu()
    proc0 = {pid: process_ticks(pid) for pid in pids}
    started = last = time.monotonic()
    last_counts, last_total, last_idle, last_proc = dict(counts), total0, idle0, dict(proc0)
    try:
        while time.monotonic() - started < args.seconds:
            rclpy.spin_once(node, timeout_sec=.05)
            now = time.monotonic()
            if now - last < 1.:
                continue
            total, idle = system_cpu()
            proc = {pid: process_ticks(pid) for pid in pids}
            used = sum(proc[p] - last_proc[p] for p in pids if proc[p] is not None and last_proc[p] is not None)
            samples.append(dict(t=round(now - started, 2),
                system_cpu_percent=100. * (1 - (idle - last_idle) / max(1, total - last_total)),
                vision_cpu_percent_of_one_core=100. * used / ticks_per_second / (now - last),
                objects_hz=(counts["objects"] - last_counts["objects"]) / (now - last),
                detections_hz=(counts["detections"] - last_counts["detections"]) / (now - last)))
            temps.append(temperatures())
            last, last_counts, last_total, last_idle, last_proc = now, dict(counts), total, idle, proc
    finally:
        node.destroy_node()
        rclpy.shutdown()
    duration = time.monotonic() - started
    total, idle = system_cpu()
    proc = {pid: process_ticks(pid) for pid in pids}
    used = sum(proc[p] - proc0[p] for p in pids if proc[p] is not None and proc0[p] is not None)
    peak = {}
    for sample in temps:
        for key, value in sample.items():
            peak[key] = max(peak.get(key, value), value)
    keys = ("person_fusion", "execution_device", "processing_ms", "average_output_fps", "detections_enabled",
            "scene_ms", "obstacle_ms", "embedding_ms", "detections_output_fps", "registry_state",
            "embedding_device", "dropped_waiting_pairs", "error_frames", "scene_errors", "detections_stale")
    result = dict(label=args.label, seconds=round(duration, 1), cpu_cores=cores, vision_pids=pids,
        skipped_pids=[dict(pid=p, reason=r) for p, r in skipped],
        system_cpu_percent=100. * (1 - (idle - idle0) / max(1, total - total0)),
        vision_cpu_percent_of_one_core=100. * used / ticks_per_second / duration,
        objects_hz=counts["objects"] / duration, detections_hz=counts["detections"] / duration,
        temperature_peak_c=peak, last_status={k: status[k] for k in keys if k in status}, samples=samples)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.expanduser().parent.mkdir(parents=True, exist_ok=True)
        args.output.expanduser().write_text(text, encoding="utf-8")
    summary = {k: result[k] for k in ("label", "seconds", "system_cpu_percent", "vision_cpu_percent_of_one_core",
                                      "objects_hz", "detections_hz")}
    print(json.dumps(dict(summary, temperature_peak_c=peak, last_status=result["last_status"]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
