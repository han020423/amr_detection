"""COCO 공식 실사 중 사람 보강 후보만 별도 수집한다. 기존 학습셋은 수정하지 않음.

첫 단계는 공식 annotation ZIP 다운로드와 실제 JSON 구조 확인이다.
COCO person ID를 최종 person ID로 그대로 복사하지 않고 names에서 확인해 변환한다.
원본 annotation/이미지는 raw에 보존하고, 선별·라벨 변환 결과만 processed에 생성한다.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import shutil
import time
from urllib.parse import urlparse
import zipfile

import cv2
import numpy as np
import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
ANNOTATION_URL = "https://s3.amazonaws.com/images.cocodataset.org/annotations/annotations_trainval2017.zip"
GROUPS = ("upper_body_candidate", "bent_leg_pose_candidate", "occluded_keypoints", "close_up", "general")


def download(url, target):
    """공식 원본을 TLS 검증 켠 상태로 받는다. 완료 파일은 덮어쓰지 않는다.

    .part는 다운로드 중 파일이고 성공 시에만 이름을 바꾼다. 네트워크 실패 시
    원본 파일을 잘못 완료로 취급하지 않는다. 크기 검증 후 실제 이미지 디코딩/ZIP
    구조 검증은 호출 단계에서 추가 수행한다.
    """
    target = Path(target)
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    with requests.get(url, stream=True, timeout=(15, 90)) as response:
        response.raise_for_status()
        expected = int(response.headers.get("Content-Length", 0))
        downloaded, announced = 0, time.monotonic()
        with partial.open("wb") as stream:
            for chunk in response.iter_content(1024 * 1024):
                stream.write(chunk)
                downloaded += len(chunk)
                if time.monotonic() - announced >= 5 and expected > 10 * 1024**2:
                    print(f"[DOWNLOAD] {target.name}: {downloaded/1024**2:.1f}/{expected/1024**2:.1f}MiB", flush=True)
                    announced = time.monotonic()
        if expected and downloaded != expected:
            raise RuntimeError(f"다운로드 크기 불일치: {target}")
    partial.replace(target)
    return target


def metadata(raw):
    """실제 ZIP member를 먼저 확인하고 필요한 두 JSON만 복사한다. 다른 데이터 제외."""
    archive = download(ANNOTATION_URL, raw / "annotations_trainval2017.zip")
    with zipfile.ZipFile(archive) as source:
        print("[ZIP MEMBERS]", source.namelist(), flush=True)
        for name in ("instances_train2017.json", "person_keypoints_train2017.json"):
            members = [info for info in source.infolist() if Path(info.filename).name == name]
            if len(members) != 1:
                raise RuntimeError(f"공식 annotation member가 유일하지 않음: {name}")
            member = members[0]
            target = raw / "annotations" / name
            if target.exists():
                if target.stat().st_size != member.file_size:
                    raise RuntimeError(f"기존 annotation 크기가 원본과 다름: {target}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            # extractall 대신 정확히 확인한 member만 읽어 ZIP 경로 탈출을 방지한다.
            with source.open(member) as incoming, target.with_suffix(".json.part").open("wb") as outgoing:
                for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                    outgoing.write(chunk)
            target.with_suffix(".json.part").replace(target)
            print(f"[ANNOTATION] {target}: {member.file_size}bytes", flush=True)


def save_json(path, value):
    """별도 선별 결과만 저장한다. 중간 .tmp를 완료 결과로 오인하지 않게 한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def digest(path):
    """원본 이미지 내용 해시. 라벨/분할 파일명만 다른 동일 사진도 탐지한다."""
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def valid_box(box, width, height):
    """COCO 실제 xywh 박스 검증. 미세한 소수점 경계 오차만 clip하고 음수 면적 거부."""
    x, y, w, h = map(float, box)
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        raise ValueError("COCO bbox 유한성/면적 오류")
    if x < -.05 or y < -.05 or x+w > width+.05 or y+h > height+.05:
        raise ValueError("COCO bbox 영상 밖 범위")
    right, bottom = min(width, x+w), min(height, y+h)
    x, y = max(0., x), max(0., y)
    if right <= x or bottom <= y:
        raise ValueError("COCO bbox clip 후 면적 오류")
    return [x, y, right-x, bottom-y]


