"""사람 라벨 품질 파일럿용 150장과 Addverb AMR/cart 사례를 CVAT에 묶는다.

이전 Task 14는 모델과 기존 라벨이 어긋난 장면을 우선 뽑았으므로 전체 라벨
품질을 대표하지 않는다. 이 스크립트는 고정 Test/Validation을 제외한 *기존
실사 Train*에서 사람 라벨 있음/없음을 데이터셋별로 20장씩 무작위 추출한다.
Addverb의 AMR·cart 경계도 각각 15장씩 더한다. 단순 연속 프레임이나 같은
Addverb 원본 변형으로 수량을 채우지 않도록 촬영 묶음마다 최대 한 장이다.

CVAT에 올리는 초안 박스는 현재 학습 라벨이며 모델이 새로 예측한 결과가
아니다. 검수 패키지만 새로 만들고 원본·학습·평가 데이터는 수정하지 않는다.
균형 표본과 묶음당 한 장의 설계이므로 전체 이미지별 오류율 추정치로 바로
해석해서는 안 된다. 이 단계의 목적은 오류 유형과 출처를 찾는 파일럿이다.
"""

from __future__ import annotations

import csv
import json
import random
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from prepare_baseline_error_review import (
    NAMES, domain_and_group, label_path, read_loco_metadata,
)


ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/train.txt"
EVAL = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml"
PREVIOUS = ROOT / "data/processed/cvat_baseline_error_review_v1/mapping.csv"
LOCO_MANIFEST = ROOT / "data/processed/final_five_class/loco_all_5593_pool_v1/manifest.csv"
OUTPUT = ROOT / "data/processed/cvat_person_random_audit_v1"
REPORT = ROOT / "reports/person_random_audit_v1.md"
SEED = 20260929
QUOTAS = [
    (f"person_present_{domain}", domain, "person_present", 20)
    for domain in ("addverb", "loco", "aihub")
] + [
    (f"person_absent_{domain}", domain, "person_absent", 20)
    for domain in ("addverb", "loco", "aihub")
] + [
    ("addverb_AMR", "addverb", "AMR", 15),
    ("addverb_cart", "addverb", "cart", 15),
]


def path_key(path: str | Path) -> str:
    """train.txt와 CSV에서 슬래시 표현이 달라도 동일한 Windows 경로로 비교한다."""
    return str(Path(path).resolve()).casefold()


def class_counts(image: Path) -> Counter[int]:
    """라벨 유무만 먼저 읽어 대량 이미지 디코딩 없이 표본 후보를 분류한다."""
    label = label_path(image)
    if not label.is_file():
        raise FileNotFoundError(f"실사 Train 이미지의 라벨 누락: {label}")
    counts: Counter[int] = Counter()
    for line_number, line in enumerate(label.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"YOLO 라벨 필드 오류: {label}:{line_number}")
        class_id = int(parts[0])
        values = [float(value) for value in parts[1:]]
        if class_id not in NAMES or any(not 0 <= value <= 1 for value in values):
            raise ValueError(f"클래스/좌표 오류: {label}:{line_number}")
        if min(values[2:]) <= 0:
            raise ValueError(f"너비·높이 0인 bbox: {label}:{line_number}")
        counts[class_id] += 1
    return counts


