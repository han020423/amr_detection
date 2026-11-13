"""Jetson 물체 힌트(등록 이름·나누기·합치기)를 IPC 장애물 추적에 반영한다(2026-11-11, 깊이 물체 IPC 일원화). ROS 없이 검사 가능.

Jetson(VLM 쪽 jetson_objects ipc 모드)이 /amr/vision/objects3d·object_labels를 받아 FastSAM·DINOv2로 판단한 결과를
amr_vision_msgs/ObjectHintArray(header = 판단한 detections의 header)로 돌려준다. 노드가 항목마다 dict로 바꿔 update에 넣는다:
  dict(id="o12", action=NAME, name="our_amr", score=0.71) / dict(id="o12", action=CLEAR_NAME)
  dict(id="o7", action=SPLIT, parts=[[x1, y1, x2, y2], ...]) / dict(id="o3", action=MERGE, merge_with="o4")
  좌표는 /amr/vision/detections와 같은 원본 영상 화소. id는 장애물 추적 번호(o<n>, 나눈 조각 o<n>-<k>는 원래 번호 n으로 본다).
HintStore가 추적 번호별로 기억하고(이름 name_age_s, 나누기·합치기 shape_age_s), apply_hints가 매 프레임 장애물 목록에 반영한다.
힌트가 늦게 와도 추적 번호로 이어지므로 박스는 IPC가 바로 내고 이름·나누기만 나중에 붙는다.
"""
import threading

import numpy as np


NAME, CLEAR_NAME, SPLIT, MERGE = 0, 1, 2, 3  # amr_vision_msgs/ObjectHint 상수와 같다


def track_number(text):
    """"o12" / "o12-1" → 12. 장애물 추적 번호가 아니면(t<n>, f<n>) None."""
    if not isinstance(text, str) or not text.startswith("o"):
        return None
    head = text[1:].split("-", 1)[0]
    return int(head) if head.isdigit() else None


def name_key(text):
    """이름 힌트 키: "o12" → "o12", "o12-1" → "o12-1"(공백·대소문자 정리만)."""
    return str(text).strip().lower()


def entry_key(entry):
    """장애물 항목의 이름 키(detections id와 같은 모양): 나눈 조각이면 "o<번호>-<조각>", 아니면 "o<번호>"."""
    sub = entry.get("sub_id")
    return f"o{entry['obstacle_track_id']}" + (f"-{sub}" if sub else "")


class HintStore:
    """힌트 기억. 구독 콜백(update)과 장면 worker(snapshot)가 같이 쓰므로 안에서 잠근다."""

    def __init__(self, name_age_s=3.0, shape_age_s=2.0, rotation=0):
        self.name_age_s, self.shape_age_s, self.rotation = name_age_s, shape_age_s, rotation
        self.lock = threading.Lock()
        # 나누기·합치기: 추적 번호 → (값, 받은 시각). 이름: 힌트 id 그대로("o12" 또는 조각 "o12-1") → (값, 받은 시각).
        # 이름을 추적 번호로만 두면 나눈 조각들이 같은 이름을 받고 조각별 이름이 서로 덮어쓴다(2026-11-13 리뷰).
        self.names, self.splits, self.merges = {}, {}, {}
        self.received = self.invalid = 0

    def update(self, stamp_s, items):
        """힌트 항목(dict 목록) 반영. 기한은 stamp_s(판단한 detections 프레임 시각)부터 잰다.
        반환: 반영한 항목 수. 장애물 번호가 아니거나 형식이 틀린 항목은 invalid로 센다."""
        count = 0
        with self.lock:
            self.received += 1
            for item in items:
                number = track_number(item.get("id"))
                action = item.get("action")
                ok = number is not None
                if ok and action == NAME and item.get("name"):
                    self.names[name_key(item["id"])] = ((str(item["name"]), float(item.get("score") or 0.0)), stamp_s)
                elif ok and action == CLEAR_NAME:
                    self.names[name_key(item["id"])] = ((None, 0.0), stamp_s)
                elif ok and action == SPLIT and len(item.get("parts") or []) >= 2:
                    self.splits[number] = ([[float(v) for v in b] for b in item["parts"]], stamp_s)
                elif ok and action == MERGE and track_number(item.get("merge_with")) not in (None, number):
                    self.merges[number] = (track_number(item["merge_with"]), stamp_s)
                else:
                    self.invalid += 1
                    continue
                count += 1
        return count

    def snapshot(self, now_s, width, height):
        """지금 쓸 힌트(기한 안, 힌트 프레임이 지금보다 뒤여도 씀). 기한 지난 것은 지운다.
        나누기 박스는 원본 영상 → 노드 내부(정방향) 영상 좌표로 바꾼다(180° 장착이면 뒤집음). 반환 dict(names, splits, merges)."""
        def internal(box):
            x1, y1, x2, y2 = box
            return [width - x2, height - y2, width - x1, height - y1] if self.rotation == 180 else list(box)
        with self.lock:
            for store, age in ((self.names, self.name_age_s), (self.splits, self.shape_age_s), (self.merges, self.shape_age_s)):
                for key in [k for k, (_, t) in store.items() if now_s - t > age]:
                    del store[key]
            return dict(names={k: v for k, (v, _) in self.names.items()},
                        splits={k: [internal(b) for b in v] for k, (v, _) in self.splits.items()},
                        merges={k: v for k, (v, _) in self.merges.items()})


