"""같은 프레임의 YOLO 항목 + 깊이 장애물 + 등록 물체 검색 결과를 한 목록으로 합친다.

ROS 메시지로 바꾸기 전 단계다(/amr/vision/detections 규칙은 node.py와 사용방법 참고).
- 장애물 박스가 YOLO 박스와 겹치면(장애물 박스 면적 중 겹친 비율 ≥ merge_min_overlap)
  그 YOLO 항목으로 합치고 따로 넣지 않는다. 가장 많이 겹친 YOLO 하나에만 합친다.
- YOLO 항목의 위치: 합쳐진 장애물들의 가장 가까운 점 → 없으면 기존 중앙 ROI 깊이
  중앙값을 박스 중심 광선에 놓은 점 → 없으면 NaN.
  사람(own_points가 주어진 항목)은 자기 점(박스 안 사람 거리 띠)의 가장 가까운 점을 먼저 쓴다(2026-11-13):
  사람 영역 빼기로 사람 점은 장애물 덩어리에 없어서, 겹친 덩어리는 사람 뒤 물체이거나 띠 밖 몸 일부다.
  11-12 노트북 기록에서 덩어리 점을 쓴 사람 19건 중 17건이 ROI보다 0.2~1.5m 멀었다.
- 합쳐지지 않은 장애물만 등록 갤러리에서 검색한다. 기준값 이상이면 registered:<이름>.
"""
import math

NAN3 = [math.nan, math.nan, math.nan]
PERSON_CLASSES = ("person",)   # 사람 영역 빼기(obstacle_person_exclude) 대상과 같은 클래스


def area(box):
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def intersection(a, b):
    return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def roi_point(item, k):
    """기존 ROI 중앙값 Z를 박스 중심 광선에 놓은 광학 좌표 점. Z가 없으면 None."""
    z = item["depth"]["z_m"]
    if z is None or not math.isfinite(z):
        return None
    x1, y1, x2, y2 = item["box_xyxy"]
    u, v = (x1 + x2) / 2, (y1 + y2) / 2
    return [(u - k[2]) * z / k[0], (v - k[5]) * z / k[4], float(z)]


def merge(items, clusters, k, merge_min_overlap, own_points=None):
    """반환: (YOLO 항목 목록, 합쳐지지 않은 장애물 목록). 각 장애물에 merged_into 기록.
    own_points: items와 같은 순서로 그 물체 자기 점의 가장 가까운 점(objects3d.nearest_own_point) 또는 None.
    값이 있는 항목(노드는 사람만 넘김)은 그 점을 위치로 쓰고(position_source person_points), 덩어리 점은 쓰지 않는다."""
    merged = {index: [] for index in range(len(items))}
    for cluster in clusters:
        cluster_area = area(cluster["box_xyxy"])
        best, best_ratio = None, 0.0
        for index, item in enumerate(items):
            ratio = intersection(cluster["box_xyxy"], item["box_xyxy"]) / cluster_area if cluster_area > 0 else 0.0
            if ratio > best_ratio:
                best, best_ratio = index, ratio
        cluster["overlap_ratio"] = best_ratio
        cluster["merged_into"] = best if best is not None and best_ratio >= merge_min_overlap else None
        if cluster["merged_into"] is not None:
            merged[best].append(cluster)
    yolo, obstacles = [], []
    for index, item in enumerate(items):
        own = own_points[index] if own_points is not None else None
        if own is not None and item["depth"].get("status") != "too_close":
            yolo.append(dict(kind="yolo", class_id=item["class_name"], score=float(item["confidence"]),
                             box_xyxy=[float(v) for v in item["box_xyxy"]], track_id=item["track_id"],
                             position=list(own), position_source="person_points", merged_clusters=len(merged[index])))
            continue
        # 사람인데 자기 점이 없으면 덩어리(사람 뒤 물체일 수 있음) 대신 ROI 깊이를 쓴다.
        person_without_points = own_points is not None and item["class_name"] in PERSON_CLASSES
        # 카메라 최소 거리 이내(too_close)면 겹친 장애물(가린 물체 뒤 배경일 수 있음)보다 0.3m를 쓴다.
        if merged[index] and item["depth"].get("status") != "too_close" and not person_without_points:
            nearest = min(merged[index], key=lambda c: c["nearest_m"])
            position, source = list(nearest["nearest_xyz"]), "obstacle_nearest"
        else:
            point = roi_point(item, k)
            # roi_median: 중앙값 / roi_near: 앞뒤 섞여 가까운 층 / too_close: 카메라 최소 거리(0.3m) 이내
            kind = {"roi_near": "roi_near", "too_close": "too_close"}.get(item["depth"].get("status"), "roi_median")
            position, source = (point, kind) if point is not None else (list(NAN3), "none")
        yolo.append(dict(kind="yolo", class_id=item["class_name"], score=float(item["confidence"]),
                         box_xyxy=[float(v) for v in item["box_xyxy"]], track_id=item["track_id"],
                         position=position, position_source=source, merged_clusters=len(merged[index])))
    for index, cluster in enumerate(clusters):
        if cluster["merged_into"] is None:
            # cluster_indices: clusters 안 번호(detect_obstacles debug["cluster"] 점 번호와 같음). 3D 상자 계산용.
            obstacles.append(dict(kind="obstacle", class_id="obstacle", score=1.0,
                                  box_xyxy=list(cluster["box_xyxy"]), track_id=None,
                                  position=list(cluster["nearest_xyz"]), position_source="obstacle_nearest",
                                  nearest_m=cluster["nearest_m"], forward_range_m=list(cluster["forward_range_m"]),
                                  merged_obstacles=1, cluster_indices=[index]))
    return yolo, obstacles


