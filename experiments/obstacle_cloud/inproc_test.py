"""실제 amr 노드(VisionNode) + 기록 재생(ReplayNode) + 가짜 Jetson·측정(Mock)을 한 프로세스에서 돌린다.

WSL 미러 네트워크에서 프로세스끼리 ROS 발견이 안 되는 문제를 피하려고 한 프로세스(같은 context)에 넣었다.
노드 처리(YOLO·장애물·추적·힌트·칸 번호 영상)는 실제 실행과 같다. 프로세스 간 전송 지연은 빠진다.
인자: --session <amr 기록> --seconds --hints true/false --out <json> [--set key=value ...(vision.yaml 덮어쓰기)]
"""
import argparse
import json
import os
import sys
import tempfile
import time

import rclpy
import yaml
from rclpy.executors import MultiThreadedExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_jetson import Mock, summarize  # noqa: E402
from replay_camera import ReplayNode  # noqa: E402

SHARE = os.path.expanduser("~/amr_vision_int8_wbf_rag_ws/install/amr_vision/share/amr_vision")
YAML = "/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--seconds", type=float, default=90)
    ap.add_argument("--hints", default="true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", action="append", default=[])
    a = ap.parse_args()
    params = yaml.safe_load(open(YAML))
    p = params["amr_vision"]["ros__parameters"]
    p.update(model_path=f"{SHARE}/models/epoch22_int8_openvino_model", coco_model_path=f"{SHARE}/models/yolo11s_coco_int8_openvino_model",
             person_fusion="wbf", backend="openvino", device="intel:cpu", show_window=False, detections_enable=True,
             registry_enable=False, hints_enable=a.hints == "true", image_rotation_deg=0)
    for item in a.set:
        key, value = item.split("=", 1)
        p[key] = yaml.safe_load(value)
    path = os.path.join(tempfile.gettempdir(), "inproc_vision.yaml")
    yaml.safe_dump(params, open(path, "w"), allow_unicode=True)
    rclpy.init(args=["--ros-args", "--params-file", path])
    from amr_vision.node import VisionNode
    vision = VisionNode()
    # 장면 처리 시간을 프레임마다 모은다(노드 통계는 마지막 값만 있음)
    scene_times, original = [], vision.process_scene

    def timed(packet):
        t = time.perf_counter()
        try:
            return original(packet)
        finally:
            scene_times.append((time.perf_counter() - t) * 1000)
    vision.process_scene = timed
    need = ["det"] + (["obj"] if p.get("objects3d_enable", True) else []) + (["labels"] if p.get("object_labels_enable", True) else [])
    mock = Mock(need)
    executor = MultiThreadedExecutor(num_threads=4)
    for node in (vision, mock):
        executor.add_node(node)
    # 모델 준비 뒤 재생 시작(첫 프레임부터 처리되게)
    time.sleep(2)
    replay = ReplayNode(a.session)
    executor.add_node(replay)
    started = time.monotonic()
    while time.monotonic() - started < a.seconds:
        executor.spin_once(timeout_sec=0.05)
    summary = summarize(mock, a.seconds)
    status = dict(vision.scene_stats)
    summary["node_scene_stats"] = {k: status[k] for k in sorted(status) if not isinstance(status[k], (list, dict))}
    summary["replay_sent"] = replay.sent
    import numpy as np
    st = np.array(scene_times[3:]) if len(scene_times) > 3 else np.array([0.0])
    summary["scene_ms"] = dict(median=round(float(np.median(st)), 1), p90=round(float(np.percentile(st, 90)), 1), n=len(st))
    json.dump(dict(summary=summary, rows=mock.rows), open(a.out, "w"), ensure_ascii=False)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    vision.close()
    for node in (replay, mock, vision):
        node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
