"""최고 YOLO11s와 같은 조건으로 YOLO26s를 학습하고 정확도·속도를 비교한다.

기존 YOLO11s를 다시 학습하지 않는다. 실제 저장된 args.yaml을 읽고 초기
가중치 및 출력 경로만 바꾼다. 두 모델은 각각 자신의 COCO 가중치에서 시작하며,
구조가 달라 YOLO11s의 학습 완료 가중치를 YOLO26s에 이식하지 않는다.

세 실사 Validation mAP@50 평균으로 checkpoint를 선택한 뒤 고정 Test를
평가한다. 속도는 같은 150개 실사 이미지로 GPU batch 1 FP16 추론을 측정한다.
원본 데이터/라벨과 기존 run은 읽기만 하며, 새로운 run/보고서만 저장한다.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import time
from pathlib import Path

import yaml

import compare_coco_synthetic_mixed_v1 as baseline
import compare_coco_synthetic_real_v3 as scoring
import compare_mosaic_strength_v1 as audit


ROOT = Path(__file__).resolve().parents[1]


def resolve(value: str) -> Path:
    """CLI/config의 상대 경로는 실행 위치가 아닌 프로젝트 루트 기준으로 해석한다."""
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def save_json(path: Path, value: object) -> None:
    """중간 산출물은 새 실험 폴더에만 저장한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def configure(config: dict) -> Path:
    """기존 다중 도메인 평가 함수를 재사용하되 출력 경로를 새 실험으로 격리한다."""
    source = yaml.safe_load(resolve(config["baseline_args"]).read_text(encoding="utf-8"))
    baseline.OUT = Path(source["data"]).parent
    baseline.RUNS = resolve(config["output"])
    baseline.RUN_NAME = config["run_name"]
    scoring.RUNS = baseline.RUNS
    return baseline.RUNS / baseline.RUN_NAME


def training_args(config: dict) -> dict:
    """저장된 실제 YOLO11s 조건에서 모델과 출력 위치만 교체한다.

    optimizer를 YOLO26 권장값으로 자동 변경하지 않는다. 사용자가 요청한
    동일 조건 비교이므로 AdamW·학습률·증강·seed 등을 그대로 둔다. 반면
    DFL 유무와 dual-head 손실처럼 모델 구조에 따른 내부 차이는 남는다.
    """
    args = yaml.safe_load(resolve(config["baseline_args"]).read_text(encoding="utf-8"))
    for key in ("model", "mode", "save_dir"):
        args.pop(key, None)
    args.update(project=str(resolve(config["output"])), name=config["run_name"], exist_ok=False)
    if args["resume"] or args["task"] != "detect":
        raise ValueError("COCO 초기 가중치의 새 Detection 학습만 허용합니다")
    if (args["seed"], args["mosaic"], args["imgsz"], args["epochs"], args["batch"]) != (42, 0.5, 640, 30, 32):
        raise ValueError("비교 기준 모델의 주요 설정이 변경됐습니다")
    return args


