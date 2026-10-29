"""Task 14 검수본을 감사하고 기존 혼합 Train의 300장 라벨만 교체한다.

CVAT에서 사람이 수정한 박스를 원본 라벨에 바로 쓰지 않는다. 검수 이미지의
복사본(가능하면 하드링크)과 새 YOLO 라벨을 별도 processed 폴더에 만들고,
기존 Train 목록의 해당 이미지 경로만 바꾼다. 같은 이미지가 Train에 두 번
노출되었다면 두 경로 모두 동일한 검수본으로 바꾼다. 실사 Validation/Test와
합성 데이터는 건드리지 않는다.

`audit`은 Job 완료·클래스·좌표·이미지 대응만 확인해 보고서를 만든다.
`prepare`는 같은 검사를 통과한 뒤 학습 목록을 생성한다. CVAT 초안과의
박스 차이는 좌표 허용 오차가 있는 감사용 통계이며 성능 수치가 아니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data/processed/cvat_baseline_error_review_v1"
BASE = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1"
OUTPUT = ROOT / "data/processed/final_five_coco_synthetic_mixed_reviewed300_v1"
REPORT = ROOT / "reports/baseline_error_review_v1_result.md"
NAMES = ("AMR", "cart", "forklift", "palletjack", "person")


def path_key(value: str | Path) -> str:
    """Train의 슬래시(`/`)와 CSV의 백슬래시(`\\`)를 같은 Windows 경로로 비교한다."""
    return str(Path(value).resolve()).casefold()


def read_inputs() -> tuple[list[dict], dict, dict, list[str], dict[str, str]]:
    """CVAT frame 번호가 패키지 이미지명·원본 경로와 일치하는지 확인한다."""
    payload = json.loads((PACKAGE / "reviewed_raw.json").read_text(encoding="utf-8"))
    if len(payload["tasks"]) != 1 or payload["tasks"][0]["task_id"] != 14:
        raise ValueError("검수본이 예상한 CVAT Task 14가 아닙니다")
    task = payload["tasks"][0]
    if task["size"] != 300 or len(task["frames"]) != 300:
        raise ValueError("검수 이미지가 300장이 아닙니다")
    jobs = sorted(task["jobs"], key=lambda job: job["start_frame"])
    if [(job["start_frame"], job["stop_frame"]) for job in jobs] != [
        (0, 99), (100, 199), (200, 299)
    ] or any(job["state"].lower() != "completed" for job in jobs):
        raise ValueError(f"세 Job의 범위 또는 완료 상태가 다릅니다: {jobs}")
    if task["tags"] or task["tracks"]:
        raise ValueError("예상하지 않은 CVAT tag 또는 track이 있습니다")
    labels = {int(item["id"]): item["name"] for item in task["labels"]}
    if set(labels.values()) != set(NAMES) or len(labels) != len(NAMES):
        raise ValueError(f"클래스가 확정된 5종과 다릅니다: {labels}")
    initial = json.loads((PACKAGE / "annotations_coco.json").read_text(encoding="utf-8"))
    if len(initial["images"]) != 300 or len(initial["annotations"]) != 884:
        raise ValueError("등록 당시 초안 수량이 다릅니다")
    with (PACKAGE / "mapping.csv").open(encoding="utf-8-sig", newline="") as stream:
        mapping = list(csv.DictReader(stream))
    if len(mapping) != 300 or len({row["cvat_frame_name"] for row in mapping}) != 300:
        raise ValueError("원본 이미지 대응표가 300장 고유 이미지가 아닙니다")
    for frame, row in enumerate(mapping):
        if task["frames"][frame]["name"] != row["cvat_frame_name"]:
            raise ValueError(f"CVAT frame/원본 대응 오류: {frame}")
        if initial["images"][frame]["file_name"] != row["cvat_frame_name"]:
            raise ValueError(f"CVAT 초안 이미지/원본 대응 오류: {frame}")
    train = [line.strip() for line in (BASE / "train.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
    selected = {path_key(row["source_image_path"]) for row in mapping}
    if len(selected) != 300 or not selected.issubset({path_key(path) for path in train}):
        raise ValueError("검수 300장이 모두 기존 Train에 있지 않습니다")
    config = {}
    for line in (BASE / "data.yaml").read_text(encoding="utf-8").splitlines():
        if line.startswith(("val:", "test:")):
            key, value = line.split(":", 1)
            config[key] = value.strip()
    if set(config) != {"val", "test"}:
        raise ValueError("고정 Validation/Test 경로를 읽지 못했습니다")
    for key in ("val", "test"):
        eval_paths = {path_key(path) for path in Path(config[key]).read_text(encoding="utf-8").splitlines() if path.strip()}
        if selected & eval_paths:
            raise ValueError(f"검수 Train 이미지가 {key}에도 있습니다")
    return mapping, task, initial, train, config


def reviewed_boxes(task: dict) -> dict[int, list[tuple[str, tuple[float, ...]]]]:
    """CVAT의 픽셀 좌표를 검증한다. 빈 frame은 정상 음성 이미지로 유지한다."""
    labels = {int(item["id"]): item["name"] for item in task["labels"]}
    result: dict[int, list[tuple[str, tuple[float, ...]]]] = defaultdict(list)
    for shape in task["shapes"]:
        frame = int(shape["frame"])
        if not 0 <= frame < 300 or shape["type"] != "rectangle" or shape["outside"]:
            raise ValueError(f"예상하지 않은 CVAT shape: {shape['id']}")
        if shape["label_id"] not in labels or len(shape["points"]) != 4:
            raise ValueError(f"클래스/좌표 누락: {shape['id']}")
        left, top, right, bottom = map(float, shape["points"])
        width, height = (int(task["frames"][frame][key]) for key in ("width", "height"))
        tolerance = 0.02  # CVAT/COCO 반올림 때문에 경계에 아주 작은 오차 가능
        if not (
            -tolerance <= left < right <= width + tolerance
            and -tolerance <= top < bottom <= height + tolerance
        ):
            raise ValueError(f"이미지 밖/크기 0 박스: frame={frame}, shape={shape['id']}")
        result[frame].append((labels[shape["label_id"]], (
            max(0.0, left), max(0.0, top), min(float(width), right), min(float(height), bottom)
        )))
    return result


def old_boxes(initial: dict) -> dict[int, list[tuple[str, tuple[float, ...]]]]:
    """CVAT import 전 COCO 초안을 같은 픽셀 좌표 형식으로 바꾼다."""
    labels = {int(item["id"]): item["name"] for item in initial["categories"]}
    result: dict[int, list[tuple[str, tuple[float, ...]]]] = defaultdict(list)
    for item in initial["annotations"]:
        left, top, width, height = map(float, item["bbox"])
        result[int(item["image_id"]) - 1].append((
            labels[item["category_id"]], (left, top, left + width, top + height)
        ))
    return result


def overlap(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """기존/검수 박스의 대응을 위한 IoU; 성능 평가에는 사용하지 않는다."""
    intersection = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[3], b[3]) - max(a[1], b[1])
    )
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def compare(old: list, new: list) -> Counter[str]:
    """형식 변환 오차를 허용해 유지/수정/추가/삭제를 대략 분리한다."""
    matched_old: set[int] = set()
    matched_new: set[int] = set()
    counts: Counter[str] = Counter()
    pairs = sorted(
        ((overlap(a[1], b[1]), i, j) for i, a in enumerate(old) for j, b in enumerate(new)),
        reverse=True,
    )
    for iou, i, j in pairs:
        if i in matched_old or j in matched_new or iou < 0.3:
            continue
        matched_old.add(i)
        matched_new.add(j)
        if old[i][0] == new[j][0] and iou >= 0.99:
            counts["unchanged"] += 1
        elif old[i][0] != new[j][0]:
            counts["reclassified"] += 1
        else:
            counts["box_adjusted"] += 1
    counts["added"] = len(new) - len(matched_new)
    counts["removed"] = len(old) - len(matched_old)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("audit", "prepare"))
    args = parser.parse_args()
    mapping, task, initial, train, config = read_inputs()
    boxes = reviewed_boxes(task)
    originals = old_boxes(initial)
    changes = Counter()
    per_domain: dict[str, Counter[str]] = defaultdict(Counter)
    per_class = Counter()
    changed_frames = 0
    empty_frames = 0
    for frame, row in enumerate(mapping):
        source = Path(row["source_image_path"])
        if not source.is_file() or not Path(row["source_label_path"]).is_file():
            raise FileNotFoundError(source)
        with Image.open(source) as image:
            actual_size = image.size
        expected = (int(task["frames"][frame]["width"]), int(task["frames"][frame]["height"]))
        if actual_size != expected:
            raise ValueError(f"원본 이미지 크기/CVAT 좌표 불일치: {source}")
        delta = compare(originals.get(frame, []), boxes.get(frame, []))
        changes.update(delta)
        if sum(delta[key] for key in ("added", "removed", "reclassified", "box_adjusted")):
            changed_frames += 1
            per_domain[row["domain"]]["changed_images"] += 1
        per_domain[row["domain"]]["images"] += 1
        if not boxes.get(frame):
            empty_frames += 1
        per_class.update(name for name, _ in boxes.get(frame, []))
    if sum(per_class.values()) != len(task["shapes"]):
        raise ValueError("클래스별 박스 합계 불일치")
    selected_keys = {path_key(row["source_image_path"]) for row in mapping}
    exposures = sum(path_key(path) in selected_keys for path in train)
    report = [
        "# CVAT Task 14 검수 결과 감사",
        "",
        f"- 세 Job: {', '.join(str(job['id']) + '=' + job['state'] for job in sorted(task['jobs'], key=lambda job: job['id']))}",
        f"- 이미지: {len(mapping)}장, 변경된 이미지: {changed_frames}장, 최종 빈 라벨: {empty_frames}장",
        f"- 박스: 초안 {len(initial['annotations'])}개 → 검수본 {len(task['shapes'])}개",
        f"- 박스 차이(근사 대응): 추가 {changes['added']}, 삭제 {changes['removed']}, 클래스 변경 {changes['reclassified']}, 위치/크기 수정 {changes['box_adjusted']}, 유지 {changes['unchanged']}",
        f"- 기존 Train에서 교체할 노출 횟수: {exposures}회 (고유 이미지 300장)",
        "- 박스 차이는 IoU 기준 대응 통계로, 추가/삭제 개별 건수는 수정 정도에 따라 달라질 수 있음",
        "- 원본 이미지·라벨, 고정 Validation/Test, CVAT annotation은 변경하지 않음",
        "",
        "| 출처 | 이미지 | 변경된 이미지 |",
        "| --- | ---: | ---: |",
    ]
    for domain in ("addverb", "loco", "aihub"):
        count = per_domain[domain]
        report.append(f"| {domain} | {count['images']} | {count['changed_images']} |")
    report += ["", "| 클래스 | 최종 박스 |", "| --- | ---: |"]
    for name in NAMES:
        report.append(f"| {name} | {per_class[name]} |")
    if args.stage == "prepare":
        if OUTPUT.exists():
            raise FileExistsError(f"기존 검수 데이터셋을 덮어쓰지 않습니다: {OUTPUT}")
        (OUTPUT / "images").mkdir(parents=True)
        (OUTPUT / "labels").mkdir()
        replacement = {}
        manifest = []
        for frame, row in enumerate(mapping):
            source = Path(row["source_image_path"])
            image = OUTPUT / "images" / row["cvat_frame_name"]
            try:
                os.link(source, image)
            except OSError:
                shutil.copy2(source, image)
            width = int(task["frames"][frame]["width"])
            height = int(task["frames"][frame]["height"])
            lines = []
            for name, (left, top, right, bottom) in boxes.get(frame, []):
                xc = (left + right) / (2 * width)
                yc = (top + bottom) / (2 * height)
                bw = (right - left) / width
                bh = (bottom - top) / height
                if min(bw, bh) <= 0 or any(not 0 <= v <= 1 for v in (xc, yc, bw, bh)):
                    raise ValueError(f"YOLO 정규화 좌표 오류: frame={frame}")
                lines.append(f"{NAMES.index(name)} {xc:.8f} {yc:.8f} {bw:.8f} {bh:.8f}")
            (OUTPUT / "labels" / f"{image.stem}.txt").write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
            replacement[path_key(source)] = str(image)
            manifest.append({"cvat_frame": frame, "source_image_path": str(source),
                             "reviewed_image_path": str(image), "domain": row["domain"],
                             "boxes": len(lines)})
        new_train = [replacement.get(path_key(path), path) for path in train]
        replaced_paths = set(replacement.values())
        if len(new_train) != len(train) or sum(path in replaced_paths for path in new_train) != exposures:
            raise ValueError("Train 목록의 검수 이미지 교체 수량이 다릅니다")
        (OUTPUT / "train.txt").write_text("\n".join(new_train) + "\n", encoding="utf-8")
        (OUTPUT / "data.yaml").write_text(
            f"path: {OUTPUT}\ntrain: {OUTPUT / 'train.txt'}\n"
            f"val: {config['val']}\ntest: {config['test']}\nnc: 5\n"
            "names:\n  0: AMR\n  1: cart\n  2: forklift\n  3: palletjack\n  4: person\n",
            encoding="utf-8",
        )
        with (OUTPUT / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(manifest[0]))
            writer.writeheader()
            writer.writerows(manifest)
        report += ["", f"- 새 학습 설정: `{OUTPUT / 'data.yaml'}`"]
    REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report), flush=True)


if __name__ == "__main__":
    main()
