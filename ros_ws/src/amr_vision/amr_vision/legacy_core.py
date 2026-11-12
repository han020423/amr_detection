"""원본 SDK 프로그램에서 객체/거리/추적 및 화면 함수를 변경 없이 복사한 모듈.
ROS 노드는 카메라 SDK를 직접 열지 않는다. 원본 파일과 가중치는 보존한다.
원본: Desktop/AMR_PT_Depth_Test/detect.py, 2026-10-12.
"""
from collections import deque
from types import SimpleNamespace
from datetime import datetime
import json
import cv2
import math
import numpy as np
import torch

EXPECTED_CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def depth_colormap(depth_m, args):
    """고정 범위로 시각화. 무효Depth는 검정, 가까울수록 따뜻한 색. 측정에는 사용하지 않는다."""
    valid = np.isfinite(depth_m) & (depth_m >= args.min_depth) & (depth_m <= args.max_depth)
    normalized = np.clip(np.nan_to_num((depth_m - args.min_depth) / (args.max_depth - args.min_depth)), 0, 1)
    colored = cv2.applyColorMap(np.uint8((1 - normalized) * 255), cv2.COLORMAP_JET)
    colored[~valid] = 0
    return colored, valid


def z_label(depth):
    """화면 거리 글자. near: 앞뒤 섞여 가까운 층 값, obs: 겹친 깊이 장애물의 가장 가까운 점, Z<0.3m: 카메라 최소 거리 이내."""
    z, status = depth["z_m"], depth.get("status")
    if z is None:
        return "Z:N/A"
    if status == "too_close":
        return f"Z<{z:.1f}m"
    return f"Z~{z:.2f}m" + {"roi_near": " near", "obstacle_nearest": " obs"}.get(status, "")