def prepare(config: dict) -> None:
    """이미지 존재·라벨 해시·분할 목록을 검증하고 기존 입력과 대조한다.

    AI-Hub가 Addverb 이름의 혼합 폴더에도 들어 있어 폴더명만으로 출처를
    판단하지 않는다. 기존 감사 함수의 파일명 기반 집계를 재사용한다.
    경로 중복 검사와 라벨 해시는 무결성 확인이며 전수 육안 검수는 아니다.
    """
    import torch
    import ultralytics

    run = configure(config)
    initial = resolve(config["initial_weight"])
    if not initial.is_file():
        raise FileNotFoundError(f"공식 YOLO26s COCO 가중치가 필요합니다: {initial}")
    if not torch.cuda.is_available():
        raise RuntimeError("동일 GPU 비교를 위해 CUDA가 필요합니다")
    current = audit.inputs()
    previous = json.loads(resolve(config["dataset_preflight"]).read_text(encoding="utf-8"))
    for key in ("files_sha256", "all_labels_sha256", "train_exposures", "train_unique", "heldout_counts"):
        if current[key] != previous[key]:
            raise ValueError(f"최근 검증한 통합 데이터가 변경됐습니다: {key}")
    reference = json.loads(resolve(config["baseline_summary"]).read_text(encoding="utf-8"))
    value = {
        "config": config, "train_args": training_args(config), "data": current,
        "initial_weight_sha256": audit.digest(initial),
        "baseline_args_sha256": audit.digest(resolve(config["baseline_args"])),
        "baseline_selected_weight_sha256": audit.digest(Path(reference["selected_weight"])),
        "environment": {"ultralytics": ultralytics.__version__, "torch": torch.__version__,
                        "gpu": torch.cuda.get_device_name(0)},
    }
    target = resolve(config["output"]) / "preflight.json"
    if target.exists() and json.loads(target.read_text(encoding="utf-8")) != value:
        raise ValueError("실험 입력/설정이 변경됐습니다. 기존 결과를 덮어쓰지 않습니다")
    save_json(target, value)
    write_report(config)
    print(f"[PREPARED] {run}, Train {current['train_exposures']}회 노출", flush=True)


def train(config: dict) -> None:
    """실제 기준 설정과 공식 YOLO26s COCO 가중치로 하나의 새 학습만 실행한다."""
    from ultralytics import YOLO

    run = configure(config)
    if run.exists():
        raise FileExistsError(f"기존 학습을 덮어쓰지 않습니다: {run}")
    params = training_args(config)
    initial = resolve(config["initial_weight"])
    plan = json.loads((resolve(config["output"]) / "preflight.json").read_text(encoding="utf-8"))
    if params != plan["train_args"] or audit.digest(initial) != plan["initial_weight_sha256"]:
        raise ValueError("학습 직전 설정/초기 가중치가 변경됐습니다")
    print("[TRAIN] YOLO26s, seed42, Mosaic0.5, 640px, 30epoch, batch32", flush=True)
    YOLO(str(initial)).train(**params)


def evaluate(config: dict) -> None:
    """기존과 동일한 세 Validation 평균으로 선택하고 도메인별 Test를 평가한다."""
    run = configure(config)
    if not (run / "fair_summary.json").exists():
        baseline.evaluate()


def speed_samples(config: dict) -> list[str]:
    """각 도메인 Test에서 균일 간격으로 같은 이미지를 선택한다.

    표본을 모델 예측이나 정답 난이도로 선택하지 않는다. 파일 읽기를 제외한
    추론 경로 비교를 위해 영상 디코딩은 측정 전에 끝낸다. 속도 표본에 합성
    이미지를 넣지 않아 실사 평가 경로와 일치시킨다.
    """
    import numpy as np

    paths = []
    for dataset in (baseline.OUT / "data.yaml", baseline.ADDVERB_TEST, baseline.LOCO / "data.yaml"):
        spec = yaml.safe_load(dataset.read_text(encoding="utf-8"))
        listing = Path(spec["test"])
        if not listing.is_absolute():
            listing = Path(spec["path"]) / listing
        images = baseline.read_lines(listing)
        count = min(config["speed"]["images_per_domain"], len(images))
        paths.extend(images[index] for index in np.linspace(0, len(images) - 1, count, dtype=int))
    save_json(resolve(config["output"]) / "speed_samples.json", paths)
    return paths


