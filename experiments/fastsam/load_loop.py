"""부하 시험용: 기록 RGB로 FastSAM-s를 정해진 속도(0=최대)로 계속 돌리고, 끝나면 실제 FPS·한 장 시간을 출력.
예: python3 load_loop.py ~/amr_vision_records/<세션> --rate 10 --seconds 40"""
import argparse
import os
from pathlib import Path
import time

os.environ.setdefault("YOLO_OFFLINE", "1")
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from ultralytics import FastSAM  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("session", type=Path)
parser.add_argument("--rate", type=float, default=0)
parser.add_argument("--seconds", type=float, default=40)
parser.add_argument("--imgsz", type=int, default=640)
parser.add_argument("--threads", type=int, default=2)
args = parser.parse_args()
torch.set_num_threads(args.threads)
files = sorted(args.session.expanduser().glob("*_rgb.png"))[:30]
images = [cv2.imread(str(f)) for f in files]
model = FastSAM(str(Path(__file__).resolve().parent / "models/FastSAM-s.pt"))
model(images[0], device="cpu", retina_masks=True, imgsz=args.imgsz, conf=.4, iou=.9, verbose=False)
times, start, i = [], time.monotonic(), 0
while time.monotonic() - start < args.seconds:
    t0 = time.perf_counter()
    model(images[i % len(images)], device="cpu", retina_masks=True, imgsz=args.imgsz, conf=.4, iou=.9, verbose=False)
    times.append((time.perf_counter() - t0) * 1000)
    i += 1
    if args.rate > 0:
        wait = 1 / args.rate - (time.perf_counter() - t0)
        if wait > 0:
            time.sleep(wait)
elapsed = time.monotonic() - start
print(f"FastSAM 목표 {args.rate or '최대'}Hz: 실제 {len(times) / elapsed:.1f} FPS, 한 장 중앙 {np.median(times):.0f}ms 90% {np.percentile(times, 90):.0f}ms", flush=True)