def read_paths() -> tuple[list[Path], set[str]]:
    """기존 학습의 고유 실사 21,251장만 읽고 평가셋·이전 검수 300장을 뺀다."""
    lines = [line.strip() for line in TRAIN.read_text(encoding="utf-8").splitlines() if line.strip()]
    unique = {path_key(path): Path(path) for path in lines if "isaac_sdg" not in path.lower()}
    if len(unique) != 21_251:
        raise ValueError(f"고유 실사 Train 수량이 예상과 다릅니다: {len(unique)}")
    config = {}
    for line in EVAL.read_text(encoding="utf-8").splitlines():
        if line.startswith(("val:", "test:")):
            key, value = line.split(":", 1)
            config[key] = Path(value.strip())
    if set(config) != {"val", "test"}:
        raise ValueError("고정 평가셋 목록을 찾지 못했습니다")
    eval_keys = {
        path_key(path)
        for list_path in config.values()
        for path in list_path.read_text(encoding="utf-8").splitlines()
        if path.strip()
    }
    if unique.keys() & eval_keys:
        raise ValueError("실사 Train과 고정 Validation/Test 경로가 겹칩니다")
    with PREVIOUS.open(encoding="utf-8-sig", newline="") as stream:
        previous = {path_key(row["source_image_path"]) for row in csv.DictReader(stream)}
    if len(previous) != 300 or not previous.issubset(unique):
        raise ValueError("이전 Task 14의 300장 대응이 다릅니다")
    remaining = [image for key, image in unique.items() if key not in previous]
    return remaining, previous


def select() -> tuple[list[dict[str, object]], dict[str, Counter[str]]]:
    """각 층에서 촬영 묶음을 셔플하고 한 묶음당 한 장을 추출한다."""
    paths, _ = read_paths()
    loco_metadata = read_loco_metadata()
    candidates: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    populations: dict[str, Counter[str]] = defaultdict(Counter)
    for image in paths:
        domain, group = domain_and_group(image, loco_metadata)
        counts = class_counts(image)
        item = {"image": image, "domain": domain, "scene_group": group,
                "class_counts": counts}
        person_status = "person_present" if counts[4] else "person_absent"
        candidates[(domain, person_status)].append(item)
        populations[domain][person_status] += 1
        if domain == "addverb":
            for index in (0, 1):
                if counts[index]:
                    candidates[(domain, NAMES[index])].append(item)
                    populations[domain][NAMES[index]] += 1
    rng = random.Random(SEED)
    chosen: list[dict[str, object]] = []
    used_images: set[str] = set()
    used_groups: set[tuple[str, str]] = set()
    for stratum, domain, kind, quota in QUOTAS:
        group_pool: dict[str, list[dict[str, object]]] = defaultdict(list)
        for item in candidates[(domain, kind)]:
            group_pool[str(item["scene_group"])].append(item)
        groups = sorted(group_pool)
        rng.shuffle(groups)
        count = 0
        for group in groups:
            if count == quota:
                break
            if (domain, group) in used_groups:
                continue
            options = sorted(group_pool[group], key=lambda row: str(row["image"]))
            item = options[rng.randrange(len(options))]
            key = path_key(item["image"])
            if key in used_images:
                continue
            chosen.append({**item, "stratum": stratum})
            used_images.add(key)
            used_groups.add((domain, group))
            count += 1
        if count != quota:
            raise ValueError(f"독립 촬영 묶음이 부족합니다: {stratum} {count}/{quota}")
    if len(chosen) != 150 or len(used_groups) != 150:
        raise ValueError("150장/독립 묶음 150개가 아닙니다")
    return chosen, populations


