"""장애물 점구름 토픽(obstacle_points_enable) 켜기 시험(2026-11-13): 실제 amr 노드 + 기록 재생을 한 프로세스에서 돌려
/amr/vision/obstacle_points의 주기·지연·점 수·전송량과, 켰을 때 CPU·detections 주기·지연이 얼마나 바뀌는지 잰다.
inproc_test.py와 같은 구성(실제 VisionNode, ReplayNode, Mock)에 점구름 구독을 더했다. 프로세스 간 전송 지연은 빠진다.
인자: --session <amr 기록> --seconds 60 --points true/false --out <json> [--set key=value ...]
"""
import argparse
import json
import os
import sys
import tempfile
import time

import numpy as np
import rclpy
import yaml
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mock_jetson import Mock, summarize  # noqa: E402
from replay_camera import ReplayNode  # noqa: E402

SHARE = os.path.expanduser("~/amr_vision_int8_wbf_rag_ws/install/amr_vision/share/amr_vision")
YAML = "/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml"


class CloudMon(Node):
    def __init__(self):
        super().__init__("cloud_mon")
        self.rows = []
        self.create_subscription(PointCloud2, "/amr/vision/obstacle_points", self.on_cloud, qos_profile_sensor_data)

    def on_cloud(self, msg):
        now = self.get_clock().now().nanoseconds
        stamp = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        data = np.frombuffer(msg.data, np.dtype({"names": ["x", "y", "z", "height", "label"], "formats": [np.float32] * 4 + [np.uint8],
                                                 "offsets": [0, 4, 8, 12, 16], "itemsize": 20}))
        self.rows.append(dict(t=time.monotonic(), latency_ms=(now - stamp) / 1e6, points=int(msg.width), bytes=len(msg.data),
                              walls=int((data["label"] == 1).sum()), max_h=float(data["height"].max()) if len(data) else 0.0,
                              min_h=float(data["height"].min()) if len(data) else 0.0, frame=msg.header.frame_id))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--points", default="true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", action="append", default=[])
    a = ap.parse_args()
    params = yaml.safe_load(open(YAML))
    p = params["amr_vision"]["ros__parameters"]
    p.update(model_path=f"{SHARE}/models/epoch22_int8_openvino_model", coco_model_path=f"{SHARE}/models/yolo11s_coco_int8_openvino_model",
             person_fusion="wbf", backend="openvino", device="intel:cpu", show_window=False, detections_enable=True,
             registry_enable=False, hints_enable=False, image_rotation_deg=0, obstacle_points_enable=a.points == "true")
    for item in a.set:
        key, value = item.split("=", 1)
        p[key] = yaml.safe_load(value)
    path = os.path.join(tempfile.gettempdir(), "cloud_test_vision.yaml")
    yaml.safe_dump(params, open(path, "w"), allow_unicode=True)
    rclpy.init(args=["--ros-args", "--params-file", path])
    from amr_vision.node import VisionNode
    vision = VisionNode()
    mock = Mock(["det", "obj", "labels"])
    mock.send_hints = False
    cloud = CloudMon()
    executor = MultiThreadedExecutor(num_threads=4)
    for node in (vision, mock, cloud):
        executor.add_node(node)
    time.sleep(2)
    replay = ReplayNode(a.session)
    executor.add_node(replay)
    warm = 5.0
    started = time.monotonic()
    cpu0 = wall0 = None
    while time.monotonic() - started < a.seconds + warm:
        executor.spin_once(timeout_sec=0.05)
        if cpu0 is None and time.monotonic() - started >= warm:
            cpu0, wall0 = time.process_time(), time.monotonic()
            n_det0, n_cloud0 = len(mock.rows), len(cloud.rows)
    cpu = (time.process_time() - cpu0) / (time.monotonic() - wall0)
    det_rows = mock.rows[n_det0:]
    rows = [r for r in cloud.rows[n_cloud0:]]
    summary = summarize(mock, a.seconds)
    lat = np.array([r["latency_ms"] for r in det_rows]) if det_rows else np.array([0.0])
    out = dict(points_enabled=a.points == "true", session=a.session, seconds=a.seconds,
               cpu_cores=round(cpu, 2), detections_hz=round(len(det_rows) / a.seconds, 2),
               detections_latency_ms=dict(median=round(float(np.median(lat)), 1), p95=round(float(np.percentile(lat, 95)), 1)),
               obstacles_per_frame=summary["obstacles_per_frame"], replay_sent=replay.sent,
               cloud_stats={k: v for k, v in vision.cloud_stats.items()})
    if rows:
        cl = np.array([r["latency_ms"] for r in rows])
        pts = np.array([r["points"] for r in rows])
        out["cloud"] = dict(hz=round(len(rows) / a.seconds, 2), latency_ms=dict(median=round(float(np.median(cl)), 1), p95=round(float(np.percentile(cl, 95)), 1)),
                            points=dict(median=int(np.median(pts)), p95=int(np.percentile(pts, 95)), max=int(pts.max())),
                            kb_per_msg=round(float(np.mean([r["bytes"] for r in rows])) / 1024, 1),
                            mb_per_s=round(sum(r["bytes"] for r in rows) / a.seconds / 1e6, 2),
                            wall_point_share=round(float(np.sum([r["walls"] for r in rows]) / max(1, pts.sum())), 3),
                            height_range=[round(min(r["min_h"] for r in rows), 3), round(max(r["max_h"] for r in rows), 3)],
                            frame_id=rows[-1]["frame"])
    json.dump(out, open(a.out, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1), flush=True)
    vision.close()
    for node in (replay, mock, cloud, vision):
        node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
