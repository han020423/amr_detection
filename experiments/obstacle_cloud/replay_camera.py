"""amr 기록(1Hz 장면 기록)을 카메라 토픽으로 낸다(실제 amr 노드 시험용, 카메라 없이).

기록 한 장을 hold_s초 동안 fps로 반복(같은 영상, stamp는 발행 시각). 낸 것: /camera/color/image_raw(rgb8),
/camera/depth/image_raw(16UC1 mm, 컬러 정렬), /camera/color/camera_info, /camera/depth/camera_info(같은 K).
기록 영상은 노드 내부(정방향) 영상이라 노드는 image_rotation_deg 0으로 돌린다.
단독 실행: --session <기록 이름 앞부분> --seconds --fps --hold-s. inproc_test.py는 ReplayNode를 같은 프로세스에서 쓴다.
"""
import argparse
import glob
import json
import os
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image


def load_records(session):
    folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{session}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{session}*")))[0]
    recs = []
    for p in glob.glob(os.path.join(folder, "*_scene.json")):
        try:
            recs.append(json.load(open(p)))
        except Exception:
            pass
    recs.sort(key=lambda r: r["stamp_ns"])
    return folder, recs


class ReplayNode(Node):
    def __init__(self, session, fps=10.0, hold_s=1.0):
        super().__init__("replay_camera")
        self.folder, self.recs = load_records(session)
        self.hold_s, self.index, self.sent, self.started = hold_s, -1, 0, time.monotonic()
        self.pubs = dict(color=self.create_publisher(Image, "/camera/color/image_raw", qos_profile_sensor_data),
                         depth=self.create_publisher(Image, "/camera/depth/image_raw", qos_profile_sensor_data),
                         cinfo=self.create_publisher(CameraInfo, "/camera/color/camera_info", qos_profile_sensor_data),
                         dinfo=self.create_publisher(CameraInfo, "/camera/depth/camera_info", qos_profile_sensor_data))
        self.timer = self.create_timer(1.0 / fps, self.tick)

    def tick(self):
        want = int((time.monotonic() - self.started) / self.hold_s) % len(self.recs)
        if want != self.index:
            self.index = want
            r = self.recs[want]
            self.rgb = cv2.cvtColor(cv2.imread(os.path.join(self.folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
            depth = cv2.imread(os.path.join(self.folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            self.depth_mm = np.clip(np.round(depth * 1000), 0, 65535).astype(np.uint16)
            self.k = [float(v) for v in r["camera_k"]]
        stamp = self.get_clock().now().to_msg()
        h, w = self.rgb.shape[:2]
        for kind, data, enc, step in (("color", self.rgb, "rgb8", w * 3), ("depth", self.depth_mm, "16UC1", w * 2)):
            msg = Image(height=h, width=w, encoding=enc, is_bigendian=0, step=step, data=data.tobytes())
            msg.header.stamp, msg.header.frame_id = stamp, "camera_color_optical_frame"
            self.pubs[kind].publish(msg)
        k = self.k
        for key in ("cinfo", "dinfo"):
            info = CameraInfo(height=h, width=w, k=k, distortion_model="plumb_bob", d=[0.0] * 5,
                              p=[k[0], 0.0, k[2], 0.0, 0.0, k[4], k[5], 0.0, 0.0, 0.0, 1.0, 0.0],
                              r=[1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0])
            info.header.stamp, info.header.frame_id = stamp, "camera_color_optical_frame"
            self.pubs[key].publish(info)
        self.sent += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--fps", type=float, default=10)
    ap.add_argument("--hold-s", type=float, default=1.0)
    a = ap.parse_args()
    rclpy.init()
    node = ReplayNode(a.session, a.fps, a.hold_s)
    end = time.monotonic() + a.seconds
    while rclpy.ok() and time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
    print(f"보낸 프레임 {node.sent}, 기록 {len(node.recs)}장")
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