def package(chosen: list[dict[str, object]], populations: dict[str, Counter[str]]) -> None:
    """이미지 사본과 기존 5클래스 박스 초안을 COCO 1.0으로 내보낸다."""
    if OUTPUT.exists():
        raise FileExistsError(f"기존 검수 패키지를 덮어쓰지 않습니다: {OUTPUT}")
    OUTPUT.mkdir(parents=True)
    categories = [{"id": index + 1, "name": name, "supercategory": ""}
                  for index, name in NAMES.items()]
    images = []
    annotations = []
    mappings = []
    loco_sources = {}
    with LOCO_MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            loco_sources[row["image_id"]] = row["label_source"]
    with zipfile.ZipFile(OUTPUT / "images.zip", "w", compression=zipfile.ZIP_STORED) as archive:
        for number, item in enumerate(chosen, 1):
            image = Path(item["image"])
            domain = str(item["domain"])
            name = f"{number:06d}_{domain}_{image.stem[:48]}{image.suffix.lower()}"
            with Image.open(image) as source:
                width, height = source.size
            archive.write(image, name)
            images.append({"id": number, "file_name": name, "width": width, "height": height})
            # 모든 클래스를 그대로 불러온다. 'person 없음'은 person 박스만
            # 없다는 뜻이며 cart/forklift 등이 있으면 CVAT에서 함께 확인한다.
            for line in label_path(image).read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                class_id, cx, cy, bw, bh = line.split()
                class_id = int(class_id)
                cx, cy, bw, bh = map(float, (cx, cy, bw, bh))
                left = max(0.0, (cx - bw / 2) * width)
                top = max(0.0, (cy - bh / 2) * height)
                right = min(float(width), (cx + bw / 2) * width)
                bottom = min(float(height), (cy + bh / 2) * height)
                if right <= left or bottom <= top:
                    raise ValueError(f"잘못된 bbox: {image}")
                annotations.append({
                    "id": len(annotations) + 1, "image_id": number,
                    "category_id": class_id + 1,
                    "bbox": [left, top, right - left, bottom - top],
                    "area": (right - left) * (bottom - top),
                    "segmentation": [], "iscrowd": 0,
                })
            mappings.append({
                "cvat_frame_name": name,
                "source_image_path": str(image),
                "source_label_path": str(label_path(image)),
                "source_split": "train",
                "domain": domain,
                "stratum": item["stratum"],
                "scene_group": item["scene_group"],
                "person_existing": int(bool(item["class_counts"][4])),
                "person_boxes_existing": item["class_counts"][4],
                "AMR_boxes_existing": item["class_counts"][0],
                "cart_boxes_existing": item["class_counts"][1],
                "loco_label_source": loco_sources.get(image.stem, "") if domain == "loco" else "",
            })
    (OUTPUT / "annotations_coco.json").write_text(json.dumps({
        "images": images, "annotations": annotations, "categories": categories,
        "info": {}, "licenses": [],
    }, ensure_ascii=False), encoding="utf-8")
    with (OUTPUT / "mapping.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(mappings[0]))
        writer.writeheader()
        writer.writerows(mappings)
    summary = {"images": len(images), "annotations": len(annotations),
               "classes": list(NAMES.values()), "seed": SEED,
               "strata": dict(Counter(row["stratum"] for row in mappings))}
    (OUTPUT / "package_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Person 라벨 품질 파일럿 및 Addverb AMR/cart 검수",
        "",
        "- 기존 혼합 실사 Train 고유 21,251장에서만 추출. 합성·Validation·Test·이전 Task 14의 300장은 제외.",
        "- 데이터셋별 person 있음/없음 각 20장씩 120장, Addverb AMR/cart 각 15장씩 30장; 총 150장.",
        f"- 난수 seed {SEED}; 출처·라벨 유무 층 내 무작위 표본. 촬영 묶음별 최대 1장.",
        "- 기존 Train 라벨을 수정 가능한 CVAT 초안으로 등록. 새 모델 예측이나 확정 정답이 아님.",
        "- person 없음은 다른 클래스 박스도 없다는 뜻이 아님. 사진 전체에서 누락된 사람을 확인해야 함.",
        "- 층별 20장과 묶음 중복 제한은 심각한 문제를 찾는 파일럿용이며 전체 이미지의 오류율 추정으로 일반화하지 않음.",
        "- 원본·기존 학습셋·고정 평가셋·모델은 변경하지 않음.",
        "",
        "| 검수층 | 장수 | 후보 모집단 이미지 |",
        "| --- | ---: | ---: |",
    ]
    for stratum, domain, kind, quota in QUOTAS:
        lines.append(f"| {stratum} | {quota} | {populations[domain][kind]} |")
    lines += ["", f"- 기존 박스 초안: {len(annotations)}개",
              f"- 이미지/annotation 패키지: `{OUTPUT}`",
              f"- 원본 대응표: `{OUTPUT / 'mapping.csv'}`"]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    print(f"report={REPORT}", flush=True)


if __name__ == "__main__":
    selected, available = select()
    package(selected, available)
