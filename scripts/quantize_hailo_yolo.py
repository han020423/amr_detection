"""기존 5-class YOLO11s를 실사 Train으로 calibration하고 Hailo INT8로 만든다.

calibration은 모델을 재학습하는 과정이 아니라 활성값의 수치 범위를 측정하는
과정이다. 따라서 원본 라벨을 수정하지 않고, 기존 Train의 실사만 선택한다.
기존 replay 경로, Addverb 색상 파생본의 같은 이름 계보, 같은 이미지 파일을
중복 선별하지 않으며 고정 Validation/Test와 겹치는 입력도 배제한다.

메모리가 제한된 WSL에서 float32 1024장을 한꺼번에 보관하지 않도록 uint8
NHWC npy와 스트리밍 TF Dataset을 쓴다. 실제 모델 스크립트에 /255 정규화를
넣어 calibration·추론 모두 0..255 RGB를 받도록 한다. GPU calibration과
bias correction은 Saitama(PyTorch), SDK TF 보조 처리는 CPU로 분리한다.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import time

if __package__:
    from .prepare_hailo_yolo import class_names, digest, local_path
else:
    from prepare_hailo_yolo import class_names, digest, local_path


def label_path(image: Path) -> Path:
    """실제 정제본 구조에서 마지막 images 폴더만 labels로 바꾼다."""
    parts = list(image.parts)
    index = len(parts) - 1 - parts[::-1].index("images")
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def domain(image: Path) -> str:
    """AI-Hub 일부가 Addverb 통합 폴더 안에 있어 파일의 시퀀스도 확인한다."""
    text = str(image).lower()
    if "isaac_sdg" in text:
        return "synthetic"
    if "loco" in text:
        return "loco"
    if "aihub" in text or re.search(r"_s_i_\d+_frame_\d+", image.stem.lower()):
        return "aihub"
    if "addverb" in text or "warehouse" in text:
        return "addverb"
    raise ValueError(f"실제 출처를 확인할 수 없는 경로: {image}")


def identity(image: Path, loco_rows: dict) -> tuple[str, str]:
    """확인된 파일명/LOCO manifest로 원본 계보와 촬영 묶음을 구한다.

    Addverb의 rf 파생 이미지명은 앞의 원본 이름이 같으므로 hash 접두사와
    rf 접미사를 제거한다. 이는 파일명 기반 계보 확인이지 모든 시각적 유사
    장면을 판별하는 검사가 아니다. LOCO는 실제 source_image_path를 사용한다.
    """
    source = domain(image)
    if source == "loco":
        row = loco_rows[str(image)]
        original = Path(row["source_image_path"].replace("\\", "/"))
        return f"loco:{original}", row.get("source_group", row.get("group", str(original.parent)))
    match = re.search(r"(S_I_\d+)_frame_(\d+)", image.stem, re.I)
    if source == "aihub":
        assert match, f"AI-Hub 시퀀스 표기가 없는 입력: {image}"
        return f"aihub:{match[1].upper()}:{int(match[2])}", match[1].upper()
    stem = re.sub(r"^[0-9a-f]{12}_", "", image.stem)
    # final_six 변환 코드가 원본명 앞에 넣었던 전역 순번 6자리도 제거한다.
    # 이 순번을 남기면 같은 원본의 rf 파생본이 서로 다른 계보로 보이게 된다.
    stem = re.sub(r"^\d{6}_", "", stem)
    stem = stem.split(".rf.")[0]
    camera = re.search(r"camera\d+", stem)
    # 숫자 이름만 있는 원본은 여러 촬영본에서 이름이 재사용된 경우가 있어
    # 같은 숫자를 같은 이미지로 단정하지 않는다. 이 경우 파일 SHA로 검사한다.
    if not camera and not re.search(r"frame_\d+|\d{16,}", stem):
        stem = image.stem
    return f"{source}:{stem}", camera[0] if camera else "filename_group_unknown"


def read_splits(args) -> tuple[dict, dict, dict]:
    """현재 YAML의 실제 Train/Validation/Test 목록을 WSL 경로로 읽는다."""
    import yaml
    config = yaml.safe_load(args.dataset.read_text(encoding="utf-8"))
    root = local_path(config["path"], args.dataset.parent)
    splits = {}
    for split in ("train", "val", "test"):
        manifest = local_path(config[split], root)
        splits[split] = list(dict.fromkeys(local_path(x, manifest.parent) for x in
                                         manifest.read_text(encoding="utf-8").splitlines() if x.strip()))
    # 별도 Addverb/LOCO 평가셋은 통합 YAML에 전부 들어 있지 않으므로 이들의
    # 고정 val/test도 배제 목록에 합친다. 파일·label·분할은 그대로 둔다.
    holdout_specs = []
    for extra in args.holdout_yaml:
        other = yaml.safe_load(extra.read_text(encoding="utf-8"))
        assert class_names(other["names"]) == class_names(config["names"])
        other_root = local_path(other["path"], extra.parent)
        for split in ("val", "test"):
            manifest = local_path(other[split], other_root)
            splits[split].extend(local_path(x, manifest.parent) for x in
                                 manifest.read_text(encoding="utf-8").splitlines() if x.strip())
        holdout_specs.append(str(extra))
    splits["holdout_specs"] = holdout_specs
    loco_rows = {}
    for manifest in (args.loco_manifest, *args.loco_alias_manifest):
        with manifest.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                loco_rows[str(local_path(row["output_image_path"], manifest.parent))] = row
    return config, splits, loco_rows


def prepare_calibration(args, report: dict) -> None:
    """3개 실사 출처에서 고정 seed로 고유 입력을 선별하고 실제 분포를 기록한다."""
    import cv2
    import numpy as np
    from ultralytics.data.augment import LetterBox

    config, splits, loco_rows = read_splits(args)
    exported = json.loads((args.reports / "hailo_yolo11s_export_v1.json").read_text(encoding="utf-8"))
    assert class_names(config["names"]) == exported["classes"]
    target = args.output / "calibration_final_uint8.npy"
    assert not target.exists(), "기존 calibration을 덮어쓰지 않습니다."
    holdout = set(splits["val"]) | set(splits["test"])
    holdout_keys = {identity(p, loco_rows)[0] for p in holdout}
    pools = defaultdict(list)
    seen_keys = set()
    excluded = Counter()
    for image in splits["train"]:
        source = domain(image)
        if source == "synthetic":
            excluded["synthetic"] += 1
            continue
        key, group = identity(image, loco_rows)
        if image in holdout or key in holdout_keys:
            excluded["holdout_path_or_origin"] += 1
            continue
        if key in seen_keys:
            excluded["repeated_origin_name"] += 1
            continue
        seen_keys.add(key)
        pools[source].append((image, key, group))
    report.update(classes=exported["classes"], available_origins={k: len(v) for k, v in pools.items()},
                  excluded=dict(excluded), unique_train=len(splits["train"]), holdout_images=len(holdout),
                  additional_holdout_yaml=splits["holdout_specs"])
    print(json.dumps(report, ensure_ascii=False), flush=True)
    # 성능 점수로 고르는 대신 실사 3개 출처에서 고정 seed로 표본을 고른다.
    # 실제 원본 목록에서만 선택하며 데이터셋별 할당량은 CLI로 변경할 수 있다.
    quotas = dict(zip(("addverb", "loco", "aihub"), args.quotas))
    rng = np.random.default_rng(args.seed)
    selected = []
    for source, count in quotas.items():
        entries = sorted(pools[source])
        assert len(entries) >= count, (source, len(entries), count)
        selected.extend(entries[int(i)] for i in rng.permutation(len(entries)))
        # 아래 원본 파일 hash 검사를 통해 중복이 발견되면 다음 후보로 보충한다.
    rng.shuffle(selected)
    selected_by_source = Counter()
    accepted = []
    selected_hashes = set()
    # 파일 크기가 같은 holdout만 hash를 읽어도 정확한 파일 중복을 놓치지 않는다.
    by_size = defaultdict(list)
    for p in holdout:
        by_size[p.stat().st_size].append(p)
    holdout_hashes = {}
    for image, key, group in selected:
        source = domain(image)
        if selected_by_source[source] >= quotas[source]:
            continue
        sha = digest(image)
        if sha in selected_hashes:
            excluded["identical_selected_sha256"] += 1
            continue
        size = image.stat().st_size
        if size not in holdout_hashes:
            holdout_hashes[size] = {digest(p) for p in by_size.get(size, [])}
        if sha in holdout_hashes[size]:
            excluded["identical_holdout_sha256"] += 1
            continue
        assert label_path(image).is_file(), image
        accepted.append({"image": str(image), "source": source, "origin_key": key,
                         "capture_group": group, "sha256": sha})
        selected_hashes.add(sha)
        selected_by_source[source] += 1
        if selected_by_source == Counter(quotas):
            break
    assert selected_by_source == Counter(quotas), selected_by_source
    arrays = np.lib.format.open_memmap(target, mode="w+", dtype="uint8", shape=(len(accepted), 640, 640, 3))
    letterbox = LetterBox(new_shape=(640, 640), auto=False, scaleup=True)
    annotations = Counter()
    image_classes = Counter()
    empty = 0
    for i, item in enumerate(accepted):
        image = Path(item["image"])
        bgr = cv2.imread(str(image))
        assert bgr is not None, image
        arrays[i] = letterbox(image=bgr)[:, :, ::-1]
        item["original_hw"] = list(bgr.shape[:2])
        item["rgb_mean"] = round(float(arrays[i].mean()), 3)
        classes = []
        for line in label_path(image).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            values = line.split()
            assert len(values) == 5
            class_id = int(values[0])
            assert 0 <= class_id < len(exported["classes"])
            assert all(0 <= float(x) <= 1 for x in values[1:])
            classes.append(class_id)
        annotations.update(classes)
        image_classes.update(set(classes))
        empty += not classes
        item["classes"] = sorted(set(classes))
        if (i + 1) % 128 == 0:
            print(f"CALIBRATION_PREPARED {i + 1}/{len(accepted)}", flush=True)
    arrays.flush()
    del arrays
    selection = args.output / "calibration_selection.json"
    selection.write_text(json.dumps(accepted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report.update(status="real_train_calibration_prepared", count=len(accepted), source_counts=dict(selected_by_source),
                  excluded=dict(excluded), annotation_counts={exported["classes"][k]: v for k, v in annotations.items()},
                  positive_image_counts={exported["classes"][k]: v for k, v in image_classes.items()},
                  empty_label_images=empty, shape=[len(accepted), 640, 640, 3], dtype="uint8", range=[0, 255],
                  selection=str(selection), selection_sha256=digest(selection), array=str(target), array_sha256=digest(target),
                  array_bytes=target.stat().st_size, calibration_holdout_path_overlap=0, calibration_holdout_origin_overlap=0,
                  calibration_holdout_exact_file_overlap=0, seed=args.seed,
                  limitation="원본명 계보와 파일 SHA 검사이며 모든 연속 장면/시각 유사성의 완전 분리를 의미하지 않음")


def quantize(args, report: dict) -> None:
    """고정 실사 calibration으로 실제 YOLO 그래프의 CUDA 양자화를 수행한다."""
    import numpy as np
    import tensorflow as tf
    tf.config.set_visible_devices([], "GPU")
    tf.config.threading.set_intra_op_parallelism_threads(4)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    import torch
    from torch.utils._python_dispatch import TorchDispatchMode
    from torch.utils._pytree import tree_flatten
    from hailo_sdk_client import ClientRunner

    assert metadata.version("hailo-dataflow-compiler") == "5.4.0"
    assert metadata.version("protobuf") == "3.20.3"
    if args.engine == "saitama":
        assert torch.cuda.is_available(), "Saitama CUDA 장치 없음"
    torch.set_num_threads(4)
    calib = json.loads((args.reports / "hailo_yolo11s_calibration_v1.json").read_text(encoding="utf-8"))
    parse = json.loads((args.reports / "hailo_yolo11s_parse_v1.json").read_text(encoding="utf-8"))
    assert calib["status"] == "real_train_calibration_prepared"
    # 모델 선택 때 실제 사용한 LOCO 세션 분할 v3까지 포함하여, 생성 이후에도
    # 최종 입력의 경로·원본 계보·SHA를 다시 검사한다. 오래된 별도 평가셋도
    # 보수적으로 배제하되 현재 고정 평가셋을 누락해서는 안 된다.
    _, splits, loco_rows = read_splits(args)
    holdout = set(splits["val"]) | set(splits["test"])
    keys = {identity(p, loco_rows)[0] for p in holdout}
    selection = json.loads(Path(calib["selection"]).read_text(encoding="utf-8"))
    assert digest(Path(calib["selection"])) == calib["selection_sha256"]
    selected_paths = {Path(item["image"]) for item in selection}
    assert selected_paths <= set(splits["train"])
    assert not selected_paths & holdout
    assert not {item["origin_key"] for item in selection} & keys
    hashes_by_size = defaultdict(set)
    sizes = {p.stat().st_size for p in selected_paths}
    for p in holdout:
        if p.stat().st_size in sizes:
            hashes_by_size[p.stat().st_size].add(digest(p))
    for item in selection:
        p = Path(item["image"])
        assert digest(p) == item["sha256"]
        assert item["sha256"] not in hashes_by_size[p.stat().st_size]
    report.update(final_calibration_holdout_audit="passed", final_holdout_images=len(holdout),
                  final_holdout_yaml=splits["holdout_specs"])
    assert digest(Path(calib["array"])) == calib["array_sha256"]
    har = args.output / "amr_yolo11s_parsed.har"
    assert digest(har) == parse["parsed_har_sha256"]
    target = args.output / "amr_yolo11s_quantized.har"
    assert not target.exists(), "기존 양자화 HAR를 덮어쓰지 않습니다."
    arrays = np.load(calib["array"], mmap_mode="r")
    assert list(arrays.shape) == calib["shape"] and arrays.dtype == np.uint8
    # normalization을 HAR 내부에 정의했으므로 여기서는 /255를 하지 않는다.
    # Dataset을 다시 순회하는 calibration/보정에도 같은 고정 입력을 제공한다.
    def examples():
        for image in arrays:
            yield np.asarray(image, dtype=np.float32), {}
    dataset = tf.data.Dataset.from_generator(examples, output_signature=(tf.TensorSpec((640, 640, 3), tf.float32), {}))
    options = tf.data.Options()
    options.threading.private_threadpool_size = 2
    dataset = dataset.with_options(options)
    script = "normalization1 = normalization([0.0, 0.0, 0.0], [255.0, 255.0, 255.0])\n" + args.config.read_text(encoding="utf-8")
    # Raw head는 그대로 두고 DFL과 sigmoid/NMS는 동일한 외부 처리로 평가한다.
    # 출력 sigmoid/NMS를 추가하지 않아 파싱 단계의 head 순서·의미를 유지한다.
    model_script = args.output / "amr_yolo11s_quantization.alls"
    model_script.write_text(script, encoding="utf-8")
    runner = ClientRunner(har=str(har))
    runner.load_model_script(script)
    cuda_operations = Counter()

    class ObserveCuda(TorchDispatchMode):
        """SDK optimize 내부 CUDA Conv/행렬곱만 관찰하여 GPU 실행 증거를 남긴다."""
        def __torch_dispatch__(self, func, types, args=(), kwargs=None):
            flat, _ = tree_flatten((args, kwargs or {}))
            using_cuda = any(isinstance(x, torch.Tensor) and x.is_cuda for x in flat)
            result = func(*args, **(kwargs or {}))
            if using_cuda and any(key in str(func) for key in ("convolution", "mm.", "bmm.", "addmm.")):
                cuda_operations[str(func)] += 1
            return result

    report.update(engine=args.engine, gpu=torch.cuda.get_device_name(0) if args.engine == "saitama" else None,
                  sdk_version=metadata.version("hailo-dataflow-compiler"),
                  tf_visible_gpus=[d.name for d in tf.config.get_visible_devices("GPU")],
                  model_script=str(model_script), config_sha256=digest(args.config), calibration_sha256=calib["array_sha256"])
    print(f"ACTUAL_YOLO_OPTIMIZE_START engine={args.engine}", flush=True)
    try:
        if args.engine == "saitama":
            with ObserveCuda():
                runner.optimize(dataset)
            torch.cuda.synchronize()
        else:
            # 실제 YOLO의 결합 Conv/Add가 Saitama에서 미지원이면 SDK 원본의
            # TensorFlow CPU 경로로 전환한다. GPU 성공이라고 기록하지 않는다.
            with tf.device("/CPU:0"):
                runner.optimize(dataset)
    finally:
        report["cuda_operations_during_sdk_optimize"] = dict(cuda_operations)
    if args.engine == "saitama":
        assert any("convolution" in k and v > 0 for k, v in cuda_operations.items()), "SDK 내부 CUDA Conv 미확인"
    runner.save_har(str(target))
    report.update(status=f"actual_yolo_{args.engine}_quantization_passed", quantized_har=str(target), quantized_sha256=digest(target),
                  bytes=target.stat().st_size, runner_state=str(runner.state), quantized=True, hef_created=False)


def main() -> int:
    """각 단계의 성공/실패와 실제 실행 증거를 JSON에 남긴다."""
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("calibration", "optimize"))
    parser.add_argument("--dataset", type=Path, default=project / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml")
    parser.add_argument("--loco-manifest", type=Path, default=project / "data/processed/final_five_class/loco_all_5593_pool_v1/manifest.csv")
    parser.add_argument("--loco-alias-manifest", type=Path, nargs="*", default=[project / f"data/processed/final_five_class/{name}/manifest.csv" for name in ("loco_reviewed_v1", "loco_balanced_eval_v3")])
    parser.add_argument("--holdout-yaml", type=Path, nargs="*", default=[project / f"data/processed/{name}/data.yaml" for name in ("final_five_no_pallet/addverb", "final_five_no_pallet/addverb_validation", "final_five_class/loco_reviewed_v1", "final_five_class/loco_balanced_eval_v3", "final_five_class/loco_grouped_split_v3")])
    parser.add_argument("--output", type=Path, default=project / "data/processed/hailo_yolo11s_v1")
    parser.add_argument("--reports", type=Path, default=project / "reports")
    parser.add_argument("--config", type=Path, default=project / "configs/hailo10h_saitama_gpu_v1.alls")
    parser.add_argument("--quotas", type=int, nargs=3, default=(512, 256, 256), metavar=("ADDVERB", "LOCO", "AIHUB"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--engine", choices=("saitama", "cpu"), default="saitama")
    args = parser.parse_args()
    if args.engine == "cpu" and args.config == project / "configs/hailo10h_saitama_gpu_v1.alls":
        args.config = project / "configs/hailo10h_cpu_ptq_v1.alls"
    assert os.name != "nt", "WSL Hailo 전용 Python으로 실행하세요."
    args.output.mkdir(parents=True, exist_ok=True)
    args.reports.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_CONFIG_DIR"] = str(args.output / "ultralytics_settings")
    started = time.monotonic()
    report = {"stage": args.stage, "status": "failed", "checked_at_utc": datetime.now(timezone.utc).isoformat(), "hef_created": False}
    try:
        if args.stage == "calibration":
            prepare_calibration(args, report)
        else:
            quantize(args, report)
    except Exception as exc:
        import traceback
        report.update(error=str(exc), traceback=traceback.format_exc())
        print(report["traceback"], flush=True)
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        suffix = "_cpu" if args.stage == "optimize" and args.engine == "cpu" else ""
        target = args.reports / f"hailo_yolo11s_{args.stage}{suffix}_v1.json"
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] != "failed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
