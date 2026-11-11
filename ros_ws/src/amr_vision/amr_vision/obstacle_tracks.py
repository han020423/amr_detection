"""깊이 장애물의 프레임 간 추적과 등록 비교 이름 기억. ROS 없이 검사 가능.

추적: 이전 추적과 새 장애물 박스를 박스 IoU와 가장 가까운 점 3D 거리로 비교해 탐욕 매칭한다.
  IoU ≥ iou_min 이거나 가장 가까운 점 거리 ≤ dist_max_m 인 쌍만 후보, (IoU 큰 순, 거리 작은 순)으로 짝짓는다.
  3D 확인(2026-11-11): IoU로만 후보가 된 쌍은, 둘 다 3D 상자(entry["box3d"])가 있고 위에서 본 상자 자리가 겹치지 않으면서
  중심이 split_m + MAX_SPEED_MPS × (추적을 마지막으로 본 뒤 지난 시간)보다 멀면 버린다 — 사진에서 겹쳐 보이는 앞뒤 물체
  (앞 2m 판넬·뒤 3.5m 물체)가 서로 번호를 뺏지 않게. 시간 항이 없으면 로봇이 다가가며 1초 간격 기록에서 같은 물체가
  1m 넘게 가까워진 것까지 막았다(11-10 기록 156번).
  (상자 중심 칼만 예측·속도도 시험했으나 덩어리 경계가 바뀔 때 중심이 튀어 1Hz 기록에서 번호가 5배 자주 바뀌어 넣지 않음.
   experiments/obstacle_cloud/track_variants.py)
  max_age_s 동안 다시 안 보이면 추적을 끝낸다. 장애물 박스는 깊이 덩어리 경계라 흔들리므로 정밀 추적은 아니다.
  확정: 새 추적은 confirm_frames 프레임 연속 매칭돼야 확정된다(SORT min_hits, DeepSORT n_init=3과 같은 방식).
  확정 전에 한 프레임이라도 놓치면 바로 지운다. 바닥 추정이 흔들려 한두 프레임만 나왔다 사라지는 덩어리를 거른다.
이름 기억(RegistryLabels): 추적 ID별로 마지막 등록 비교 결과(이름 또는 None, 유사도, 상위 후보, 비교 시각)를
  보관한다. 추적이 끝나면 버린다. 이름이 바뀌려면 같은 새 결과가 switch_confirm번 연속 나와야 한다.
"""
import math

import numpy as np

from .scene import area, intersection

MIN_HALF_M = 0.05        # 자리 겹침 계산 때 상자 반폭 최소값(얇은 판·점 하나짜리)
MAX_SPEED_MPS = 2.0      # 카메라 기준 물체 최대 상대 속도(로봇 약 1m/s + 걷는 사람 약 1m/s)


def box_iou(a, b):
    inter = intersection(a, b)
    union = area(a) + area(b) - inter
    return inter / union if union > 0 else 0.0


def footprint_of(entry):
    """장애물 항목의 바닥 기준 자리 (중심 [앞, 왼쪽], 반폭 [앞, 왼쪽]) 또는 None(3D 상자 없음)."""
    box3d = entry.get("box3d")
    if not box3d or box3d.get("floor_center") is None:
        return None
    return np.asarray(box3d["floor_center"], float), np.maximum(np.asarray(box3d["floor_half"], float), MIN_HALF_M)


def apart_3d(a, b, split_m):
    """위에서 본 축 정렬 자리 두 개가 겹치지 않고 중심이 split_m보다 멀면 True."""
    (ca, ha), (cb, hb) = a, b
    overlap = np.all(np.minimum(ca + ha, cb + hb) > np.maximum(ca - ha, cb - hb))
    return (not overlap) and float(np.linalg.norm(ca - cb)) > split_m


