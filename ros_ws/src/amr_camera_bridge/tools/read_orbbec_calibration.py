#!/usr/bin/env python3
"""AMR-01 보정값 읽기: 카메라 SDK(pyorbbecsdk)로 컬러 내부값·왜곡·깊이→컬러 위치 차이를 한 번 읽어 파일로 저장한다.

카메라는 한 프로그램만 열 수 있으므로 **주행 카메라 프로그램(depth_camera.py, 04-camera.sh)을 끈 상태**에서 실행한다.
스트림은 켜지 않고 장치의 공장 보정값만 읽는다(주행 저장소 scripts/capture_orbbec_rgb_calibration.py와 같은 방법·형식).
주행 카메라 프로그램과 같은 프로필(깊이 Y16, 컬러 MJPG, 640×480@15)의 값을 읽는다.

  python3 read_orbbec_calibration.py                         # → ~/.config/amr_camera_bridge/camera_calibration.json
  python3 read_orbbec_calibration.py --out amr01.json --robot AMR-01

주행 카메라 프로그램 환경(pyorbbecsdk2 2.1.2)의 파이썬으로 실행한다.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

KEYS = ("k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6")
DEFAULT_OUT = "~/.config/amr_camera_bridge/camera_calibration.json"


def read(width, height, fps):
    from pyorbbecsdk import OBFormat, OBSensorType, Pipeline
    pipeline = Pipeline()
    info = pipeline.get_device().get_device_info()
    depth = pipeline.get_stream_profile_list(OBSensorType.DEPTH_SENSOR).get_video_stream_profile(width, height, OBFormat.Y16, fps)
    color = pipeline.get_stream_profile_list(OBSensorType.COLOR_SENSOR).get_video_stream_profile(width, height, OBFormat.MJPG, fps)

    def intrinsic(profile):
        v = profile.get_intrinsic()
        return {k: (int(getattr(v, k)) if k in ("width", "height") else float(getattr(v, k)))
                for k in ("width", "height", "fx", "fy", "cx", "cy")}

    dist = color.get_distortion()
    extr = depth.get_extrinsic_to(color)
    return dict(device=info.get_name(), serial_number=info.get_serial_number(),
                depth=intrinsic(depth), color=intrinsic(color),
                color_distortion=[float(getattr(dist, k)) for k in KEYS],
                color_distortion_model=str(getattr(getattr(dist, "model", ""), "name", getattr(dist, "model", ""))),
                depth_to_color_rotation=np.asarray(extr.rot, dtype=float).reshape(-1).tolist(),
                # SDK 위치 차이는 mm → 파일은 m
                depth_to_color_translation_m=(np.asarray(extr.transform, dtype=float).reshape(-1)/1000.0).tolist())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--robot", default="AMR-01")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--fps", type=int, default=15)
    a = p.parse_args()
    data = {"robot": a.robot, "source": "Orbbec factory stream-profile calibration (pyorbbecsdk, unaligned streams)",
            "captured_at": datetime.now(timezone.utc).isoformat(), **read(a.width, a.height, a.fps)}
    t = data["depth_to_color_translation_m"]
    if len(data["depth_to_color_rotation"]) != 9 or len(t) != 3 or max(abs(v) for v in t) > 0.2:
        raise SystemExit(f"SDK 위치 차이 값이 이상함: {t}")
    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    c = data["color"]
    print(f"저장: {out}\n  {data['device']} {data['serial_number']}\n  컬러 fx={c['fx']:.2f} fy={c['fy']:.2f} cx={c['cx']:.2f} "
          f"cy={c['cy']:.2f}, 깊이→컬러 {[round(v*1000, 2) for v in t]}mm")


if __name__ == "__main__":
    main()
