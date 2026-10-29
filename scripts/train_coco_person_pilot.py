"""COCO 사람 실사 보강 효과를 동일 학습량의 일반 추가 학습과 비교한다.

prepare → 부분 사람 대표 박스 확인 → integration → train/evaluate 순서다.
두 arm은 현재 epoch22를 독립 로드한다. 원본/기존 분할/배포 프로그램은 수정하지
않는다. 통제군은 기존 Train+기존 사진 1,000회 재노출, 보강군은 기존 Train+
COCO 1,000장이다. 원래 Train 항목을 모두 유지하면서 epoch당 batch 수를 같게
만들어 단순 추가 계산량 효과를 분리한다. 증류/새 pseudo-label은 사용하지 않는다.

부분 사람의 전수 라벨 정책이 완전히 일치한다는 보장은 없다. 이 파일럿은
기존 GT를 고정하고 COCO 공식 person GT도 보존한다. 작거나 가렸다는 이유로
삭제하거나 보이지 않는 몸을 새로 추정하지 않는다. 자세한 한계는 preflight에 기록.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import random
import shutil

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
import cv2
import numpy as np
import torch
import yaml
from ultralytics import YOLO
from ultralytics.models.yolo.detect import DetectionTrainer

import compare_mosaic_strength_v1 as audit
import compare_coco_synthetic_real_v3 as scoring
from train_person_distill import common_arguments, resolve, write_json, status
from select_coco_person import box_labels

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("control", "coco")


def fixed_text(path, content):
    """새 실험 목록/config만 작성. 기존 내용이 다르면 덮어쓰지 않고 중단한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_text(encoding="utf-8") != content:
            raise RuntimeError(f"기존 실험 입력과 불일치: {path}")
    else:
        path.write_text(content, encoding="utf-8")


def matched_lists(original, extra, seed):
    """기존 항목을 양쪽 모두 유지하고 길이만 맞춘다. 동일 사진 중복은 재노출이다.

보강군에 원본을 덜 주는 방식은 '새 사람 사진 효과'와 '기존 사진 제거 효과'를
섞는다. 대신 대조군에 기존 노출 목록에서 1,000회를 복원 추출해 붙인다.
출처별 분포는 기존 노출 비율에 따른 확률 표본이며 정확한 비율 고정은 아니다.
"""
    return {"control": original + random.Random(seed).choices(original, k=len(extra)),
            "coco": original + extra}


