#!/usr/bin/env python3
"""다리 노드 한 프로세스 시험(개발 PC 전용). 다리 노드 + 받는 쪽 확인 노드(+ 선택: amr_vision)를 한 프로세스에 띄운다.

개발 PC WSL은 방화벽 때문에 ROS 도메인 61(실제 장비와 이어짐)에서만 프로세스끼리 통신된다. 그래서 같은 프로세스 안에서 시험한다.
가짜 서버는 별도 프로세스(tools/fake_pair_server.py 등)로 띄우거나 --inproc-server로 이 프로세스 안에 띄운다.

  python3 bridge_check.py --source pair --seconds 30 --json-out result.json
  python3 bridge_check.py --source pair --vision-params <vision_conveyor.yaml> --model-dir <models 폴더>
  python3 bridge_check.py --source pair --inproc-server --record <녹화> --scenario   # 멈춤·끊김·서버 재시작
  (pair의 --inproc-server는 기본으로 제어 실제 구현 복사본(fake_control_rgbd_server)을 씀. 처음 설계 형식은 --server spec)

확인하는 것: 토픽별 주기·크기·형식, 네 토픽 stamp·frame_id 일치, amr_vision validate_pair 통과,
다리 지연(받기→발행), 영상 나이(받은 시각 − X-Stamp), 받는 쪽까지 지연(확인 노드가 받은 시각 − stamp).
"""
import argparse
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import rclpy
from rclpy.executors import MultiThreadedExecutor, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, Image

from amr_camera_bridge.node import CameraBridge

TOPICS = dict(color=(Image, "/camera/color/image_raw"), depth=(Image, "/camera/depth/image_raw"),
              color_info=(CameraInfo, "/camera/color/camera_info"), depth_info=(CameraInfo, "/camera/depth/camera_info"))


def stamp_ns(stamp):
    return stamp.sec*1_000_000_000 + stamp.nanosec


def summary(values):
    if not len(values):
        return None
    a = np.asarray(values, float)
    return dict(n=int(a.size), mean=round(float(a.mean()), 2), p50=round(float(np.percentile(a, 50)), 2),
                p95=round(float(np.percentile(a, 95)), 2), max=round(float(a.max()), 2))


class Checker(Node):
    """VLM·amr_vision처럼 BEST_EFFORT(sensor_data)로 구독."""

    def __init__(self):
        super().__init__("bridge_checker")
        self.rows = {key: [] for key in TOPICS}
        self.msgs = {key: {} for key in TOPICS}       # stamp → 메시지(최근 몇 개, validate_pair용)
        self.lock = threading.Lock()
        for key, (kind, topic) in TOPICS.items():
            self.create_subscription(kind, topic, lambda msg, k=key: self.got(k, msg), qos_profile_sensor_data)
        self.vision = dict(detections=[], objects=[], status=[])

    def got(self, key, msg):
        now = time.time()
        row = dict(t=now, m=time.monotonic(), stamp=stamp_ns(msg.header.stamp), frame=msg.header.frame_id, w=msg.width, h=msg.height)
        if isinstance(msg, Image):
            row.update(enc=msg.encoding, step=msg.step, size=len(msg.data))
        else:
            row.update(k=list(msg.k), d=list(msg.d), model=msg.distortion_model)
        with self.lock:
            self.rows[key].append(row)
            box = self.msgs[key]
            box[row["stamp"]] = (now, msg)
            if len(box) > 30:
                del box[min(box)]

    def watch_vision(self):
        from amr_vision_msgs.msg import TrackedObjectArray
        from diagnostic_msgs.msg import DiagnosticArray
        from vision_msgs.msg import Detection2DArray
        reliable = QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(Detection2DArray, "/amr/vision/detections",
                                 lambda m: self.vision["detections"].append((time.time(), stamp_ns(m.header.stamp), len(m.detections))), reliable)
        self.create_subscription(TrackedObjectArray, "/amr/vision/objects",
                                 lambda m: self.vision["objects"].append((time.time(), stamp_ns(m.header.stamp), len(m.objects),
                                                                          [o.class_name for o in m.objects])), reliable)
        self.create_subscription(DiagnosticArray, "/amr/vision/status",
                                 lambda m: self.vision["status"].append({kv.key: kv.value for s in m.status for kv in s.values}), reliable)