def draw_frame(color, depth_m, detections, reference, args, overlay=False, boxes_on_left=True):
    """표본 ROI를 RGB/Depth 양쪽에 그려 실제 측정 위치를 확인할 수 있게 한다.
    boxes_on_left=False면 박스는 오른쪽 깊이에만 그린다(왼쪽 RGB는 화면 3D 분할이 YOLO 물체를 따로 그림)."""
    colored, valid = depth_colormap(depth_m, args)
    left = color.copy()
    if overlay:
        blend = cv2.addWeighted(color, 0.65, colored, 0.35, 0)
        left[valid] = blend[valid]
    for item in detections:
        box = tuple(int(round(v)) for v in item["box_xyxy"])
        roi, z = item["depth"]["roi_xyxy"], item["depth"]["z_m"]
        identity = f" ID:{item['track_id']}" if item.get("track_id") is not None else (
            " ID:pending" if item.get("track_status") == "pending" else "")
        label = f"{item['class_name']}{identity} {item['confidence']:.2f} | " + z_label(item["depth"])
        tint = (0, 230, 0) if z is not None else (0, 180, 255)
        for canvas in ((left, colored) if boxes_on_left else (colored,)):
            # 관측된 현재 객체에만 이전 중심점 선을 그린다. 예측 위치/미탐 박스는 표시하지 않는다.
            history = item.get("observed_history", [])
            if len(history) >= 2:
                points = np.int32([sample["center_xy"] for sample in history]).reshape(-1, 1, 2)
                cv2.polylines(canvas, [points], False, (255, 200, 0), 2)
            cv2.rectangle(canvas, box[:2], box[2:], tint, 2)
            cv2.rectangle(canvas, tuple(roi[:2]), tuple(roi[2:]), (255, 255, 255), 1)
            # 화면 끝의 객체에서도 ID/깊이 글씨가 잘리지 않도록 글자 폭에 맞춰 위치를 보정한다.
            text_size, baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
            text_x = max(4, min(box[0], canvas.shape[1] - text_size[0] - 4))
            text_y = min(canvas.shape[0] - baseline - 4, max(50, box[1] - 5))
            cv2.rectangle(canvas, (text_x - 2, text_y - text_size[1] - 3),
                          (text_x + text_size[0] + 2, text_y + baseline + 2), (0, 0, 0), -1)
            cv2.putText(canvas, label, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.48, tint, 1, cv2.LINE_AA)
    height, width = depth_m.shape
    for canvas in (left, colored):
        cv2.drawMarker(canvas, (width // 2, height // 2), (255, 255, 255), cv2.MARKER_CROSS, 14, 1)
    center = reference["z_m"]
    text = f"Center Z~{center:.2f}m (not object)" if center is not None else "Center Z:N/A (not object)"
    cv2.putText(left, text, (8, height - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.putText(colored, f"Aligned depth {args.min_depth:g}-{args.max_depth:g}m | black=invalid",
                (8, height - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    return np.hstack((left, colored))


def save_snapshot(folder, display, color, depth_m, record):
    """저장 요청에만 새 시각 이름으로 화면/RGB/정렬Depth(m)/JSON을 남긴다. 덮어쓰기 없음."""
    folder = folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    for suffix, image in (("_screen.png", display), ("_rgb.png", color)):
        if not cv2.imwrite(str(prefix) + suffix, image):
            raise RuntimeError(f"이미지 저장 실패: {prefix}")
    np.save(str(prefix) + "_depth_m.npy", depth_m, allow_pickle=False)
    with open(str(prefix) + "_info.json", "x", encoding="utf-8") as stream:
        json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(f"저장: {prefix}", flush=True)

# 설치된 Ultralytics8.4.146 botsort.yaml의 기본값을 코드 안에 둔다.
# 전달 파일을 늘리지 않으면서 기본 추적기가 다른 것으로 바뀌는 버전 차이를 피한다.
TRACKER_DEFAULTS = dict(tracker_type="botsort", track_high_thresh=0.25, track_low_thresh=0.1,
                        new_track_thresh=0.25, track_buffer=30, match_thresh=0.8, fuse_score=True,
                        gmc_method="sparseOptFlow", proximity_thresh=0.5, appearance_thresh=0.8,
                        with_reid=False, model="auto")


def resolve_device(requested):
    """원본과 동일하게 GPU 자동 선택; 명시한 GPU 실패 시 몰래 CPU로 바꾸지 않는다."""
    if requested == "auto":
        return "0" if torch.cuda.is_available() else "cpu"
    if requested == "cpu":
        return "cpu"
    if not requested.isdecimal() or not torch.cuda.is_available() or int(requested) >= torch.cuda.device_count():
        raise ValueError("사용할 수 없는 GPU입니다. CUDA용 PyTorch/드라이버 또는 --device cpu를 확인하세요.")
    return requested



def create_tracker(args):
    """공식 BoT-SORT 구현을 한 번 생성해 모든 프레임에서 재사용한다.

    model.track의 자동 콜백 대신 공식 BOTSORT.update를 직접 사용한다. 반환된 검출
    인덱스로 ID만 원본 YOLO 박스에 연결하여, 칼만 예측 박스에서 배경 깊이를 잘못
    읽거나 미탐 객체의 과거 거리를 현재 거리로 표시하지 않기 위해서다.
    모델 추론은 기존 GPU 경로, 칼만/박스 연결/GMC는 CPU 경로다. ReID는 사용하지 않는다.
    """
    try:
        import lap
        from ultralytics.trackers.bot_sort import BOTSORT
    except ImportError as exc:
        raise RuntimeError("추적 패키지가 없습니다. 실행 Python에 lap==0.5.13을 설치하세요.") from exc
    settings = dict(TRACKER_DEFAULTS)
    settings.update(track_high_thresh=args.conf, new_track_thresh=args.conf,
                    track_low_thresh=min(0.1, args.conf))
    return BOTSORT(SimpleNamespace(**settings))



def new_tracking_state():
    """ID 표시 번호와 짧은 이력만 보관한다. 깊이 미측정을 과거 값으로 채우지 않는다."""
    return {"last_timestamp_us": None, "id_map": {}, "next_id": 1, "paths": {}, "resets": 0}



def collect_detections(result, color, depth_m, args, tracker, state, timestamp_us):
    """현재 검출 + 공식 추적 ID + 현재 프레임 Depth를 연결한다.

    BoT-SORT 출력은 [추적xyxy, rawID, score, class, 원본검출index]이다. YOLO 검출의
    6열 구조와 혼동하면 ID가 confidence로 읽히므로 별도 파싱하고 모양을 검사한다.
    낮은 신뢰도 후보는 추적에 넘기되 사용자가 지정한 표시 임계값 미만은 그리지 않는다.
    빈 검출도 update하여 lost buffer가 정상 진행되게 한다. 이력은30개 관측까지만 유지.
    """
    boxes = result.boxes.cpu().numpy()
    if boxes.data.ndim != 2 or boxes.data.shape[1] != 6:
        raise RuntimeError("예상한 YOLO detect 박스6열 구조가 아닙니다.")
    matched = {}
    if tracker is not None:
        previous = state["last_timestamp_us"]
        if previous is not None and (timestamp_us <= previous or timestamp_us - previous > 1_000_000):
            # Kalman/GMC는 연속 프레임을 가정한다. 오래된 장면을 강제로 연결하지 않는다.
            # 내부 ID는 reset 후 재사용될 수 있으므로 표시용 next_id는 초기화하지 않는다.
            tracker.reset()
            state["id_map"].clear()
            state["paths"].clear()
            state["resets"] += 1
        state["last_timestamp_us"] = timestamp_us
        tracked = np.asarray(tracker.update(boxes, color))
        if tracked.size:
            if tracked.ndim != 2 or tracked.shape[1] != 8 or not np.isfinite(tracked).all():
                raise RuntimeError("BoT-SORT 출력 구조가 예상한8열과 다릅니다.")
            for row in tracked:
                raw_id, index = int(row[4]), int(row[7])
                if raw_id <= 0 or row[4] != raw_id or row[7] != index or not 0 <= index < len(boxes) or index in matched:
                    raise RuntimeError("BoT-SORT ID/원본검출 인덱스가 유효하지 않습니다.")
                if raw_id not in state["id_map"]:
                    state["id_map"][raw_id] = state["next_id"]
                    state["next_id"] += 1
                matched[index] = (state["id_map"][raw_id], raw_id)
        # 내부 lost/active에 남아 있는 ID만 보관하여 장시간 실행의 메모리 누적을 막는다.
        live_ids = {t.track_id for t in tracker.tracked_stracks + tracker.lost_stracks}
        for raw_id in list(state["id_map"]):
            if raw_id not in live_ids:
                display_id = state["id_map"].pop(raw_id)
                state["paths"].pop(display_id, None)
    detections = []
    for index, row in enumerate(boxes.data):
        box, confidence, class_id = row[:4], float(row[4]), int(row[5])
        if confidence < args.conf:
            continue
        display_id, raw_id = matched.get(index, (None, None))
        depth = estimate_depth(depth_m, box, args)
        path = []
        if display_id is not None:
            history = state["paths"].setdefault(display_id, deque(maxlen=30))
            history.append({"center_xy": [float((box[0]+box[2])/2), float((box[1]+box[3])/2)],
                            "timestamp_us": int(timestamp_us), "z_m": depth["z_m"]})
            path = list(history)
        detections.append({"class_id": class_id, "class_name": result.names[class_id],
                           "confidence": confidence, "box_xyxy": [float(v) for v in box],
                           "track_id": display_id, "raw_track_id": raw_id,
                           "track_status": ("tracked" if display_id is not None else
                                            "pending" if tracker is not None else "disabled"),
                           "depth": depth, "observed_history": path})
    return detections



def estimate_depth(depth_m, box, args):
    """박스 중앙 ROI의 유효 깊이 중앙값. 객체 표면임을 보장하는 값은 아니다.

    최소값은 단일 노이즈/앞쪽 가림에 끌리고 전체 박스 중앙값은 배경/바닥이 섞인다.
    중앙40%를 사용하고 유효40%(표본 4개 이상)를 요구한다. 모두 PoC 휴리스틱이다.
    status: roi_estimate(중앙값) / roi_near(IQR이 max(15cm, 중앙값10%)보다 커서 앞뒤가 섞임 →
    가까운 층인 하위 25% 값, 사람 팔·다리 사이로 배경이 보이는 경우) / too_close(큰 박스인데 깊이가 거의 없거나
    최소 거리 근처 → 카메라 최소 거리(min_depth, 0.3m) 이내로 보고 z=min_depth) /
    insufficient_depth·too_small(거리 없음).
    2026-10-29 노트북 기록 YOLO 700개: 거리 없음 56 → 섞임 16·작은 먼 박스 2·너무 가까움 27 채움.
    """
    height, width = depth_m.shape
    x1, y1, x2, y2 = map(float, box)
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
        raise ValueError("탐지 박스 좌표가 유효하지 않습니다.")
    x1, x2 = np.clip([x1, x2], 0, width)
    y1, y2 = np.clip([y1, y2], 0, height)
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    half_w, half_h = (x2 - x1) * args.roi_fraction / 2, (y2 - y1) * args.roi_fraction / 2
    rx1, ry1 = max(0, int(math.ceil(cx - half_w))), max(0, int(math.ceil(cy - half_h)))
    rx2, ry2 = min(width, int(math.floor(cx + half_w))), min(height, int(math.floor(cy + half_h)))
    record = {"z_m": None, "status": "too_small", "roi_xyxy": [rx1, ry1, rx2, ry2],
              "valid_fraction": 0.0, "valid_pixels": 0, "iqr_m": None}
    if rx2 <= rx1 or ry2 <= ry1:
        return record
    roi = depth_m[ry1:ry2, rx1:rx2]
    valid = roi[np.isfinite(roi) & (roi >= args.min_depth) & (roi <= args.max_depth)]
    record.update(valid_fraction=float(valid.size / roi.size), valid_pixels=int(valid.size))
    if valid.size < 4 or record["valid_fraction"] < 0.4:
        record["status"] = "too_close" if too_close(depth_m, (x1, y1, x2, y2), args) else "insufficient_depth"
        if record["status"] == "too_close":
            record["z_m"] = float(args.min_depth)
        return record
    q25, median, q75 = np.percentile(valid, [25, 50, 75])
    iqr = float(q75 - q25)
    record["iqr_m"] = iqr
    if iqr > max(0.15, float(median) * 0.1):
        record.update(z_m=float(q25), status="roi_near")
        return record
    record.update(z_m=float(median), status="roi_estimate")
    return record


def too_close(depth_m, box, args):
    """카메라 바로 앞이라 깊이가 안 나오는 경우: 화면 25% 이상 큰 박스, 박스 80% 영역에 유효 깊이 20% 미만,
    박스 전체에 남은 깊이(0 초과)가 아예 없거나 하위 25%가 0.4m 이하(최소 거리 근처 값이 많음).
    가장자리 배경 때문에 중앙값은 멀게 나오므로 하위 25%를 본다. 멀리 있는 검은 물체는 최소 거리 근처 값이 없어 제외된다."""
    height, width = depth_m.shape
    x1, y1, x2, y2 = box
    if (x2 - x1) * (y2 - y1) < 0.25 * width * height:
        return False
    cx, cy, hw, hh = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) * 0.4, (y2 - y1) * 0.4
    region = depth_m[max(0, int(cy - hh)):min(height, int(cy + hh)), max(0, int(cx - hw)):min(width, int(cx + hw))]
    if region.size == 0:
        return False
    finite = region[np.isfinite(region)]
    usable = finite[(finite >= args.min_depth) & (finite <= args.max_depth)]
    if usable.size / region.size >= 0.2:
        return False
    whole = depth_m[max(0, int(y1)):min(height, int(y2)), max(0, int(x1)):min(width, int(x2))]
    positive = whole[np.isfinite(whole) & (whole > 0)]
    return positive.size == 0 or float(np.percentile(positive, 25)) <= 0.4