def box_labels(people, width, height, final_person_id):
    """기존 COCO 정답 person 모두 보존해 최종 ID로 변환. 큰 사람만 남기지 않는다."""
    rows = []
    for ann in people:
        x, y, w, h = valid_box(ann["bbox"], width, height)
        rows.append([final_person_id, (x+w/2)/width, (y+h/2)/height, w/width, h/height])
    return rows


def pose_flags(ann, image, keypoint_names):
    """관절 주석을 선별 근거로 사용한다. 앉음/상반신이라는 확정 라벨을 만들지 않음.

    실제 COCO v=1은 표기됐지만 보이지 않는 관절, v=2는 보이는 관절이다.
    v=0은 미표기이므로 이를 '가려졌다'고 단정하지 않는다. 굽힌 무릎의 2D
    각도는 앉음뿐 아니라 달리기/웅크리기일 수 있어 candidate라고 명시한다.
    """
    values = np.array(ann["keypoints"], dtype=float).reshape(-1, 3)
    if len(values) != len(keypoint_names):
        raise ValueError("관절 이름/개수 불일치")
    points = dict(zip(keypoint_names, values))
    visible_upper = sum(points[name][2] == 2 for name in keypoint_names
                        if not any(part in name for part in ("hip", "knee", "ankle")))
    lower_known = sum(points[name][2] > 0 for name in keypoint_names
                      if any(part in name for part in ("hip", "knee", "ankle")))
    known = np.count_nonzero(values[:, 2] > 0)
    occluded = np.count_nonzero(values[:, 2] == 1)
    area = ann["bbox"][2] * ann["bbox"][3] / (image["width"] * image["height"])
    result = {"upper_body_candidate": visible_upper >= 5 and lower_known <= 1 and area >= .04,
              "occluded_keypoints": known >= 8 and occluded >= 3 and occluded/known >= .25,
              "bent_leg_pose_candidate": False}
    for side in ("left", "right"):
        hip, knee, ankle = (points[f"{side}_{joint}"] for joint in ("hip", "knee", "ankle"))
        if min(hip[2], knee[2], ankle[2]) < 2:
            continue
        a, b = hip[:2]-knee[:2], ankle[:2]-knee[:2]
        lengths = np.linalg.norm(a), np.linalg.norm(b)
        if min(lengths) < .035 * max(image["width"], image["height"]):
            continue
        angle = math.degrees(math.acos(float(np.clip(np.dot(a, b)/np.prod(lengths), -1, 1))))
        if 40 <= angle <= 125 and area >= .03:
            result["bent_leg_pose_candidate"] = True
    return result