def topic_report(rows, since):
    rows = [r for r in rows if r["t"] >= since]
    if not rows:
        return dict(count=0)
    t = np.array([r["m"] for r in rows])   # 주기·간격은 단조 시계(WSL 시스템 시계가 튀는 일이 있음)
    gaps = np.diff(t)*1000. if len(t) > 1 else np.array([])
    out = dict(count=len(rows), hz=round((len(rows)-1)/max(t[-1]-t[0], 1e-6), 2), gap_ms=summary(gaps),
               frame_ids=sorted({r["frame"] for r in rows}), size=sorted({f"{r['w']}x{r['h']}" for r in rows}),
               recv_minus_stamp_ms=summary([(r["t"]*1e9 - r["stamp"])/1e6 for r in rows]))
    if "enc" in rows[0]:
        out.update(encodings=sorted({r["enc"] for r in rows}), steps=sorted({r["step"] for r in rows}),
                   bytes=sorted({r["size"] for r in rows}))
    else:
        out.update(k=rows[-1]["k"], d=rows[-1]["d"], distortion_model=rows[-1]["model"])
    return out


def validate_with_amr_vision(checker, max_age_ms=500., slop_ms=15.):
    """amr_vision이 실제로 쓰는 검사(validation.validate_pair)를 같은 stamp 네 메시지에 돌린다."""
    try:
        from amr_vision.validation import validate_pair
    except ImportError as exc:
        return dict(skipped=f"amr_vision 없음: {exc}")
    with checker.lock:
        boxes = {k: dict(v) for k, v in checker.msgs.items()}
    stamps = sorted(set(boxes["color"]) & set(boxes["depth"]) & set(boxes["color_info"]) & set(boxes["depth_info"]))
    ok, errors = 0, {}
    for stamp in stamps:
        recv, color = boxes["color"][stamp]
        try:
            validate_pair(color, boxes["depth"][stamp][1], boxes["color_info"][stamp][1], boxes["depth_info"][stamp][1],
                          int(recv*1e9), max_age_ms, slop_ms)
            ok += 1
        except ValueError as exc:
            errors[str(exc)] = errors.get(str(exc), 0) + 1
    return dict(checked=len(stamps), passed=ok, errors=errors)


