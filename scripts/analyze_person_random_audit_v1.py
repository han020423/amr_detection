"""CVAT Task 15의 사람 중심 검수 결과를 초안과 비교해 보고한다.

표본은 각 출처의 person 라벨 유무에 따라 균형 추출됐고 촬영 묶음마다
한 장이므로 이미지 전체의 오류율을 직접 추정할 수 없다. 또한 사용자는
person 위주로 검수했으므로 다른 클래스는 확정 검수본으로 취급하지 않는다.
CVAT 저장본·원본·학습셋·고정 평가셋은 이 스크립트에서 수정하지 않는다.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data/processed/cvat_person_random_audit_v1"
REPORT = ROOT / "reports/person_random_audit_v1_result.md"
NAMES = ("AMR", "cart", "forklift", "palletjack", "person")


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def main() -> None:
    initial = json.loads((PACKAGE / "annotations_coco.json").read_text(encoding="utf-8"))
    payload = json.loads((PACKAGE / "reviewed_raw.json").read_text(encoding="utf-8"))
    with (PACKAGE / "mapping.csv").open(encoding="utf-8-sig", newline="") as stream:
        mapping = list(csv.DictReader(stream))
    if len(payload["tasks"]) != 1 or payload["tasks"][0]["task_id"] != 15:
        raise ValueError("CVAT Task 15의 스냅샷이 아닙니다")
    task = payload["tasks"][0]
    if len(mapping) != 150 or len(task["frames"]) != 150 or len(initial["images"]) != 150:
        raise ValueError("표본 수가 150장이 아닙니다")
    labels = {int(label["id"]): label["name"] for label in task["labels"]}
    if set(labels.values()) != set(NAMES):
        raise ValueError("CVAT 클래스가 기존 5종과 다릅니다")
    if task["tags"] or task["tracks"]:
        raise ValueError("예상하지 않은 tag 또는 track이 있습니다")
    for frame, row in enumerate(mapping):
        if task["frames"][frame]["name"] != row["cvat_frame_name"]:
            raise ValueError(f"프레임-원본 이미지 대응 오류: {frame}")
    old: dict[int, list[tuple[str, tuple[float, ...]]]] = defaultdict(list)
    new: dict[int, list[tuple[str, tuple[float, ...]]]] = defaultdict(list)
    for ann in initial["annotations"]:
        left, top, width, height = map(float, ann["bbox"])
        old[int(ann["image_id"]) - 1].append((NAMES[int(ann["category_id"]) - 1],
                                               (left, top, left + width, top + height)))
    for shape in task["shapes"]:
        frame = int(shape["frame"])
        if not 0 <= frame < 150 or shape["type"] != "rectangle" or shape["outside"]:
            raise ValueError(f"예상하지 않은 CVAT shape: {shape['id']}")
        x1, y1, x2, y2 = map(float, shape["points"])
        if x2 <= x1 or y2 <= y1:
            raise ValueError(f"크기 0인 CVAT shape: {shape['id']}")
        new[frame].append((labels[shape["label_id"]], (x1, y1, x2, y2)))
    changes = []
    stratum_counts: dict[str, Counter[str]] = defaultdict(Counter)
    domain_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for frame, row in enumerate(mapping):
        before = old.get(frame, [])
        after = new.get(frame, [])
        used_after: set[int] = set()
        removed = []
        for name, box in before:
            # CVAT이 가져온 박스 좌표의 반올림은 허용하지만 실제 수정은 분리한다.
            matches = [(iou(box, other_box), index)
                       for index, (other_name, other_box) in enumerate(after)
                       if index not in used_after and name == other_name]
            score, index = max(matches, default=(0.0, -1))
            if score >= 0.99:
                used_after.add(index)
            else:
                removed.append((name, box))
        added = [value for index, value in enumerate(after) if index not in used_after]
        if len(before) != len(after) - len(added) + len(removed):
            raise ValueError(f"박스 대응 수량 오류: frame={frame}")
        domain, stratum = row["domain"], row["stratum"]
        domain_counts[domain]["images"] += 1
        stratum_counts[stratum]["images"] += 1
        if any(name == "person" for name, _ in removed + added):
            domain_counts[domain]["person_changed_images"] += 1
            stratum_counts[stratum]["person_changed_images"] += 1
        for name, box in removed:
            domain_counts[domain][f"removed_{name}"] += 1
            stratum_counts[stratum][f"removed_{name}"] += 1
            changes.append((frame + 1, domain, stratum, "removed", name, box))
        for name, box in added:
            domain_counts[domain][f"added_{name}"] += 1
            stratum_counts[stratum][f"added_{name}"] += 1
            changes.append((frame + 1, domain, stratum, "added", name, box))
    person_changes = [row for row in changes if row[4] == "person"]
    other_changes = [row for row in changes if row[4] != "person"]
    old_people = sum(int(ann["category_id"]) == 5 for ann in initial["annotations"])
    new_people = sum(labels[shape["label_id"]] == "person" for shape in task["shapes"])
    if old_people - sum(row[3] == "removed" for row in person_changes) + sum(
        row[3] == "added" for row in person_changes
    ) != new_people:
        raise ValueError("person 박스 증감과 최종 수량이 다릅니다")
    job_states = ", ".join(
        f"{job['id']}={job['state']}" for job in sorted(task["jobs"], key=lambda job: job["id"])
    )
    loco_deleted_sources = Counter(
        mapping[frame - 1]["loco_label_source"]
        for frame, domain, _, kind, name, _ in person_changes
        if domain == "loco" and kind == "removed" and name == "person"
    )
    lines = [
        "# Person 라벨 무작위 파일럿 검수 결과",
        "",
        f"- CVAT Task 15의 저장된 스냅샷. Job 상태: {job_states}. 사용자가 person 위주로 확인 완료했다고 알림.",
        "- 이미지 150장, 초안 박스 290개 → 현재 저장본 286개.",
        f"- person 박스 {old_people}개 → {new_people}개: 삭제 {sum(row[3] == 'removed' for row in person_changes)}개, 추가 {sum(row[3] == 'added' for row in person_changes)}개.",
        f"- person 외 클래스의 추가/삭제/이동 후보: {len(other_changes)}개. 이번에는 다른 클래스를 완료 검수한 것으로 해석하지 않음.",
        "- 층별 20장·촬영 묶음별 한 장의 파일럿 표본이므로 전체 데이터의 person 오라벨률로 일반화하지 않음.",
        "- 원본 라벨·현재 학습셋·Validation/Test·모델은 수정하지 않음.",
        "",
        "## Person 검수층별",
        "",
        "| 검수층 | 이미지 | person 변경 이미지 | person 삭제 | person 추가 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for stratum in (
        "person_present_addverb", "person_present_loco", "person_present_aihub",
        "person_absent_addverb", "person_absent_loco", "person_absent_aihub",
        "addverb_AMR", "addverb_cart",
    ):
        count = stratum_counts[stratum]
        lines.append(f"| {stratum} | {count['images']} | {count['person_changed_images']} | "
                     f"{count['removed_person']} | {count['added_person']} |")
    lines += ["", "## 변경 프레임", "",
              "| CVAT frame (1부터) | 출처 | 층 | 변경 | 클래스 | 기존/신규 박스 xyxy |",
              "| ---: | --- | --- | --- | --- | --- |"]
    for frame, domain, stratum, kind, name, box in changes:
        lines.append(f"| {frame} | {domain} | {stratum} | {kind} | {name} | "
                     f"{tuple(round(value, 1) for value in box)} |")
    lines += [
        "",
        "## 해석",
        "",
        "- 삭제된 person 박스는 LOCO 3개, AI-Hub 1개. Addverb 표본의 person 박스는 변경 없음.",
        "- LOCO 삭제 박스의 이전 라벨 출처: " + ", ".join(
            f"{source} {count}개" for source, count in sorted(loco_deleted_sources.items())
        ) + ". 과거 Job 완료 이력만으로 현재 person 기준의 일관성을 보증할 수 없음.",
        "- 세 데이터셋의 person 미표기 표본 각 20장에서는 새 person 박스가 추가되지 않음.",
        "- frame 28의 삭제 박스는 화면 오른쪽 끝의 아주 작은/부분 가림 대상, frame 36은 운반함 사이의 먼 대상에 해당하므로 '오라벨'인지 '작거나 가린 사람은 제외' 기준인지 확인 필요.",
        "- 삭제 4개만으로 현재 모델의 성능 하락 원인을 설명할 수 없으며, 추가 학습 전에 person의 작은·부분 가림 객체 기준을 먼저 고정해야 함.",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report={REPORT}")
    print(f"person={old_people}->{new_people}, person_changes={len(person_changes)}, other_changes={len(other_changes)}")


if __name__ == "__main__":
    main()