def pool(args):
    """실제 원본 annotation에서 층별 후보를 만든다. crowd/위험 조건은 이미지째 제외.

    군중을 단일 사람 박스로 변환하면 기존 사람 GT와 의미가 달라진다. 그래서
    iscrowd가 있는 사진은 버린다. 차량 사진은 cart/장비 미라벨 위험을 줄이기
    위해 제외하며, 없는 cart 주석을 억지로 COCO 다른 클래스에서 만들지 않는다.
    원본 라이선스 메타데이터상 CC BY만 선택하고 출처 URL을 남긴다. 이것만으로
    출처 표시 의무 이행이나 상업 배포 권리 검토가 완료된 것은 아니다.
    """
    output, raw = args.output.resolve(), args.raw.resolve()
    if (output / "selection.json").exists():
        raise FileExistsError("완료 선별본은 덮어쓰지 않음")
    output.mkdir(parents=True, exist_ok=True)
    data = json.loads((raw / "annotations/instances_train2017.json").read_text(encoding="utf-8"))
    category_names = {item["id"]: item["name"] for item in data["categories"]}
    person_ids = [key for key, value in category_names.items() if value == "person"]
    if len(person_ids) != 1:
        raise ValueError("원본 person category가 유일하지 않음")
    original_person_id = person_ids[0]
    licenses = {item["id"]: item for item in data["licenses"]}
    accepted_licenses = {key for key, item in licenses.items()
                         if urlparse(item["url"]).path.startswith("/licenses/by/")}
    images = {item["id"]: item for item in data["images"]}
    people, other_categories, crowds = defaultdict(list), defaultdict(set), set()
    for ann in data["annotations"]:
        if ann["category_id"] == original_person_id:
            if ann["iscrowd"]:
                crowds.add(ann["image_id"])
            else:
                # segmentation은 보존된 raw JSON에 있고 선별에서는 box만 필요하다.
                people[ann["image_id"]].append({key: ann[key] for key in
                      ("id", "image_id", "category_id", "bbox", "area", "iscrowd")})
        else:
            other_categories[ann["image_id"]].add(category_names[ann["category_id"]])
    counts = {"all_train_images": len(images), "person_images": len(people), "person_annotations": sum(map(len, people.values()))}
    del data
    pose_data = json.loads((raw / "annotations/person_keypoints_train2017.json").read_text(encoding="utf-8"))
    pose_category = next(item for item in pose_data["categories"] if item["name"] == "person")
    keypoint_names = pose_category["keypoints"]
    flags = defaultdict(set)
    recognizable_annotations = set()
    for ann in pose_data["annotations"]:
        if ann["num_keypoints"] > 0 and not ann["iscrowd"]:
            values = np.array(ann["keypoints"], dtype=float).reshape(-1, 3)
            visible_names = {name for name, point in zip(keypoint_names, values) if point[2] == 2}
            head_visible = len(visible_names & {"nose", "left_eye", "right_eye", "left_ear", "right_ear"})
            shoulders = bool(visible_names & {"left_shoulder", "right_shoulder"})
            hips = bool(visible_names & {"left_hip", "right_hip"})
            # COCO의 person에는 손/발만 보이는 GT도 포함된다. 보강용 대표 사람은
            # 머리 관절2개 이상 또는 어깨+골반이 보이는 정답으로 한정한다.
            # 뒷모습도 어깨/골반 조건으로 유지한다. 작은 다른 사람 GT는 삭제 안 함.
            if head_visible >= 2 or (shoulders and hips):
                recognizable_annotations.add(ann["id"])
            for group, present in pose_flags(ann, images[ann["image_id"]], keypoint_names).items():
                if present:
                    flags[ann["image_id"]].add(group)
    del pose_data
    forbidden = {"bicycle", "car", "motorcycle", "bus", "train", "truck", "boat"}
    excluded, eligible = Counter(), []
    for image_id, anns in people.items():
        image = images[image_id]
        if image["license"] not in accepted_licenses:
            excluded["non_CC_BY_license"] += 1
            continue
        if image_id in crowds:
            excluded["person_crowd"] += 1
            continue
        if other_categories[image_id] & forbidden:
            excluded["transport_categories"] += 1
            continue
        if len(anns) > 6:
            excluded["many_people"] += 1
            continue
        recognizable = [ann["id"] for ann in anns if ann["id"] in recognizable_annotations]
        if not recognizable:
            excluded["no_head_or_torso_keypoints"] += 1
            continue
        try:
            checked = [valid_box(ann["bbox"], image["width"], image["height"]) for ann in anns]
        except ValueError:
            excluded["invalid_bbox"] += 1
            continue
        areas = [box[2]*box[3]/(image["width"]*image["height"]) for box in checked]
        if not any(box[2] >= 40 and box[3] >= 60 for box in checked):
            excluded["only_tiny_people"] += 1
            continue
        image_flags = set(flags[image_id])
        if max(areas) >= .25:
            image_flags.add("close_up")
        image_flags.add("general")
        eligible.append({"image": image, "people": anns, "flags": sorted(image_flags),
                         "recognizable_pose_annotation_ids": recognizable,
                         "other_categories": sorted(other_categories[image_id]),
                         "license": licenses[image["license"]], "max_person_area_ratio": max(areas)})
    random.Random(args.seed).shuffle(eligible)
    groups = {group: [item["image"]["id"] for item in eligible if group in item["flags"]] for group in GROUPS}
    available = {key: len(value) for key, value in groups.items()}
    lookup = {item["image"]["id"]: item for item in eligible}
    # 부족 층이 있으면 아직 다운로드/완료 처리하지 않고 실제 개수로 보고한다.
    quota = args.count // len(GROUPS)
    if args.count % len(GROUPS) or min(available.values()) < quota:
        raise RuntimeError(f"요청한 균등 층별 선별 수 확보 불가: {available}")
    save_json(output / "candidate_pool.json", {"source": ANNOTATION_URL, "source_split": "COCO train2017",
              "original_person_id": original_person_id, "groups": groups, "images": lookup,
              "available": available, "source_counts": counts, "metadata_exclusions": dict(excluded),
              "seed": args.seed, "requested_count": args.count,
              "annotation_sha256": {name: digest(raw / "annotations" / name) for name in
                                      ("instances_train2017.json", "person_keypoints_train2017.json")}})
    print(f"[POOL] counts={counts}, eligible={len(eligible)}, groups={available}", flush=True)