def stamp_match(checker, since):
    with checker.lock:
        sets = {k: {r["stamp"] for r in rows if r["t"] >= since} for k, rows in checker.rows.items()}
    color = sets["color"]
    if not color:
        return dict(color=0)
    return dict(color=len(color), **{f"color_with_{k}": round(len(color & sets[k])/len(color), 4)
                                     for k in ("depth", "color_info", "depth_info")})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--source", choices=("pair", "mjpeg"), default="pair")
    p.add_argument("--url", default="")
    p.add_argument("--seconds", type=float, default=30.)
    p.add_argument("--warmup", type=float, default=3.)
    p.add_argument("--camera-info-file", default="")
    p.add_argument("--rotate-deg", type=int, default=0)
    p.add_argument("--qos", default="default")
    p.add_argument("--executor", choices=("multi", "single", "split"), default="split",
                   help="split(기본) = 노드마다 SingleThreadedExecutor 스레드(amr_vision·VLM처럼) / single = 하나 / "
                        "multi = MultiThreadedExecutor(rclpy 다중 스레드 실행기는 받는 쪽에 30ms쯤 더해 지연 측정에 안 맞음)")
    p.add_argument("--compare-record", help="녹화 폴더: 받은 깊이가 원본 mm와 똑같은지, 컬러가 같은 JPEG를 푼 것과 똑같은지 확인")
    p.add_argument("--compare-depth-scale-mm", type=float, default=1.0, help="가짜 서버 --depth-scale-mm와 같게")
    p.add_argument("--json-out")
    p.add_argument("--save-dir", help="첫 컬러·깊이를 png로 저장(눈으로 확인용)")
    p.add_argument("--vision-params", help="주면 amr_vision을 같은 프로세스에 띄움(start_camera 없이 토픽만 받음)")
    p.add_argument("--model-dir", help="epoch22_int8_openvino_model·yolo11s_coco_int8_openvino_model가 있는 폴더")
    p.add_argument("--inproc-server", action="store_true", help="가짜 서버를 이 프로세스 안에 띄움(시나리오 시험용)")
    p.add_argument("--record", help="--inproc-server용 녹화 폴더(없으면 만든 영상)")
    p.add_argument("--scenario", action="store_true", help="--inproc-server: 5초 멈춤 → 끊기 → 서버 껐다 켜기")
    p.add_argument("--server", choices=("control", "spec"), default="control",
                   help="pair --inproc-server: control = 제어 실제 구현 복사본 / spec = 처음 설계 형식(fake_pair_server)")
    a = p.parse_args()

    server = None
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if a.inproc_server:
        from fake_common import load_record, synthetic
        import fake_mjpeg_server
        import fake_pair_server
        frames, info = load_record(a.record) if a.record else synthetic()
        make = (lambda port: fake_pair_server.make_server(frames, info, port=port)) if a.source == "pair" else \
               (lambda port: fake_mjpeg_server.make_server(frames, port=port))
        if a.source == "pair" and a.server == "control":
            import fake_control_rgbd_server
            make = lambda port: fake_control_rgbd_server.FakeControl(frames, info, port=port)
        server = make(0)
        if a.scenario and a.server == "control" and a.source == "pair":
            server.pause()            # 시작 때 아직 영상 없음 → /info 503
        server = server.start()
        a.url = f"http://127.0.0.1:{server.port}" + ("/stream.mjpg" if a.source == "mjpeg" else "")

    ros_args = []
    if a.vision_params:
        # vision.launch.py 기본값과 같게(OpenVINO INT8 CPU + 사람 WBF), 창·기록·등록 검색은 끔
        overlay = dict(amr_vision=dict(ros__parameters=dict(show_window=False, record_enable=False, registry_enable=False,
                                                            backend="openvino", device="intel:cpu", person_fusion="wbf",
                                                            ov_precision="auto")))
        if a.model_dir:
            overlay["amr_vision"]["ros__parameters"].update(
                model_path=os.path.join(a.model_dir, "epoch22_int8_openvino_model"),
                coco_model_path=os.path.join(a.model_dir, "yolo11s_coco_int8_openvino_model"))
        tmp = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
        json.dump(overlay, tmp)       # JSON은 YAML이기도 함
        tmp.close()
        ros_args = ["--ros-args", "--params-file", a.vision_params, "--params-file", tmp.name]
    rclpy.init(args=["bridge_check"] + ros_args)
    bridge = CameraBridge(source=a.source, url=a.url, camera_info_file=a.camera_info_file, rotate_deg=a.rotate_deg,
                          qos=a.qos, stats_interval_s=5.0, warn_interval_s=5.0)
    checker = Checker()
    nodes = [bridge, checker]
    vision = None
    if a.vision_params:
        from amr_vision.node import VisionNode
        vision = VisionNode()
        checker.watch_vision()
        nodes.append(vision)
    executors = []
    if a.executor == "split":
        for node in nodes:
            executors.append(SingleThreadedExecutor())
            executors[-1].add_node(node)
    else:
        executors.append(MultiThreadedExecutor(num_threads=4) if a.executor == "multi" else SingleThreadedExecutor())
        for node in nodes:
            executors[0].add_node(node)
    for executor in executors:
        threading.Thread(target=executor.spin, daemon=True).start()

    events, stalled = [], []
    start, start_m = time.time(), time.monotonic()   # 시간표는 단조 시계(WSL 시스템 시계가 튀는 일이 있음)
    since = start + a.warmup
    plan = []
    control = a.scenario and a.source == "pair" and a.server == "control" and server is not None
    if control:
        # (시각, 조작, 설명, 다시 영상이 나올 수 있는 시각까지 더할 초)
        plan = [(2, "resume", "카메라 첫 영상(그 전엔 /info 503)", 0), (5, "pause", "카메라 멈춤 3초(/pair 204)", None),
                (8, "resume", "다시 찍음", 0), (10, "error", "카메라 오류 1초(store.invalidate)", None),
                (11, "resume", "오류 풀림", 0), (13, "recalibrate", "보정값 다시 읽음(번호 이어짐, calibration_id만 바뀜)", 0),
                (15, "restart0", "제어 재시작, 포트 안 닫힘(번호 1부터·새 calibration_id)", 0),
                (19, "restart3", "제어 재시작, 포트 3초 닫힘(번호 1부터·새 calibration_id)", 3)]
        a.seconds = max(a.seconds, 28)
    elif a.scenario and server is not None:
        plan = [(5, "pause", "카메라 멈춤(서버 204) 3초"), (8, "resume", "다시 찍음"),
                (11, "drop", "연결 강제로 끊기"), (14, "stop", "서버 끄기 3초"), (17, "start", "서버 다시 켜기(번호 1부터)")]
        a.seconds = max(a.seconds, 24)
    port = server.port if server else None
    try:
        while time.monotonic() - start_m < a.seconds:
            el = time.monotonic() - start_m
            while plan and el >= plan[0][0]:
                _, action, text, *back = plan.pop(0)
                now_m = time.monotonic()
                if control:
                    if action == "resume":
                        server.resume()
                    elif action == "pause":
                        server.pause()
                    elif action == "error":
                        server.pause()
                        server.invalidate()
                    elif action == "recalibrate":
                        server.recalibrate()
                    elif action == "restart0":
                        server.restart(0)
                    elif action == "restart3":
                        threading.Thread(target=server.restart, args=(3,), daemon=True).start()
                    events.append(dict(t=round(el, 2), action=text, published=bridge.published,
                                       back_m=None if back[0] is None else ("reopen" if action == "restart3" else now_m + back[0])))
                    continue
                if action == "pause":
                    server.producer.paused.set()
                elif action == "resume":
                    server.producer.paused.clear()
                elif action == "drop":
                    server.drop_connections()
                elif action == "stop":
                    server.stop()
                elif action == "start":
                    server = make(port).start()
                events.append(dict(t=round(el, 2), action=text, published=bridge.published))
            stalled.append((round(el, 2), bridge.stalled_since is not None, bridge.published))
            time.sleep(0.05)
        if a.save_dir:
            save_first(checker, Path(a.save_dir).expanduser())
        bridge_samples = [x for x in list(bridge.samples) if x[0] >= since]
        report = dict(
            source=a.source, url=a.url, seconds=a.seconds, warmup=a.warmup, qos=a.qos, executor=a.executor,
            topics={k: topic_report(rows, since) for k, rows in checker.rows.items()},
            stamp_match=stamp_match(checker, since),
            amr_vision_validate_pair=validate_with_amr_vision(checker),
            bridge=dict(status=bridge.status(),
                        age_ms=summary([x[1] for x in bridge_samples]),
                        bridge_ms=summary([x[2] for x in bridge_samples]),
                        decode_ms=summary([x[3] for x in bridge_samples])))
        if a.compare_record:
            report["compare_record"] = compare_record(checker, a.compare_record, a.rotate_deg, a.compare_depth_scale_mm)
        if events:
            report["scenario"] = dict(events=events, stall_windows=stall_windows(stalled))
            if control:
                report["scenario"]["recovery"] = recovery(checker, events, server)
        if vision is not None:
            v = checker.vision
            det = [x for x in v["detections"] if x[0] >= since]
            obj = [x for x in v["objects"] if x[0] >= since]
            names = {}
            for x in obj:
                for n in x[3]:
                    names[n] = names.get(n, 0) + 1
            report["amr_vision"] = dict(
                detections=dict(count=len(det), hz=round((len(det)-1)/max(det[-1][0]-det[0][0], 1e-6), 2) if len(det) > 1 else 0,
                                with_items=sum(1 for x in det if x[2]), latency_ms=summary([(x[0]*1e9 - x[1])/1e6 for x in det])),
                objects=dict(count=len(obj), hz=round((len(obj)-1)/max(obj[-1][0]-obj[0][0], 1e-6), 2) if len(obj) > 1 else 0,
                             class_counts=names),
                processed=vision.processed, received=vision.received, errors=vision.errors, last_error=vision.last_error)
    finally:
        for executor in executors:
            executor.shutdown(timeout_sec=2)
        for node in nodes:
            if hasattr(node, "close"):
                node.close()
            node.destroy_node()
        if server is not None:
            server.stop()
        if rclpy.ok():
            rclpy.shutdown()
    text = json.dumps(report, ensure_ascii=False, indent=1)
    print(text, flush=True)
    if a.json_out:
        Path(a.json_out).expanduser().write_text(text, encoding="utf-8")


