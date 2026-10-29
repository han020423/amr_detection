"""실시간 카메라 토픽을 읽기만 해서(카메라 노드 건드리지 않음) 컬러·정렬 깊이·K를 10Hz로 저장한다.
예: python3 capture_live.py 15 <출력 폴더>  (사용자 카메라와 같은 ROS 환경에서 실행)"""
import json, sys, time
from pathlib import Path
import cv2, numpy as np, rclpy
from cv_bridge import CvBridge
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, CameraInfo

seconds, out = float(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
rclpy.init(); node = rclpy.create_node("capture_live")
bridge = CvBridge()
colors, info, saved, last = {}, {}, [], [0.0]
def stamp(m):
    return m.header.stamp.sec * 10**9 + m.header.stamp.nanosec
def on_color(m):
    colors[stamp(m)] = bridge.imgmsg_to_cv2(m, "bgr8")
    for k in sorted(colors)[:-30]:
        del colors[k]
def on_info(m):
    info["k"] = [float(v) for v in m.k]
def on_depth(m):
    s = stamp(m)
    if not colors or "k" not in info or time.monotonic() - last[0] < 0.095:
        return
    near = min(colors, key=lambda c: abs(c - s))  # 정렬 깊이와 컬러 시각이 정확히 같지 않음 → 20ms 안 가장 가까운 것
    if abs(near - s) > 20_000_000:
        return
    last[0] = time.monotonic()
    i = len(saved)
    cv2.imwrite(str(out / f"{i:04d}_rgb.png"), colors[near])
    cv2.imwrite(str(out / f"{i:04d}_depth.png"), bridge.imgmsg_to_cv2(m, "16UC1"))
    saved.append(dict(index=i, stamp_ns=s))
node.create_subscription(Image, "/camera/color/image_raw", on_color, qos_profile_sensor_data)
node.create_subscription(Image, "/camera/depth/image_raw", on_depth, qos_profile_sensor_data)
node.create_subscription(CameraInfo, "/camera/color/camera_info", on_info, qos_profile_sensor_data)
t0 = time.monotonic()
while time.monotonic() - t0 < seconds:
    rclpy.spin_once(node, timeout_sec=.01)
(out / "frames.json").write_text(json.dumps(dict(k=info.get("k"), frames=saved)))
print(f"저장 {len(saved)}장 ({len(saved) / seconds:.1f}Hz), K={info.get('k')}")