def entry_points(entry, debug):
    """장애물 항목의 점 번호(debug 배열 기준): 나눈 조각이면 point_index, 아니면 덩어리 번호로."""
    if entry.get("point_index") is not None:
        return np.asarray(entry["point_index"])
    return np.nonzero(np.isin(debug["cluster"], entry.get("cluster_indices") or []))[0]


def from_points(entry, index, debug, stride, **extra):
    """점 번호로 박스·가장 가까운 점을 다시 만든 항목(원래 항목 복사)."""
    u, v, points = debug["u"][index], debug["v"][index], debug["points"][index]
    distance = np.linalg.norm(points, axis=1)
    nearest = int(np.argmin(distance))
    out = dict(entry, point_index=index, box_xyxy=[float(u.min()), float(v.min()), float(u.max() + stride), float(v.max() + stride)],
               position=[float(x) for x in points[nearest]], nearest_m=float(distance[nearest]), **extra)
    out.pop("box3d", None)
    return out


def apply_hints(obstacles, debug, hints, stride, min_points=5):
    """장애물 목록(추적 번호 붙은 것)에 힌트 반영. 반환: (새 목록, 바뀐 항목 목록 — 3D 상자를 다시 만들어야 함).

    합치기: 두 추적이 다 있으면 뒤 것을 앞 것에 합친다(점·박스 합침, 가까운 점은 더 가까운 쪽).
    나누기: 추적 점을 화소가 든 박스로(여러 박스면 먼저 것, 어디에도 없으면 박스 중심이 가장 가까운 쪽) 나눈다.
      조각이 min_points 이상인 것이 둘 이상일 때만 나누고, 조각 번호 sub_id(1부터)를 붙인다 → id "o<n>-<k>".
    이름: 등록 이름이 있으면 kind registered, class_id "registered:<이름>", score. 이름 None이면 obstacle로 둔다.
      이름은 조각 단위(id "o12-1")로 붙는다. 나눈 조각에 부모(o12) 이름을 물려주지 않는다(다른 물체일 수 있음).
    """
    by_id = {o["obstacle_track_id"]: o for o in obstacles}
    changed = {}
    for a, b in hints["merges"].items():
        if a in by_id and b in by_id and a != b:
            A, B = by_id[a], by_id.pop(b)
            index = np.union1d(entry_points(A, debug), entry_points(B, debug))
            if len(index):
                merged = from_points(A, index, debug, stride, merged_obstacles=A.get("merged_obstacles", 1) + B.get("merged_obstacles", 1),
                                     cluster_indices=list(A.get("cluster_indices") or []) + list(B.get("cluster_indices") or []),
                                     hint="merged")
                by_id[a] = merged
                changed[a] = merged
    out = []
    for track, entry in by_id.items():
        boxes = hints["splits"].get(track)
        if boxes:
            index = entry_points(entry, debug)
            if len(index):
                u, v = debug["u"][index], debug["v"][index]
                b = np.asarray(boxes, float)
                inside = (u[:, None] >= b[:, 0]) & (u[:, None] < b[:, 2]) & (v[:, None] >= b[:, 1]) & (v[:, None] < b[:, 3])
                centers = np.column_stack([(b[:, 0] + b[:, 2]) / 2, (b[:, 1] + b[:, 3]) / 2])
                nearest = np.argmin((u[:, None] - centers[:, 0]) ** 2 + (v[:, None] - centers[:, 1]) ** 2, axis=1)
                assign = np.where(inside.any(1), np.argmax(inside, 1), nearest)
                parts = [index[assign == k] for k in range(len(b))]
                parts = [p for p in parts if len(p) >= min_points]
                if len(parts) >= 2:
                    for k, part in enumerate(parts, 1):
                        piece = from_points(entry, part, debug, stride, sub_id=k, hint="split")
                        out.append(piece)
                        changed[(track, k)] = piece
                    continue
        out.append(entry)
    for entry in out:
        # 이름은 조각 단위: 나눈 조각은 그 조각 id(o12-1)의 이름만, 나누지 않은 추적은 o12의 이름만 쓴다.
        named = hints["names"].get(entry_key(entry))
        if named is not None and named[0] is not None:
            entry.update(kind="registered", class_id=f"registered:{named[0]}", score=float(named[1]), hint_name=True)
        elif named is not None:
            entry.update(kind="obstacle", class_id="obstacle", score=1.0, hint_name=True)
    out.sort(key=lambda o: o["nearest_m"])
    return out, list(changed.values())
