"""사람 전용 증류 5 epoch와 일반 추가 학습을 공정 비교하는 실행기.

실행: python scripts/train_person_distill.py all
       python scripts/train_person_distill.py prepare
       python scripts/train_person_distill.py smoke
       python scripts/train_person_distill.py integration
       python scripts/train_person_distill.py repair-validation
       python scripts/train_person_distill.py train --arm control
       python scripts/train_person_distill.py train --arm person
       python scripts/train_person_distill.py evaluate

원본 데이터/가중치/분할/바탕화면 프로그램은 변경하지 않는다. 기존 mixed Train만
재사용하는 증류 자체의 파일럿이며, 새로운 COCO 학습 이미지 다운로드는 하지 않는다.
두 arm은 같은 현재 epoch22에서 독립적으로 시작한다. 서로의 결과를 이어 학습하지 않음.
교사 비용으로 학습 시간은 달라지지만 학생의 데이터 노출/step/배치/증강 조건은 같다.
checkpoint는 세 도메인 Validation 평균으로만 선택하고 Test 및 캡처는 선택에 쓰지 않음.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import csv
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile
import shutil

os.environ.setdefault("YOLO_AUTOINSTALL", "false")
import cv2
import numpy as np
import torch
import yaml
from ultralytics import YOLO
import ultralytics.engine.trainer as trainer_module
from ultralytics.cfg import get_cfg

import compare_mosaic_strength_v1 as audit
import compare_coco_synthetic_real_v3 as scoring
from person_distillation import PersonDistillationModel, export_student, person_id

ROOT = Path(__file__).resolve().parents[1]
ARMS = ("control", "person")


def resolve(value):
    """설정의 프로젝트 상대 경로만 절대 경로로 바꾼다. 사용자 디렉터리를 추측하지 않음."""
    path = Path(value)
    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def write_json(path, value):
    """이 실행의 출력 폴더에만 JSON 생성/갱신. 원본 경로에는 쓰지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def status(config, stage, **fields):
    """진행 조회용 상태. 무응답 학습을 완료로 오인하지 않도록 단계/시각/실패를 기록."""
    write_json(resolve(config["output"]) / "status.json",
               {"stage": stage, "updated": datetime.now().isoformat(), **fields})


def common_arguments(config):
    """기준 증강/손실 설정을 명시적으로 재사용하고 두 arm의 추가 학습 조건만 함께 변경."""
    previous = yaml.safe_load(resolve(config["baseline_args"]).read_text(encoding="utf-8"))
    keys = ("optimizer", "lrf", "momentum", "weight_decay", "cls_pw", "cos_lr",
            "hsv_h", "hsv_s", "hsv_v", "degrees", "translate", "scale", "shear",
            "perspective", "flipud", "fliplr", "mosaic", "mixup", "cutmix", "copy_paste",
            "box", "cls", "dfl", "bgr")
    values = {key: previous[key] for key in keys}
    values.update(data=str(resolve(config["data"])), epochs=int(config["epochs"]),
                  batch=int(config["batch"]), imgsz=int(config["imgsz"]), seed=int(config["seed"]),
                  lr0=float(config["lr0"]), warmup_epochs=float(config["warmup_epochs"]),
                  warmup_bias_lr=float(config["warmup_bias_lr"]), close_mosaic=int(config["close_mosaic"]),
                  device="0", workers=4, deterministic=True, amp=True, cache=False,
                  save_period=1, plots=False, val=True, pretrained=True, resume=False,
                  patience=int(config["epochs"]), exist_ok=False, verbose=True)
    return values