def recovery(checker, events, server):
    """다시 영상이 나올 수 있게 된 때부터 그 뒤에 찍힌 첫 컬러를 받는 쪽이 받기까지(초)와 그 사이 컬러 간격 최대."""
    with checker.lock:
        rows = list(checker.rows["color"])
    out = []
    for e in events:
        back = e.pop("back_m", None)
        if back == "reopen":           # 포트가 실제로 다시 열린 때(닫는 데도 1초쯤 걸림)
            back = server.opened_m
        if back is None:
            continue
        first = next((r for r in rows if r["m"] >= back), None)
        before = [r for r in rows if r["m"] < back]
        out.append(dict(action=e["action"], back_to_first_s=None if first is None else round(first["m"] - back, 3),
                        gap_s=None if first is None or not before else round(first["m"] - before[-1]["m"], 3)))
    return out


def stall_windows(samples):
    """감시가 '새 영상 없음'으로 본 구간(시작, 끝)과 그사이 발행 수."""
    out, start, count = [], None, None
    for t, stalled, published in samples:
        if stalled and start is None:
            start, count = t, published
        elif not stalled and start is not None:
            out.append(dict(start=start, end=t, published_during=published - count))
            start = None
    if start is not None:
        out.append(dict(start=start, end=None, published_during=samples[-1][2] - count))
    return out


