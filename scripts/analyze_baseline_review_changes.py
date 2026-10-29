"""CVAT Task 14의 검수 전후 차이를 클래스·출처·후보 유형별로 분석한다.

기존 COCO 초안과 CVAT 최종 박스를 위치가 겹치는 순서로 대응한다. 겹침이
작으면 동일 객체의 큰 수정도 '삭제+추가'로 계산될 수 있으므로 이 집계는
라벨 변경 유형의 근사치이며 모델 성능이나 정답 정확도 수치가 아니다.
이미지/라벨/학습 모델을 변경하지 않고 reports에 감사 결과만 기록한다.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

from prepare_baseline_reviewed300_dataset import (
    NAMES, ROOT, old_boxes, overlap, read_inputs, reviewed_boxes,
)


REPORT = ROOT / "reports/baseline_error_review_v1_change_analysis.md"
DETAILS = ROOT / "reports/baseline_error_review_v1_changed_frames.csv"


def compare_detailed(old: list, new: list) -> list[dict[str, object]]:
    """서로 겹치는 박스를 한 번씩만 연결해 유지·수정·추가·삭제로 분류한다."""
    candidates = sorted(
        ((overlap(before[1], after[1]), i, j)
         for i, before in enumerate(old) for j, after in enumerate(new)),
        reverse=True,
    )
    used_old: set[int] = set()
    used_new: set[int] = set()
    changes = []
    for iou, i, j in candidates:
        if iou < 0.3 or i in used_old or j in used_new:
            continue
        used_old.add(i)
        used_new.add(j)
        before, after = old[i], new[j]
        if before[0] == after[0] and iou >= 0.99:
            kind = "unchanged"
        elif before[0] != after[0]:
            kind = "reclassified"
        else:
            kind = "box_adjusted"
        changes.append({"kind": kind, "from_class": before[0],
                        "to_class": after[0], "iou": round(iou, 3)})
    for i, (name, _) in enumerate(old):
        if i not in used_old:
            changes.append({"kind": "removed", "from_class": name,
                            "to_class": "", "iou": ""})
    for j, (name, _) in enumerate(new):
        if j not in used_new:
            changes.append({"kind": "added", "from_class": "",
                            "to_class": name, "iou": ""})
    return changes


def markdown_table(headers: list[str], rows: list[list[object]]) -> list[str]:
    return ["| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |"] + [
        "| " + " | ".join(str(value) for value in row) + " |" for row in rows
    ]


def main() -> None:
    mapping, task, initial, _, _ = read_inputs()
    old = old_boxes(initial)
    new = reviewed_boxes(task)
    class_counts: dict[str, Counter[str]] = defaultdict(Counter)
    domain_counts: dict[str, Counter[str]] = defaultdict(Counter)
    focus_counts: dict[str, Counter[str]] = defaultdict(Counter)
    issue_counts: dict[str, Counter[str]] = defaultdict(Counter)
    transitions = Counter()
    loco_person_removed_sources = Counter()
    with (ROOT / "data/processed/final_five_class/loco_all_5593_pool_v1/manifest.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        loco_label_sources = {item["image_id"]: item["label_source"]
                              for item in csv.DictReader(stream)}
    details = []
    examples: dict[str, list[int]] = defaultdict(list)
    for frame, row in enumerate(mapping):
        events = compare_detailed(old.get(frame, []), new.get(frame, []))
        changes = [event for event in events if event["kind"] != "unchanged"]
        domain = row["domain"]
        issue = row["issue_kind"]
        focus = row["focus_class"]
        domain_counts[domain]["images"] += 1
        issue_counts[issue]["images"] += 1
        focus_counts[focus]["images"] += 1
        if changes:
            domain_counts[domain]["changed_images"] += 1
            issue_counts[issue]["changed_images"] += 1
            focus_counts[focus]["changed_images"] += 1
        for event in events:
            kind = str(event["kind"])
            if kind == "unchanged":
                continue
            domain_counts[domain][kind] += 1
            issue_counts[issue][kind] += 1
            if kind == "reclassified":
                transitions[(event["from_class"], event["to_class"])] += 1
                class_counts[str(event["from_class"])]["reclassified_from"] += 1
                class_counts[str(event["to_class"])]["reclassified_to"] += 1
            elif kind in ("removed", "box_adjusted"):
                class_counts[str(event["from_class"])][kind] += 1
            else:
                class_counts[str(event["to_class"])][kind] += 1
            if domain == "loco" and kind == "removed" and event["from_class"] == "person":
                image_id = Path(row["source_image_path"]).stem
                loco_person_removed_sources[loco_label_sources[image_id]] += 1
            examples[kind].append(frame + 1)
            details.append({
                "cvat_frame": frame + 1,
                "domain": domain,
                "focus_class": focus,
                "issue_kind": issue,
                "change_kind": kind,
                "from_class": event["from_class"],
                "to_class": event["to_class"],
                "iou": event["iou"],
                "image": row["source_image_path"],
            })
    with DETAILS.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)
    lines = [
        "# CVAT Task 14 검수 변경 패턴",
        "",
        "- 300장 중 109장 변경, 191장 유지. 초안 박스 884개 → 검수본 905개.",
        "- 기존/검수 박스 IoU 0.3 이상을 한 객체로 대응한 근사 집계: 추가 83, 삭제 62, 클래스 변경 4, 박스 위치·크기 수정 16.",
        "- '유지'는 해당 이미지의 라벨이 바뀌지 않았다는 뜻일 뿐, 모델 예측이 정확했다는 뜻이 아님.",
        "- 클래스 변경·추가·삭제는 사람이 CVAT에서 수정한 결과. 모델의 오탐/미탐 원인과 1:1 대응하지 않음.",
        "",
        "## 데이터셋별",
        "",
    ]
    lines += markdown_table(
        ["출처", "검수 이미지", "변경 이미지", "추가", "삭제", "클래스 변경", "박스 수정"],
        [[domain, count["images"], count["changed_images"], count["added"],
          count["removed"], count["reclassified"], count["box_adjusted"]]
         for domain, count in ((name, domain_counts[name]) for name in ("addverb", "loco", "aihub"))],
    )
    lines += ["", "## 클래스별 변경", ""]
    lines += markdown_table(
        ["클래스", "추가", "삭제", "다른 클래스로", "이 클래스로", "박스 수정"],
        [[name, class_counts[name]["added"], class_counts[name]["removed"],
          class_counts[name]["reclassified_from"], class_counts[name]["reclassified_to"],
          class_counts[name]["box_adjusted"]] for name in NAMES],
    )
    lines += ["", "## 원래 검수 후보 유형별", ""]
    lines += markdown_table(
        ["후보 유형", "이미지", "라벨 변경 이미지", "변경률"],
        [[name, counts["images"], counts["changed_images"],
          f"{counts['changed_images'] / counts['images']:.1%}"]
         for name, counts in sorted(issue_counts.items())],
    )
    lines += ["", "## 선별 초점 클래스별", ""]
    lines += markdown_table(
        ["초점", "이미지", "라벨 변경 이미지", "변경률"],
        [[name, counts["images"], counts["changed_images"],
          f"{counts['changed_images'] / counts['images']:.1%}"]
         for name, counts in sorted(focus_counts.items())],
    )
    lines += ["", "## 클래스 변경 상세", ""]
    if transitions:
        lines += markdown_table(
            ["기존", "검수 후", "박스"],
            [[source, target, count] for (source, target), count in sorted(transitions.items())],
        )
    else:
        lines.append("클래스 변경 없음")
    lines += [
        "",
        "## 원본 이미지 표본 확인",
        "",
        "- Addverb frame 43·47: 이동식 선반/카트 전체를 AMR로 감싼 초안을 cart로 고치고, 아래에 보이는 로봇 본체는 AMR 박스로 추가한 사례. 단순히 AMR을 제거한 것이 아니라 두 물체를 분리한 것.",
        "- Addverb frame 8·165: 먼 거리의 작은 객체와 가까운 작업자·운반 장비 박스가 검수 후 추가된 사례. Addverb의 주요 패턴은 누락 박스 보완(70건).",
        "- LOCO frame 130: 같은 롤케이지에 여러 cart 박스가 겹쳐 있던 초안에서 일부를 삭제한 사례. frame 209에는 사람이 뚜렷이 보이지 않는데 person 박스 2개가 제거됨. LOCO의 주요 패턴은 과잉/중복 박스 제거(42건).",
        "- AI-Hub frame 222: 원래 person 박스 2개가 제거되고 cart 박스 3개가 추가됨. 이 데이터셋에서는 클래스 범위와 가림/블러가 겹쳐 변경이 혼재함.",
        "- 위 설명은 해당 표본의 이미지·박스 좌표를 직접 확인한 결과이며, 같은 출처의 모든 변경이 동일한 원인이라는 뜻은 아님.",
        "",
        "## LOCO person 라벨의 출처",
        "",
        "- 이번에 제거된 LOCO person 박스 26개는 기존 자동 채택분이 아니라, 이전에 사람이 검수 완료한 이미지에서 나옴.",
        "- 이전 검수 출처별 제거: " + ", ".join(
            f"{name} {count}개" for name, count in sorted(loco_person_removed_sources.items())
        ) + ".",
        "- 따라서 이전 CVAT Job의 완료 상태만으로 person 라벨 정확도를 보증할 수 없음. 다만 이 300장은 오류 중심으로 선별됐으므로 26개를 전체 LOCO 오라벨 비율로 일반화하면 안 됨.",
    ]
    lines += ["", "## 확인할 점", "",
              "- '추가'는 기존 미라벨 객체를 채운 경우뿐 아니라 기존 박스를 크게 이동해 재작성한 경우도 포함될 수 있음.",
              "- '삭제'는 잘못된 기존 박스 제거뿐 아니라 같은 객체를 새 박스로 다시 그린 경우도 포함될 수 있음.",
              "- 변경 프레임별 상세는 CSV에서 확인. 학습 중인 데이터셋·평가셋은 수정하지 않음.",
              "", f"- 상세 CSV: `{DETAILS}`"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report={REPORT}")
    print(f"details={DETAILS}")
    print("transitions=", dict(transitions))
    print("examples=", {key: values[:12] for key, values in examples.items()})


if __name__ == "__main__":
    main()