def values(path):
    """실제 YOLO 라벨을 읽는다. 빈 라벨은 기존 음성 이미지로 유지한다."""
    rows = [[float(v) for v in line.split()] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if any(len(row) != 5 for row in rows):
        raise ValueError(f"YOLO 라벨은 class/x/y/w/h 5개 열이어야 함: {path}")
    array = np.asarray(rows, dtype=float).reshape(-1, 5)
    if not np.isfinite(array).all() or np.any(array[:, 1:] < 0) or np.any(array[:, 1:] > 1):
        raise ValueError(f"라벨 좌표 범위/유한성 오류: {path}")
    if np.any(array[:, 0] != array[:, 0].astype(int)) or np.any(array[:, 0] < 0) or np.any(array[:, 0] >= 5):
        raise ValueError(f"현행5클래스 ID 오류: {path}")
    return array


def fingerprint(config):
    """기존 실사/합성 분할과 새 COCO 원본 대응을 실제 파일로 재검사한다."""
    proof = audit.inputs()
    subset = resolve(config["subset"])
    summary = json.loads((subset / "selection.json").read_text(encoding="utf-8"))
    data = yaml.safe_load(resolve(config["data"]).read_text(encoding="utf-8"))
    names = {int(k): v for k, v in data["names"].items()}
    if summary["names"] != {str(k): v for k, v in names.items()} or len(summary["selected"]) != 1000:
        raise ValueError("COCO 선별본 크기/현재 클래스 불일치")
    if YOLO(str(resolve(config["initial_weight"]))).names != names:
        raise ValueError("초기 가중치 클래스 불일치")
    coco_label_hash = hashlib.sha256()
    for item in summary["selected"]:
        image, label = Path(item["image_path"]), Path(item["label_path"])
        image.relative_to(subset / "images")
        label.relative_to(subset / "labels")
        decoded = cv2.imread(str(image))
        if decoded is None or decoded.shape[:2] != (item["image"]["height"], item["image"]["width"]):
            raise ValueError("COCO 이미지 디코딩/크기 오류")
        if audit.digest(image) != item["sha256"] or audit.digest(Path(item["raw_path"])) != item["sha256"]:
            raise ValueError("선별 이미지 원본 대응 변경")
        current = values(label)
        expected = np.asarray(box_labels(item["people"], item["image"]["width"], item["image"]["height"], summary["final_person_id"]))
        if current.shape != expected.shape or not np.allclose(current, expected, rtol=0, atol=5.1e-9):
            raise ValueError("COCO 공식 GT 변환 변경")
        coco_label_hash.update(str(label).encode())
        coco_label_hash.update(label.read_bytes())
    proof.update(config=config, coco_labels_sha256=coco_label_hash.hexdigest(),
                 selection_sha256=audit.digest(subset / "selection.json"),
                 initial_sha256=audit.digest(resolve(config["initial_weight"])),
                 baseline_args_sha256=audit.digest(resolve(config["baseline_args"])),
                 implementation_sha256=audit.digest(Path(__file__)),
                 train_arguments=common_arguments(config),
                 diagnostic_captures_sha256={stem: audit.digest(resolve(config["capture_directory"]) / (stem+"_rgb.png"))
                                            for stem in config["capture_stems"]})
    proof.pop("mosaic_probabilities")
    return json.loads(json.dumps(proof))


def preview(config, train, selected):
    """기존3출처와 COCO의 화면 경계에 걸친 person GT를 같은 모음에 표시한다.

경계 접촉은 부분/가림 확정 판정이 아니라 내용 확인용 후보 조건이다.
소형/가림 객체 전체 정책 검증이 아닌 대표 박스 확인임을 파일명/기록에 명시한다.
"""
    picked = {}
    for source in train + [item["image_path"] for item in selected]:
        group = "coco" if "coco_person_1000" in source else audit.kind(source)
        if group == "synthetic" or len(picked.get(group, [])) >= 3:
            continue
        array = values(audit.label_path(Path(source)))
        people = array[array[:, 0] == 4]
        if not any(w*h > .06 and (x-w/2 < .02 or y-h/2 < .02 or x+w/2 > .98 or y+h/2 > .98)
                   for _, x, y, w, h in people):
            continue
        if source not in picked.get(group, []):
            picked.setdefault(group, []).append(source)
    records = [(group, path) for group in ("addverb", "aihub", "loco", "coco") for path in picked.get(group, [])]
    sheet = np.full((math.ceil(len(records)/3)*250, 3*400, 3), 245, dtype=np.uint8)
    for index, (group, source) in enumerate(records):
        color = cv2.imread(source)
        height, width = color.shape[:2]
        # 현재 클래스 순서 확인은 fingerprint에서 먼저 수행한다.
        # 이 모음에는 person 박스만 표시해 다른 객체와 혼동하지 않는다.
        for cid, x, y, w, h in values(audit.label_path(Path(source))):
            if int(cid) == 4:
                cv2.rectangle(color, (round((x-w/2)*width), round((y-h/2)*height)),
                              (round((x+w/2)*width), round((y+h/2)*height)), (0,220,0), 2)
        gain = min(396/width, 216/height)
        color = cv2.resize(color, (round(width*gain), round(height*gain)))
        row, col = divmod(index, 3)
        sheet[row*250+26:row*250+26+color.shape[0], col*400:col*400+color.shape[1]] = color
        cv2.putText(sheet, group + " / " + Path(source).stem[:28], (col*400+4, row*250+19),
                    cv2.FONT_HERSHEY_SIMPLEX, .4, (20,20,20), 1)
    output = resolve(config["output"])
    if not cv2.imwrite(str(output / "partial_person_policy_preview.jpg"), sheet):
        raise RuntimeError("대표 박스 모음 저장 실패")
    write_json(output / "partial_person_policy_preview.json", records)


def prepare(config):
    """신규 출력에만 목록 작성. 평가 분할 유지 및 새 사진의 정확 중복을 확인한다."""
    output, folder = resolve(config["output"]), resolve(config["dataset_output"])
    output.mkdir(parents=True, exist_ok=True)
    actual = fingerprint(config)
    data = yaml.safe_load(resolve(config["data"]).read_text(encoding="utf-8"))
    original = scoring.lines(Path(data["train"]))
    selected = json.loads((resolve(config["subset"]) / "selection.json").read_text(encoding="utf-8"))["selected"]
    extra = [item["image_path"] for item in selected]
    prior = {}
    for spec, keys in ((resolve(config["data"]), ("train", "val", "test")),
                       (scoring.ADDVERB_VAL, ("val",)), (scoring.ADDVERB_TEST, ("test",)),
                       (scoring.LOCO / "data.yaml", ("val", "test"))):
        row = yaml.safe_load(spec.read_text(encoding="utf-8"))
        for key in keys:
            listing = Path(row[key])
            if not listing.is_absolute():
                listing = Path(row["path"]) / listing
            prior.update({audit.normalized(p): Path(p) for p in scoring.lines(listing)})
    with ThreadPoolExecutor(max_workers=8) as workers:
        hashes = set(workers.map(audit.digest, prior.values()))
    if any(item["sha256"] in hashes for item in selected):
        raise ValueError("새 COCO 이미지가 기존 학습/평가 사진과 정확 중복")
    lists = matched_lists(original, extra, config["seed"])
    plan = {"base_exposures": len(original), "base_unique": len(set(original)),
            "coco_unique": len(extra), "exposures_per_arm_epoch": len(lists["control"]),
            "batches_per_arm_epoch": math.ceil(len(lists["control"])/config["batch"]),
            "planned_minibatches_per_arm": config["epochs"]*math.ceil(len(lists["control"])/config["batch"]),
            "existing_images_content_checked": len(prior), "coco_exact_overlap": 0,
            "label_policy": "기존 GT와 COCO 공식 GT를 고정. 작음/가림만으로 삭제하지 않음. 부분 객체 전수 일관성 확정 아님.",
            "arms": {}}
    label_cache = {p: values(audit.label_path(Path(p))) for p in set(original+extra)}
    for arm, paths in lists.items():
        listing, yaml_path = folder / arm / "train.txt", folder / arm / "data.yaml"
        fixed_text(listing, "\n".join(paths)+"\n")
        row = {**data, "path": str(yaml_path.parent), "train": str(listing)}
        fixed_text(yaml_path, yaml.safe_dump(row, allow_unicode=True, sort_keys=False))
        counts = Counter(int(cid) for p in paths for cid in label_cache[p][:, 0])
        plan["arms"][arm] = {"data": str(yaml_path), "train_sha256": audit.digest(listing),
            "yaml_sha256": audit.digest(yaml_path), "unique_images": len(set(paths)),
            "annotations_per_epoch": {data["names"][cid]: counts[cid] for cid in sorted(data["names"])}}
    actual["plan"] = plan
    preflight = output / "preflight.json"
    if preflight.exists() and json.loads(preflight.read_text(encoding="utf-8")) != actual:
        raise RuntimeError("실험 입력 변경; 기존 기록을 덮어쓰지 않음")
    write_json(preflight, actual)
    preview(config, original, selected)
    status(config, "prepared", **plan)
    print("[PREPARED] " + json.dumps(plan, ensure_ascii=False), flush=True)


def check_inputs(config):
    """학습 직전 원본/새 정답/구현/독립 초기 모델 및 두 arm 목록을 다시 확인한다."""
    expected = json.loads((resolve(config["output"]) / "preflight.json").read_text(encoding="utf-8"))
    plan = expected.pop("plan")
    if fingerprint(config) != expected:
        raise RuntimeError("준비 후 데이터/가중치/구현이 변경됨")
    for arm in plan["arms"].values():
        data = Path(arm["data"])
        if audit.digest(data) != arm["yaml_sha256"]:
            raise RuntimeError("실험 YAML 변경")
        if audit.digest(Path(yaml.safe_load(data.read_text(encoding="utf-8"))["train"])) != arm["train_sha256"]:
            raise RuntimeError("실험 Train 목록 변경")
    return plan


class CountedTrainer(DetectionTrainer):
    """공식 학습기는 그대로 사용하고 실제 batch 수와 성공한 optimizer update를 기록.

AMP overflow로 scaler가 optimizer를 건너뛰면 성공 update로 세지 않는다.
모델/설치된 라이브러리는 수정하지 않으며 조용한 OOM batch 축소도 허용하지 않는다.
"""
    expected_images = 0
    expected_batch = 32
    initial_scale = 1024.0

    def _setup_train(self):
        super()._setup_train()
        if len(self.train_loader.dataset) != self.expected_images or self.batch_size != self.expected_batch:
            raise RuntimeError("실제 학습 이미지 수/batch가 비교 계획과 다름")
        if self.device.type != "cuda":
            raise RuntimeError("GPU 대신 CPU로 대체 학습하지 않음")
        # 첫 단일 배치 검사에서 기본 scale65536의 optimizer 갱신이 생략됐다.
        # 정밀도를 FP32로 바꾸거나 GPU를 끄는 대신 동일한 낮은 시작 scale을
        # 두 arm에 명시 적용한다. gradient를 나눠 복원하므로 lr 변경이 아니다.
        self.scaler = torch.amp.GradScaler("cuda", init_scale=self.initial_scale, enabled=bool(self.amp))
        self.successful_updates = 0
        self.attempted_updates = 0
        self.observed_batches = 0
        self.optimizer.register_step_post_hook(self._count_update)
        self.callbacks["on_train_batch_end"].append(self._count_batch)

    def _count_update(self, optimizer, args, kwargs):
        self.successful_updates += 1

    def _count_batch(self, trainer):
        self.observed_batches += 1
        if self.batch_size != self.expected_batch:
            raise RuntimeError("학습 도중 batch 축소로 공정 조건 변경")

    def optimizer_step(self):
        self.attempted_updates += 1
        super().optimizer_step()


def training(config, arm, integration=False):
    """모든 arm을 초기 epoch22에서 새 optimizer로 시작. 이어받기/resume은 하지 않는다."""
    plan = check_inputs(config)
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU를 사용할 수 없음")
    output = resolve(config["output"])
    if not integration:
        proof = json.loads((output / "integration.json").read_text(encoding="utf-8"))
        if proof["implementation_sha256"] != audit.digest(Path(__file__)) or not proof["passed"]:
            raise RuntimeError("실제 학습→검증→저장 통합 검사를 먼저 통과해야 함")
        if not (output / "policy_review.json").is_file():
            raise RuntimeError("부분 사람 대표 박스 확인 기록이 필요함")
    name = "integration" if integration else arm
    if (output / name).exists():
        raise FileExistsError("기존 학습 결과 덮어쓰기 금지")
    arguments = common_arguments(config)
    arguments.update(data=plan["arms"][arm]["data"], project=str(output), name=name, distill_model=None)
    expected = plan["exposures_per_arm_epoch"]
    if integration:
        data = yaml.safe_load(Path(arguments["data"]).read_text(encoding="utf-8"))
        paths = scoring.lines(Path(data["train"]))
        existing = [p for p in paths if "coco_person_1000" not in p]
        coco = [p for p in paths if "coco_person_1000" in p]
        smoke = list(dict.fromkeys(existing))[:16] + coco[:16]
        folder = resolve(config["dataset_output"]) / "integration"
        fixed_text(folder / "train.txt", "\n".join(smoke)+"\n")
        data["train"] = str(folder / "train.txt")
        fixed_text(folder / "data.yaml", yaml.safe_dump(data, allow_unicode=True, sort_keys=False))
        # 검사도 실제 optimizer update가 있어야 하므로 단일 batch 검사만 nbs32.
        # 정식 두 arm에서는 기존 nbs64 및 5epoch 조건을 그대로 유지한다.
        arguments.update(data=str(folder / "data.yaml"), epochs=1, patience=1, close_mosaic=0,
                         nbs=config["batch"], warmup_epochs=0.0)
        expected = len(smoke)
    CountedTrainer.expected_images, CountedTrainer.expected_batch = expected, config["batch"]
    CountedTrainer.initial_scale = float(config["amp_initial_scale"])
    def saved(trainer):
        source = trainer.wdir / f"epoch{trainer.epoch}.pt"
        destination = trainer.save_dir / "plain_weights" / source.name
        destination.parent.mkdir(exist_ok=True)
        shutil.copy2(source, destination)  # 이미 일반 DetectionModel인 checkpoint. 증류 래퍼 없음.
        status(config, "integration_running" if integration else f"training_{arm}",
               epoch=trainer.epoch+1, epochs=trainer.epochs, minibatches=trainer.observed_batches,
               successful_updates=trainer.successful_updates, attempted_updates=trainer.attempted_updates)
    status(config, f"training_{name}", epochs=arguments["epochs"], device=torch.cuda.get_device_name())
    model = YOLO(str(resolve(config["initial_weight"])))
    model.add_callback("on_model_save", saved)
    model.train(trainer=CountedTrainer, **arguments)
    trainer = model.trainer
    record = {"observed_minibatches": trainer.observed_batches, "successful_updates": trainer.successful_updates,
              "attempted_updates": trainer.attempted_updates, "actual_batch": trainer.batch_size,
              "actual_train_images": len(trainer.train_loader.dataset), "initial_weight": config["initial_weight"],
              "initial_amp_scale": config["amp_initial_scale"], "final_amp_scale": float(trainer.scaler.get_scale()),
              "skipped_amp_updates": trainer.attempted_updates-trainer.successful_updates,
              "initial_sha256": audit.digest(resolve(config["initial_weight"]))}
    write_json(output / name / "step_audit.json", record)
    expected_batches = math.ceil(expected/config["batch"])*arguments["epochs"]
    if record["observed_minibatches"] != expected_batches or record["successful_updates"] <= 0:
        raise RuntimeError("예정한 학습 batch/update가 완료되지 않음")
    if integration:
        weight = output / name / "plain_weights/epoch0.pt"
        loaded = YOLO(str(weight))
        loaded.predict(smoke[-1], imgsz=config["imgsz"], device="0", verbose=False)
        write_json(output / "integration.json", {"passed": True, "implementation_sha256": audit.digest(Path(__file__)),
            "train_images": expected, "validation_images": len(trainer.validator.dataloader.dataset),
            "reload_inference_passed": True, **record})
    status(config, "integration_passed" if integration else f"trained_{arm}", **record)
    del model
    torch.cuda.empty_cache()


def evaluate(config):
    """세 Validation 평균으로만 각각 선택한 후 고정 Test 및 진단5장을 비교한다."""
    output = resolve(config["output"])
    steps = {arm: json.loads((output / arm / "step_audit.json").read_text(encoding="utf-8")) for arm in ARMS}
    equal_batches = steps["control"]["observed_minibatches"] == steps["coco"]["observed_minibatches"]
    equal_updates = steps["control"]["successful_updates"] == steps["coco"]["successful_updates"]
    if not equal_batches:
        raise RuntimeError("두 조건의 실제 학습 batch 수가 다름")
    domains = {"aihub": resolve(config["data"]), "addverb": scoring.ADDVERB_VAL, "loco": scoring.LOCO / "data.yaml"}
    results = {}
    for arm in ("original", *ARMS):
        status(config, f"evaluating_{arm}")
        weights = [resolve(config["initial_weight"])] if arm == "original" else [output / arm / "plain_weights" / f"epoch{i}.pt" for i in range(config["epochs"])]
        validation = []
        def score_cached(weight, data, split, name):
            path = output / "evaluation" / name / "metrics.json"
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
            scoring.RUNS = path.parent
            result = scoring.score(weight, data, split)
            write_json(path, result)
            return result
        for index, weight in enumerate(weights):
            row = {"epoch": None if arm == "original" else index+1, "weight": str(weight), "domains": {}}
            for domain, data in domains.items():
                row["domains"][domain] = score_cached(weight, data, "val", f"{arm}_epoch{index}_{domain}_val")
            row["mean_map50"] = sum(v["overall"]["map50"] for v in row["domains"].values())/3
            validation.append(row)
        selected = max(validation, key=lambda row: row["mean_map50"])
        write_json(output / arm / "validation_selection.json", {"epochs": validation, "selected": selected})
        result = {"selected": selected, "test": {}, "diagnostic_captures": []}
        for domain, data in (("aihub", resolve(config["data"])), ("addverb", scoring.ADDVERB_TEST), ("loco", scoring.LOCO / "data.yaml")):
            result["test"][domain] = score_cached(Path(selected["weight"]), data, "test", f"{arm}_{domain}_test")
        model = YOLO(selected["weight"])
        pid = next(k for k, name in model.names.items() if name == "person")
        for stem in config["capture_stems"]:
            path = resolve(config["capture_directory"]) / (stem+"_rgb.png")
            prediction = model.predict(str(path), imgsz=config["imgsz"], device="0", rect=False,
                conf=.001, iou=.7, max_det=300, quantize=32, augment=False, verbose=False)[0]
            rows = prediction.boxes.cpu().data.tolist()
            people = [{"confidence": row[4], "box_xyxy": row[:4]} for row in rows if int(row[5]) == pid]
            result["diagnostic_captures"].append({"image": stem, "people": people,
                "detections_at_0_25": sum(v["confidence"] >= .25 for v in people)})
            canvas = cv2.imread(str(path))
            for person in people:
                if person["confidence"] < .25:
                    continue
                x1,y1,x2,y2 = [round(v) for v in person["box_xyxy"]]
                cv2.rectangle(canvas, (x1,y1), (x2,y2), (0,220,0), 2)
                cv2.putText(canvas, f"person {person['confidence']:.3f}", (x1,max(18,y1-4)), cv2.FONT_HERSHEY_SIMPLEX,.6,(0,220,0),2)
            target = output / arm / "capture_predictions" / (stem+".jpg")
            target.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(target), canvas):
                raise RuntimeError("진단 박스 이미지 저장 실패")
        results[arm] = result
        write_json(output / arm / "summary.json", result)
        del model
        torch.cuda.empty_cache()
    proof = {"equal_minibatches": equal_batches, "equal_successful_optimizer_updates": equal_updates, "step_audits": steps,
             "limitation": "1 seed/추가5epoch 파일럿, 반복 사용 Test, 진단5장은 독립 정확도 평가셋 아님. AMP 성공 update 차이가 있으면 엄밀한 동일 update 비교 아님.",
             "results": results}
    write_json(output / "comparison.json", proof)
    rows = [{"arm": arm, "domain": domain, "class": name, "selected_epoch": result["selected"]["epoch"], **metrics}
            for arm, result in results.items() for domain, test in result["test"].items()
            for name, metrics in {"all": test["overall"], **test["classes"]}.items()]
    with (ROOT / "reports/coco_person_pilot_v1_metrics.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    status(config, "complete", comparison=str(output / "comparison.json"), equal_successful_updates=equal_updates)
    print("[COMPLETE] " + str(output / "comparison.json"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "integration", "train", "evaluate", "run"))
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/coco_person_pilot_v1.yaml")
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    try:
        if args.stage == "prepare": prepare(config)
        elif args.stage == "integration": training(config, "coco", integration=True)
        elif args.stage == "train":
            if args.arm is None: parser.error("train에는 --arm 필요")
            training(config, args.arm)
        elif args.stage == "evaluate": evaluate(config)
        else:
            for arm in ARMS: training(config, arm)
            evaluate(config)
    except Exception as exc:
        status(config, "failed", error=str(exc))
        raise


if __name__ == "__main__":
    main()