def compare_record(checker, folder, rotate_deg, depth_scale_mm=1.0):
    """받은 영상(최근 30쌍)을 원본과 비교. 깊이는 mm 그대로 같아야 하고, 컬러는 가짜 서버가 보낸 JPEG를
    같은 cv2로 푼 BGR과 픽셀 하나 안 틀려야 한다(RGB 순서·회전·잘림 확인)."""
    import cv2
    from fake_common import load_record
    from amr_camera_bridge.protocol import depth_to_mm
    frames, _ = load_record(folder)
    if depth_scale_mm != 1.0:   # 가짜 서버가 raw = mm/scale로 보내며 65535에서 잘린 것까지 기대값에 넣음
        frames = [(c, depth_to_mm(np.clip(np.rint(d/depth_scale_mm), 0, 65535).astype(np.uint16), depth_scale_mm))
                  for c, d in frames]
    turn = (lambda x: cv2.rotate(x, cv2.ROTATE_180)) if rotate_deg == 180 else (lambda x: x)
    by_depth = {turn(d).tobytes(): i for i, (_, d) in enumerate(frames)}
    with checker.lock:
        pairs = [(checker.msgs["color"][s][1], checker.msgs["depth"][s][1])
                 for s in set(checker.msgs["color"]) & set(checker.msgs["depth"])]
    depth_ok = color_ok = 0
    worst = 0
    for color, depth in pairs:
        i = by_depth.get(bytes(depth.data))
        if i is None:
            continue
        depth_ok += 1
        expect = turn(cv2.imdecode(np.frombuffer(frames[i][0], np.uint8), cv2.IMREAD_COLOR))
        got = cv2.cvtColor(np.frombuffer(bytes(color.data), np.uint8).reshape(color.height, color.width, 3), cv2.COLOR_RGB2BGR)
        diff = int(np.abs(got.astype(int) - expect.astype(int)).max())
        worst = max(worst, diff)
        color_ok += diff == 0
    return dict(pairs=len(pairs), depth_equal_to_record_mm=depth_ok, color_equal_to_jpeg_decode=color_ok, color_max_diff=worst)


def save_first(checker, folder):
    import cv2
    folder.mkdir(parents=True, exist_ok=True)
    with checker.lock:
        color = next(iter(checker.msgs["color"].values()), None)
        depth = next(iter(checker.msgs["depth"].values()), None)
    if color:
        m = color[1]
        rgb = np.frombuffer(bytes(m.data), np.uint8).reshape(m.height, m.width, 3)
        cv2.imwrite(str(folder / "bridge_color.png"), cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if depth:
        m = depth[1]
        cv2.imwrite(str(folder / "bridge_depth.png"), np.frombuffer(bytes(m.data), "<u2").reshape(m.height, m.width))


if __name__ == "__main__":
    main()