def merge_nested(obstacles, min_overlap, depth_margin_m, max_container_area=None, max_container_span_m=None, near=None):
    """같은 물체가 박스 여러 개로 겹쳐 나온 것을 합친다(YOLO와 합친 뒤 남은 장애물끼리만).

    작은 박스 B의 면적 중 min_overlap 이상이 큰 박스 A 안에 있고, B의 앞 거리 범위가 A의 범위를
    depth_margin_m만큼 넓힌 범위와 겹치면 B를 A에 합친다. 박스는 둘을 감싸는 박스, 위치는 더 가까운 점.
    거리가 다른 물체(앞의 의자와 뒤의 벽 등)는 앞 거리 범위가 안 겹쳐 합치지 않는다.
    벽처럼 화면을 크게 차지하거나(max_container_area, 픽셀²) 앞뒤로 길게 뻗은(max_container_span_m) 박스는
    다른 박스를 흡수하지 않는다(복도 벽이 그 앞 선반·물체를 삼키는 것 방지, 2026-10-22 기록 확인).
    near(big, small)를 주면 위 조건을 모두 만족해도 near가 False면 합치지 않는다(2026-11-11: 사진에서 겹쳐 보여도
    위에서 보면 떨어진 물체 — 줄지어 선 판넬과 뒤 물체 등 — 를 합치지 않게, objects3d.footprint_near).
    더 이상 합칠 것이 없을 때까지 반복하고, 가까운 순으로 돌려준다.
    """
    items = [dict(o) for o in obstacles]

    def can_contain(o):
        span = o["forward_range_m"][1] - o["forward_range_m"][0]
        return ((max_container_area is None or area(o["box_xyxy"]) <= max_container_area) and
                (max_container_span_m is None or span <= max_container_span_m))

    changed = True
    while changed:
        changed = False
        items.sort(key=lambda o: -area(o["box_xyxy"]))
        for i, big in enumerate(items):
            if not can_contain(big):
                continue
            for j in range(len(items) - 1, i, -1):
                small = items[j]
                small_area = area(small["box_xyxy"])
                if small_area <= 0 or intersection(small["box_xyxy"], big["box_xyxy"]) / small_area < min_overlap:
                    continue
                (a1, a2), (b1, b2) = big["forward_range_m"], small["forward_range_m"]
                if b2 < a1 - depth_margin_m or b1 > a2 + depth_margin_m:
                    continue
                box = [min(big["box_xyxy"][0], small["box_xyxy"][0]), min(big["box_xyxy"][1], small["box_xyxy"][1]),
                       max(big["box_xyxy"][2], small["box_xyxy"][2]), max(big["box_xyxy"][3], small["box_xyxy"][3])]
                merged_range = [min(a1, b1), max(a2, b2)]
                if not can_contain(dict(box_xyxy=box, forward_range_m=merged_range)):
                    continue
                if near is not None and not near(big, small):
                    continue
                nearer = big if big["nearest_m"] <= small["nearest_m"] else small
                big.update(box_xyxy=box, position=list(nearer["position"]), nearest_m=nearer["nearest_m"],
                           forward_range_m=merged_range,
                           merged_obstacles=big["merged_obstacles"] + small["merged_obstacles"],
                           cluster_indices=big.get("cluster_indices", []) + small.get("cluster_indices", []))
                del items[j]
                changed = True
            if changed:
                break
    return sorted(items, key=lambda o: o["nearest_m"])


