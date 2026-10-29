"""FastSAM-s CPU 속도(기록 RGB만 사용, 노드와 무관). 스레드 수·입력 크기별 한 장 시간과 FPS.
예: python3 bench_speed.py ~/amr_vision_records/<세션> --frames 20"""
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
parser.add_argument("--frames", type=int, default=20)
parser.add_argument("--threads", nargs="+", type=int, default=[2, 4, 8])
parser.add_argument("--imgsz", nargs="+", type=int, default=[640, 480, 320])
args = parser.parse_args()
files = sorted(args.session.expanduser().glob("*_rgb.png"))
files = [files[i] for i in np.linspace(0, len(files) - 1, args.frames).astype(int)]
images = [cv2.imread(str(f)) for f in files]
model = FastSAM(str(Path(__file__).resolve().parent / "models/FastSAM-s.pt"))
print(f"이미지 {len(images)}장, CPU {os.cpu_count()}코어(WSL)")
for threads in args.threads:
    torch.set_num_threads(threads)
    for size in args.imgsz:
        model(images[0], device="cpu", retina_masks=True, imgsz=size, conf=.4, iou=.9, verbose=False)  # 준비
        times = []
        for image in images:
            started = time.perf_counter()
            model(image, device="cpu", retina_masks=True, imgsz=size, conf=.4, iou=.9, verbose=False)
            times.append((time.perf_counter() - started) * 1000)
        t = np.array(times)
        print(f"스레드 {threads} / 입력 {size}: 중앙 {np.median(t):5.0f}ms 90% {np.percentile(t, 90):5.0f}ms → {1000 / np.median(t):4.1f} FPS")