def input_fingerprint(config):
    """기존 전체 분할/라벨 감사를 재사용해 같은 이미지 목록과 원본 내용을 고정한다."""
    data = yaml.safe_load(resolve(config["data"]).read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in data["names"].items()}
    student, teacher = YOLO(str(resolve(config["initial_weight"]))), YOLO(str(resolve(config["teacher_weight"])))
    if student.names != names:
        raise ValueError("초기 모델과 data.yaml 클래스 불일치")
    captures = {}
    for stem in config["capture_stems"]:
        path = resolve(config["capture_directory"]) / (stem + "_rgb.png")
        captures[str(path)] = audit.digest(path)
    # 실제 이미지 존재·전체 라벨 해시·Train과 세 Validation/Test 사이 중복을 검사한다.
    value = audit.inputs()
    value.update(config=config, common_train_args=common_arguments(config), names=names,
                 student_sha256=audit.digest(resolve(config["initial_weight"])),
                 teacher_sha256=audit.digest(resolve(config["teacher_weight"])),
                 teacher_person_id=person_id(teacher.names), student_person_id=person_id(names),
                 diagnostic_captures_sha256=captures,
                 implementation_sha256={name: audit.digest(ROOT / "scripts" / name)
                                        for name in ("person_distillation.py", "train_person_distill.py")})
    value.pop("mosaic_probabilities")
    value["seed"] = config["seed"]
    return value


def prepare(config):
    """실제 파일 감사 후 계획 저장. 기존 파일럿 입력이 다르면 덮어쓰기/계속 실행하지 않음."""
    output = resolve(config["output"])
    output.mkdir(parents=True, exist_ok=True)
    value = input_fingerprint(config)
    # JSON은 정수 key를 문자열로 바꾸므로 같은 형식으로 정규화해 엄격히 비교한다.
    value = json.loads(json.dumps(value))
    preflight = output / "preflight.json"
    if preflight.exists() and json.loads(preflight.read_text(encoding="utf-8")) != value:
        raise RuntimeError("파일럿 입력/코드가 변경됐습니다. 기존 run을 덮어쓰지 않습니다.")
    write_json(preflight, value)
    status(config, "prepared", train_exposures=value["train_exposures"], train_unique=value["train_unique"])
    print(f"[PREPARED] {value['train_exposures']} exposures / {value['train_unique']} unique", flush=True)


