#!/usr/bin/env python3
"""AMR-02 보정값 저장: 제어 카메라 프로그램 8091 /info의 컬러 내부값·왜곡을 다리 노드 보정값 파일로 저장한다.

제어 카메라 프로그램이 켜져 있고 카메라 영상이 들어올 때만 된다(/info는 0.35초 안의 새 영상이 없으면 503).
8091은 127.0.0.1에만 열려 있으므로 AMR-02 IPC 안에서 실행한다. /info를 읽기만 하고 아무것도 켜거나 끄지 않는다.

  python3 save_amr02_calibration.py                                  # → ~/.config/amr_camera_bridge/camera_calibration.json
  python3 save_amr02_calibration.py --out amr02.json --url http://127.0.0.1:8091
  python3 save_amr02_calibration.py --info-json saved_info.json      # 미리 받아 둔 /info JSON에서(개발 PC 시험용)

/info에는 깊이→컬러 위치 차이가 없어서 파일에 넣지 않는다(다리 노드는 모델 공통값 약 24mm를 씀).
파일 형식은 주행 저장소 real_saved_map_rgb_calibration.json과 같다(color, color_distortion 8개).
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

KEYS = ("k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6")
DEFAULT_OUT = "~/.config/amr_camera_bridge/camera_calibration.json"


def fetch_info(url, tries=10, wait_s=0.5):
    """/info JSON. 503(아직 새 영상 없음)이면 wait_s 간격으로 다시."""
    last = None
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/info", timeout=3) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
            if exc.code != 503:
                break
        except OSError as exc:
            last = str(exc)
            break
        time.sleep(wait_s)
    raise RuntimeError(f"{url}/info를 못 읽음({last}). 제어 카메라 프로그램이 켜져 있고 영상이 들어오는지 확인")


def to_calibration(info, url):
    for key in ("width", "height", "fx", "fy", "cx", "cy"):
        if key not in info:
            raise ValueError(f"/info에 {key}가 없음")
    dist = info.get("distortion") or {}
    return {
        "robot": "AMR-02",
        "source": f"제어 카메라 프로그램 {url}/info (pyorbbecsdk get_camera_param rgb_intrinsic·rgb_distortion)",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "calibration_id": info.get("calibration_id", ""),
        "color": {k: (int(info[k]) if k in ("width", "height") else float(info[k]))
                  for k in ("width", "height", "fx", "fy", "cx", "cy")},
        "color_distortion": [float(dist.get(k, 0.0)) for k in KEYS],
        "color_distortion_model": info.get("distortion_model", ""),
        "mirrored": bool(info.get("mirrored", False)),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://127.0.0.1:8091")
    p.add_argument("--out", default=DEFAULT_OUT)
    p.add_argument("--info-json", help="/info 응답을 저장해 둔 파일(이걸 주면 접속하지 않음)")
    a = p.parse_args()
    info = json.loads(Path(a.info_json).read_text(encoding="utf-8")) if a.info_json else fetch_info(a.url)
    data = to_calibration(info, a.url)
    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    c = data["color"]
    print(f"저장: {out}\n  컬러 {c['width']}x{c['height']} fx={c['fx']:.2f} fy={c['fy']:.2f} cx={c['cx']:.2f} cy={c['cy']:.2f}"
          f" 왜곡 {data['color_distortion_model'] or '-'} {['%.4g' % v for v in data['color_distortion']]}")
    if data["mirrored"]:
        print("  주의: mirrored=true", file=sys.stderr)


if __name__ == "__main__":
    main()
