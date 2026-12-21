"""화면 표시 방식 전/후 그림과 그리기 시간(2026-12-21). 개발 PC WSL(Ubuntu-24.04, ROS Jazzy)에서만 돌린다.

실제 amr 노드(VisionNode, 이 작업 트리의 코드) + 기록 재생(ReplayNode)을 한 프로세스에서 돌리고,
노드의 화면 함수(update_preview)를 그대로 불러 같은 프레임을 names_ko(새 기본)·detail(예전)로 그린다.
창은 열지 않는다(cv2 창 함수만 빈 함수로 바꿈). 등록 이름은 registry_enable(DINOv2 갤러리)로 붙인다.

python3 experiments/vision_display/render_compare.py --session 20261026_145614 --out experiments/vision_display
"""
import argparse
import json
import os
import sys
import tempfile
import time

import cv2
import numpy as np
import rclpy
import yaml
from rclpy.executors import MultiThreadedExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "../.."))
sys.path.insert(0, os.path.join(ROOT, "ros_ws/src/amr_vision"))
sys.path.insert(0, os.path.join(ROOT, "experiments/obstacle_cloud"))
from replay_camera import ReplayNode  # noqa: E402

SHARE = os.path.expanduser("~/amr_vision_int8_wbf_rag_ws/install/amr_vision/share/amr_vision")


def pick(recs, count):
    """사람·등록 이름·이름 없는 장애물이 함께 있는 기록을 고른다(많이 섞인 장 먼저)."""
    def score(r):
        ids = [d["class_id"] for d in r["detections"]]
        reg, person, obstacle = (sum(i.startswith("registered:") for i in ids), ids.count("person"), ids.count("obstacle"))
        return (min(reg, 1) + min(person, 1) + min(obstacle, 1), reg + person, obstacle)
    return sorted(recs, key=score, reverse=True)[:count]


def no_window():
    for name in ("namedWindow", "resizeWindow", "imshow", "destroyAllWindows"):
        setattr(cv2, name, lambda *a, **k: None)
    cv2.waitKey = lambda *a, **k: -1
    cv2.getWindowProperty = lambda *a, **k: 1.0


def render(vision, style, segments, painter):
    vision.settings["display_style"], vision.painter = style, painter
    vision.preview_segments, vision.preview_canvas = segments, None
    started = time.perf_counter()
    vision.update_preview()
    return vision.preview_canvas.copy(), (time.perf_counter() - started) * 1000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--frames", type=int, default=2)
    ap.add_argument("--hold-s", type=float, default=8.0)
    ap.add_argument("--repeat", type=int, default=60)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.environ.setdefault("DISPLAY", ":0")  # show_window 검사용. 창은 열지 않는다.
    no_window()
    params = yaml.safe_load(open(os.path.join(ROOT, "ros_ws/src/amr_vision/config/vision.yaml"), encoding="utf-8"))
    p = params["amr_vision"]["ros__parameters"]
    p.update(model_path=f"{SHARE}/models/epoch22_int8_openvino_model", coco_model_path=f"{SHARE}/models/yolo11s_coco_int8_openvino_model",
             person_fusion="wbf", backend="openvino", device="intel:cpu", show_window=True, detections_enable=True,
             registry_enable=True, hints_enable=False, record_enable=False, image_rotation_deg=0)
    path = os.path.join(tempfile.gettempdir(), "vision_display_compare.yaml")
    yaml.safe_dump(params, open(path, "w"), allow_unicode=True)
    rclpy.init(args=["--ros-args", "--params-file", path])
    from amr_vision import display
    from amr_vision.node import VisionNode
    vision = VisionNode()
    painter = vision.painter
    replay = ReplayNode(a.session, fps=10.0, hold_s=a.hold_s)
    replay.recs = pick(replay.recs, a.frames)
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(vision)
    time.sleep(2)
    replay.started = time.monotonic()
    executor.add_node(replay)
    os.makedirs(a.out, exist_ok=True)
    timing, shots = {}, []
    for index, rec in enumerate(replay.recs):
        # 등록 이름이 붙을 때까지 같은 기록을 hold_s 동안 보낸다. 끝나기 1초 전에 그린다.
        while time.monotonic() - replay.started < (index + 1) * a.hold_s - 1.0:
            executor.spin_once(timeout_sec=0.05)
        name = f"{a.session}_{rec['stamp_ns']}"
        images = {}
        for segments in (True, False):
            for style in ("names_ko", "detail"):
                canvas, _ = render(vision, style, segments, painter if style == "names_ko" else None)
                images[(segments, style)] = canvas
                times = [render(vision, style, segments, painter if style == "names_ko" else None)[1] for _ in range(a.repeat)]
                key = f"{'3d' if segments else '2d'}_{style}"
                timing.setdefault(key, []).extend(times)
                cv2.imwrite(os.path.join(a.out, f"{name}_{key}.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 88])
        # 전/후 한 장: 위 = 예전(detail), 아래 = 새 기본(names_ko). 기본 화면(3D 분할) 기준.
        both = np.vstack([images[(True, "detail")], np.full((8, images[(True, "detail")].shape[1], 3), 255, np.uint8),
                          images[(True, "names_ko")]])
        cv2.imwrite(os.path.join(a.out, f"{name}_before_after.jpg"), both, [cv2.IMWRITE_JPEG_QUALITY, 88])
        view = vision.scene_view
        shots.append(dict(record=name, scene_entries=[(e["kind"], e.get("class_id")) for e in view["preview"][1]] if view else None,
                          yolo=[(e[0], e[4]) for e in (vision.scene_yolo[1] if vision.scene_yolo else [])]))
    # 글씨만의 시간: 한글 이름 글씨(기억 안 됨 = 첫 그림 / 기억됨) vs 예전 영어 putText 한 줄.
    canvas = np.zeros((480, 640, 3), np.uint8)
    fresh = display.TextPainter("", painter.size if painter else 20)
    t = time.perf_counter(); fresh.label(canvas, "핸드 파렛트", 100, 200, (0, 230, 0)); first_ms = (time.perf_counter() - t) * 1000
    reps = 2000
    t = time.perf_counter()
    for _ in range(reps):
        fresh.label(canvas, "핸드 파렛트", 100, 200, (0, 230, 0))
    cached_ms = (time.perf_counter() - t) * 1000 / reps
    t = time.perf_counter()
    for _ in range(reps):
        cv2.putText(canvas, "palletjack ID:12 0.87 | Z~2.31m obs", (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 230, 0), 1, cv2.LINE_AA)
    puttext_ms = (time.perf_counter() - t) * 1000 / reps
    summary = dict(
        font=painter.font_path if painter else None, font_size=painter.size if painter else None,
        update_preview_ms={k: dict(median=round(float(np.median(v)), 2), p90=round(float(np.percentile(v, 90)), 2), n=len(v))
                           for k, v in timing.items()},
        label_ms=dict(korean_first=round(first_ms, 3), korean_cached=round(cached_ms, 4), english_puttext=round(puttext_ms, 4)),
        shots=shots)
    json.dump(summary, open(os.path.join(a.out, "timing.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    vision.close()
    for node in (replay, vision):
        node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