def smoke(config):
    """실제 Train 사진32장의 GPU AMP 역전파 확인. optimizer step/원본 가중치 수정은 없음.

    실제 라벨의 정규화 xywh를 읽고 RGB를 letterbox에 맞춰 좌표도 변환한다.
    사람 GT가 있는 사진을 사용해 사람 mask가 실제로 활성화되는지 확인한다.
    가상 tensor 단위 검사를 실제 데이터 학습 성공으로 간주하지 않는다.
    """
    output = resolve(config["output"])
    if not torch.cuda.is_available():
        raise RuntimeError("GPU가 없으므로 CPU로 몰래 학습하지 않습니다.")
    data = yaml.safe_load(resolve(config["data"]).read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in data["names"].items()}
    pid = person_id(names)
    train = audit.baseline.read_lines(Path(data["train"]))
    size, requested = int(config["imgsz"]), int(config["batch"])
    images, classes, boxes, indices, used = [], [], [], [], []
    for source in train:
        path = Path(source)
        label = audit.label_path(path)
        values = np.array([[float(value) for value in line.split()]
                           for line in label.read_text(encoding="utf-8").splitlines() if line.strip()],
                          dtype=np.float32).reshape(-1, 5)
        if not np.any(values[:, 0] == pid) or source in used:
            continue
        color = cv2.imread(source)
        if color is None:
            raise RuntimeError(f"Train 실제 RGB 읽기 실패: {source}")
        height, width = color.shape[:2]
        gain = min(size / height, size / width)
        rh, rw = round(height * gain), round(width * gain)
        top, left = round((size-rh)/2 - .1), round((size-rw)/2 - .1)
        color = cv2.resize(color, (rw, rh))
        canvas = np.full((size, size, 3), 114, dtype=np.uint8)
        canvas[top:top+rh, left:left+rw] = color
        adjusted = values[:, 1:].copy()
        adjusted *= np.array([width, height, width, height]) * gain
        adjusted[:, :2] += np.array([left, top])
        adjusted /= size
        images.append(canvas[:, :, ::-1].transpose(2, 0, 1).copy())  # SDK/YOLO 원본과 동일 BGR→RGB
        classes.append(values[:, :1])
        boxes.append(adjusted)
        indices.append(np.full(len(values), len(images)-1, dtype=np.float32))
        used.append(source)
        if len(images) == requested:
            break
    if len(images) != requested:
        raise RuntimeError("GPU smoke에 필요한 실제 사람 Train 이미지가 부족함")
    batch = {"img": torch.from_numpy(np.stack(images)).cuda().float()/255,
             "cls": torch.from_numpy(np.concatenate(classes)).cuda(),
             "bboxes": torch.from_numpy(np.concatenate(boxes)).cuda(),
             "batch_idx": torch.from_numpy(np.concatenate(indices)).cuda()}
    student = YOLO(str(resolve(config["initial_weight"]))).model.cuda().float()
    student.args = get_cfg(overrides={**common_arguments(config), "model": str(resolve(config["initial_weight"]))})
    for parameter in student.parameters():
        parameter.requires_grad = True
    PersonDistillationModel.configure(config)
    model = PersonDistillationModel(str(resolve(config["teacher_weight"])), student).cuda().train()
    torch.cuda.reset_peak_memory_stats()
    with torch.autocast("cuda", dtype=torch.float16):
        losses, items = model(batch)
    if not torch.isfinite(losses).all():
        raise RuntimeError("실제 GPU smoke 손실이 유한하지 않음")
    losses.sum().backward()
    stats = {key: float(value) for key, value in model.last_person_stats.items()}
    if stats["active_anchors"] <= 0:
        raise RuntimeError("실제 사람 증류 mask가 활성화되지 않음")
    if any(parameter.grad is not None for parameter in model.teacher_model.parameters()):
        raise RuntimeError("고정해야 하는 교사에 gradient가 생김")
    if not any(parameter.grad is not None and torch.count_nonzero(parameter.grad) > 0
               for parameter in model.student_model.parameters()):
        raise RuntimeError("학생에게 gradient가 전달되지 않음")
    peak = torch.cuda.max_memory_allocated() / 1024**3
    # 교사 없는 일반 PT가 별도 모듈 없이 로드/추론되는지 확인하기 위한 일시 checkpoint.
    model._remove_feature_hooks()
    model.teacher_model = None
    model.criterion = None
    model.cpu().half().eval()
    with tempfile.TemporaryDirectory(prefix="distill_smoke_", dir=output) as temporary:
        source = Path(temporary) / "wrapper.pt"
        torch.save({"ema": model, "model": None, "train_args": vars(student.args)}, source)
        plain = export_student(source, output / "smoke_student.pt")
    loaded = YOLO(str(plain))
    if loaded.names != names or hasattr(loaded.model, "teacher_model"):
        raise RuntimeError("학생 단독 추출 실패")
    prediction = loaded.predict(str(resolve(config["capture_directory"]) / (config["capture_stems"][0] + "_rgb.png")),
                                imgsz=size, device="0", conf=.001, quantize=32, rect=False, verbose=False)
    write_json(output / "smoke.json", {"batch": requested, "imgsz": size, "device": torch.cuda.get_device_name(),
               "teacher_frozen": True, "student_gradient": True, "optimizer_step_performed": False,
               "person_terms": stats, "peak_allocated_GiB": peak, "train_images": used,
               "plain_names": loaded.names, "plain_inference_success": bool(prediction)})
    print(f"[SMOKE] batch{requested}, peak{peak:.2f}GiB, {stats}", flush=True)
    del model, student, loaded, batch, prediction
    torch.cuda.empty_cache()


def on_model_save(trainer):
    """매 epoch EMA에서 학생만 저장. 평가는 custom 래퍼가 아닌 배포 가능한 PT를 사용."""
    source = trainer.wdir / f"epoch{trainer.epoch}.pt"
    target = trainer.save_dir / "plain_weights" / source.name
    export_student(source, target)
    model = trainer.model
    if isinstance(model, PersonDistillationModel):
        values = {key: float(value) for key, value in model.last_person_stats.items()}
        write_json(trainer.save_dir / f"person_terms_epoch{trainer.epoch}.json", values)