def drop_contained(obstacles, min_ioa, keep_front_m=None):
    """큰 박스 순으로 보며, 이미 남긴 박스 안에 면적 min_ioa 이상 들어간 장애물을 뺀다(Jetson A2 contain_ioa와 같은 규칙).
    keep_front_m을 주면, 감싸는 박스들보다 모두 keep_front_m 이상 가까운 장애물(책상 앞 의자 등)은 남긴다.
    가까운 순으로 돌려준다. 2026-11-11 IPC 일원화: A2 수준 박스 수(11/10 기록 7.68 → 5.61/프레임, A2 5.72)."""
    kept = []
    for entry in sorted(obstacles, key=lambda o: -area(o["box_xyxy"])):
        box_area = area(entry["box_xyxy"])
        inside = [q for q in kept if box_area and intersection(entry["box_xyxy"], q["box_xyxy"]) / box_area >= min_ioa]
        if inside and not (keep_front_m is not None and all(entry["nearest_m"] < q["nearest_m"] - keep_front_m for q in inside)):
            continue
        kept.append(entry)
    return sorted(kept, key=lambda o: o["nearest_m"])


def front_area_m2(entry, k):
    """박스 실제 넓이(Jetson A2 min_area_m2와 같은 계산): 화소 폭·높이 × 가까운 거리 / 초점거리."""
    x1, y1, x2, y2 = entry["box_xyxy"]
    z = entry["position"][2]
    return (x2 - x1) * z / k[0] * (y2 - y1) * z / k[4]


def search_candidates(obstacles, max_crops, min_box_px):
    """검색할 장애물 번호(가까운 순, 너무 작은 박스 제외, 최대 max_crops개)."""
    chosen = []
    for index, entry in enumerate(obstacles):
        x1, y1, x2, y2 = entry["box_xyxy"]
        if min(x2 - x1, y2 - y1) >= min_box_px:
            chosen.append(index)
        if len(chosen) >= max_crops:
            break
    return chosen


def apply_matches(obstacles, chosen, matches, threshold):
    """검색 상위 결과를 붙이고, 1위가 기준값 이상이면 registered:<이름>으로 바꾼다."""
    for index, top in zip(chosen, matches):
        entry = obstacles[index]
        entry["search_top"] = [dict(name=name, score=score) for name, score in top]
        if top and top[0][1] >= threshold:
            entry.update(kind="registered", class_id=f"registered:{top[0][0]}", score=float(top[0][1]))
    return obstacles


def detection_ids(entries):
    """Detection2D.id: YOLO 추적 ID가 있으면 "t<ID>", 깊이 장애물 추적 ID가 있으면 "o<ID>",
    둘 다 없으면 "f<프레임 안 번호(배열 위치)>".

    번호마다 출처가 달라 숫자만 쓰면 한 프레임 안에서 겹친다(예: 사람 추적 1과 1번 자리 장애물).
    앞 글자로 출처를 구분해 같은 메시지 안에서 항상 서로 다르게 한다(2026-10-22 t/f 사용자 결정,
    2026-10-23 장애물 추적 o 추가 — IPC-Jetson 실시간 세션 요청). 등록 물체도 장애물 추적이므로 o.
    """
    ids = []
    for index, entry in enumerate(entries):
        if entry.get("track_id") is not None:
            ids.append(f"t{entry['track_id']}")
        elif entry.get("obstacle_track_id") is not None:
            # Jetson 힌트로 나눈 조각은 "o<추적>-<조각>"(hints.apply_hints)
            sub = entry.get("sub_id")
            ids.append(f"o{entry['obstacle_track_id']}" + (f"-{sub}" if sub else ""))
        else:
            ids.append(f"f{index}")
    return ids
