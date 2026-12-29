#!/usr/bin/env python3
"""가짜 주행 카메라(개발 PC 시험 전용). 주행 depth_camera.py와 같은 이름·형식·QoS로 15Hz로 낸다.

  /camera/color/image_raw/compressed     JPEG, camera_color_optical_frame
  /camera/depth/image_raw                32FC1 m, 못 잰 곳 NaN, 깊이 렌즈 시점, camera_depth_optical_frame
  /camera/registered_color/camera_info   깊이 내부값
(컬러 camera_info는 내지 않음 — 주행 쪽과 같게. --color-info를 주면 /camera/color/camera_info도 냄)

녹화(laptop_records: 컬러에 정렬된 깊이 mm + 컬러 + 컬러 K)를 깊이 렌즈 시점으로 되돌린다:
  컬러 픽셀 → 컬러 K로 3D → 깊이→컬러 위치 차이의 반대로 옮김 → 깊이 K로 깊이 화면에 찍음(가까운 점).
다리 노드가 이것을 다시 컬러 시점으로 맞추면 원래 녹화 깊이와 거의 같아야 한다(확인 도구 driving_check.py가 비교).

  python3 fake_driving_camera.py --record ~/laptop_records/20261110_134056_826bc7bd --write-calibration cal.json
  --flip          카메라를 뒤집어 단 AMR-01 흉내(컬러·깊이를 180° 돌려서 냄, 보정값 파일의 컬러 K도 돌린 값)
  --depth-offset-ms -3   깊이 시각을 컬러보다 3ms 앞서게(하드웨어 시각이 서로 다름)
  --depth-delay-ms 8     컬러를 내고 8ms 뒤에 깊이를 냄(주행 카메라는 필터 뒤 깊이를 냄)
  --drop-depth-at 10 --drop-depth-s 4   10초부터 4초 동안 깊이를 안 냄(끊김 알림 시험)
--frames-log에 (컬러 시각 ns, 녹화 번호)를 한 줄씩 적는다(확인 도구가 원본과 맞춰 봄).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, CompressedImage, Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fake_common import load_record   # noqa: E402

# AMR-01 공장 보정값의 깊이 내부값·위치 차이(주행 저장소 real_saved_map_rgb_calibration.json)
DEPTH_K = dict(width=640, height=480, fx=376.0555114746094, fy=376.0555114746094, cx=319.1000061035156, cy=243.5)
ROT = [0.9999992847442627, 0.0010675943922251463, 0.0005672915722243488, -0.0010686437599360943, 0.9999977350234985,
       0.0018527442589402199, -0.0005653123371303082, -0.0018533491529524326, 0.999998152256012]
TRANS_M = [-0.023796892166137694, 0.00011828447133302688, 0.0001675487756729126]


def to_depth_view(aligned_mm, color, depth, rot, trans):
    """컬러 시점 깊이(mm, 0 = 없음) → 깊이 렌즈 시점 깊이(m, NaN = 없음)."""
    h, w = aligned_mm.shape
    v, u = np.nonzero(aligned_mm)
    z = aligned_mm[v, u].astype(np.float64)/1000.0
    pc = np.stack([(u - color["cx"])/color["fx"]*z, (v - color["cy"])/color["fy"]*z, z])
    r = np.asarray(rot, np.float64).reshape(3, 3)
    pd = r.T @ (pc - np.asarray(trans, np.float64)[:, None])        # X_d = Rᵀ(X_c − t)
    keep = pd[2] > 1e-3
    pd = pd[:, keep]
    ud = np.rint(depth["fx"]*pd[0]/pd[2] + depth["cx"]).astype(np.int64)
    vd = np.rint(depth["fy"]*pd[1]/pd[2] + depth["cy"]).astype(np.int64)
    ok = (ud >= 0) & (ud < depth["width"]) & (vd >= 0) & (vd < depth["height"])
    idx, zd = (vd*depth["width"] + ud)[ok], pd[2][ok]
    out = np.full(depth["width"]*depth["height"], np.nan, np.float32)
    order = np.argsort(-zd)                       # 먼 것부터 써서 가까운 것이 남게
    out[idx[order]] = zd[order]
    return out.reshape(depth["height"], depth["width"])


def build(record, limit, flip, quality):
    frames, info = load_record(record, limit, quality=quality)
    color = dict(width=info["width"], height=info["height"], fx=info["fx"], fy=info["fy"], cx=info["cx"], cy=info["cy"])
    if flip:
        color["cx"], color["cy"] = (color["width"] - 1) - color["cx"], (color["height"] - 1) - color["cy"]
    out = []
    for jpeg, aligned in frames:
        if flip:
            bgr = cv2.rotate(cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR), cv2.ROTATE_180)
            jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
            aligned = cv2.rotate(aligned, cv2.ROTATE_180)
        out.append((jpeg, to_depth_view(aligned, color, DEPTH_K, ROT, TRANS_M)))
    return out, color


def stamp(msg, ns, frame):
    msg.header.stamp.sec, msg.header.stamp.nanosec = ns//1_000_000_000, ns % 1_000_000_000
    msg.header.frame_id = frame
    return msg


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--record", required=True)
    p.add_argument("--limit", type=int, default=150)
    p.add_argument("--fps", type=float, default=15.0)
    p.add_argument("--seconds", type=float, default=0.0, help="0이면 계속")
    p.add_argument("--flip", action="store_true")
    p.add_argument("--quality", type=int, default=85)
    p.add_argument("--depth-offset-ms", type=float, default=-3.0)
    p.add_argument("--depth-delay-ms", type=float, default=8.0)
    p.add_argument("--drop-depth-at", type=float, default=-1.0)
    p.add_argument("--drop-depth-s", type=float, default=0.0)
    p.add_argument("--color-info", action="store_true")
    p.add_argument("--write-calibration", help="다리 노드에 줄 보정값 파일(가짜 카메라 값)")
    p.add_argument("--frames-log")
    a = p.parse_args()

    t0 = time.monotonic()
    frames, color = build(a.record, a.limit, a.flip, a.quality)
    print(f"[FAKE DRIVING CAMERA] {len(frames)}장 준비 {time.monotonic() - t0:.1f}초, flip={a.flip}", flush=True)
    if a.write_calibration:
        Path(a.write_calibration).write_text(json.dumps(dict(
            source="fake_driving_camera.py(시험용 가짜 값)", color=color, color_distortion=[0.0]*8, depth=DEPTH_K,
            depth_to_color_rotation=ROT, depth_to_color_translation_m=TRANS_M), indent=1), encoding="utf-8")
    log = open(a.frames_log, "w", encoding="utf-8", buffering=1) if a.frames_log else None   # 줄마다 씀(확인 도구가 도중에 읽음)

    rclpy.init()
    node = rclpy.create_node("fake_drive_camera")
    qos = QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=5, reliability=ReliabilityPolicy.BEST_EFFORT)
    depth_pub = node.create_publisher(Image, "/camera/depth/image_raw", qos)
    info_pub = node.create_publisher(CameraInfo, "/camera/registered_color/camera_info", qos)
    rgb_pub = node.create_publisher(CompressedImage, "/camera/color/image_raw/compressed", qos)
    color_info_pub = node.create_publisher(CameraInfo, "/camera/color/camera_info", qos) if a.color_info else None
    k = DEPTH_K
    time.sleep(1.0)
    start, seq = time.monotonic(), 0
    print("[FAKE DRIVING CAMERA] 내기 시작", flush=True)
    try:
        while rclpy.ok():
            el = time.monotonic() - start
            if a.seconds and el >= a.seconds:
                break
            i = seq % len(frames)
            jpeg, depth = frames[i]
            cns = time.time_ns()
            rgb_pub.publish(stamp(CompressedImage(format="jpeg", data=jpeg), cns, "camera_color_optical_frame"))
            if color_info_pub is not None:
                color_info_pub.publish(stamp(CameraInfo(width=color["width"], height=color["height"], distortion_model="plumb_bob",
                                                        d=[0.0]*5, k=[color["fx"], 0., color["cx"], 0., color["fy"], color["cy"], 0., 0., 1.]),
                                             cns, "camera_color_optical_frame"))
            if log:
                log.write(f"{cns} {i}\n")
            dropping = a.drop_depth_at >= 0 and a.drop_depth_at <= el < a.drop_depth_at + a.drop_depth_s
            if not dropping:
                time.sleep(a.depth_delay_ms/1000.)
                dns = cns + int(a.depth_offset_ms*1e6)
                info_pub.publish(stamp(CameraInfo(width=k["width"], height=k["height"], distortion_model="plumb_bob", d=[0.0]*5,
                                                  k=[k["fx"], 0., k["cx"], 0., k["fy"], k["cy"], 0., 0., 1.],
                                                  r=[1., 0., 0., 0., 1., 0., 0., 0., 1.],
                                                  p=[k["fx"], 0., k["cx"], 0., 0., k["fy"], k["cy"], 0., 0., 0., 1., 0.]),
                                       dns, "camera_depth_optical_frame"))
                depth_pub.publish(stamp(Image(width=k["width"], height=k["height"], encoding="32FC1", is_bigendian=0,
                                              step=k["width"]*4, data=depth.tobytes()), dns, "camera_depth_optical_frame"))
            seq += 1
            time.sleep(max(0.0, start + seq/a.fps - time.monotonic()))
    except KeyboardInterrupt:
        pass
    finally:
        if log:
            log.close()
        print(f"[FAKE DRIVING CAMERA] 낸 컬러 {seq}장", flush=True)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