def implementation_hashes():
    """검증 성공 뒤 코드가 다시 바뀌면 본 학습을 시작하지 않도록 현재 해시 반환."""
    return {name: audit.digest(ROOT / "scripts" / name)
            for name in ("person_distillation.py", "train_person_distill.py")}


def integration(config):
    """실제 Train 한 배치 → 전체 Validation → EMA 저장 → 재로드의 회귀 검사.

    이전 GPU smoke는 역전파만 확인해 Validator의 scalar 누적 오류를 놓쳤다.
    이번에는 실제 공식 학습기를 끝까지 실행한다. 검사에서 학습된 가중치는
    본 실험의 초기값으로 쓰지 않고 전용 폴더에만 남긴다. 원본 라벨 변경 없음.
    """
    output = resolve(config["output"])
    name = "integration_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    args = common_arguments(config)
    # 설치된 API의 integer fraction=32는 Train 32장을 선택한다.
    # get_split_fraction은 단일 fraction 값에 대해 val/test를 전체로 유지한다.
    args.update(project=str(output), name=name, epochs=1, patience=1,
                fraction=int(config["batch"]), close_mosaic=0,
                distill_model=str(resolve(config["teacher_weight"])), dis=1.0)
    status(config, "integration_validation", run=name)
    model = YOLO(str(resolve(config["initial_weight"])))
    model.add_callback("on_model_save", on_model_save)
    original = trainer_module.DistillationModel
    try:
        PersonDistillationModel.configure(config)
        trainer_module.DistillationModel = PersonDistillationModel
        model.train(**args)
    finally:
        trainer_module.DistillationModel = original
    trainer = model.trainer
    if len(trainer.train_loader.dataset) != int(config["batch"]):
        raise RuntimeError("회귀 검사의 실제 Train 장수가 한 배치와 다름")
    data = yaml.safe_load(resolve(config["data"]).read_text(encoding="utf-8"))
    expected_val = len(scoring.lines(Path(data["val"])))
    if len(trainer.validator.dataloader.dataset) != expected_val:
        raise RuntimeError("회귀 검사에서 전체 Validation을 사용하지 않았음")
    plain = output / name / "plain_weights/epoch0.pt"
    loaded = YOLO(str(plain))
    if hasattr(loaded.model, "teacher_model"):
        raise RuntimeError("저장된 PT에 교사가 남음")
    capture = resolve(config["capture_directory"]) / (config["capture_stems"][0] + "_rgb.png")
    loaded.predict(str(capture), device="0", imgsz=config["imgsz"], verbose=False)
    proof = {"run": name, "train_images": len(trainer.train_loader.dataset),
             "validation_images": expected_val, "epoch_validation_and_save_passed": True,
             "plain_student_reload_passed": True,
             "implementation_sha256": implementation_hashes()}
    write_json(output / "integration.json", proof)
    status(config, "integration_passed", **proof)
    print(f"[INTEGRATION PASSED] {proof}", flush=True)