def benchmark(config: dict) -> None:
    """같은 GPU에서 두 모델을 번갈아 측정해 추론 지연과 처리율을 비교한다.

    batch32 Validation의 처리율은 AMR의 프레임당 지연이 아니다. 그래서
    batch1, 640 정사각형 입력, FP16, 같은 conf/iou에서 따로 측정한다.
    워밍업을 제외하고 매 프레임 CUDA 동기화로 비동기 실행의 과소 측정을
    방지한다. 전체 시간에는 전처리·GPU 전송·후처리·결과 객체 생성이 포함되며,
    파일 읽기와 화면 표시는 제외한다. FPS는 이 경로의 처리율이지 Hailo 속도가 아니다.
    """
    import cv2
    import numpy as np
    import torch
    from ultralytics import YOLO

    run = configure(config)
    summaries = {"yolo11s": json.loads(resolve(config["baseline_summary"]).read_text(encoding="utf-8")),
                 "yolo26s": json.loads((run / "fair_summary.json").read_text(encoding="utf-8"))}
    images = []
    for path in speed_samples(config):
        image = cv2.imread(path)
        if image is None:
            raise ValueError(f"속도 표본 이미지 읽기 실패: {path}")
        images.append(image)
    settings = config["speed"]
    kwargs = {key: settings[key] for key in ("conf", "iou", "max_det", "quantize", "rect", "nms")}
    kwargs.update(imgsz=640, device="0", batch=1, verbose=False, save=False, augment=False)
    timings = {key: {"wall": [], "preprocess": [], "inference": [], "postprocess": []} for key in summaries}
    for repeat in range(settings["repeats"]):
        # 11→26 / 26→11로 순서를 번갈아 바꿔 GPU 온도·클럭에 따른 순서 편향을 줄인다.
        order = list(summaries) if repeat % 2 == 0 else list(reversed(summaries))
        for name in order:
            model = YOLO(summaries[name]["selected_weight"])
            for index in range(settings["warmup"]):
                model.predict(images[index % len(images)], **kwargs)
            for image in images:
                torch.cuda.synchronize()
                start = time.perf_counter()
                results = model.predict(image, **kwargs)
                torch.cuda.synchronize()
                timings[name]["wall"].append((time.perf_counter() - start) * 1000)
                for stage in ("preprocess", "inference", "postprocess"):
                    timings[name][stage].append(float(results[0].speed[stage]))
            print(f"[SPEED] {name}, repeat {repeat + 1}/{settings['repeats']}", flush=True)
            del model, results
            gc.collect()
            torch.cuda.empty_cache()
    metrics = {}
    for name, stages in timings.items():
        wall = stages["wall"]
        metrics[name] = {"images": len(images), "measurements": len(wall),
                         "mean_ms": float(np.mean(wall)), "median_ms": float(np.median(wall)),
                         "p95_ms": float(np.percentile(wall, 95)), "fps": float(1000 / np.mean(wall)),
                         **{f"{stage}_ms": float(np.mean(stages[stage]))
                            for stage in ("preprocess", "inference", "postprocess")}}
    save_json(resolve(config["output"]) / "speed_summary.json", {
        "settings": kwargs, "warmup_per_round": settings["warmup"], "repeats": settings["repeats"],
        "gpu": torch.cuda.get_device_name(0), "metrics": metrics, "raw_ms": timings,
        "sample_list_sha256": audit.digest(resolve(config["output"]) / "speed_samples.json"),
        "scope": "PyTorch GPU batch1 FP16, 디코딩 제외. Hailo-10H 실측 아님.",
    })


