"""LOCO, Addverb, AI-Hub 원본 데이터셋의 구조와 annotation을 감사한다.

이 스크립트는 학습용 데이터 변환기가 아니다. 원본 파일을 읽기만 하며 다음 결과만
``reports`` 아래에 생성한다.

* 데이터셋/클래스 통계 CSV
* 초기 9-class taxonomy에 대한 매핑 및 Missing Annotation 검토표
* 원본 bounding box를 덧그린 샘플 이미지
* 현재 단계의 사실과 한계를 정리한 프로젝트 보고서

LOCO와 AI-Hub는 COCO JSON의 ``image_id``로 이미지와 annotation을 연결한다.
Addverb는 ``data.yaml``의 실제 class 순서와 같은 stem을 가진 YOLO txt 파일을
연결한다. AI-Hub는 JSON마다 category ID 순서가 다르므로 각 파일의 ``categories``를
따로 읽고 이름을 기준으로만 통계를 합친다.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
SPLIT_ORDER = ("train", "valid", "test")
SAMPLE_COUNT_PER_DATASET = 20

# 서로 다른 데이터셋에서 같은 숫자 class_id가 다른 뜻을 가질 수 있으므로 이름을
# 기준으로만 매핑한다. 이 표는 PROJECT_PLAN.md의 초안이며 최종 taxonomy가 아니다.
PROPOSED_MAPPING = {
    "loco": {
        "forklift": ("forklift", "유지"),
        "pallet_truck": ("pallet_truck", "유지"),
        "pallet": ("pallet", "유지"),
        "small_load_carrier": ("small_load_carrier", "유지"),
        "stillage": ("stillage", "유지"),
    },
    "addverb": {
        "amr": ("amr", "유지"),
        "cart": ("cart", "유지"),
        "forklift": ("forklift", "유지"),
        "ladder": ("ladder", "유지"),
        "pallet": ("pallet", "유지"),
        "palletjack": ("pallet_truck", "통합"),
        "person": ("person", "유지"),
    },
    "aihub": {
        # AI-Hub의 moving/fixed object는 여러 물체를 합친 coarse label이어서
        # AMR, cart, pallet 등의 세부 클래스로 자동 변환하지 않는다.
        "person": ("person", "유지"),
    },
}

BOX_COLORS = (
    "#ff595e",
    "#ffca3a",
    "#8ac926",
    "#1982c4",
    "#6a4c93",
    "#00b4d8",
    "#f72585",
    "#fb8500",
    "#43aa8b",
)


class AuditError(RuntimeError):
    """감사를 계속하면 잘못된 통계를 만들 수 있을 때 사용하는 예외."""


def parse_args() -> argparse.Namespace:
    """CLI 인자를 읽는다.

    기본 경로는 이 스크립트가 들어 있는 프로젝트를 기준으로 찾는다. 현재 전달된
    원본처럼 ``loco``와 ``Warehouse_v1i``가 프로젝트 바로 아래에 있어도 찾고,
    향후 계획서의 표준 구조인 ``data/raw/*``로 옮겨져도 같은 코드를 쓸 수 있다.
    명시적 CLI 경로가 있으면 자동 탐색보다 항상 우선한다.
    """

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AMR 객체탐지 원본 데이터셋 Audit")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--loco-root", type=Path)
    parser.add_argument("--addverb-root", type=Path)
    parser.add_argument("--aihub-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    parser.add_argument(
        "--skip-duplicate-check",
        action="store_true",
        help="대용량 환경에서만 사용. 정확한 파일 중복 검사를 생략한다.",
    )
    parser.add_argument(
        "--sample-count",
        type=int,
        default=SAMPLE_COUNT_PER_DATASET,
        help="사용 가능한 데이터셋마다 생성할 bbox 샘플 수(기본 20)",
    )
    return parser.parse_args()


def choose_existing_path(explicit: Path | None, candidates: Iterable[Path]) -> Path:
    """명시 경로 또는 첫 번째 실재 후보를 반환한다.

    실재하지 않는 명시 경로도 그대로 반환한다. 이렇게 해야 사용자가 잘못 지정한
    경로를 조용히 다른 데이터로 대체하지 않고 보고서에 누락 상태로 드러낼 수 있다.
    """

    if explicit is not None:
        return explicit.expanduser().resolve()
    candidates = list(candidates)
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    return candidates[0].resolve()


def discover_paths(args: argparse.Namespace) -> dict[str, Path]:
    """계획서 표준 경로와 현재 내려받은 실제 경로를 모두 지원한다."""

    project_root = args.project_root.expanduser().resolve()
    raw_root = project_root / "data" / "raw"
    return {
        "project_root": project_root,
        "loco": choose_existing_path(
            args.loco_root,
            (raw_root / "loco", project_root / "loco"),
        ),
        "addverb": choose_existing_path(
            args.addverb_root,
            (raw_root / "addverb", project_root / "Warehouse_v1i"),
        ),
        "aihub": choose_existing_path(
            args.aihub_root,
            (raw_root / "aihub", project_root / "aihub"),
        ),
        "reports": (args.reports_dir or project_root / "reports").resolve(),
        "taxonomy": project_root / "configs" / "taxonomy.yaml",
    }


def read_taxonomy_classes(path: Path) -> dict[int, str]:
    """외부 YAML 패키지 없이 taxonomy.yaml의 ``classes`` 블록을 읽는다.

    프로젝트의 실행 환경을 가볍게 유지하기 위해, 이 단계에서 필요한 단순
    ``정수 ID: 클래스명`` 블록만 엄격히 해석한다. 중복 ID/이름이나 비연속 ID는
    이후 변환에서 치명적이므로 Audit 시점에 즉시 실패시킨다.
    """

    if not path.is_file():
        raise AuditError(f"taxonomy 파일이 없습니다: {path}")
    classes: dict[int, str] = {}
    in_classes = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith((" ", "\t")):
            in_classes = line.strip() == "classes:"
            continue
        if not in_classes:
            continue
        match = re.match(r"^\s+(\d+)\s*:\s*([^\s#]+)\s*$", line)
        if not match:
            raise AuditError(f"taxonomy classes 항목을 해석할 수 없습니다: {raw_line}")
        class_id, name = int(match.group(1)), match.group(2)
        classes[class_id] = name
    if not classes:
        raise AuditError(f"taxonomy classes가 비어 있습니다: {path}")
    expected_ids = list(range(len(classes)))
    if sorted(classes) != expected_ids or len(set(classes.values())) != len(classes):
        raise AuditError("taxonomy class ID는 0부터 연속이어야 하고 이름은 중복될 수 없습니다.")
    return dict(sorted(classes.items()))


def collect_images(root: Path) -> list[Path]:
    """하위 폴더의 지원 이미지 파일을 대소문자 구분 없이 정렬해 반환한다."""

    if not root.is_dir():
        return []
    return sorted(
        (path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS),
        key=lambda path: path.as_posix().lower(),
    )


def summarize_counter(counter: Counter[tuple[int, int]] | Counter[str], limit: int = 12) -> str:
    """CSV 한 셀에서 읽기 좋은 ``값:개수`` 문자열을 만든다."""

    if not counter:
        return ""
    items = sorted(counter.items(), key=lambda item: (-item[1], str(item[0])))
    formatted = []
    for key, count in items[:limit]:
        label = f"{key[0]}x{key[1]}" if isinstance(key, tuple) else str(key)
        formatted.append(f"{label}:{count}")
    if len(items) > limit:
        formatted.append(f"기타:{sum(count for _, count in items[limit:])}")
    return "; ".join(formatted)


def find_exact_duplicates(
    image_paths: list[Path],
    partition_for_path: dict[Path, str] | None = None,
) -> tuple[int, int, int, int, list[list[Path]]]:
    """파일 크기가 같은 후보만 SHA-256으로 확인해 정확히 같은 이미지를 센다.

    파일명 중복은 서로 다른 촬영 폴더에서 자연스럽게 생길 수 있으므로 중복 판정에
    쓰지 않는다. 해시가 같은 그룹 수와 각 그룹의 첫 파일을 제외한 중복 파일 수를
    반환한다. partition 정보가 있으면 동일 이미지가 train/valid/test 또는 LOCO
    subset 경계를 넘는지도 별도로 센다. 원본을 열어 읽을 뿐 어떠한 파일도 변경하지
    않는다.
    """

    by_size: dict[int, list[Path]] = defaultdict(list)
    for path in image_paths:
        by_size[path.stat().st_size].append(path)
    by_digest: dict[str, list[Path]] = defaultdict(list)
    for same_size_paths in by_size.values():
        if len(same_size_paths) < 2:
            continue
        for path in same_size_paths:
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            by_digest[digest.hexdigest()].append(path)
    groups = [paths for paths in by_digest.values() if len(paths) > 1]
    cross_partition_groups = []
    if partition_for_path:
        cross_partition_groups = [
            paths
            for paths in groups
            if len({partition_for_path.get(path.resolve(), "unknown") for path in paths}) > 1
        ]
    return (
        len(groups),
        sum(len(paths) - 1 for paths in groups),
        len(cross_partition_groups),
        sum(len(paths) - 1 for paths in cross_partition_groups),
        groups,
    )


def make_issue(dataset: str, issue_type: str, location: str, detail: str) -> dict[str, str]:
    """서로 다른 파서가 같은 형태의 문제 레코드를 만들게 한다."""

    return {
        "dataset": dataset,
        "issue_type": issue_type,
        "location": location,
        "detail": detail,
    }


def resolve_loco_image(loco_root: Path, image_info: dict[str, Any]) -> Path | None:
    """LOCO JSON의 ``path``를 실제 내려받은 이미지 경로로 연결한다.

    현재 JSON의 path는 ``/dataset/subset-*``로 시작하지만 실제 압축 해제 결과는
    ``loco/dataset/dataset/subset-*``다. 배포본에 따라 바깥 ``dataset`` 단계가
    하나 줄어든 경우도 지원하되, 존재 여부를 확인한 경로만 채택한다. ``file_name``
    단독 검색은 동명 파일을 잘못 연결할 수 있어 사용하지 않는다.
    """

    raw_path = image_info.get("path") or image_info.get("file_name")
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    relative = Path(*PurePosixPath(raw_path.replace("\\", "/").lstrip("/")).parts)
    candidates = (loco_root / relative, loco_root / "dataset" / relative)
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def validate_coco_bbox(
    bbox: Any,
    width: int,
    height: int,
) -> str | None:
    """COCO ``[x, y, width, height]``가 이미지 안의 유효한 상자인지 검사한다."""

    if not isinstance(bbox, list) or len(bbox) != 4:
        return "bbox는 숫자 4개의 list여야 합니다."
    try:
        x, y, box_width, box_height = (float(value) for value in bbox)
    except (TypeError, ValueError):
        return "bbox에 숫자가 아닌 값이 있습니다."
    if not all(math.isfinite(value) for value in (x, y, box_width, box_height)):
        return "bbox에 NaN 또는 무한대가 있습니다."
    if box_width <= 0 or box_height <= 0:
        return "bbox 너비와 높이는 0보다 커야 합니다."
    tolerance = 1.0
    if x < -tolerance or y < -tolerance or x + box_width > width + tolerance or y + box_height > height + tolerance:
        return "bbox가 이미지 경계를 벗어납니다."
    return None


def audit_loco(root: Path, check_duplicates: bool) -> dict[str, Any]:
    """실제 LOCO COCO JSON과 이미지 파일을 연결해 통계를 계산한다."""

    result: dict[str, Any] = {
        "key": "loco",
        "dataset": "LOCO",
        "root": root,
        "status": "미수신",
        "format": "COCO JSON",
        "class_rows": [],
        "issues": [],
        "samples": [],
    }
    if not root.is_dir():
        result["note"] = "원본 폴더가 없습니다."
        return result

    exact_annotation = root / "loco-all-v1.json"
    json_files = sorted(root.glob("*.json"))
    if exact_annotation.is_file():
        annotation_path = exact_annotation
    elif len(json_files) == 1:
        annotation_path = json_files[0]
    else:
        raise AuditError(f"LOCO annotation JSON을 하나로 결정할 수 없습니다: {root}")

    with annotation_path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    for required_key in ("images", "categories", "annotations"):
        if not isinstance(data.get(required_key), list):
            raise AuditError(f"LOCO JSON의 {required_key!r}가 list가 아닙니다.")

    categories = data["categories"]
    category_by_id: dict[int, str] = {}
    for category in categories:
        category_id = category.get("id")
        category_name = category.get("name")
        if not isinstance(category_id, int) or not isinstance(category_name, str):
            raise AuditError(f"LOCO category 형식이 잘못되었습니다: {category}")
        if category_id in category_by_id or category_name in category_by_id.values():
            raise AuditError(f"LOCO category ID 또는 이름이 중복됩니다: {category}")
        category_by_id[category_id] = category_name

    images_by_id: dict[int, dict[str, Any]] = {}
    resolved_by_id: dict[int, Path] = {}
    size_counts: Counter[tuple[int, int]] = Counter()
    for image_info in data["images"]:
        image_id = image_info.get("id")
        if not isinstance(image_id, int) or image_id in images_by_id:
            raise AuditError(f"LOCO image ID가 없거나 중복됩니다: {image_id}")
        images_by_id[image_id] = image_info
        width, height = image_info.get("width"), image_info.get("height")
        if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
            size_counts[(width, height)] += 1
        else:
            result["issues"].append(make_issue("LOCO", "invalid_image_metadata", str(image_id), "width/height가 유효하지 않습니다."))
        path_text = str(image_info.get("path", "")).replace("\\", "/")
        resolved = resolve_loco_image(root, image_info)
        if resolved is None:
            result["issues"].append(make_issue("LOCO", "missing_image_file", path_text or str(image_id), "JSON image 레코드와 연결되는 파일이 없습니다."))
        else:
            resolved_by_id[image_id] = resolved

    bbox_counts: Counter[int] = Counter()
    image_ids_by_category: dict[int, set[int]] = defaultdict(set)
    boxes_by_image: dict[int, list[tuple[str, tuple[float, float, float, float]]]] = defaultdict(list)
    annotated_image_ids: set[int] = set()
    invalid_annotation_count = 0
    for annotation in data["annotations"]:
        image_id = annotation.get("image_id")
        category_id = annotation.get("category_id")
        if image_id not in images_by_id:
            invalid_annotation_count += 1
            result["issues"].append(make_issue("LOCO", "unknown_image_id", str(annotation.get("id", "")), f"image_id={image_id}"))
            continue
        if category_id not in category_by_id:
            invalid_annotation_count += 1
            result["issues"].append(make_issue("LOCO", "unknown_category_id", str(annotation.get("id", "")), f"category_id={category_id}"))
            continue
        image_info = images_by_id[image_id]
        bbox_error = validate_coco_bbox(annotation.get("bbox"), int(image_info.get("width", 0)), int(image_info.get("height", 0)))
        if bbox_error:
            invalid_annotation_count += 1
            result["issues"].append(make_issue("LOCO", "invalid_bbox", str(annotation.get("id", "")), bbox_error))
            continue
        x, y, width, height = (float(value) for value in annotation["bbox"])
        class_name = category_by_id[category_id]
        bbox_counts[category_id] += 1
        image_ids_by_category[category_id].add(image_id)
        annotated_image_ids.add(image_id)
        boxes_by_image[image_id].append((class_name, (x, y, x + width, y + height)))

    # JSON에 없는 추가 이미지도 전체 이미지 수와 annotation 없는 이미지 수에 포함해야
    # 하므로 물리 파일을 별도로 센다. 현재 배포본에는 이 경우가 실제로 존재한다.
    physical_images = collect_images(root)
    physical_image_set = {path.resolve() for path in physical_images}
    resolved_image_set = {path.resolve() for path in resolved_by_id.values()}
    unregistered_images = sorted(physical_image_set - resolved_image_set)
    physical_subset_counts: Counter[str] = Counter()
    partition_for_path: dict[Path, str] = {}
    for path in physical_images:
        subset = next((part for part in path.relative_to(root).parts if part.startswith("subset-")), "unknown")
        physical_subset_counts[subset] += 1
        partition_for_path[path.resolve()] = subset
    for path in unregistered_images:
        result["issues"].append(
            make_issue(
                "LOCO",
                "image_not_registered_in_coco",
                str(path),
                "실제 이미지 파일은 있으나 loco-all-v1.json의 images에 등록되지 않아 bbox annotation과 연결되지 않습니다.",
            )
        )

    duplicate_groups = duplicate_images = cross_partition_groups = cross_partition_images = 0
    if check_duplicates:
        duplicate_groups, duplicate_images, cross_partition_groups, cross_partition_images, _ = find_exact_duplicates(
            physical_images, partition_for_path
        )

    class_rows = [
        {
            "dataset": "LOCO",
            "source_class_id": category_id,
            "source_class_name": category_by_id[category_id],
            "bbox_count": bbox_counts[category_id],
            "image_count": len(image_ids_by_category[category_id]),
        }
        for category_id in sorted(category_by_id)
    ]
    sample_records = []
    for image_id, boxes in boxes_by_image.items():
        path = resolved_by_id.get(image_id)
        if path is None:
            continue
        image_info = images_by_id[image_id]
        path_text = str(image_info.get("path", "")).replace("\\", "/")
        partition = next((part for part in path_text.split("/") if part.startswith("subset-")), "unknown")
        sample_records.append({"path": path, "partition": partition, "boxes": boxes})

    result.update(
        {
            "status": "사용 가능",
            "annotation_path": annotation_path,
            "annotation_file_count": 1,
            "image_count": len(physical_images),
            "physical_image_count": len(physical_images),
            "registered_image_count": len(images_by_id),
            "bbox_count": sum(bbox_counts.values()),
            "annotated_image_count": len(annotated_image_ids),
            "unannotated_image_count": len(unregistered_images) + len(images_by_id) - len(annotated_image_ids),
            "missing_image_count": len(images_by_id) - len(resolved_by_id),
            "extra_image_count": len(unregistered_images),
            "invalid_annotation_count": invalid_annotation_count,
            "empty_label_file_count": "",
            "orphan_label_file_count": "",
            "class_count": len(category_by_id),
            "class_rows": class_rows,
            "size_counts": size_counts,
            "split_structure": summarize_counter(physical_subset_counts),
            "duplicate_check": "수행" if check_duplicates else "생략",
            "duplicate_group_count": duplicate_groups,
            "duplicate_image_count": duplicate_images,
            "cross_partition_duplicate_group_count": cross_partition_groups,
            "cross_partition_duplicate_image_count": cross_partition_images,
            "samples": sample_records,
            "note": (
                "공식 train/validation/test 분할은 없고 subset-1~5 및 촬영 세션 폴더로 구성됩니다. "
                f"실제 이미지 {len(physical_images):,}장 중 JSON에 등록되지 않은 {len(unregistered_images):,}장은 "
                "annotation 없는 원본으로 분리 집계했습니다."
            ),
        }
    )
    return result


def parse_data_yaml_names(path: Path) -> list[str]:
    """실제 Addverb data.yaml의 ``names``를 class_id 순서로 읽는다.

    현재 파일은 Roboflow의 한 줄 Python-list 표현이다. 향후 ``0: name`` mapping 또는
    ``- name`` block 표현으로 바뀌어도 처리한다. 데이터 구조를 추측해 기본 클래스
    목록을 대신 넣는 fallback은 두지 않는다.
    """

    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for index, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped.startswith("names:"):
            continue
        remainder = stripped.split(":", 1)[1].strip()
        if remainder:
            parsed = ast.literal_eval(remainder)
            if isinstance(parsed, list) and all(isinstance(name, str) for name in parsed):
                return parsed
            if isinstance(parsed, dict):
                return [str(parsed[key]) for key in sorted(parsed, key=int)]
            raise AuditError(f"data.yaml names 형식을 지원하지 않습니다: {remainder}")

        block_lines = []
        base_indent = len(raw_line) - len(raw_line.lstrip())
        for following in lines[index + 1 :]:
            if not following.strip():
                continue
            indent = len(following) - len(following.lstrip())
            if indent <= base_indent:
                break
            block_lines.append(following.strip())
        if all(line.startswith("-") for line in block_lines):
            return [line[1:].strip().strip("'\"") for line in block_lines]
        mapping: dict[int, str] = {}
        for line in block_lines:
            match = re.match(r"^(\d+)\s*:\s*(.+)$", line)
            if not match:
                raise AuditError(f"data.yaml names block을 해석할 수 없습니다: {line}")
            mapping[int(match.group(1))] = match.group(2).strip().strip("'\"")
        return [mapping[key] for key in sorted(mapping)]
    raise AuditError(f"data.yaml에 names 항목이 없습니다: {path}")


def parse_data_yaml_split_paths(path: Path) -> dict[str, str]:
    """Addverb data.yaml의 train/val/test 선언값을 문자열 그대로 읽는다.

    실제 폴더를 자동 탐색한 결과와 YAML 선언이 다를 수 있으므로 둘을 구분한다.
    여기서는 경로를 고치지 않고, 선언 경로가 실제로 존재하는지만 Audit한다.
    """

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        match = re.match(r"^(train|val|test)\s*:\s*(.+?)\s*$", line)
        if match:
            values[match.group(1)] = match.group(2).strip().strip("'\"")
    return values


def inspect_image(path: Path) -> tuple[int, int]:
    """이미지 헤더를 실제로 열어 크기와 파일 손상 여부를 확인한다."""

    with Image.open(path) as image:
        width, height = image.size
        image.verify()
    return width, height


def validate_yolo_values(values: list[float]) -> str | None:
    """YOLO ``cx cy width height`` 정규화 bbox의 범위와 경계를 검사한다."""

    center_x, center_y, width, height = values
    if not all(math.isfinite(value) for value in values):
        return "bbox에 NaN 또는 무한대가 있습니다."
    if width <= 0 or height <= 0:
        return "bbox 너비와 높이는 0보다 커야 합니다."
    if not all(0.0 <= value <= 1.0 for value in values):
        return "정규화 좌표가 0~1 범위를 벗어납니다."
    tolerance = 1e-5
    if center_x - width / 2 < -tolerance or center_x + width / 2 > 1 + tolerance:
        return "bbox의 x 경계가 이미지를 벗어납니다."
    if center_y - height / 2 < -tolerance or center_y + height / 2 > 1 + tolerance:
        return "bbox의 y 경계가 이미지를 벗어납니다."
    return None


def audit_addverb(root: Path, check_duplicates: bool) -> dict[str, Any]:
    """Addverb의 실제 data.yaml과 split별 YOLO txt를 감사한다."""

    result: dict[str, Any] = {
        "key": "addverb",
        "dataset": "Addverb Warehouse",
        "root": root,
        "status": "미수신",
        "format": "YOLO txt + data.yaml",
        "class_rows": [],
        "issues": [],
        "samples": [],
    }
    if not root.is_dir():
        result["note"] = "원본 폴더가 없습니다."
        return result
    yaml_files = sorted((*root.glob("*.yaml"), *root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise AuditError(f"Addverb data YAML을 하나로 결정할 수 없습니다: {yaml_files}")
    yaml_path = yaml_files[0]
    class_names = parse_data_yaml_names(yaml_path)
    declared_split_paths = parse_data_yaml_split_paths(yaml_path)

    yaml_text = yaml_path.read_text(encoding="utf-8-sig")
    nc_match = re.search(r"^\s*nc\s*:\s*(\d+)\s*$", yaml_text, re.MULTILINE)
    if nc_match and int(nc_match.group(1)) != len(class_names):
        raise AuditError("Addverb data.yaml의 nc와 names 개수가 다릅니다.")

    bbox_counts: Counter[int] = Counter()
    image_paths_by_class: dict[int, set[Path]] = defaultdict(set)
    all_images: list[Path] = []
    annotated_images: set[Path] = set()
    size_counts: Counter[tuple[int, int]] = Counter()
    split_counts: Counter[str] = Counter()
    invalid_annotation_count = 0
    missing_label_count = 0
    empty_label_count = 0
    orphan_label_count = 0
    sample_records = []

    # data.yaml 안의 경로와 내려받은 실제 폴더를 모두 확인한다. 현재 Roboflow YAML의
    # ``../train/images`` 같은 값은 YAML 위치 기준으로 해석하면 실제 폴더와 다르다.
    yaml_key_by_split = {"train": "train", "valid": "val", "test": "test"}
    declared_path_status = []
    for split, yaml_key in yaml_key_by_split.items():
        declared = declared_split_paths.get(yaml_key)
        if declared is None:
            declared_path_status.append(f"{yaml_key}=미선언")
            result["issues"].append(
                make_issue("Addverb Warehouse", "yaml_split_path_missing", str(yaml_path), f"{yaml_key} 경로가 선언되지 않았습니다.")
            )
            continue
        declared_path = Path(declared)
        if not declared_path.is_absolute():
            declared_path = (yaml_path.parent / declared_path).resolve()
        actual_path = (root / split / "images").resolve()
        exists = declared_path.is_dir()
        declared_path_status.append(f"{yaml_key}={declared}({'존재' if exists else '미존재'})")
        if declared_path != actual_path or not exists:
            result["issues"].append(
                make_issue(
                    "Addverb Warehouse",
                    "yaml_split_path_mismatch",
                    str(yaml_path),
                    f"{yaml_key}: 선언 해석={declared_path}, 실제={actual_path}. 원본 YAML은 수정하지 않았습니다.",
                )
            )

    for split in SPLIT_ORDER:
        image_dir = root / split / "images"
        label_dir = root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            result["issues"].append(make_issue("Addverb Warehouse", "missing_split_directory", split, "images 또는 labels 폴더가 없습니다."))
            continue
        split_images = collect_images(image_dir)
        split_counts[split] = len(split_images)
        all_images.extend(split_images)
        labels_by_stem = {path.stem: path for path in sorted(label_dir.glob("*.txt"))}
        image_stems = {path.stem for path in split_images}
        orphan_stems = sorted(set(labels_by_stem) - image_stems)
        orphan_label_count += len(orphan_stems)
        for stem in orphan_stems:
            result["issues"].append(make_issue("Addverb Warehouse", "orphan_label_file", f"{split}/{stem}.txt", "같은 stem의 이미지가 없습니다."))

        for image_path in split_images:
            try:
                image_width, image_height = inspect_image(image_path)
                size_counts[(image_width, image_height)] += 1
            except Exception as error:  # Pillow는 손상 유형별로 여러 예외를 낸다.
                result["issues"].append(make_issue("Addverb Warehouse", "unreadable_image", str(image_path), str(error)))
                continue

            label_path = labels_by_stem.get(image_path.stem)
            if label_path is None:
                missing_label_count += 1
                result["issues"].append(make_issue("Addverb Warehouse", "missing_label_file", str(image_path), "같은 stem의 txt가 없습니다."))
                continue
            lines = [line.strip() for line in label_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
            if not lines:
                empty_label_count += 1
                continue
            valid_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
            for line_number, line in enumerate(lines, start=1):
                fields = line.split()
                location = f"{label_path}:{line_number}"
                if len(fields) != 5:
                    invalid_annotation_count += 1
                    result["issues"].append(make_issue("Addverb Warehouse", "invalid_yolo_line", location, "필드가 5개가 아닙니다."))
                    continue
                try:
                    class_id = int(fields[0])
                    values = [float(value) for value in fields[1:]]
                except ValueError:
                    invalid_annotation_count += 1
                    result["issues"].append(make_issue("Addverb Warehouse", "invalid_yolo_line", location, "class_id 또는 bbox를 숫자로 해석할 수 없습니다."))
                    continue
                if not 0 <= class_id < len(class_names):
                    invalid_annotation_count += 1
                    result["issues"].append(make_issue("Addverb Warehouse", "unknown_category_id", location, f"class_id={class_id}"))
                    continue
                bbox_error = validate_yolo_values(values)
                if bbox_error:
                    invalid_annotation_count += 1
                    result["issues"].append(make_issue("Addverb Warehouse", "invalid_bbox", location, bbox_error))
                    continue
                center_x, center_y, width, height = values
                x1 = (center_x - width / 2) * image_width
                y1 = (center_y - height / 2) * image_height
                x2 = (center_x + width / 2) * image_width
                y2 = (center_y + height / 2) * image_height
                bbox_counts[class_id] += 1
                image_paths_by_class[class_id].add(image_path)
                valid_boxes.append((class_names[class_id], (x1, y1, x2, y2)))
            if valid_boxes:
                annotated_images.add(image_path)
                sample_records.append({"path": image_path, "partition": split, "boxes": valid_boxes})

    partition_for_path = {
        path.resolve(): path.relative_to(root).parts[0] if path.is_relative_to(root) else "unknown"
        for path in all_images
    }
    duplicate_groups = duplicate_images = cross_partition_groups = cross_partition_images = 0
    duplicate_paths: list[list[Path]] = []
    if check_duplicates:
        duplicate_groups, duplicate_images, cross_partition_groups, cross_partition_images, duplicate_paths = find_exact_duplicates(
            all_images, partition_for_path
        )
    duplicate_label_mismatch_groups = 0
    for duplicate_group in duplicate_paths:
        label_contents = set()
        for image_path in duplicate_group:
            label_path = image_path.parent.parent / "labels" / f"{image_path.stem}.txt"
            if label_path.is_file():
                # 공백 차이만 있는 label은 같은 annotation으로 본다.
                normalized = "\n".join(line.strip() for line in label_path.read_text(encoding="utf-8-sig").splitlines() if line.strip())
                label_contents.add(normalized)
            else:
                label_contents.add("<missing label>")
        if len(label_contents) > 1:
            duplicate_label_mismatch_groups += 1
            result["issues"].append(
                make_issue(
                    "Addverb Warehouse",
                    "duplicate_image_label_mismatch",
                    " | ".join(str(path) for path in duplicate_group),
                    "byte가 같은 이미지들의 YOLO annotation 내용이 서로 다릅니다.",
                )
            )
    class_rows = [
        {
            "dataset": "Addverb Warehouse",
            "source_class_id": class_id,
            "source_class_name": class_name,
            "bbox_count": bbox_counts[class_id],
            "image_count": len(image_paths_by_class[class_id]),
        }
        for class_id, class_name in enumerate(class_names)
    ]
    result.update(
        {
            "status": "사용 가능",
            "annotation_path": yaml_path,
            "annotation_file_count": sum(1 for _ in root.glob("*/labels/*.txt")),
            "image_count": len(all_images),
            "physical_image_count": len(all_images),
            "registered_image_count": len(all_images) - missing_label_count,
            "bbox_count": sum(bbox_counts.values()),
            "annotated_image_count": len(annotated_images),
            "unannotated_image_count": len(all_images) - len(annotated_images),
            "missing_image_count": 0,
            "extra_image_count": 0,
            "invalid_annotation_count": invalid_annotation_count,
            "missing_label_file_count": missing_label_count,
            "empty_label_file_count": empty_label_count,
            "orphan_label_file_count": orphan_label_count,
            "class_count": len(class_names),
            "class_rows": class_rows,
            "size_counts": size_counts,
            "split_structure": summarize_counter(split_counts),
            "declared_split_paths": "; ".join(declared_path_status),
            "duplicate_check": "수행" if check_duplicates else "생략",
            "duplicate_group_count": duplicate_groups,
            "duplicate_image_count": duplicate_images,
            "cross_partition_duplicate_group_count": cross_partition_groups,
            "cross_partition_duplicate_image_count": cross_partition_images,
            "duplicate_label_mismatch_group_count": duplicate_label_mismatch_groups,
            "samples": sample_records,
            "note": "train/valid/test가 분리된 YOLO 구조이며 class 이름과 순서는 data.yaml을 기준으로 했습니다.",
        }
    )
    return result


def normalize_aihub_category_name(raw_name: str) -> str:
    """실제 JSON에서 확인한 대소문자 차이와 한 가지 명백한 오타를 정규화한다.

    ``Door``/``door``처럼 철자 의미가 같은 대소문자만 소문자로 맞춘다. 수신본에
    실제로 존재하는 ``movin object``는 categories에만 있고 bbox는 없으며,
    ``moving object``의 명백한 철자 누락으로 별도 이슈를 남긴 뒤 같은 이름으로
    정규화한다. 그 밖의 이름은 새로운 클래스일 수 있으므로 임의 변환하지 않는다.
    """

    normalized = " ".join(raw_name.strip().lower().split())
    return "moving object" if normalized == "movin object" else normalized


def audit_aihub(root: Path, check_duplicates: bool) -> dict[str, Any]:
    """AI-Hub 산업시설 이미지와 시퀀스별 COCO JSON을 실제 구조대로 감사한다.

    실제 수신본은 ``1.Training``의 S_I_001~048과 ``2.Validation``의
    S_I_049~054로 나뉘며, 각 시퀀스 폴더에 COCO JSON이 하나씩 있다. 모든 이미지
    이름이 ``frame_000000.jpg``처럼 시퀀스마다 반복되므로 파일명만으로 연결하면
    다른 주행 영상의 프레임을 잘못 고를 수 있다. 따라서 ``partition + S_I 번호 +
    file_name`` 세 항목을 함께 사용한다.

    또 실제 JSON은 네 클래스의 category ID 순서가 파일마다 다르다. 예를 들어 어떤
    파일의 ID 1은 ``moving object``이고 다른 파일에서는 ``person``이다. annotation의
    ID를 전역 상수로 해석하지 않고 반드시 해당 JSON의 categories 표를 거쳐 이름으로
    변환한 뒤 통계를 합친다.

    ``2.동영상`` 아래 ZIP은 사용자 요청에 따라 열거나 해제하지 않는다. 이미 풀린
    이미지와 JSON annotation만 검사한다.
    """

    result: dict[str, Any] = {
        "key": "aihub",
        "dataset": "AI-Hub 로봇 관점 주행 영상",
        "root": root,
        "status": "미수신",
        "format": "시퀀스별 COCO JSON",
        "class_rows": [],
        "issues": [],
        "samples": [],
        "image_count": 0,
        "physical_image_count": 0,
        "registered_image_count": 0,
        "bbox_count": 0,
        "annotated_image_count": 0,
        "unannotated_image_count": 0,
        "missing_image_count": 0,
        "extra_image_count": 0,
        "invalid_annotation_count": 0,
        "annotation_file_count": 0,
        "empty_label_file_count": "",
        "orphan_label_file_count": "",
        "class_count": 0,
        "size_counts": Counter(),
        "split_structure": "",
        "declared_split_paths": "",
        "duplicate_check": "미수행(데이터 미수신)",
        "duplicate_group_count": "",
        "duplicate_image_count": "",
        "cross_partition_duplicate_group_count": "",
        "cross_partition_duplicate_image_count": "",
        "duplicate_label_mismatch_group_count": "",
        "sequence_rows": [],
        "note": "원본이 아직 다운로드되지 않아 schema, 클래스, bbox와 이미지 연결 규칙을 판단하지 않았습니다.",
    }
    if not root.exists():
        result["issues"].append(make_issue(result["dataset"], "dataset_not_received", str(root), result["note"]))
        return result
    json_files = sorted(root.rglob("*.json"))
    images = collect_images(root)
    result["physical_image_count"] = len(images)
    result["image_count"] = len(images)
    result["annotation_file_count"] = len(json_files)
    if not json_files:
        result["status"] = "annotation 없음"
        result["note"] = "폴더는 있지만 JSON annotation이 없어 schema를 확인할 수 없습니다."
        result["issues"].append(make_issue(result["dataset"], "annotation_not_received", str(root), result["note"]))
        return result

    physical_images = collect_images(root)

    def partition_name(path: Path) -> str:
        """실제 상위 폴더명에서 공식 Training/Validation 구분을 반환한다."""

        if "1.Training" in path.parts:
            return "Training"
        if "2.Validation" in path.parts:
            return "Validation"
        return "unknown"

    def sequence_name(path: Path) -> str | None:
        """경로에 있는 zero-padded S_I 시퀀스 이름을 찾는다."""

        return next((part for part in path.parts if re.fullmatch(r"S_I_\d{3}", part)), None)

    # frame 파일명은 모든 시퀀스에서 반복되므로 세 항목 복합 key를 쓴다.
    physical_by_key: dict[tuple[str, str, str], Path] = {}
    partition_for_path: dict[Path, str] = {}
    physical_counts_by_sequence: Counter[tuple[str, str]] = Counter()
    for image_path in physical_images:
        partition = partition_name(image_path)
        sequence = sequence_name(image_path)
        if sequence is None:
            result["issues"].append(
                make_issue(result["dataset"], "unknown_image_sequence", str(image_path), "경로에서 S_I_### 시퀀스를 찾지 못했습니다.")
            )
            continue
        key = (partition, sequence, image_path.name)
        if key in physical_by_key:
            raise AuditError(f"같은 partition/sequence/file_name 이미지가 중복됩니다: {key}")
        physical_by_key[key] = image_path
        partition_for_path[image_path.resolve()] = f"{partition}/{sequence}"
        physical_counts_by_sequence[(partition, sequence)] += 1

    category_ids_by_name: dict[str, set[int]] = defaultdict(set)
    raw_names_by_category: dict[str, set[str]] = defaultdict(set)
    bbox_counts_by_name: Counter[str] = Counter()
    image_keys_by_category: dict[str, set[tuple[str, str, int]]] = defaultdict(set)
    registered_paths: set[Path] = set()
    registered_image_count = 0
    annotated_image_keys: set[tuple[str, str, int]] = set()
    invalid_annotation_count = 0
    size_counts: Counter[tuple[int, int]] = Counter()
    sample_records = []
    unannotated_rows = []
    sequence_stats: dict[tuple[str, str], dict[str, Any]] = {}
    category_signatures: Counter[tuple[tuple[int, str], ...]] = Counter()

    for json_path in json_files:
        partition = partition_name(json_path)
        sequence = sequence_name(json_path)
        if sequence is None:
            raise AuditError(f"AI-Hub JSON 경로에서 S_I_### 시퀀스를 찾지 못했습니다: {json_path}")
        with json_path.open(encoding="utf-8-sig") as stream:
            data = json.load(stream)
        for required_key in ("images", "categories", "annotations"):
            if not isinstance(data.get(required_key), list):
                raise AuditError(f"AI-Hub JSON의 {required_key!r}가 list가 아닙니다: {json_path}")

        # ID 의미는 이 JSON 안에서만 유효하다. 동일 파일 안의 ID/이름 중복은 오류다.
        local_category_by_id: dict[int, str] = {}
        local_names = set()
        for category in data["categories"]:
            category_id = category.get("id")
            category_name = category.get("name")
            if not isinstance(category_id, int) or not isinstance(category_name, str) or not category_name.strip():
                raise AuditError(f"AI-Hub category 형식 오류: {json_path}: {category}")
            normalized_name = normalize_aihub_category_name(category_name)
            if category_id in local_category_by_id or normalized_name in local_names:
                raise AuditError(f"AI-Hub category ID 또는 이름 중복: {json_path}: {category}")
            local_category_by_id[category_id] = normalized_name
            local_names.add(normalized_name)
            category_ids_by_name[normalized_name].add(category_id)
            raw_names_by_category[normalized_name].add(category_name)
        category_signatures[tuple(sorted(local_category_by_id.items()))] += 1

        images_by_id: dict[int, dict[str, Any]] = {}
        resolved_by_id: dict[int, Path] = {}
        for image_info in data["images"]:
            image_id = image_info.get("id")
            file_name = image_info.get("file_name")
            if not isinstance(image_id, int) or image_id in images_by_id:
                raise AuditError(f"AI-Hub image ID가 없거나 중복됩니다: {json_path}: {image_id}")
            if not isinstance(file_name, str) or not file_name:
                raise AuditError(f"AI-Hub file_name이 없습니다: {json_path}: image_id={image_id}")
            images_by_id[image_id] = image_info
            width, height = image_info.get("width"), image_info.get("height")
            if isinstance(width, int) and isinstance(height, int) and width > 0 and height > 0:
                size_counts[(width, height)] += 1
            else:
                result["issues"].append(
                    make_issue(result["dataset"], "invalid_image_metadata", f"{json_path}:{image_id}", "width/height가 유효하지 않습니다.")
                )
            physical_path = physical_by_key.get((partition, sequence, file_name))
            if physical_path is None:
                result["issues"].append(
                    make_issue(
                        result["dataset"],
                        "missing_image_file",
                        f"{partition}/{sequence}/{file_name}",
                        "JSON image 레코드와 연결되는 실제 이미지가 없습니다.",
                    )
                )
            else:
                resolved_by_id[image_id] = physical_path
                registered_paths.add(physical_path.resolve())
        registered_image_count += len(images_by_id)

        local_bbox_counts: Counter[str] = Counter()
        local_annotated_ids: set[int] = set()
        boxes_by_image: dict[int, list[tuple[str, tuple[float, float, float, float]]]] = defaultdict(list)
        for annotation in data["annotations"]:
            image_id = annotation.get("image_id")
            category_id = annotation.get("category_id")
            if image_id not in images_by_id:
                invalid_annotation_count += 1
                result["issues"].append(
                    make_issue(result["dataset"], "unknown_image_id", str(json_path), f"annotation_id={annotation.get('id')}, image_id={image_id}")
                )
                continue
            if category_id not in local_category_by_id:
                invalid_annotation_count += 1
                result["issues"].append(
                    make_issue(result["dataset"], "unknown_category_id", str(json_path), f"annotation_id={annotation.get('id')}, category_id={category_id}")
                )
                continue
            image_info = images_by_id[image_id]
            bbox_error = validate_coco_bbox(
                annotation.get("bbox"), int(image_info.get("width", 0)), int(image_info.get("height", 0))
            )
            if bbox_error:
                invalid_annotation_count += 1
                result["issues"].append(
                    make_issue(result["dataset"], "invalid_bbox", f"{json_path}:{annotation.get('id')}", bbox_error)
                )
                continue
            class_name = local_category_by_id[category_id]
            image_key = (partition, sequence, image_id)
            x, y, width, height = (float(value) for value in annotation["bbox"])
            bbox_counts_by_name[class_name] += 1
            local_bbox_counts[class_name] += 1
            image_keys_by_category[class_name].add(image_key)
            annotated_image_keys.add(image_key)
            local_annotated_ids.add(image_id)
            boxes_by_image[image_id].append((class_name, (x, y, x + width, y + height)))

        for image_id, boxes in boxes_by_image.items():
            image_path = resolved_by_id.get(image_id)
            if image_path is not None:
                image_info = images_by_id[image_id]
                sample_records.append(
                    {
                        "path": image_path,
                        "partition": f"{partition}_{sequence}",
                        "boxes": boxes,
                        # 대표 이미지 추출 같은 후속 작업이 4K 원본 3만여 장을
                        # 다시 열지 않도록 실제 JSON의 검증된 크기도 함께 넘긴다.
                        "image_width": int(image_info["width"]),
                        "image_height": int(image_info["height"]),
                    }
                )
        for image_id in sorted(set(images_by_id) - local_annotated_ids):
            image_info = images_by_id[image_id]
            resolved_path = resolved_by_id.get(image_id)
            unannotated_rows.append(
                {
                    "partition": partition,
                    "sequence": sequence,
                    "image_id": image_id,
                    "file_name": image_info.get("file_name", ""),
                    "image_path": str(resolved_path or ""),
                    "status": "registered_without_bbox",
                }
            )
            result["issues"].append(
                make_issue(
                    result["dataset"],
                    "registered_without_annotation_review",
                    str(resolved_path or f"{partition}/{sequence}/{image_info.get('file_name', image_id)}"),
                    "JSON images에는 등록됐지만 bbox가 없습니다. 정상 배경인지 누락 annotation인지 시각 검수가 필요합니다.",
                )
            )
        sequence_stats[(partition, sequence)] = {
            "partition": partition,
            "sequence": sequence,
            "physical_image_count": physical_counts_by_sequence[(partition, sequence)],
            "registered_image_count": len(images_by_id),
            "annotated_image_count": len(local_annotated_ids),
            "unannotated_image_count": len(images_by_id) - len(local_annotated_ids),
            "bbox_count": sum(local_bbox_counts.values()),
            "bbox_by_class": local_bbox_counts,
        }

    physical_set = {path.resolve() for path in physical_images}
    extra_images = sorted(physical_set - registered_paths)
    for path in extra_images:
        result["issues"].append(
            make_issue(
                result["dataset"],
                "image_not_registered_in_coco",
                str(path),
                "실제 이미지는 있으나 해당 시퀀스 JSON의 images에 등록되지 않았습니다.",
            )
        )
        unannotated_rows.append(
            {
                "partition": partition_name(path),
                "sequence": sequence_name(path) or "unknown",
                "image_id": "",
                "file_name": path.name,
                "image_path": str(path),
                "status": "image_not_registered_in_coco",
            }
        )

    # 전체 데이터에서 동일한 숫자 ID의 뜻이 고정되지 않는다는 사실을 변환 단계가
    # 놓치지 않도록 한 건의 명시적인 구조 이슈로 남긴다.
    if len(category_signatures) > 1:
        result["issues"].append(
            make_issue(
                result["dataset"],
                "category_id_order_varies_by_json",
                str(root),
                f"54개 JSON에서 category ID-이름 순서가 {len(category_signatures)}종류입니다. 각 파일의 categories 기준으로 변환해야 합니다.",
            )
        )

    for category_name, raw_names in sorted(raw_names_by_category.items()):
        if len(raw_names) > 1:
            result["issues"].append(
                make_issue(
                    result["dataset"],
                    "category_name_variant",
                    category_name,
                    "같은 의미로 정규화한 실제 표기: " + ", ".join(sorted(raw_names)),
                )
            )
        if "movin object" in {name.strip().lower() for name in raw_names}:
            result["issues"].append(
                make_issue(
                    result["dataset"],
                    "category_name_typo",
                    category_name,
                    "실제 categories의 'movin object'를 'moving object'로 정규화했습니다. 해당 오타 category의 bbox는 0개입니다.",
                )
            )

    # 모든 4K 이미지를 decode하면 Audit 비용이 크게 늘어나므로, 각 시퀀스의 처음과
    # 마지막 이미지를 실제로 열어 JSON 크기와 대조한다. 나머지는 파일 존재와 JSON
    # metadata/bbox를 전수 검사한다.
    header_check_count = 0
    for partition_sequence in sorted(physical_counts_by_sequence):
        candidates = sorted(
            path
            for (partition, sequence, _), path in physical_by_key.items()
            if (partition, sequence) == partition_sequence
        )
        for image_path in candidates[:1] + candidates[-1:]:
            actual_width, actual_height = inspect_image(image_path)
            header_check_count += 1
            if (actual_width, actual_height) != (3840, 2160):
                result["issues"].append(
                    make_issue(
                        result["dataset"],
                        "unexpected_image_size",
                        str(image_path),
                        f"실제 크기가 {actual_width}x{actual_height}이며 JSON 공통 크기 3840x2160과 다릅니다.",
                    )
                )

    duplicate_groups = duplicate_images = cross_partition_groups = cross_partition_images = 0
    if check_duplicates:
        duplicate_groups, duplicate_images, cross_partition_groups, cross_partition_images, _ = find_exact_duplicates(
            physical_images, partition_for_path
        )

    class_rows = []
    for class_name in sorted(category_ids_by_name):
        ids = sorted(category_ids_by_name[class_name])
        id_text = str(ids[0]) if len(ids) == 1 else "파일별 상이(" + ",".join(map(str, ids)) + ")"
        class_rows.append(
            {
                "dataset": result["dataset"],
                "source_class_id": id_text,
                "source_class_name": class_name,
                "bbox_count": bbox_counts_by_name[class_name],
                "image_count": len(image_keys_by_category[class_name]),
            }
        )

    sequence_rows = []
    for stats in sorted(sequence_stats.values(), key=lambda row: (row["partition"], row["sequence"])):
        row = {key: value for key, value in stats.items() if key != "bbox_by_class"}
        sequence_number = int(stats["sequence"].rsplit("_", 1)[1])
        row["recommended_split"] = (
            "train" if sequence_number <= 42 else "valid" if sequence_number <= 48 else "test"
        )
        row.update(
            {
                "bbox_" + class_name.lower().replace(" ", "_"): stats["bbox_by_class"][class_name]
                for class_name in sorted(category_ids_by_name)
            }
        )
        sequence_rows.append(row)

    partition_counts = Counter(partition_name(path) for path in physical_images)
    missing_image_count = registered_image_count - len(registered_paths)
    registered_unannotated = registered_image_count - len(annotated_image_keys)
    video_zip_count = sum(1 for path in root.rglob("*.zip") if "2.동영상" in path.parts)
    result.update(
        {
            "status": "사용 가능",
            "annotation_path": root,
            "annotation_file_count": len(json_files),
            "image_count": len(physical_images),
            "physical_image_count": len(physical_images),
            "registered_image_count": registered_image_count,
            "bbox_count": sum(bbox_counts_by_name.values()),
            "annotated_image_count": len(annotated_image_keys),
            "unannotated_image_count": registered_unannotated + len(extra_images),
            "missing_image_count": missing_image_count,
            "extra_image_count": len(extra_images),
            "invalid_annotation_count": invalid_annotation_count,
            "class_count": len(category_ids_by_name),
            "class_rows": class_rows,
            "size_counts": size_counts,
            "split_structure": summarize_counter(partition_counts),
            "duplicate_check": "수행" if check_duplicates else "생략",
            "duplicate_group_count": duplicate_groups,
            "duplicate_image_count": duplicate_images,
            "cross_partition_duplicate_group_count": cross_partition_groups,
            "cross_partition_duplicate_image_count": cross_partition_images,
            "samples": sample_records,
            "sequence_rows": sequence_rows,
            "unannotated_rows": unannotated_rows,
            "image_header_check_count": header_check_count,
            "video_zip_count": video_zip_count,
            "raw_category_variants": {
                name: sorted(raw_names) for name, raw_names in sorted(raw_names_by_category.items())
            },
            "note": (
                f"Training 48개와 Validation 6개 시퀀스의 이미지/COCO JSON을 검사했습니다. "
                f"각 시퀀스 처음·마지막 이미지 {header_check_count}장을 실제로 열어 크기를 확인했고, "
                f"동영상 ZIP {video_zip_count}개는 열거나 해제하지 않았습니다. category ID는 JSON마다 달라 이름 기준으로 집계했고, "
                "대소문자와 실제 'movin object' 오타만 명시적으로 정규화했습니다."
            ),
        }
    )
    return result


def select_sample_records(records: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    """클래스와 partition을 먼저 고르게 포함하고 나머지는 전체 구간에서 뽑는다."""

    if count <= 0 or not records:
        return []
    ordered = sorted(records, key=lambda record: record["path"].as_posix().lower())
    selected: list[dict[str, Any]] = []
    selected_paths: set[Path] = set()
    seen_classes: set[str] = set()
    seen_partitions: set[str] = set()

    # 드문 클래스와 작은 split이 샘플에서 빠지지 않도록 새로운 정보를 주는 이미지를 우선한다.
    while len(selected) < count:
        best = None
        best_score = 0
        for record in ordered:
            if record["path"] in selected_paths:
                continue
            classes = {name for name, _ in record["boxes"]}
            score = 3 * len(classes - seen_classes) + int(record["partition"] not in seen_partitions)
            if score > best_score:
                best, best_score = record, score
        if best is None or best_score == 0:
            break
        selected.append(best)
        selected_paths.add(best["path"])
        seen_classes.update(name for name, _ in best["boxes"])
        seen_partitions.add(best["partition"])

    remaining = [record for record in ordered if record["path"] not in selected_paths]
    needed = min(count - len(selected), len(remaining))
    if needed:
        # 앞부분 파일에만 몰리지 않도록 정렬된 전체 범위에서 같은 간격으로 선택한다.
        indices = [min(len(remaining) - 1, int(index * len(remaining) / needed)) for index in range(needed)]
        for index in indices:
            record = remaining[index]
            if record["path"] not in selected_paths:
                selected.append(record)
                selected_paths.add(record["path"])
    return selected[:count]


def render_samples(dataset_result: dict[str, Any], output_root: Path, count: int) -> list[dict[str, str]]:
    """원본은 그대로 두고 보고서 폴더에 bbox가 그려진 JPEG 복사본을 만든다."""

    if dataset_result["status"] != "사용 가능":
        return []
    output_dir = output_root / dataset_result["key"]
    output_dir.mkdir(parents=True, exist_ok=True)
    # 이전 실행의 더 많은 샘플이 남아 현재 결과로 오해되지 않도록 이 스크립트가 만든 jpg만 정리한다.
    for old_sample in output_dir.glob("sample_*.jpg"):
        old_sample.unlink()
    selected = select_sample_records(dataset_result["samples"], count)
    class_names = [row["source_class_name"] for row in dataset_result["class_rows"]]
    color_by_name = {name: BOX_COLORS[index % len(BOX_COLORS)] for index, name in enumerate(class_names)}
    font = ImageFont.load_default()
    manifest = []
    for sample_index, record in enumerate(selected, start=1):
        with Image.open(record["path"]) as source:
            image = source.convert("RGB")
        draw = ImageDraw.Draw(image)
        line_width = max(2, round(min(image.size) / 300))
        for class_name, coordinates in record["boxes"]:
            color = color_by_name.get(class_name, "#ff0000")
            draw.rectangle(coordinates, outline=color, width=line_width)
            x1, y1, _, _ = coordinates
            text_box = draw.textbbox((max(0, x1), max(0, y1)), class_name, font=font)
            draw.rectangle(text_box, fill=color)
            draw.text((max(0, x1), max(0, y1)), class_name, fill="black", font=font)
        safe_stem = re.sub(r"[^0-9A-Za-z_.-]+", "_", record["path"].stem)[:60]
        destination = output_dir / f"sample_{sample_index:02d}_{record['partition']}_{safe_stem}.jpg"
        image.save(destination, quality=92)
        manifest.append(
            {
                "dataset": dataset_result["dataset"],
                "sample_path": str(destination),
                "source_path": str(record["path"]),
                "partition": record["partition"],
                "box_count": str(len(record["boxes"])),
                "classes": ";".join(sorted({name for name, _ in record["boxes"]})),
            }
        )
    return manifest


def build_mapping_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """실제 원본 클래스 이름에 대해서만 공통 클래스 매핑 초안을 만든다."""

    rows = []
    for result in results:
        if result["status"] != "사용 가능":
            rows.append(
                {
                    "dataset": result["dataset"],
                    "source_class_id": "",
                    "source_class_name": "",
                    "proposed_common_class": "",
                    "decision": "재라벨링 필요",
                    "approval_status": "유보",
                    "reason": "실제 annotation 미수신으로 클래스 의미와 매핑을 판단하지 않음",
                }
            )
            continue
        mapping = PROPOSED_MAPPING.get(result["key"], {})
        for class_row in result["class_rows"]:
            source_name = str(class_row["source_class_name"])
            normalized = source_name.strip().lower().replace(" ", "_")
            proposed, decision = mapping.get(normalized, ("", "재라벨링 필요"))
            if decision == "통합":
                reason = "원본 palletjack을 공통 의미의 pallet_truck으로 통합하는 계획서 초안"
            elif decision == "유지":
                reason = "원본 의미와 초기 공통 taxonomy의 클래스 의미가 일치"
            else:
                reason = "초기 mapping에 없는 실제 클래스이므로 샘플 검수 후 결정 필요"
            rows.append(
                {
                    "dataset": result["dataset"],
                    "source_class_id": class_row["source_class_id"],
                    "source_class_name": source_name,
                    "proposed_common_class": proposed,
                    "decision": decision,
                    "approval_status": "사용자 승인 대기",
                    "reason": reason,
                }
            )
    return rows


def build_missing_rows(
    results: list[dict[str, Any]],
    taxonomy_classes: dict[int, str],
    mapping_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """taxonomy 클래스별로 데이터셋의 라벨 정의 존재 여부와 위험을 정리한다.

    라벨 정의가 없다는 사실만으로 실제 이미지에 그 객체가 있다고 단정할 수 없다.
    따라서 이 표는 Missing Annotation의 확정 목록이 아니라, 이미지 샘플/검출 후보를
    사람이 확인해야 하는 우선순위 표다. 라벨 정의가 있어도 개별 instance 누락은
    별도 검수 없이는 보장할 수 없다는 점도 명시한다.
    """

    source_by_dataset_common: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in mapping_rows:
        if row["proposed_common_class"]:
            source_by_dataset_common[(row["dataset"], row["proposed_common_class"])].append(row["source_class_name"])
    rows = []
    for result in results:
        for class_id, class_name in taxonomy_classes.items():
            sources = source_by_dataset_common.get((result["dataset"], class_name), [])
            if result["status"] != "사용 가능":
                definition, risk, action = "판단 불가", "미정", "재라벨링 필요"
                note = "원본 annotation 수신 후 실제 schema와 클래스 의미를 먼저 확인해야 합니다."
            elif sources:
                definition, risk, action = "있음", "낮음(클래스 정의 기준)", "유지"
                note = "클래스 정의는 있으나 개별 객체의 누락 여부는 샘플/후속 후보 검수 없이는 확정할 수 없습니다."
            else:
                definition, risk, action = "없음", "높음(등장 시 background 처리)", "Missing Annotation 검토 필요"
                note = "이 클래스가 이미지에 실제 등장하는지 시각 검수하고, 등장한다면 검수된 bbox만 보완해야 합니다."
            rows.append(
                {
                    "dataset": result["dataset"],
                    "common_class_id": class_id,
                    "common_class_name": class_name,
                    "mapped_source_classes": ";".join(sources),
                    "label_definition": definition,
                    "risk": risk,
                    "decision": action,
                    "note": note,
                }
            )
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    """Excel에서도 한글이 깨지지 않도록 UTF-8 BOM CSV를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def markdown_table(headers: list[str], rows: Iterable[Iterable[Any]]) -> str:
    """보고서에 사용할 간단한 Markdown 표를 만든다."""

    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|").replace("\n", "<br>")

    body = ["| " + " | ".join(cell(header) for header in headers) + " |"]
    body.append("| " + " | ".join("---" for _ in headers) + " |")
    body.extend("| " + " | ".join(cell(value) for value in row) + " |" for row in rows)
    return "\n".join(body)


def write_project_report(
    path: Path,
    results: list[dict[str, Any]],
    mapping_rows: list[dict[str, Any]],
    missing_rows: list[dict[str, Any]],
    sample_manifest: list[dict[str, str]],
) -> None:
    """PROJECT_PLAN.md 17절의 목차를 유지하면서 Audit 결과를 누적 기록한다."""

    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    dataset_table = markdown_table(
        ["데이터셋", "상태", "실제 이미지", "bbox", "클래스", "무 annotation 이미지", "정확 중복", "partition 간 중복", "구조"],
        (
            (
                result["dataset"],
                result["status"],
                result.get("image_count", 0),
                result.get("bbox_count", 0),
                result.get("class_count", 0),
                result.get("unannotated_image_count", 0),
                result.get("duplicate_image_count", ""),
                result.get("cross_partition_duplicate_image_count", ""),
                result.get("split_structure", ""),
            )
            for result in results
        ),
    )
    class_table = markdown_table(
        ["데이터셋", "원본 ID", "실제 클래스", "bbox 수", "이미지 수"],
        (
            (row["dataset"], row["source_class_id"], row["source_class_name"], row["bbox_count"], row["image_count"])
            for result in results
            for row in result["class_rows"]
        ),
    )
    mapping_table = markdown_table(
        ["데이터셋", "원본 클래스", "공통 클래스 초안", "판정", "상태"],
        (
            (row["dataset"], row["source_class_name"] or "(미확인)", row["proposed_common_class"] or "(유보)", row["decision"], row["approval_status"])
            for row in mapping_rows
        ),
    )
    missing_table = markdown_table(
        ["공통 클래스", "LOCO", "Addverb", "AI-Hub"],
        (
            (
                class_name,
                *[
                    next(
                        row["label_definition"]
                        for row in missing_rows
                        if row["common_class_name"] == class_name and row["dataset"] == dataset
                    )
                    for dataset in ("LOCO", "Addverb Warehouse", "AI-Hub 로봇 관점 주행 영상")
                ],
            )
            for class_name in dict.fromkeys(row["common_class_name"] for row in missing_rows)
        ),
    )
    details = []
    for result in results:
        source_classes = ", ".join(row["source_class_name"] for row in result["class_rows"]) or "미확인"
        if result["key"] == "loco":
            purpose = "물류 운반 장비와 적재물의 세부 클래스를 확보"
            advantage = "물류 특화 5개 클래스와 많은 bbox를 COCO 구조로 제공"
            limitation = "공식 train/validation/test 분할이 없고 person·cart·amr·ladder 라벨 정의가 없음"
        elif result["key"] == "addverb":
            purpose = "사람·AMR·카트·사다리를 포함한 창고 장애물 범위를 보완"
            advantage = "train/valid/test가 분리되어 있고 초기 taxonomy 9개 중 7개 의미를 포함"
            limitation = "small_load_carrier·stillage 라벨 정의가 없고 data.yaml의 상대 split 경로가 실제 폴더와 맞지 않으며 촬영 시퀀스 누출 여부는 별도 확인 필요"
        else:
            purpose = "로봇 관점 국내 환경의 외부 검증/검수 후보 데이터"
            if result["status"] == "사용 가능":
                advantage = "Training/Validation이 주행 시퀀스 단위로 분리된 4K 로봇 관점 데이터"
                limitation = "moving/fixed object가 세부 장비를 합친 coarse label이고 별도 Test가 없으며 category ID 순서가 JSON마다 다름"
            else:
                advantage = "원본 미수신으로 아직 평가할 수 없음"
                limitation = "JSON schema, class/category, bbox 및 이미지 연결 방식을 전혀 확인하지 못함"
        details.append(
            f"### {result['dataset']}\n\n"
            f"- 실제 경로: `{result['root']}`\n"
            f"- 상태/형식: {result['status']} / {result['format']}\n"
            f"- 목적: {purpose}\n"
            f"- 이미지/bbox: {result.get('image_count', 0):,} / {result.get('bbox_count', 0):,}\n"
            f"- 실제 원본 클래스: {source_classes}\n"
            f"- 이미지 크기 분포: {summarize_counter(result.get('size_counts', Counter())) or '미확인'}\n"
            f"- YAML 선언 split 경로: {result.get('declared_split_paths', '') or '해당 없음/미확인'}\n"
            f"- 장점: {advantage}\n"
            f"- 한계: {limitation}\n"
            f"- 확인 메모: {result.get('note', '')}"
        )
    issue_count = sum(len(result["issues"]) for result in results)
    issue_summary = Counter(
        (row["dataset"], row["issue_type"])
        for result in results
        for row in result["issues"]
    )
    issue_table = markdown_table(
        ["데이터셋", "이슈 유형", "건수"],
        ((dataset, issue_type, count) for (dataset, issue_type), count in sorted(issue_summary.items())),
    )
    loco_result = next(result for result in results if result["key"] == "loco")
    addverb_result = next(result for result in results if result["key"] == "addverb")
    aihub_result = next(result for result in results if result["key"] == "aihub")
    sample_counts = Counter(row["dataset"] for row in sample_manifest)
    report = f"""# AMR 객체탐지 프로젝트 보고서

> 생성 시각: {generated_at}  
> 현재 단계: Dataset Audit 완료, taxonomy 사용자 승인 대기  
> 학습 상태: 시작하지 않음

## 1. 프로젝트 개요

산업용 AMR의 RGB 영상에서 사람, 운반 장비, 물류 적재물과 주요 장애물을 탐지하기 위한 PoC다. 이번 갱신은 `PROJECT_PLAN.md` 20~21절의 Dataset Audit 단계만 수행했다.

## 2. 시스템 적용 목표

추후 실제 AMR 카메라 데이터로 fine-tuning하고 ROS2 시스템에 연결할 수 있는 detection 모델의 데이터 기반을 만든다. 현재 Audit은 안전 LiDAR를 대체하거나 추적·분할 기능을 구현하지 않는다.

## 3. 사용 데이터셋

{dataset_table}

{chr(10).join(details)}

## 4. 데이터셋 분석 결과

{class_table}

- LOCO JSON의 최상위 key는 `images`, `categories`, `annotations`이며 `path`, `image_id`, `category_id`, `bbox`를 실제로 사용했다. 실제 파일 {loco_result.get('physical_image_count', 0):,}장 중 JSON 등록 {loco_result.get('registered_image_count', 0):,}장과 미등록 {loco_result.get('extra_image_count', 0):,}장을 구분했다.
- Addverb는 `data.yaml`의 실제 names 순서와 split별 `images`/`labels`를 사용했다.
- Addverb의 실제 split 폴더는 `Warehouse_v1i/train|valid|test/images`지만 원본 `data.yaml`은 `../train|valid|test/images`를 가리켜 YAML 위치 기준으로 모두 존재하지 않는다. 원본을 수정하지 않았으며 학습 전 별도 설정에서 바로잡아야 한다.
- Addverb에서 byte가 완전히 같은 중복 이미지 {addverb_result.get('duplicate_image_count', 0):,}장({addverb_result.get('duplicate_group_count', 0):,}그룹)을 찾았다. partition 간 중복은 {addverb_result.get('cross_partition_duplicate_image_count', 0):,}장이고, 동일 이미지 그룹의 label 불일치는 {addverb_result.get('duplicate_label_mismatch_group_count', 0):,}그룹이다.
- AI-Hub는 시퀀스별 COCO JSON 54개를 실제로 확인했다. 네 클래스의 숫자 ID 순서가 JSON마다 달라 각 파일의 `categories`를 거쳐 이름 기준으로만 집계했다. 동영상 ZIP {aihub_result.get('video_zip_count', 0):,}개는 열거나 해제하지 않았다.
- 상세 수치와 검증 필드는 `dataset_statistics.csv`, `class_statistics.csv`, 문제 상세는 `audit_issues.csv`에 있다.
- bbox 샘플은 LOCO {sample_counts['LOCO']}장, Addverb {sample_counts['Addverb Warehouse']}장, AI-Hub {sample_counts['AI-Hub 로봇 관점 주행 영상']}장을 생성했다.

## 5. 데이터셋 간 라벨 문제

{missing_table}

`없음`은 해당 원본 taxonomy에 그 클래스 정의가 없다는 뜻이지, 이미지에 객체가 실제로 존재한다는 뜻은 아니다. 다만 통합 taxonomy로 그대로 학습할 때 그 객체가 등장하면 background로 학습될 수 있으므로 시각 검수와 후속 누락 후보 탐지가 필요하다. `있음`도 개별 instance가 모두 라벨링됐음을 보장하지 않는다.

## 6. Taxonomy 설계

현재 `configs/taxonomy.yaml`은 person, forklift, pallet_truck, cart, amr, pallet, small_load_carrier, stillage, ladder의 9-class 초안이다. Audit 결과를 사용자가 승인하기 전에는 최종 taxonomy가 아니다.

## 7. Class Mapping

{mapping_table}

LOCO의 실제 이름은 공백형 예상치가 아니라 underscore 형식이었다. Addverb의 원본 `AMR`은 대소문자만 정규화해 `amr`로 유지하고, `palletjack`만 의미가 대응되는 `pallet_truck` 통합 초안으로 두었다. AI-Hub에서는 `person`만 공통 person으로 유지하며, `moving object`, `fixed object`, `door`는 세부 의미를 임의로 추측하지 않고 매핑을 유보했다.

## 8. Missing Annotation 보완

현재 단계에서는 원본 annotation을 수정하거나 pseudo-label을 만들지 않았다. 다음 단계가 승인되면 pretrained detector의 누락 후보를 별도 저장하고 bbox 시각화 후 사람이 검수한 것만 병합해야 한다. 우선 검토 대상은 LOCO의 person/cart/amr/ladder, Addverb의 small_load_carrier/stillage, AI-Hub coarse label 내부의 실제 장비 종류다.

## 9. 모델 학습 조건

아직 정의하거나 실행하지 않았다. Dataset Audit과 taxonomy 승인 전에는 학습하지 않는 계획을 유지한다.

## 10. 모델 비교 결과

학습 전 단계이므로 결과 없음.

## 11. 오류 분석

Audit 검증 이슈는 총 {issue_count:,}건이다. `audit_issues.csv`에서 누락 파일, 손상 이미지, 잘못된 class ID/bbox 등을 구분한다. bbox 샘플은 `reports/figures/bbox_samples`에서 사람이 직접 확인할 수 있다.

{issue_table}

## 12. 최종 모델 선정

학습 전 단계이므로 선정하지 않음.

## 13. 한계

- AI-Hub는 별도 Test split이 없고 moving/fixed object가 세부 장비를 구분하지 않는 coarse label이다.
- AI-Hub category ID 의미가 JSON마다 달라 전역 ID mapping을 사용할 수 없다.
- Missing Annotation은 라벨 정의의 유무로 위험을 선별했을 뿐, 모든 이미지의 실제 누락 객체를 확정한 결과가 아니다.
- LOCO의 JSON 미등록 이미지 {loco_result.get('extra_image_count', 0):,}장은 어떤 클래스 객체가 들어 있는지 아직 사람 검수하지 않았다. 통합 학습에 사용해서는 안 된다.
- 정확 중복 검사는 파일 byte가 완전히 같은 경우만 찾으므로 재인코딩·crop·augmentation 유사 이미지는 포함하지 않는다.
- 연속 프레임 또는 동일 촬영 장면이 Addverb split 사이에 섞였는지는 이번 파일/annotation Audit만으로 확정하지 않았다.

## 14. 향후 계획

1. 사용자가 9-class taxonomy와 mapping 초안을 검토·승인한다.
2. AI-Hub는 주행 시퀀스 단위로 train/validation/test 후보를 나누고 클래스 분포를 비교한다.
3. coarse label 처리 방침 승인 후에만 YOLO 변환, 통합 데이터셋 구축, Missing Annotation 후보 검수로 진행한다.
4. Dataset Audit과 split 승인 전에는 모델 학습을 시작하지 않는다.
"""
    # Addverb 정제 단계가 이미 실행됐다면 그 누적 기록을 보존한다. Dataset Audit을
    # 재실행해도 이후 단계 보고가 사라지지 않아야 project_report가 단일 이력이 된다.
    marker_pairs = (
        ("<!-- ADDVERB_PREPARATION_START -->", "<!-- ADDVERB_PREPARATION_END -->"),
        ("<!-- CLASS_DISTRIBUTION_START -->", "<!-- CLASS_DISTRIBUTION_END -->"),
        ("<!-- ADDVERB_SPLIT_AUDIT_START -->", "<!-- ADDVERB_SPLIT_AUDIT_END -->"),
        ("<!-- ADDVERB_GROUPED_SPLIT_START -->", "<!-- ADDVERB_GROUPED_SPLIT_END -->"),
    )
    if path.is_file():
        previous = path.read_text(encoding="utf-8")
        for start_marker, end_marker in marker_pairs:
            if start_marker in previous and end_marker in previous:
                preserved_section = previous.split(start_marker, 1)[1].split(end_marker, 1)[0]
                report = report.rstrip() + f"\n\n{start_marker}{preserved_section}{end_marker}\n"
    path.write_text(report, encoding="utf-8")


def write_aihub_audit_report(path: Path, result: dict[str, Any]) -> None:
    """AI-Hub 전용 구조·품질 통계와 시퀀스 기반 split 권고안을 기록한다."""

    sequence_rows = result.get("sequence_rows", [])
    if result.get("status") != "사용 가능" or not sequence_rows:
        return
    class_names = [row["source_class_name"] for row in result["class_rows"]]

    def aggregate(rows: list[dict[str, Any]]) -> dict[str, int]:
        fields = (
            "physical_image_count",
            "registered_image_count",
            "annotated_image_count",
            "unannotated_image_count",
            "bbox_count",
        )
        totals = {field: sum(int(row[field]) for row in rows) for field in fields}
        totals.update(
            {
                f"bbox_{name}": sum(int(row[f"bbox_{name.replace(' ', '_')}"]) for row in rows)
                for name in class_names
            }
        )
        return totals

    official_rows = []
    for partition in ("Training", "Validation"):
        rows = [row for row in sequence_rows if row["partition"] == partition]
        totals = aggregate(rows)
        official_rows.append(
            [
                partition,
                len(rows),
                totals["physical_image_count"],
                totals["annotated_image_count"],
                totals["unannotated_image_count"],
                totals["bbox_count"],
            ]
        )

    proposed_rows = []
    for split in SPLIT_ORDER:
        rows = [row for row in sequence_rows if row["recommended_split"] == split]
        totals = aggregate(rows)
        proposed_rows.append(
            [split, len(rows), totals["physical_image_count"]]
            + [totals[f"bbox_{name}"] for name in class_names]
            + [totals["unannotated_image_count"]]
        )

    class_total = sum(row["bbox_count"] for row in result["class_rows"])
    class_rows = [
        [
            row["source_class_name"],
            row["bbox_count"],
            f"{100 * row['bbox_count'] / class_total:.2f}%",
            row["image_count"],
            row["source_class_id"],
        ]
        for row in result["class_rows"]
    ]
    report = f"""# AI-Hub 로봇 관점 주행 영상 Audit

> 대상: `{result['root']}`  
> 검사 범위: 압축 해제된 이미지와 COCO JSON annotation  
> 동영상 ZIP: 열기/해제하지 않음  
> 학습 및 데이터 변환: 미실행

## 실제 구조

{markdown_table(["공식 구분", "시퀀스", "이미지", "bbox 있는 이미지", "bbox 없는 이미지", "bbox"], official_rows)}

- 이미지 32,420장과 JSON images 32,420건이 모두 1:1 연결됨
- 누락 이미지 및 JSON 미등록 이미지 0장
- 전체 이미지 크기 3840x2160
- 시퀀스별 JSON 54개에서 category ID 순서가 18종류이므로 파일별 categories 해석 필수
- 유효하지 않은 bbox 3건 확인

## 클래스 분포

{markdown_table(["정규화 클래스", "bbox", "비율", "포함 이미지", "실제 ID"], class_rows)}

`fixed object`가 전체 bbox의 대부분을 차지한다. `moving object`는 세부적으로 AMR,
지게차, 카트 등을 구분하지 않는 coarse label이므로 Addverb의 7개 클래스에 자동
매핑하면 안 된다. 대소문자 표기와 실제 `movin object` 오타만 정규화했다.

## 권장 split 후보

{markdown_table(["split", "시퀀스", "이미지"] + class_names + ["bbox 없는 이미지"], proposed_rows)}

- train: S_I_001~042
- valid: S_I_043~048
- test: S_I_049~054(공식 Validation)
- 같은 주행 시퀀스의 연속 프레임을 서로 다른 split으로 나누지 않는 약 78/11/11 구성
- 공식 Validation을 검증과 테스트에 동시에 사용하지 않고 독립 test로 보존
- bbox 없는 이미지 {result['unannotated_image_count']:,}장은 정상 배경 또는 누락 annotation일 수 있으므로 `aihub_unannotated_images.csv` 기준 검수 필요
- 이 보고서는 권고안만 산출했으며 원본 이동, split 생성 및 학습은 수행하지 않음
"""
    path.write_text(report, encoding="utf-8")


def main() -> int:
    """세 데이터셋을 감사하고 재현 가능한 보고서 파일을 생성한다."""

    args = parse_args()
    if args.sample_count < 0:
        raise AuditError("--sample-count는 0 이상이어야 합니다.")
    paths = discover_paths(args)
    taxonomy_classes = read_taxonomy_classes(paths["taxonomy"])
    check_duplicates = not args.skip_duplicate_check

    results = [
        audit_loco(paths["loco"], check_duplicates),
        audit_addverb(paths["addverb"], check_duplicates),
        audit_aihub(paths["aihub"], check_duplicates),
    ]
    reports_dir = paths["reports"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    sample_manifest = []
    for result in results:
        sample_manifest.extend(
            render_samples(result, reports_dir / "figures" / "bbox_samples", args.sample_count)
        )

    dataset_rows = [
        {
            "dataset": result["dataset"],
            "status": result["status"],
            "source_root": str(result["root"]),
            "annotation_format": result["format"],
            "annotation_path": str(result.get("annotation_path", "")),
            "split_structure": result.get("split_structure", ""),
            "declared_split_paths": result.get("declared_split_paths", ""),
            "image_count": result.get("image_count", 0),
            "physical_image_count": result.get("physical_image_count", 0),
            "registered_image_count": result.get("registered_image_count", 0),
            "annotation_file_count": result.get("annotation_file_count", 0),
            "bbox_count": result.get("bbox_count", 0),
            "annotated_image_count": result.get("annotated_image_count", 0),
            "unannotated_image_count": result.get("unannotated_image_count", 0),
            "missing_image_count": result.get("missing_image_count", 0),
            "extra_image_count": result.get("extra_image_count", 0),
            "missing_label_file_count": result.get("missing_label_file_count", ""),
            "empty_label_file_count": result.get("empty_label_file_count", ""),
            "orphan_label_file_count": result.get("orphan_label_file_count", ""),
            "invalid_annotation_count": result.get("invalid_annotation_count", 0),
            "class_count": result.get("class_count", 0),
            "image_size_distribution": summarize_counter(result.get("size_counts", Counter())),
            "duplicate_check": result.get("duplicate_check", ""),
            "duplicate_group_count": result.get("duplicate_group_count", ""),
            "duplicate_image_count": result.get("duplicate_image_count", ""),
            "cross_partition_duplicate_group_count": result.get("cross_partition_duplicate_group_count", ""),
            "cross_partition_duplicate_image_count": result.get("cross_partition_duplicate_image_count", ""),
            "duplicate_label_mismatch_group_count": result.get("duplicate_label_mismatch_group_count", ""),
            "note": result.get("note", ""),
        }
        for result in results
    ]
    class_rows = [row for result in results for row in result["class_rows"]]
    mapping_rows = build_mapping_rows(results)
    missing_rows = build_missing_rows(results, taxonomy_classes, mapping_rows)
    issue_rows = [row for result in results for row in result["issues"]]

    write_csv(reports_dir / "dataset_statistics.csv", dataset_rows, list(dataset_rows[0]))
    write_csv(
        reports_dir / "class_statistics.csv",
        class_rows,
        ["dataset", "source_class_id", "source_class_name", "bbox_count", "image_count"],
    )
    write_csv(
        reports_dir / "class_mapping.csv",
        mapping_rows,
        ["dataset", "source_class_id", "source_class_name", "proposed_common_class", "decision", "approval_status", "reason"],
    )
    write_csv(
        reports_dir / "missing_label_report.csv",
        missing_rows,
        ["dataset", "common_class_id", "common_class_name", "mapped_source_classes", "label_definition", "risk", "decision", "note"],
    )
    write_csv(
        reports_dir / "audit_issues.csv",
        issue_rows,
        ["dataset", "issue_type", "location", "detail"],
    )
    write_csv(
        reports_dir / "sample_manifest.csv",
        sample_manifest,
        ["dataset", "sample_path", "source_path", "partition", "box_count", "classes"],
    )
    aihub_result = next(result for result in results if result["key"] == "aihub")
    aihub_sequence_rows = aihub_result.get("sequence_rows", [])
    if aihub_sequence_rows:
        write_csv(
            reports_dir / "aihub_sequence_statistics.csv",
            aihub_sequence_rows,
            list(aihub_sequence_rows[0]),
        )
    aihub_unannotated_rows = aihub_result.get("unannotated_rows", [])
    if aihub_unannotated_rows:
        write_csv(
            reports_dir / "aihub_unannotated_images.csv",
            aihub_unannotated_rows,
            list(aihub_unannotated_rows[0]),
        )
    write_project_report(reports_dir / "project_report.md", results, mapping_rows, missing_rows, sample_manifest)
    write_aihub_audit_report(reports_dir / "aihub_audit_report.md", aihub_result)

    print(f"보고서 저장 위치: {reports_dir}")
    for result in results:
        print(
            f"{result['dataset']}: 상태={result['status']}, "
            f"이미지={result.get('image_count', 0):,}, bbox={result.get('bbox_count', 0):,}, "
            f"클래스={result.get('class_count', 0)}, 이슈={len(result['issues']):,}"
        )
        for row in result["class_rows"]:
            print(
                f"  [{row['source_class_id']}] {row['source_class_name']}: "
                f"bbox={row['bbox_count']:,}, images={row['image_count']:,}"
            )
    print(f"bbox 샘플: {len(sample_manifest):,}장")
    print("학습/변환은 실행하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