def repair_validation(config):
    """검증 형태 오류 재시도만 허용. 대조군/데이터/학습 조건을 바꾸는 우회는 금지.

    원래 감사 기록과 지금 입력을 비교해 구현 코드 해시만 달라야 한다.
    실패 person 폴더를 정확히 한 곳으로 이동해 보존하고 기존 완료 대조군은
    이동/덮어쓰기하지 않는다. 초기 모델은 다시 epoch22를 사용한다.
    """
    output = resolve(config["output"])
    # 폴더 이동 대상이 작업 영역의 runs 하위인지 절대 경로로 먼저 검증한다.
    relative = output.relative_to((ROOT / "runs").resolve())
    if not relative.parts:
        raise ValueError("runs 루트 자체는 복구 대상이 아님")
    old = json.loads((output / "preflight.json").read_text(encoding="utf-8"))
    actual = json.loads(json.dumps(input_fingerprint(config)))
    old_inputs, new_inputs = deepcopy(old), deepcopy(actual)
    old_inputs.pop("implementation_sha256")
    new_inputs.pop("implementation_sha256")
    if old_inputs != new_inputs:
        raise RuntimeError("데이터/초기 모델/교사/학습 조건 변경: 기존 대조군 재사용 불가")
    proof = json.loads((output / "integration.json").read_text(encoding="utf-8"))
    if proof["implementation_sha256"] != actual["implementation_sha256"]:
        raise RuntimeError("검증 회귀 검사 후 코드가 변경됨")
    if not proof["epoch_validation_and_save_passed"] or not proof["plain_student_reload_passed"]:
        raise RuntimeError("실제 검증/저장 회귀 검사가 완료되지 않음")
    failed = (output / "person").resolve()
    if failed.parent != output or failed.is_symlink() or not failed.is_dir():
        raise RuntimeError("실패 person 폴더의 정확한 경로 확인 실패")
    if any((failed / "weights").glob("*.pt")) or (failed / "plain_weights").exists():
        raise RuntimeError("이미 저장된 증류 checkpoint가 있으므로 실패 첫 epoch 복구로 취급하지 않음")
    checkpoints = [output / "control/plain_weights" / f"epoch{i}.pt" for i in range(config["epochs"])]
    if not all(path.is_file() for path in checkpoints):
        raise RuntimeError("대조군의 모든 epoch checkpoint가 필요함")
    with (output / "control/results.csv").open(encoding="utf-8-sig", newline="") as stream:
        if len(list(csv.DictReader(stream))) != config["epochs"]:
            raise RuntimeError("대조군이 전체 epoch를 완료하지 않음")
    saved_args = yaml.safe_load((output / "control/args.yaml").read_text(encoding="utf-8"))
    if any(saved_args[key] != value for key, value in actual["common_train_args"].items()):
        raise RuntimeError("저장된 대조군 학습 조건과 현재 조건 불일치")
    archive = output / ("failed_validation_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    archive.mkdir()
    shutil.copy2(output / "preflight.json", archive / "preflight.json")
    shutil.copy2(output / "status.json", archive / "status_before_repair.json")
    failed.rename(archive / "person")
    write_json(archive / "repair.json", {"reason": "validation dis_loss scalar/[1] shape mismatch",
               "old_implementation_sha256": old["implementation_sha256"],
               "new_implementation_sha256": actual["implementation_sha256"],
               "control_reused_sha256": {str(path): audit.digest(path) for path in checkpoints},
               "data_and_training_conditions_unchanged": True, "integration": proof})
    write_json(output / "preflight.json", actual)
    status(config, "ready_to_retry_person", archive=str(archive), control_reused=True)
    print(f"[REPAIR READY] preserved failed run: {archive}; control unchanged", flush=True)


def train(config, arm):
    """같은 epoch22 독립 로드. COCO→현재 모델→추가5epoch의 경로를 명시한다."""
    output = resolve(config["output"])
    actual = json.loads(json.dumps(input_fingerprint(config)))
    if actual != json.loads((output / "preflight.json").read_text(encoding="utf-8")):
        raise RuntimeError("학습 직전 입력/코드 해시가 변경됨")
    if not (output / "smoke.json").is_file():
        raise RuntimeError("GPU smoke를 먼저 실행하세요")
    if arm == "person":
        proof = json.loads((output / "integration.json").read_text(encoding="utf-8"))
        if proof["implementation_sha256"] != implementation_hashes():
            raise RuntimeError("실제 학습→검증→저장 회귀 검사를 먼저 실행하세요")
    if (output / arm).exists():
        raise FileExistsError(f"기존 arm을 덮어쓰지 않음: {output / arm}")
    arguments = common_arguments(config)
    arguments.update(project=str(output), name=arm,
                     distill_model=str(resolve(config["teacher_weight"])) if arm == "person" else None, dis=1.0)
    status(config, f"training_{arm}", epochs=arguments["epochs"], device="GPU0")
    model = YOLO(str(resolve(config["initial_weight"])))
    model.add_callback("on_model_save", on_model_save)
    # 공식 학습기가 생성할 래퍼 클래스만 현재 프로세스 안에서 바꾼다. site-packages는 수정하지 않음.
    original = trainer_module.DistillationModel
    try:
        if arm == "person":
            PersonDistillationModel.configure(config)
            trainer_module.DistillationModel = PersonDistillationModel
        print(f"[TRAIN] {arm}: {arguments}", flush=True)
        model.train(**arguments)
    finally:
        trainer_module.DistillationModel = original
    del model
    torch.cuda.empty_cache()
    status(config, f"trained_{arm}")


def evaluate(config):
    """세 Validation 평균으로 checkpoint 선택 → 고정 Test 1회 → 5장 캡처의 응답 비교."""
    output = resolve(config["output"])
    domains = {"aihub": resolve(config["data"]), "addverb": scoring.ADDVERB_VAL,
               "loco": scoring.LOCO / "data.yaml"}
    summaries = {}
    for arm in ARMS:
        status(config, f"evaluating_{arm}")
        validation = []
        for epoch in range(int(config["epochs"])):
            weight = output / arm / "plain_weights" / f"epoch{epoch}.pt"
            row = {"epoch": epoch+1, "weight": str(weight), "domains": {}}
            for domain, data in domains.items():
                result_path = output / arm / f"val_epoch{epoch}_{domain}.json"
                if result_path.exists():
                    result = json.loads(result_path.read_text(encoding="utf-8"))
                else:
                    scoring.RUNS = output / arm / f"val_epoch{epoch}_{domain}"
                    result = scoring.score(weight, data, "val")
                    write_json(result_path, result)
                row["domains"][domain] = result
            row["mean_map50"] = sum(v["overall"]["map50"] for v in row["domains"].values())/3
            validation.append(row)
        selected = max(validation, key=lambda row: row["mean_map50"])
        write_json(output / arm / "validation_selection.json", {"epochs": validation, "selected": selected})
        result = {"selected": selected, "test": {}, "diagnostic_captures": []}
        for domain, data in (("aihub", resolve(config["data"])), ("addverb", scoring.ADDVERB_TEST),
                             ("loco", scoring.LOCO / "data.yaml")):
            result_path = output / arm / f"test_{domain}.json"
            if result_path.exists():
                score = json.loads(result_path.read_text(encoding="utf-8"))
            else:
                scoring.RUNS = output / arm / f"test_{domain}"
                score = scoring.score(Path(selected["weight"]), data, "test")
                write_json(result_path, score)
            result["test"][domain] = score
        model = YOLO(selected["weight"])
        pid = person_id(model.names)
        for stem in config["capture_stems"]:
            path = resolve(config["capture_directory"]) / (stem + "_rgb.png")
            prediction = model.predict(str(path), imgsz=config["imgsz"], rect=False, device="0",
                                       conf=.001, iou=.7, max_det=300, quantize=32,
                                       augment=False, verbose=False)[0]
            rows = prediction.boxes.cpu().numpy().data
            people = [{"confidence": float(row[4]), "box_xyxy": [float(v) for v in row[:4]]}
                      for row in rows if int(row[5]) == pid]
            result["diagnostic_captures"].append({"image": stem, "people": people})
        write_json(output / arm / "summary.json", result)
        summaries[arm] = result
        del model
        torch.cuda.empty_cache()
    write_json(output / "comparison.json", summaries)
    status(config, "complete", result=str(output / "comparison.json"),
           limitation="1 seed/추가5epoch 파일럿. 기존 Test 반복 사용, 캡처5장은 독립 정확도 평가셋이 아님.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "smoke", "integration", "repair-validation", "train", "evaluate", "all"))
    parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/person_distill_pilot_v1.yaml")
    args = parser.parse_args()
    if args.stage == "train" and args.arm is None:
        parser.error("train에는 --arm 필요")
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    try:
        if args.stage in ("prepare", "all"):
            prepare(config)
        if args.stage in ("smoke", "all"):
            smoke(config)
        if args.stage in ("integration", "all"):
            integration(config)
        if args.stage == "repair-validation":
            repair_validation(config)
        if args.stage == "train":
            train(config, args.arm)
        if args.stage == "all":
            for arm in ARMS:
                train(config, arm)
        if args.stage in ("evaluate", "all"):
            evaluate(config)
    except Exception as exc:
        status(config, "failed", error=str(exc))
        raise


if __name__ == "__main__":
    main()
