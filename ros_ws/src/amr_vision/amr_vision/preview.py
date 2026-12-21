"""로컬 화면 창의 3D 분할 겹침(2026-11-12): YOLO 물체·장애물 점을 물체별 색으로 칠하고 3D 상자 선·이름·거리를 그린다.

노드 장면 worker가 segments(점 화소·물체 순서·3D 상자)를 만들고, 주 스레드 update_preview가 이 함수로 그린다.
점은 numpy로 한 번에 칠한다(11-12 기록 178장 측정: 물체 점 약 1.1만 개·물체 6개에 장당 약 2ms).
색: YOLO 물체 초록(2D 화면과 같음, 글씨 '종류 검출점수 ID:번호 거리'), 등록 물체 분홍(이름 유사도 거리), 나머지 장애물은 팔레트(거리).
"""
import math

import cv2
import numpy as np

# BGR. YOLO 물체는 초록, 등록 물체는 분홍(2D 화면과 같은 색), 나머지 장애물은 순서대로 이 색을 돌려 쓴다(초록 계열 뺌).
PALETTE = np.array([(255, 170, 90), (90, 150, 255), (80, 200, 240), (200, 130, 255), (230, 220, 90),
                    (150, 160, 255), (230, 230, 90), (60, 110, 230)], np.uint8)
REGISTERED = (255, 0, 255)
YOLO = (0, 230, 0)
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
SIGNS = np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], float)


def segment_points(debug, selections):
    """화면용 물체 점: 점마다 물체 순서. selections = 물체마다 점 번호 배열·bool 배열·None(점 없음).
    겹치는 점은 뒤 물체가 덮는다(노드는 YOLO 다음 장애물 순서로 준다). 반환 dict(u, v, owner)."""
    owner = np.full(len(debug["u"]), -1, np.int32)
    for index, selection in enumerate(selections):
        if selection is not None:
            owner[selection] = index
    keep = owner >= 0
    return dict(u=debug["u"][keep], v=debug["v"][keep], owner=owner[keep])


def box_corners_px(box, k):
    """3D 상자(center·axes·size, 광학 좌표) 8 꼭짓점 → 화소. 카메라 뒤(앞 0.2m 이하) 꼭짓점이 있으면 None."""
    if not box or box.get("center") is None or box.get("method") != "points":
        return None
    axes, center, half = np.asarray(box["axes"], float), np.asarray(box["center"], float), np.asarray(box["size"], float) / 2
    corners = center + (SIGNS * half) @ axes
    if (corners[:, 2] <= 0.2).any():
        return None
    return np.stack([corners[:, 0] * k[0] / corners[:, 2] + k[2], corners[:, 1] * k[4] / corners[:, 2] + k[5]], 1).round().astype(np.int32)


def entry_label(entry):
    """화면 글씨(2026-11-17 사용자 요청: YOLO·등록 이름에 점수). YOLO = "종류 검출점수 ID:번호 거리",
    등록 이름 = "registered:<이름> 유사도 거리"(YOLO 물체에 등록 이름이 붙었으면 원래 YOLO 종류·점수도 괄호로), 장애물 = 거리만."""
    distance = math.sqrt(sum(t * t for t in entry["position"]))
    dist = f"{distance:.1f}m" if math.isfinite(distance) else ""
    score = f"{float(entry.get('score') or 0.0):.2f}"
    if entry["kind"] == "yolo":
        name = f"{entry['class_id']} {score}"
        if entry.get("yolo_class") is not None:
            name += f" ({entry['yolo_class']} {float(entry.get('yolo_score') or 0.0):.2f})"
        if entry.get("track_id") is not None:
            name += f" ID:{entry['track_id']}"
    elif entry["kind"] == "registered":
        name = f"{entry['class_id']} {score}"
    else:
        name = ""
    return " ".join(x for x in (name, dist) if x)


def draw_segments(canvas, segments, entries, boxes, k, stride, alpha=0.6, label=entry_label, painter=None, fallback=None):
    """canvas(BGR, 처리 영상과 같은 화소 좌표)에 물체 점·3D 상자·글씨를 그린다(제자리 변경).

    entries: 물체 항목(kind yolo/obstacle/registered, segments owner 순서와 같음).
    boxes: 같은 순서의 3D 상자(box3d). 상자가 없으면 2D 사각형으로 대신 그린다.
    label: 항목 → 글씨. painter(display.TextPainter)를 주면 한글 글씨로 그리고, 한글 글꼴이 없으면 fallback(항목 → 영어)을 쓴다.
    """
    height, width = canvas.shape[:2]
    colors, n_obstacle = [], 0
    for e in entries:
        if e["kind"] == "yolo":
            colors.append(YOLO)
            continue
        colors.append(REGISTERED if e["kind"] == "registered" else tuple(int(c) for c in PALETTE[n_obstacle % len(PALETTE)]))
        n_obstacle += 1
    if segments is not None and len(segments["owner"]):
        table = np.array(colors, np.uint8) if colors else np.zeros((1, 3), np.uint8)
        owner = segments["owner"]
        ok = owner < len(colors)
        u, v, c = segments["u"][ok], segments["v"][ok], table[owner[ok]]
        over = canvas.copy()
        for du in range(stride):
            for dv in range(stride):
                over[np.clip(v + dv, 0, height - 1), np.clip(u + du, 0, width - 1)] = c
        cv2.addWeighted(over, alpha, canvas, 1 - alpha, 0, dst=canvas)
    for entry, box, color in zip(entries, boxes, colors):
        uv = box_corners_px(box, k)
        x1, y1, x2, y2 = (int(round(t)) for t in entry["box_xyxy"])
        if uv is None:
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        else:
            for p, q in EDGES:
                cv2.line(canvas, tuple(int(t) for t in uv[p]), tuple(int(t) for t in uv[q]), color, 2, cv2.LINE_AA)
    # 글씨는 상자 선을 다 그린 뒤에(다른 물체 선에 가리지 않게). YOLO 글씨를 맨 위에.
    order = sorted(range(len(entries)), key=lambda i: entries[i]["kind"] == "yolo")
    for i in order:
        entry, color = entries[i], colors[i]
        x1, y1 = (int(round(t)) for t in entry["box_xyxy"][:2])
        text = label(entry)
        if not text:
            continue
        if painter is not None:
            painter.label(canvas, text, x1, y1, color, fallback=fallback(entry) if fallback else None)
            continue
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        tx = max(0, min(x1, width - tw - 6))
        ty = max(th + 6, y1 - 4)
        cv2.rectangle(canvas, (tx, ty - th - 5), (tx + tw + 6, ty + base - 1), (0, 0, 0), -1)
        cv2.putText(canvas, text, (tx + 3, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