def image_url(image):
    """실제 coco_url의 공식 bucket 경로를 TLS 가능한 S3 endpoint로 옮긴다."""
    parsed = urlparse(image["coco_url"])
    if parsed.hostname != "images.cocodataset.org" or not parsed.path.startswith("/train2017/"):
        raise ValueError("확인된 공식 COCO 이미지 경로가 아님")
    if Path(parsed.path).name != image["file_name"] or Path(image["file_name"]).name != image["file_name"]:
        raise ValueError("이미지 파일명/URL 불일치 또는 경로 탈출")
    return "https://s3.amazonaws.com/images.cocodataset.org" + parsed.path


def image_features(item, raw):
    """원본 JPG를 받으며 디코딩·실제 크기·내용 해시·유사 이미지 해시를 확인한다."""
    image = item["image"]
    target = raw / "images" / image["file_name"]
    for attempt in range(3):
        try:
            download(image_url(image), target)
            break
        except requests.RequestException:
            if attempt == 2:
                raise
    color = cv2.imread(str(target))
    if color is None or color.shape[:2] != (image["height"], image["width"]):
        raise ValueError(f"실제 이미지 디코딩/크기 불일치: {target}")
    gray = cv2.cvtColor(cv2.resize(color, (32, 32)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    frequency = cv2.dct(gray)[:8, :8]
    bits = frequency > np.median(frequency.flatten()[1:])
    phash = sum(int(bit) << index for index, bit in enumerate(bits.flatten()))
    return target, digest(target), phash


def existing_hashes():
    """기존 Train/Validation/Test 실제 파일과 정확 중복을 비교한다. 분할은 변경 안 함."""
    from compare_mosaic_strength_v1 import DATA, baseline, normalized
    specs = ((DATA / "data.yaml", ("train", "val", "test")),
             (baseline.ADDVERB_VAL, ("val",)), (baseline.ADDVERB_TEST, ("test",)),
             (baseline.LOCO / "data.yaml", ("val", "test")))
    paths = {}
    for path, splits in specs:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        for split in splits:
            listing = Path(config[split])
            if not listing.is_absolute():
                listing = Path(config["path"]) / listing
            for name in listing.read_text(encoding="utf-8").splitlines():
                if name.strip():
                    paths[normalized(name)] = Path(name)
    print(f"[EXISTING HASH] {len(paths)} unique images", flush=True)
    with ThreadPoolExecutor(max_workers=8) as workers:
        values = set(workers.map(digest, paths.values()))
    return values, len(paths)


def iou(box, gt):
    """교사 후보가 기존 COCO 정답 어느 것과 겹치는지만 검사. 새 정답 생성은 안 함."""
    x, y, w, h = gt
    intersection = max(0., min(box[2], x+w)-max(box[0], x)) * max(0., min(box[3], y+h)-max(box[1], y))
    area = max(0., box[2]-box[0]) * max(0., box[3]-box[1])
    return intersection / max(area+w*h-intersection, 1e-9)


def collect(args):
    """층별 다운로드→자동 위험 검사→1,000장 선택. pseudo-label은 GT로 쓰지 않는다.

    현재 5클래스 모델이 AMR/cart/forklift/palletjack 후보를 내거나, COCO 교사가
    정답에 없는 person 고신뢰도 후보를 내면 그 사진 자체를 보수적으로 제외한다.
    모델의 미탐 때문에 다른 객체가 없다고 보장되지는 않으며 완료 정보에 검수
    범위를 명시한다. 단독 person ID0이 아닌 현행 names의 person ID로 변환한다.
    """
    from ultralytics import YOLO
    output, raw = args.output.resolve(), args.raw.resolve()
    if (output / "selection.json").exists():
        raise FileExistsError("완료 선별본은 덮어쓰지 않음")
    candidates = json.loads((output / "candidate_pool.json").read_text(encoding="utf-8"))
    if candidates["requested_count"] != args.count or candidates["seed"] != args.seed:
        raise ValueError("pool 생성 조건과 collect 조건이 다름")
    config = yaml.safe_load(args.taxonomy.read_text(encoding="utf-8"))
    names = {int(key): name for key, name in config["names"].items()}
    person_ids = [key for key, name in names.items() if name == "person"]
    if len(person_ids) != 1:
        raise ValueError("현행 person class 이름이 유일하지 않음")
    final_id = person_ids[0]
    detector, teacher = YOLO(str(args.weight)), YOLO(str(args.teacher))
    if detector.names != names:
        raise ValueError("검사 모델과 현재 taxonomy 불일치")
    teacher_person = next(key for key, name in teacher.names.items() if name == "person")
    other_ids = [key for key in names if key != final_id]
    prior_hashes, prior_count = existing_hashes()
    selected, used, checked, rejected = [], set(), {}, []
    # 대표 샘플에서 확인한 인쇄 인물 사진/장난감처럼 자동 모델이 사람으로
    # 판정해도 실제 보강 목적에 맞지 않는 사진은 ID를 기록하고 교체한다.
    # 원본 JPG/annotation은 지우지 않으며 이 제외가 전수 수동 검수를 뜻하지 않는다.
    visual_excluded = set(args.exclude_image_ids)
    rejected.extend({"image_id": value, "reasons": ["representative_visual_review_rejection"]}
                    for value in sorted(visual_excluded))
    hashes, perceptual = set(), []
    quota = args.count // len(GROUPS)
    for group in GROUPS:
        target = quota
        group_selected = 0
        remaining = [int(value) for value in candidates["groups"][group]
                     if int(value) not in used and int(value) not in visual_excluded]
        cursor = 0
        while group_selected < target and cursor < len(remaining):
            pending = []
            for image_id in remaining[cursor:cursor+args.batch]:
                if image_id not in checked:
                    pending.append(candidates["images"][str(image_id)])
            cursor += args.batch
            with ThreadPoolExecutor(max_workers=args.download_workers) as workers:
                downloaded = list(workers.map(lambda item: image_features(item, raw), pending))
            paths = [str(value[0]) for value in downloaded]
            # GPU 후보는 제외 판정에만 쓴다. 검출 박스를 라벨로 저장하지 않는다.
            hazards = detector.predict(paths, imgsz=640, device=args.device, batch=args.batch,
                       conf=.10, classes=other_ids, rect=False, quantize=32, verbose=False) if paths else []
            people_preds = teacher.predict(paths, imgsz=640, device=args.device, batch=args.batch,
                           conf=.50, classes=[teacher_person], rect=False, quantize=32, verbose=False) if paths else []
            for item, features, hazard, people_prediction in zip(pending, downloaded, hazards, people_preds):
                image_id = item["image"]["id"]
                path, sha, phash = features
                reasons = []
                if sha in prior_hashes:
                    reasons.append("existing_dataset_exact_duplicate")
                if len(hazard.boxes):
                    reasons.append("non_person_target_candidate")
                unmatched = [row.tolist() for row in people_prediction.boxes.cpu().data
                             if max(iou(row[:4].tolist(), ann["bbox"]) for ann in item["people"]) < .30]
                if unmatched:
                    reasons.append("person_missing_annotation_candidate")
                # 첫 초안의 실제 샘플에서 손/발만 있는 사진과 매우 흐릿한 사람을
                # 확인했다. metadata만으로 '실제 사람 모습'을 보증하지 않으므로
                # 교사 confidence>=.5 검출이 충분히 큰 원본 GT와 IoU>=.5로
                # 맞는 사진만 보강 후보로 남긴다. 교사 박스는 GT로 쓰지 않는다.
                reliable = [row.tolist() for row in people_prediction.boxes.cpu().data
                            if any(iou(row[:4].tolist(), ann["bbox"]) >= .50
                                   and ann["id"] in item["recognizable_pose_annotation_ids"]
                                   and ann["bbox"][2]*ann["bbox"][3] >= .03*item["image"]["width"]*item["image"]["height"]
                                   for ann in item["people"])]
                if not reliable:
                    reasons.append("no_reliable_person_gt_match")
                record = {"image_id": image_id, "reasons": reasons,
                          "target_candidates": hazard.boxes.cpu().data.tolist(),
                          "unmatched_person_candidates": unmatched,
                          "reliable_person_gt_matches": reliable,
                          "sha256": sha, "phash": phash, "path": str(path)}
                checked[image_id] = record
                if reasons:
                    rejected.append(record)
            # 앞 그룹에서 이미 검사한 후보가 이후 그룹의 후보이면 재사용한다.
            batch_ids = remaining[max(0, cursor-args.batch):cursor]
            for image_id in batch_ids:
                if group_selected >= target or image_id in used:
                    continue
                check = checked.get(image_id)
                if check is None or check["reasons"]:
                    continue
                if check["sha256"] in hashes or any((check["phash"] ^ value).bit_count() <= 4 for value in perceptual):
                    rejected.append({"image_id": image_id, "reasons": ["selected_duplicate_or_phash_distance_le_4"]})
                    continue
                item = dict(candidates["images"][str(image_id)])
                item.update(group=group, sha256=check["sha256"], phash=check["phash"], raw_path=check["path"])
                selected.append(item)
                used.add(image_id)
                hashes.add(check["sha256"])
                perceptual.append(check["phash"])
                group_selected += 1
            print(f"[SELECT] {group}: {group_selected}/{target}; total={len(selected)}; checked={len(checked)}", flush=True)
        if group_selected != target:
            save_json(output / "incomplete.json", {"selected": selected, "checked": list(checked.values()), "rejected": rejected})
            raise RuntimeError(f"실제 검사 후 {group} 확보 부족: {group_selected}/{target}")
    save_json(output / "screening.json", {"checked": list(checked.values()), "rejected": rejected,
              "current_weight_sha256": digest(args.weight), "teacher_weight_sha256": digest(args.teacher),
              "non_person_candidate_threshold": .10, "unmatched_person_threshold": .50,
              "required_person_gt_match": {"confidence": .50, "iou": .50, "gt_minimum_image_area_ratio": .03},
              "existing_unique_images_checked": prior_count, "note": "자동 후보 검사이며 전수 수동 검수는 아님"})
    for item in selected:
        image = item["image"]
        dest = output / "images" / image["file_name"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and digest(dest) != item["sha256"]:
            raise FileExistsError("다른 이미지로 덮어쓸 수 없음")
        if not dest.exists():
            shutil.copy2(item["raw_path"], dest)
        label = output / "labels" / (Path(image["file_name"]).stem + ".txt")
        label.parent.mkdir(parents=True, exist_ok=True)
        rows = box_labels(item["people"], image["width"], image["height"], final_id)
        label.write_text("".join(f"{row[0]} " + " ".join(f"{value:.8f}" for value in row[1:]) + "\n" for row in rows), encoding="utf-8")
        item.update(image_path=str(dest.resolve()), label_path=str(label.resolve()))
    annotation_count = sum(len(item["people"]) for item in selected)
    fields = ("image_id", "file_name", "group", "flags", "person_annotations", "width", "height",
              "max_person_area_ratio", "license", "license_url", "source_url", "flickr_url", "sha256")
    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for item in selected:
            image = item["image"]
            writer.writerow(dict(image_id=image["id"], file_name=image["file_name"], group=item["group"],
                         flags="|".join(item["flags"]), person_annotations=len(item["people"]), width=image["width"],
                         height=image["height"], max_person_area_ratio=item["max_person_area_ratio"],
                         license=item["license"]["name"], license_url=item["license"]["url"],
                         source_url=image["coco_url"], flickr_url=image["flickr_url"], sha256=item["sha256"]))
    summary = {"images": len(selected), "person_annotations": annotation_count, "names": names,
               "original_person_id": candidates["original_person_id"], "final_person_id": final_id,
               "groups": dict(Counter(item["group"] for item in selected)),
               "matched_flags": dict(Counter(flag for item in selected for flag in item["flags"])),
               "source_split": "COCO train2017", "existing_exact_duplicates": 0,
               "selected_exact_duplicates": 0, "selected_minimum_phash_distance": 5,
               "screened_images": len(checked), "rejection_reasons": dict(Counter(reason for item in rejected for reason in item["reasons"])),
               "training_started": False, "merged_into_current_dataset": False,
               "visual_excluded_image_ids": sorted(visual_excluded),
               "review_status": "metadata_selection_and_model_screening_only; representative_visual_review_pending",
               "limitation": "상반신/굽힌 자세는 주석 기반 후보이며 확정 장면 분류 아님. 자동 검사 미탐 가능. COCO train2017이므로 COCO 사전학습 모델의 독립 테스트로 사용 불가.",
               "seed": args.seed, "selected": selected}
    previews(output, selected)
    save_json(output / "selection.json", summary)
    print(f"[COMPLETE] {len(selected)} images / {annotation_count} person GT boxes; groups={summary['groups']}", flush=True)


def previews(output, selected):
    """층별20장 대표 샘플에 원본 COCO 정답 박스를 표시. 사진/GT 자체는 수정 안 함."""
    for group in GROUPS:
        examples = [item for item in selected if item["group"] == group]
        # 처음20장만 보지 않도록 해당 층 전체에 걸친 균등 인덱스로 선택한다.
        examples = [examples[i] for i in np.linspace(0, len(examples)-1, 20, dtype=int)]
        sheet = np.full((4*220, 5*300, 3), 245, dtype=np.uint8)
        for index, item in enumerate(examples):
            image = item["image"]
            color = cv2.imread(item["image_path"])
            for ann in item["people"]:
                x, y, w, h = valid_box(ann["bbox"], image["width"], image["height"])
                cv2.rectangle(color, (round(x), round(y)), (round(x+w), round(y+h)), (0, 220, 0), 2)
            gain = min(296/image["width"], 192/image["height"])
            color = cv2.resize(color, (round(image["width"]*gain), round(image["height"]*gain)))
            row, col = divmod(index, 5)
            left, top = col*300+(300-color.shape[1])//2, row*220+24
            sheet[top:top+color.shape[0], left:left+color.shape[1]] = color
            cv2.putText(sheet, f"{image['id']:012d} GT:{len(item['people'])}", (col*300+5, row*220+17),
                        cv2.FONT_HERSHEY_SIMPLEX, .45, (20,20,20), 1)
        target = output / "preview" / (group + ".jpg")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(target), sheet):
            raise RuntimeError("대표 샘플 저장 실패")


def audit_selection(args):
    """완료된 실제 파일/정답 변환을 전부 재검사하고 reports 통계 CSV를 생성한다.

    원본 바이트 동일성, 이미지 크기, 빠짐없는 person 박스 개수, 현행 class ID,
    정규화 좌표를 pixel로 역변환한 오차를 확인한다. 사진 내용의 전수 수동 검수와
    이 프로그램 검사는 별개이다. 대표 샘플 확인 수는 실제 확인 후에만 입력한다.
    """
    output = args.output.resolve()
    path = output / "selection.json"
    summary = json.loads(path.read_text(encoding="utf-8"))
    selected = summary["selected"]
    names = yaml.safe_load(args.taxonomy.read_text(encoding="utf-8"))["names"]
    pid = next(int(key) for key, name in names.items() if name == "person")
    if len(selected) != args.count or len({item["image"]["id"] for item in selected}) != args.count:
        raise RuntimeError("선별 이미지 수/고유 ID 불일치")
    if len(list((output / "images").glob("*.jpg"))) != args.count or len(list((output / "labels").glob("*.txt"))) != args.count:
        raise RuntimeError("저장된 JPG/라벨 개수 불일치")
    boxes, maximum_error, source_equal = 0, 0., 0
    for item in selected:
        image = item["image"]
        actual = cv2.imread(item["image_path"])
        if actual is None or actual.shape[:2] != (image["height"], image["width"]):
            raise RuntimeError("실제 선별 이미지 크기/디코딩 실패")
        if digest(item["image_path"]) != item["sha256"] or digest(item["raw_path"]) != item["sha256"]:
            raise RuntimeError("선별본이 원본 이미지 바이트와 다름")
        source_equal += 1
        values = np.array([[float(value) for value in line.split()] for line in
                           Path(item["label_path"]).read_text(encoding="utf-8").splitlines()])
        expected = np.array(box_labels(item["people"], image["width"], image["height"], pid))
        if values.shape != expected.shape or not np.isfinite(values).all():
            raise RuntimeError("원본 person annotation 개수/정규화 형식 불일치")
        if not np.all(values[:, 0] == pid) or np.any(values[:, 1:] < 0) or np.any(values[:, 1:] > 1):
            raise RuntimeError("현행 person ID/좌표 범위 불일치")
        error = float(np.max(np.abs(values[:, 1:]-expected[:, 1:]) *
                     np.array([image["width"], image["height"], image["width"], image["height"]])))
        maximum_error = max(maximum_error, error)
        if error > 1e-4:
            raise RuntimeError("pixel 역변환 오차 허용 범위 초과")
        boxes += len(values)
    if boxes != summary["person_annotations"]:
        raise RuntimeError("총 person 정답 박스 수 불일치")
    pool_info = json.loads((output / "candidate_pool.json").read_text(encoding="utf-8"))
    for name, expected_sha in pool_info["annotation_sha256"].items():
        if digest(args.raw / "annotations" / name) != expected_sha:
            raise RuntimeError("원본 annotation 내용 변경")
    report_rows = []
    for group in GROUPS:
        items = [item for item in selected if item["group"] == group]
        report_rows.append({"selection_group": group, "images": len(items),
             "person_annotations": sum(len(item["people"]) for item in items),
             "median_max_person_bbox_area_ratio": float(np.median([item["max_person_area_ratio"] for item in items])),
             "source_person_id": summary["original_person_id"], "final_person_id": pid})
    args.statistics.parent.mkdir(parents=True, exist_ok=True)
    with args.statistics.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(report_rows[0]))
        writer.writeheader()
        writer.writerows(report_rows)
    summary["review_status"] = "metadata_and_model_screening_complete; representative_visual_review_only"
    summary["representative_visual_samples_reviewed"] = args.visual_samples_reviewed
    save_json(path, summary)
    proof = {"images": args.count, "person_annotations": boxes, "source_bytes_equal_images": source_equal,
             "maximum_bbox_roundtrip_error_pixels": maximum_error, "class_id": pid,
             "representative_visual_samples_reviewed": args.visual_samples_reviewed,
             "all_images_manually_reviewed": False, "statistics": str(args.statistics.resolve())}
    save_json(output / "audit.json", proof)
    print(f"[AUDIT PASSED] {proof}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("metadata", "pool", "collect", "audit"))
    parser.add_argument("--raw", type=Path, default=ROOT / "data/raw/coco2017_person")
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed/coco_person_1000")
    parser.add_argument("--taxonomy", type=Path, default=ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml")
    parser.add_argument("--weight", type=Path, default=ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt")
    parser.add_argument("--teacher", type=Path, default=ROOT / "weights/pretrained/yolo11s.pt")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--download-workers", type=int, default=8)
    parser.add_argument("--device", default="0")
    parser.add_argument("--statistics", type=Path, default=ROOT / "reports/coco_person_selection_statistics.csv")
    parser.add_argument("--visual-samples-reviewed", type=int, default=0)
    parser.add_argument("--exclude-image-ids", type=int, nargs="*", default=[],
                        help="대표 사진 내용 확인 후 보강 대상에서 제외할 COCO image ID")
    args = parser.parse_args()
    {"metadata": lambda: metadata(args.raw.resolve()), "pool": lambda: pool(args),
     "collect": lambda: collect(args), "audit": lambda: audit_selection(args)}[args.stage]()


if __name__ == "__main__":
    main()