def limit_cpu(threads: int) -> dict:
    """현재 벤치마크 프로세스만 제한하고 다른 앱의 CPU 설정은 변경하지 않는다.

    PyTorch 스레드만 줄이면 OpenMP/OpenCV 또는 라이브러리 초기화가 다시
    스레드를 늘릴 수 있다. 환경변수·실제 런타임 설정과 프로세스 affinity를
    함께 적용해 사용 가능한 논리 코어도 제한한다. 논리 코어는 물리 코어와
    동일하다고 가정하지 않으며 다른 장치의 CPU를 재현하는 설정도 아니다.
    """
    import ctypes
    import platform

    if not 1 <= threads <= (os.cpu_count() or 1):
        raise ValueError("스레드 제한은 이 PC의 논리 CPU 수 이내여야 합니다")
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = str(threads)
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.GetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
        kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        process = kernel.GetCurrentProcess()
        current, system = ctypes.c_size_t(), ctypes.c_size_t()
        if not kernel.GetProcessAffinityMask(process, ctypes.byref(current), ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        available = [index for index in range(system.value.bit_length()) if current.value & (1 << index)]
        if len(available) < threads:
            raise RuntimeError("현재 프로세스에 허용된 논리 코어가 제한 수보다 적습니다")
        selected = available[:threads]
        if not kernel.SetProcessAffinityMask(process, sum(1 << index for index in selected)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.GetProcessAffinityMask(process, ctypes.byref(current), ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        if current.value != sum(1 << index for index in selected):
            raise RuntimeError("CPU affinity 제한이 적용되지 않았습니다")
    else:
        available = sorted(os.sched_getaffinity(0))
        selected = available[:threads]
        os.sched_setaffinity(0, selected)
    cpu_name = platform.processor()
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu_name = str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
    return {"cpu": cpu_name, "logical_cpu_count": os.cpu_count(), "allowed_logical_cpus": selected,
            "intra_op_threads": threads, "inter_op_threads": 1, "opencv_threads": 1}


def benchmark_cpu(config: dict, threads: int, seconds: float) -> None:
    """저장된 동일 표본과 가중치를 CPU FP32로 제한된 시간 안에 비교한다.

    GPU 속도와 별도 파일에 저장한다. CPU에서는 CUDA 동기화가 필요 없고,
    FP16이 항상 빠르다는 보장이 없어 두 모델 모두 FP32를 사용한다.
    YOLO26의 기본 NMS 경로를 유지해 기존 GPU 및 정확도 평가와 대응시킨다.
    제한 시간이 지나면 다음 프레임부터 중단하며 미완료 측정을 결과로 확정하지 않는다.
    """
    resources = limit_cpu(threads)  # torch/OpenCV를 불러오기 전에 환경과 affinity 설정
    started = time.perf_counter()
    import cv2
    import numpy as np
    import torch
    import ultralytics
    import ultralytics.utils.torch_utils as torch_utils
    from ultralytics import YOLO

    # Ultralytics의 select_device('cpu')가 기본 8스레드로 되돌리는 것을 방지한다.
    ultralytics.utils.NUM_THREADS = threads
    torch_utils.NUM_THREADS = threads
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    cv2.setNumThreads(1)
    run = configure(config)
    paths_file = resolve(config["output"]) / "speed_samples.json"
    paths = json.loads(paths_file.read_text(encoding="utf-8"))
    if len(paths) != config["speed"]["images_per_domain"] * 3:
        raise ValueError("기존 GPU 측정의 도메인별 표본 수가 달라졌습니다")
    gpu = json.loads((resolve(config["output"]) / "speed_summary.json").read_text(encoding="utf-8"))
    if audit.digest(paths_file) != gpu["sample_list_sha256"]:
        raise ValueError("GPU와 CPU의 속도 표본 목록이 달라졌습니다")
    images = []
    for path in paths:
        image = cv2.imread(path)
        if image is None:
            raise ValueError(f"CPU 측정 이미지 읽기 실패: {path}")
        images.append(image)
    summaries = {"yolo11s": json.loads(resolve(config["baseline_summary"]).read_text(encoding="utf-8")),
                 "yolo26s": json.loads((run / "fair_summary.json").read_text(encoding="utf-8"))}
    kwargs = {key: config["speed"][key] for key in ("conf", "iou", "max_det", "rect", "nms")}
    kwargs.update(imgsz=640, device="cpu", batch=1, quantize=None, verbose=False, save=False, augment=False)
    timings = {name: {"wall": [], "preprocess": [], "inference": [], "postprocess": []} for name in summaries}
    repeats, warmup = config["speed"]["repeats"], config["speed"]["warmup"]

    def check_deadline() -> None:
        """프레임 사이에 제한을 확인한다. 현재 실행 중인 한 프레임은 완료될 수 있다."""
        if time.perf_counter() - started >= seconds:
            save_json(resolve(config["output"]) / "cpu_speed_partial.json", {
                "status": "time_limit", "elapsed_seconds": time.perf_counter() - started,
                "resources": resources, "raw_ms": timings,
            })
            raise TimeoutError(f"CPU 측정 {seconds:g}초 제한 도달. 일부 결과는 확정 비교에서 제외합니다")

    for repeat in range(repeats):
        order = list(summaries) if repeat % 2 == 0 else list(reversed(summaries))
        for name in order:
            check_deadline()
            model = YOLO(summaries[name]["selected_weight"])
            for index in range(warmup):
                check_deadline()
                model.predict(images[index % len(images)], **kwargs)
            if torch.get_num_threads() != threads or torch.get_num_interop_threads() != 1:
                raise RuntimeError("PyTorch CPU 스레드 제한이 변경됐습니다")
            if str(model.predictor.model.device) != "cpu":
                raise RuntimeError("CPU 측정에서 GPU가 선택됐습니다")
            for image in images:
                check_deadline()
                start = time.perf_counter()
                results = model.predict(image, **kwargs)
                timings[name]["wall"].append((time.perf_counter() - start) * 1000)
                for stage in ("preprocess", "inference", "postprocess"):
                    timings[name][stage].append(float(results[0].speed[stage]))
            print(f"[CPU SPEED] {name}, {repeat + 1}/{repeats}, 150장 완료, elapsed={time.perf_counter()-started:.1f}s", flush=True)
            del model, results
            gc.collect()
    metrics = {}
    for name, stages in timings.items():
        wall = stages["wall"]
        metrics[name] = {"images": len(images), "measurements": len(wall),
                         "mean_ms": float(np.mean(wall)), "median_ms": float(np.median(wall)),
                         "p95_ms": float(np.percentile(wall, 95)), "fps": float(1000 / np.mean(wall)),
                         **{f"{stage}_ms": float(np.mean(stages[stage]))
                            for stage in ("preprocess", "inference", "postprocess")}}
    save_json(resolve(config["output"]) / "cpu_speed_summary.json", {
        "status": "complete", "resources": resources, "settings": kwargs, "metrics": metrics,
        "elapsed_seconds": time.perf_counter() - started, "time_limit_seconds": seconds,
        "repeats": repeats, "warmup_per_round": warmup, "raw_ms": timings,
        "sample_list_sha256": audit.digest(paths_file),
        "weights_sha256": {name: audit.digest(Path(result["selected_weight"])) for name, result in summaries.items()},
        "environment": {"torch": torch.__version__, "ultralytics": ultralytics.__version__},
        "scope": f"PC CPU PyTorch FP32, 논리 코어 {threads}개 제한. Hailo/AMR 실기기 실측 아님.",
    })
    write_report(config)
    update_project_report(config)
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


def write_report(config: dict) -> None:
    """미완료 결과는 채우지 않고 계획·완료 성능·속도를 같은 보고서에 누적한다."""
    run = configure(config)
    target = resolve(config["report"])
    lines = ["# YOLO11s–YOLO26s 동일 조건 비교", "",
             "- 최고 YOLO11s(seed42)를 재사용하고 YOLO26s만 자신의 COCO 가중치에서 새 학습.",
             "- 실사+합성 Train 고유 26,111장, 27,165회 노출. 원본 이미지/라벨 수정 없음.",
             "- 5클래스 AMR/cart/forklift/palletjack/person. 기존 데이터 YAML의 ID 순서 유지.",
             "- 640px, 30 epoch, batch32, seed42, AdamW lr0=0.0005, Mosaic0.5, 마지막 5 epoch Mosaic 해제.",
             "- 실제 기준 args.yaml을 재사용하며 모델/출력 경로만 변경. 내부 dual-head 손실은 구조 차이로 남음.",
             "- 세 실사 Validation mAP@50 동일 가중 평균으로 각 checkpoint 선택 후 고정 Test 평가.",
             "- 기존 YOLO11s는 다시 학습하지 않으며 Test 반복 사용/한 seed 비교의 한계가 있음.",
             f"- 기준 args: `{resolve(config['baseline_args'])}`", f"- 신규 run: `{run}`", ""]
    result_path = run / "fair_summary.json"
    if result_path.exists():
        old = json.loads(resolve(config["baseline_summary"]).read_text(encoding="utf-8"))
        new = json.loads(result_path.read_text(encoding="utf-8"))
        lines += ["## 고정 실사 Test", "", "| 도메인 | 11s mAP50 | 26s mAP50 | 차이 | 11s Recall | 26s Recall |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for domain in ("aihub", "addverb", "loco"):
            left, right = old["test"][domain]["overall"], new["test"][domain]["overall"]
            lines.append(f"| {domain} | {left['map50']:.4f} | {right['map50']:.4f} | {right['map50']-left['map50']:+.4f} | {left['recall']:.4f} | {right['recall']:.4f} |")
        lines += ["", "| 도메인 | 클래스 | 11s AP50 | 26s AP50 |", "| --- | --- | ---: | ---: |"]
        for domain in ("aihub", "addverb", "loco"):
            for name, left in old["test"][domain]["classes"].items():
                right = new["test"][domain]["classes"].get(name)
                if right:
                    lines.append(f"| {domain} | {name} | {left['map50']:.4f} | {right['map50']:.4f} |")
        lines += ["", f"- 11s 선택 epoch {old['selected_epoch']}, 26s 선택 epoch {new['selected_epoch']}.",
                  f"- 26s 선택 가중치: `{new['selected_weight']}`", ""]
    else:
        lines += ["- 상태: 학습/평가 대기 또는 진행 중. 최종 성능은 아직 없음.", ""]
    speed_path = resolve(config["output"]) / "speed_summary.json"
    if speed_path.exists():
        speed = json.loads(speed_path.read_text(encoding="utf-8"))
        lines += ["## 동일 PC 추론 속도", "", f"- {speed['gpu']}, PyTorch FP16, batch1, 640×640, rect=False, conf0.25, iou0.7.",
                  "- NMS 기본 추론 경로 사용. 파일 읽기/화면 출력 제외, 전처리/전송/후처리 포함.",
                  "- 세 실사 도메인에서 각 50장, 3회 반복. 회차별 30장 워밍업 제외, CUDA 동기화 적용.",
                  "", "| 모델 | GPU forward ms | 전체 평균 ms | 중앙값 ms | P95 ms | 처리율 FPS |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
        for name, metric in speed["metrics"].items():
            lines.append(f"| {name} | {metric['inference_ms']:.3f} | {metric['mean_ms']:.3f} | {metric['median_ms']:.3f} | {metric['p95_ms']:.3f} | {metric['fps']:.1f} |")
        lines += ["", "- Hailo-10H 실측이 아니며 컴파일·INT8 양자화·실기기 성능은 별도 확인 필요.",
                  "- 정확도는 기존 FP32 평가 조건, 속도는 FP16 추론 조건. INT8/FP16 정확도 비교 실험은 아님.", ""]
    target.parent.mkdir(parents=True, exist_ok=True)
    cpu_path = resolve(config["output"]) / "cpu_speed_summary.json"
    if cpu_path.exists():
        cpu = json.loads(cpu_path.read_text(encoding="utf-8"))
        resources = cpu["resources"]
        lines += ["## CPU 자원 제한 추론 속도", "",
                  f"- {resources['cpu']}, 논리 코어 {resources['allowed_logical_cpus']}, intra-op {resources['intra_op_threads']} / inter-op 1 / OpenCV 1스레드.",
                  "- 같은 150장, 3회 반복, 회차별 30장 워밍업. batch1·640×640·FP32·기본 NMS.",
                  f"- 파일 읽기/화면 출력 제외, 전·후처리 포함. 총 {cpu['elapsed_seconds']:.1f}초, 프레임 사이 {cpu['time_limit_seconds']:g}초 제한 확인.",
                  "", "| 모델 | CPU forward ms | 전체 평균 ms | P95 ms | FPS |", "| --- | ---: | ---: | ---: | ---: |"]
        for name, metric in cpu["metrics"].items():
            lines.append(f"| {name} | {metric['inference_ms']:.3f} | {metric['mean_ms']:.3f} | {metric['p95_ms']:.3f} | {metric['fps']:.1f} |")
        lines += ["", "- CPU 종류·실행 엔진·스레드 수에 따라 속도는 달라진다. ONNX/OpenVINO 최적화 또는 Hailo-10H 실측 결과가 아니다.", ""]
    target.write_text("\n".join(lines), encoding="utf-8")


def update_project_report(config: dict) -> None:
    """통합 보고서의 기존 내용을 보존하며 이번 실험 블록만 누적 갱신한다."""
    run = configure(config)
    path = ROOT / "reports/project_report.md"
    content = path.read_text(encoding="utf-8")
    start, end = "<!-- YOLO26S_COMPARISON_V1_START -->", "<!-- YOLO26S_COMPARISON_V1_END -->"
    block = [start, "## YOLO26s 동일 조건 학습 및 속도 비교", "",
             "- 기존 최고 YOLO11s(seed42) 설정 재사용, YOLO11s 재학습 없이 YOLO26s COCO 가중치에서 신규 학습",
             "- 동일 실사+합성 Train 27,165회 노출(고유 26,111장), 640px·30 epoch·batch32·AdamW·Mosaic0.5",
             "- 원본·기존 가중치 수정 없음; 세 실사 Validation 평균 선택 후 도메인별 Test 평가",
             "- RTX 5070 Ti batch1 FP16 추론 속도 비교 계획, Hailo-10H 실기기 속도와 구분"]
    summary = run / "fair_summary.json"
    speed = resolve(config["output"]) / "speed_summary.json"
    if summary.exists():
        result = json.loads(summary.read_text(encoding="utf-8"))
        block.append("- YOLO26s Test mAP@50: " + ", ".join(
            f"{domain} {result['test'][domain]['overall']['map50']:.4f}" for domain in ("aihub", "addverb", "loco")))
    else:
        block.append("- 상태: 학습/평가 대기 또는 진행 중, 성능 결과 미확정")
    if speed.exists():
        metrics = json.loads(speed.read_text(encoding="utf-8"))["metrics"]
        block.append("- 동일 PC 전·후처리 포함 FPS: " + ", ".join(f"{name} {row['fps']:.1f}" for name, row in metrics.items()))
    cpu_path = resolve(config["output"]) / "cpu_speed_summary.json"
    if cpu_path.exists():
        cpu = json.loads(cpu_path.read_text(encoding="utf-8"))
        block.append(f"- CPU 논리 코어 {len(cpu['resources']['allowed_logical_cpus'])}개 제한, FP32 전·후처리 포함 FPS: " + ", ".join(
            f"{name} {row['fps']:.1f}" for name, row in cpu['metrics'].items()))
    block.extend([f"- 상세 보고서: `{resolve(config['report'])}`", end])
    text = "\n".join(block)
    if start in content:
        if end not in content:
            raise ValueError("기존 프로젝트 보고서의 실험 블록 끝 표시가 없습니다")
        before, rest = content.split(start, 1)
        _, after = rest.split(end, 1)
        content = before + text + after
    else:
        content = content.rstrip() + "\n\n" + text + "\n"
    path.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "benchmark", "benchmark_cpu", "report", "all"))
    parser.add_argument("--config", default="configs/yolo26s_comparison_v1.yaml")
    parser.add_argument("--cpu-threads", type=int, default=4)
    parser.add_argument("--cpu-time-limit", type=float, default=300)
    args = parser.parse_args()
    config = yaml.safe_load(resolve(args.config).read_text(encoding="utf-8"))
    configure(config)
    stages = {"prepare": prepare, "train": train, "evaluate": evaluate,
              "benchmark": benchmark, "report": write_report}
    if args.stage == "benchmark_cpu":
        if args.cpu_time_limit <= 0:
            parser.error("CPU 시간 제한은 양수여야 합니다")
        benchmark_cpu(config, args.cpu_threads, args.cpu_time_limit)
    elif args.stage == "all":
        for stage in ("prepare", "train", "evaluate", "benchmark", "report"):
            stages[stage](config)
            if stage in ("prepare", "evaluate", "report"):
                update_project_report(config)
        print("[COMPLETE] YOLO26s 학습·평가·속도 비교 완료", flush=True)
    else:
        stages[args.stage](config)


if __name__ == "__main__":
    main()