class ObstacleTracker:
    def __init__(self, iou_min=0.3, dist_max_m=0.5, max_age_s=1.0, confirm_frames=1, split_m=1.0):
        self.iou_min, self.dist_max_m, self.max_age_s, self.split_m = iou_min, dist_max_m, max_age_s, split_m
        self.confirm_frames = max(1, int(confirm_frames))
        self.tracks = {}  # id -> dict(box, position, footprint, last_s, first_s, hits, confirmed)
        self.next_id = 1

    def update(self, obstacles, time_s):
        """obstacles(목록 안 dict)에 obstacle_track_id와 obstacle_track_confirmed를 붙인다.
        반환: 이번에 끝난 추적 ID 목록."""
        ended = []
        if any(time_s < t["last_s"] for t in self.tracks.values()):
            # 시각이 뒤로 가면(재생 반복·시계 보정) 모든 추적을 끝낸다. 오래된 장면을 이어 붙이지 않는다.
            ended = list(self.tracks)
            self.tracks.clear()
        pairs = []
        for index, entry in enumerate(obstacles):
            fp = footprint_of(entry)
            for track_id, track in self.tracks.items():
                iou = box_iou(entry["box_xyxy"], track["box"])
                dist = math.dist(entry["position"], track["position"])
                split = self.split_m + MAX_SPEED_MPS * max(0.0, time_s - track["last_s"])
                if dist <= self.dist_max_m or (iou >= self.iou_min and not (
                        fp is not None and track["footprint"] is not None and apart_3d(fp, track["footprint"], split))):
                    pairs.append((-iou, dist, index, track_id))
        pairs.sort()
        used_entries, used_tracks = set(), set()
        for _, _, index, track_id in pairs:
            if index in used_entries or track_id in used_tracks:
                continue
            used_entries.add(index)
            used_tracks.add(track_id)
            track = self.tracks[track_id]
            hits = track["hits"] + 1
            track.update(box=list(obstacles[index]["box_xyxy"]), position=list(obstacles[index]["position"]),
                         footprint=footprint_of(obstacles[index]),
                         last_s=time_s, hits=hits, confirmed=track["confirmed"] or hits >= self.confirm_frames)
            obstacles[index].update(obstacle_track_id=track_id, obstacle_track_confirmed=track["confirmed"])
        for index, entry in enumerate(obstacles):
            if index not in used_entries:
                track_id = self.next_id
                self.next_id += 1
                confirmed = self.confirm_frames <= 1
                self.tracks[track_id] = dict(box=list(entry["box_xyxy"]), position=list(entry["position"]),
                                             footprint=footprint_of(entry),
                                             last_s=time_s, first_s=time_s, hits=1, confirmed=confirmed)
                entry.update(obstacle_track_id=track_id, obstacle_track_confirmed=confirmed)
        # 확정 전 추적은 한 프레임만 놓쳐도 끝, 확정된 추적은 max_age_s 동안 기다린다.
        expired = [tid for tid, t in self.tracks.items()
                   if time_s - t["last_s"] > self.max_age_s or (not t["confirmed"] and t["last_s"] != time_s)]
        for track_id in expired:
            del self.tracks[track_id]
        return ended + expired


class RegistryLabels:
    """추적 ID별 등록 비교 결과. 장면 worker(붙이기)와 등록 worker(갱신)가 같이 쓰므로 호출하는 쪽이 잠근다."""

    def __init__(self, switch_confirm=1):
        self.switch_confirm = max(1, int(switch_confirm))
        self.labels = {}  # track_id -> dict(name, score, top, checked_s, checks, pending_name, pending_count)

    def drop(self, track_ids):
        for track_id in track_ids:
            self.labels.pop(track_id, None)

    def clear(self):
        self.labels.clear()

    def update(self, track_id, top, threshold, checked_s):
        """비교 결과 반영. top=[(이름, 유사도)...] 높은 순. 1위가 기준값 이상이면 그 이름, 아니면 None(장애물)."""
        name = top[0][0] if top and top[0][1] >= threshold else None
        score = float(top[0][1]) if top else 0.0
        label = self.labels.get(track_id)
        if label is None:
            self.labels[track_id] = dict(name=name, score=score, top=list(top), checked_s=checked_s, checks=1,
                                         pending_name=None, pending_count=0)
            return
        label.update(top=list(top), checked_s=checked_s, checks=label["checks"] + 1)
        if name == label["name"]:
            label.update(score=score, pending_name=None, pending_count=0)
            return
        # 이름이 바뀌는 결과는 switch_confirm번 연속일 때만 받아들인다(한 번 튀는 결과로 이름이 흔들리지 않게).
        count = label["pending_count"] + 1 if label["pending_name"] == name else 1
        if count >= self.switch_confirm:
            label.update(name=name, score=score, pending_name=None, pending_count=0)
        else:
            label.update(pending_name=name, pending_count=count)

    def attach(self, obstacles, now_s, max_age_s):
        """obstacles에 기억한 이름을 붙인다. 비교가 max_age_s보다 오래됐으면 이름을 쓰지 않는다.

        반환: 붙인 이름들의 나이(ms) 목록.
        """
        ages = []
        for entry in obstacles:
            label = self.labels.get(entry.get("obstacle_track_id"))
            if label is None:
                continue
            age_s = now_s - label["checked_s"]
            entry["search_top"] = [dict(name=n, score=s) for n, s in label["top"]]
            entry["label_age_ms"] = round(age_s * 1000.0, 1)
            if label["name"] is not None and 0 <= age_s <= max_age_s:
                entry.update(kind="registered", class_id=f"registered:{label['name']}", score=label["score"])
                ages.append(age_s * 1000.0)
        return ages

    def candidates(self, obstacles, now_s, recheck_s, max_crops, min_box_px):
        """이번에 비교할 장애물 번호. 아직 비교 안 한 추적 → 재확인 시각이 지난 것 중 가장 오래된 추적,
        같은 순위면 가까운 순. 박스 짧은 변이 min_box_px 미만이면 제외. 반환: (번호 목록, 비교 대기 수)."""
        due = []
        for index, entry in enumerate(obstacles):
            x1, y1, x2, y2 = entry["box_xyxy"]
            if min(x2 - x1, y2 - y1) < min_box_px or entry.get("obstacle_track_id") is None:
                continue
            label = self.labels.get(entry["obstacle_track_id"])
            if label is None:
                due.append((0, 0.0, entry["nearest_m"], index))
            elif now_s - label["checked_s"] >= recheck_s:
                due.append((1, label["checked_s"], entry["nearest_m"], index))
        due.sort()
        return [index for *_, index in due[:max_crops]], len(due)
