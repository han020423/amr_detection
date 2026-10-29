"""고정 실사 Test에서 같은 전처리·후처리로 ONNX FP32와 Hailo INT8를 비교한다.

파싱 HAR에는 YOLO raw head 6개만 들어 있어 DFL·sigmoid·NMS를 외부에서
수행해야 한다. 이 코드는 실제 export 보고서의 head 순서와 reg_max를 읽어
박스를 복원하며, 먼저 FP32 head 복원 결과를 전체 ONNX 출력과 비교한다.
변환 동등성 확인이 통과해야 INT8 결과를 평가한다.

모든 입력은 640×640 정사각 letterbox를 사용한다. 기존 batch32 rect 평가와
입력 모양이 다를 수 있으므로 과거 mAP와 완전히 같은 수치라고 단정하지 않고,
이번 동일 조건 FP32 대비 INT8 하락을 판단한다. SDK 에뮬레이션이며 실기기
속도나 bit-exact Hailo-10H 하드웨어 결과가 아니다. 원본 label은 읽기만 한다.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time

import numpy as np

if __package__:
    from .prepare_hailo_yolo import class_names, digest, local_path
    from .quantize_hailo_yolo import label_path
else:
    from prepare_hailo_yolo import class_names, digest, local_path
    from quantize_hailo_yolo import label_path


def json_numpy(value):
    """지표의 NumPy 숫자를 값 손실 없이 JSON 기본형으로 바꾼다.

    Ultralytics 클래스별 summary의 이미지/객체 수는 np.int64일 수 있다.
    이를 문자열로 바꾸면 후속 통계 계산이 어려워지므로 item()으로 실제
    정수/실수를 반환한다. 배열도 수치 목록으로 유지하고, 예상하지 못한
    객체는 숨기지 않고 TypeError를 발생시켜 잘못된 보고서 저장을 막는다.
    """
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def save_report(path: Path, report: dict) -> None:
    """완전한 JSON을 임시 파일에 쓴 뒤 교체해 대기 프로세스의 부분 읽기를 막는다."""
    encoded = json.dumps(report, ensure_ascii=False, indent=2, default=json_numpy, allow_nan=False)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(encoded + "\n", encoding="utf-8")
    temporary.replace(path)


def decode_heads(values, heads: list[dict], reg_max: int, classes: int) -> np.ndarray:
    """NCHW 원시 head를 실제 DFL과 anchor grid로 `[B,4+nc,8400]`로 복원한다.

    박스의 64채널은 x/y/w/h가 아니라 4방향 거리의 16-bin 분포이다. 이를
    softmax·기댓값으로 거리로 바꾸고 각 셀 중심 0.5와 stride를 적용한다.
    클래스 출력은 아직 logit이므로 sigmoid를 한 번만 적용한다.
    """
    decoded = []
    assert len(values) == len(heads) == 6
    for i in range(0, len(heads), 2):
        boxes, logits = np.asarray(values[i]), np.asarray(values[i + 1])
        assert heads[i]["kind"] == "box_distribution" and heads[i + 1]["kind"] == "class_logits"
        batch, channels, height, width = boxes.shape
        assert channels == 4 * reg_max and logits.shape == (batch, classes, height, width)
        assert np.isfinite(boxes).all() and np.isfinite(logits).all(), "head에 NaN/Inf 발생"
        bins = boxes.reshape(batch, 4, reg_max, height * width)
        probabilities = np.exp(bins - bins.max(axis=2, keepdims=True))
        probabilities /= probabilities.sum(axis=2, keepdims=True)
        distances = (probabilities * np.arange(reg_max, dtype=np.float32)[None, None, :, None]).sum(axis=2)
        y, x = np.meshgrid(np.arange(height, dtype=np.float32), np.arange(width, dtype=np.float32), indexing="ij")
        anchor = np.stack((x.reshape(-1), y.reshape(-1)))[None] + 0.5
        lo, hi = anchor - distances[:, :2], anchor + distances[:, 2:]
        xywh = np.concatenate(((lo + hi) / 2, hi - lo), axis=1) * heads[i]["stride"]
        scores = 1 / (1 + np.exp(-np.clip(logits.reshape(batch, classes, -1), -80, 80)))
        decoded.append(np.concatenate((xywh, scores), axis=1))
    return np.concatenate(decoded, axis=2)


def load_test(yaml_path: Path, names: list[str]) -> tuple[list[Path], str]:
    """실제 YAML에서 고정 Test 목록을 읽는다. 새로운 split은 만들지 않는다."""
    import yaml
    config = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    assert class_names(config["names"]) == names
    root = local_path(config["path"], yaml_path.parent)
    manifest = local_path(config["test"], root)
    paths = [local_path(line, manifest.parent) for line in manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(set(paths)) == len(paths)
    return paths, digest(manifest)


def image_and_labels(path: Path):
    """한 이미지와 기존 YOLO GT를 같은 640×640 letterbox 좌표계로 맞춘다."""
    import cv2
    from ultralytics.data.augment import LetterBox
    bgr = cv2.imread(str(path))
    assert bgr is not None, path
    height, width = bgr.shape[:2]
    ratio = min(640 / height, 640 / width)
    left = round((640 - round(width * ratio)) / 2 - 0.1)
    top = round((640 - round(height * ratio)) / 2 - 0.1)
    rgb = LetterBox(new_shape=(640, 640), auto=False, scaleup=True)(image=bgr)[:, :, ::-1]
    labels = []
    for line in label_path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        c, x, y, w, h = map(float, line.split())
        assert c.is_integer() and 0 <= c < 5
        labels.append((c, (x - w / 2) * width * ratio + left, (y - h / 2) * height * ratio + top,
                       (x + w / 2) * width * ratio + left, (y + h / 2) * height * ratio + top))
    bounds = (left, top, left + width * ratio, top + height * ratio)
    return np.ascontiguousarray(rgb, dtype=np.float32), np.asarray(labels, dtype=np.float32).reshape(-1, 5), bounds


def metric_update(metric, prediction, labels, image: Path) -> None:
    """Ultralytics 기본 IoU 매칭과 AP 계산을 사용해 동일 조건 지표를 누적한다."""
    import torch
    from ultralytics.engine.validator import BaseValidator
    from ultralytics.utils.metrics import box_iou
    gt = torch.as_tensor(labels)
    matching = BaseValidator.match_predictions
    # 거대한 Validator/model을 만들지 않고 실제 SDK에 설치된 기본 매칭만 쓴다.
    thresholds = type("IoUThresholds", (), {"iouv": torch.linspace(0.5, 0.95, 10)})()
    correct = matching(thresholds, prediction[:, 5], gt[:, 0], box_iou(gt[:, 1:5], prediction[:, :4]))
    metric.update_stats({"tp": correct.numpy(), "conf": prediction[:, 4].numpy(), "pred_cls": prediction[:, 5].numpy(),
                         "target_cls": gt[:, 0].numpy(), "target_img": np.unique(gt[:, 0].numpy()), "im_name": str(image)})


def run(args, report: dict) -> None:
    """복원 동등성을 통과한 뒤 실제 고정 Test의 FP32와 INT8를 비교한다."""
    import onnx
    import onnxruntime as ort
    import tensorflow as tf
    tf.config.set_visible_devices([], "GPU")
    tf.config.threading.set_intra_op_parallelism_threads(4)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    import torch
    torch.set_num_threads(4)
    from hailo_sdk_client import ClientRunner, InferenceContext
    from ultralytics.utils.metrics import DetMetrics
    from ultralytics.utils.nms import non_max_suppression

    export = json.loads((args.reports / "hailo_yolo11s_export_v1.json").read_text(encoding="utf-8"))
    model_path = args.output / "amr_yolo11s.onnx"
    assert digest(model_path) == export["onnx_sha256"]
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model_path), options, providers=["CPUExecutionProvider"])
    graph = onnx.load(model_path)
    del graph.graph.output[:]
    for head in export["heads"]:
        graph.graph.output.append(onnx.helper.make_tensor_value_info(head["tensor_name"], onnx.TensorProto.FLOAT, head["shape_nchw"]))
    raw_session = ort.InferenceSession(graph.SerializeToString(), options, providers=["CPUExecutionProvider"])
    parity = []
    for sample in export["output_comparisons"]:
        rgb, _, _ = image_and_labels(Path(sample["image"]))
        nchw = rgb.transpose(2, 0, 1)[None] / 255.0
        full = session.run(None, {"images": nchw})[0]
        raw = raw_session.run(None, {"images": nchw})
        decoded = decode_heads(raw, export["heads"], export["reg_max"], len(export["classes"]))
        error = np.abs(full - decoded)
        parity.append({"image": sample["image"], "bbox_error_px": float(error[:, :4].max()),
                       "score_error": float(error[:, 4:].max())})
    report["raw_decoder_parity"] = parity
    assert all(x["bbox_error_px"] <= 0.05 and x["score_error"] <= 0.0002 for x in parity)
    print("RAW_HEAD_DECODER_PARITY_PASSED", flush=True)
    if args.decoder_only:
        report["status"] = "raw_decoder_parity_passed"
        return
    quant = json.loads((args.reports / "hailo_yolo11s_optimize_cpu_v1.json").read_text(encoding="utf-8"))
    assert quant["status"] == "actual_yolo_cpu_quantization_passed"
    assert digest(Path(quant["quantized_har"])) == quant["quantized_sha256"]
    names = dict(enumerate(export["classes"]))
    runner = ClientRunner(har=quant["quantized_har"])
    hn = runner.get_hn_dict()
    hn_path = args.output / "amr_yolo11s_quantized_hn.json"
    hn_path.write_text(json.dumps(hn, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert len(hn["net_params"]["output_layers_order"]) == 6
    for output_name, head in zip(hn["net_params"]["output_layers_order"], export["heads"]):
        assert head["node_name"] in hn["layers"][output_name]["original_names"]
    from collections import Counter
    report["layer_precision_modes"] = dict(Counter(layer.get("quantization_params", {}).get("precision_mode", "not_recorded")
                                                   for layer in hn["layers"].values()))
    report.update(settings={"imgsz": 640, "rect": False, "confidence": 0.001, "nms_iou": 0.7, "max_det": 300,
                            "multi_label": True, "sdk_context": "SDK_QUANTIZED", "sdk_device": "CPU", "limit_per_source": args.limit},
                  quantized_sha256=quant["quantized_sha256"], evaluation={}, status="evaluation_running")
    with tf.device("/CPU:0"), runner.infer_context(InferenceContext.SDK_QUANTIZED) as context:
        for source, yaml_path in zip(("aihub", "addverb", "loco"), args.test_yaml):
            images, manifest_hash = load_test(yaml_path, export["classes"])
            if args.limit:
                images = [images[int(i)] for i in np.linspace(0, len(images) - 1, min(args.limit, len(images)), dtype=int)]
            metrics = {mode: DetMetrics(names=names) for mode in ("fp32", "int8")}
            inference_seconds = {mode: 0.0 for mode in metrics}
            for start in range(0, len(images), args.chunk):
                chunk_paths = images[start:start + args.chunk]
                prepared = [image_and_labels(p) for p in chunk_paths]
                rgb = np.stack([x[0] for x in prepared])
                begin = time.monotonic()
                heads = runner.infer(context, rgb, batch_size=1)
                inference_seconds["int8"] += time.monotonic() - begin
                assert len(heads) == 6
                int8_prediction = decode_heads([np.asarray(x).transpose(0, 3, 1, 2) for x in heads], export["heads"], export["reg_max"], len(names))
                for i, (path, (pixels, gt, bounds)) in enumerate(zip(chunk_paths, prepared)):
                    begin = time.monotonic()
                    fp32_prediction = session.run(None, {"images": pixels.transpose(2, 0, 1)[None] / 255.0})[0]
                    inference_seconds["fp32"] += time.monotonic() - begin
                    for mode, prediction in (("fp32", fp32_prediction), ("int8", int8_prediction[i:i + 1])):
                        detection = non_max_suppression(torch.from_numpy(prediction), conf_thres=0.001, iou_thres=0.7,
                                                        multi_label=True, nc=len(names), max_det=300)[0].cpu()
                        # 일반 YOLO Validator가 scale_boxes 후 원본 크기에 자르는
                        # 것과 같은 효과이다. padding 바깥의 박스를 실제 영상 범위로
                        # 잘라 FP32/INT8 모두 동일한 좌표계에서 IoU를 계산한다.
                        detection[:, [0, 2]] = detection[:, [0, 2]].clamp(bounds[0], bounds[2])
                        detection[:, [1, 3]] = detection[:, [1, 3]].clamp(bounds[1], bounds[3])
                        metric_update(metrics[mode], detection, gt, path)
                print(f"EVALUATION {source} {min(start + args.chunk, len(images))}/{len(images)}", flush=True)
            result = {"images": len(images), "test_manifest_sha256": manifest_hash, "source_yaml": str(yaml_path)}
            for mode, metric in metrics.items():
                metric.process(plot=False)
                result[mode] = {"overall": dict(zip(("precision", "recall", "map50", "map50_95"), map(float, metric.mean_results()))),
                                "classes": metric.summary(decimals=6), "inference_seconds_with_sdk_setup": inference_seconds[mode]}
            result["delta_int8_minus_fp32"] = {key: result["int8"]["overall"][key] - result["fp32"]["overall"][key]
                                                for key in result["fp32"]["overall"]}
            report["evaluation"][source] = result
            save_report(args.report, report)
            print(json.dumps({source: result}, ensure_ascii=False, default=json_numpy, allow_nan=False), flush=True)
    report["status"] = "test_subset_evaluated" if args.limit else "full_fixed_test_evaluated"


def main() -> int:
    """평가 크기를 명시하며 부분 결과를 전체 Test 성능으로 보고하지 않는다."""
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=project / "data/processed/hailo_yolo11s_v1")
    parser.add_argument("--reports", type=Path, default=project / "reports")
    parser.add_argument("--test-yaml", type=Path, nargs=3, default=[project / f"data/processed/{name}/data.yaml" for name in
                        ("final_five_coco_synthetic_mixed_v1", "final_five_no_pallet/addverb", "final_five_class/loco_grouped_split_v3")])
    parser.add_argument("--limit", type=int, default=0, help="0이면 전체 고정 Test, 양수이면 출처별 균등 간격 부분 점검")
    parser.add_argument("--chunk", type=int, default=16)
    parser.add_argument("--decoder-only", action="store_true", help="양자화 전 raw head 복원 코드의 ONNX 동등성만 검사")
    parser.add_argument("--wait-for-quantization", action="store_true", help="진행 중 CPU 양자화의 성공 기록을 기다린 뒤 평가 시작")
    parser.add_argument("--wait-for-smoke", action="store_true", help="48장 실행 점검이 성공한 뒤 전체 Test 평가 시작")
    parser.add_argument("--report", type=Path, default=project / "reports/hailo_yolo11s_int8_accuracy_v1.json")
    args = parser.parse_args()
    assert os.name != "nt", "WSL Hailo 환경에서 실행하세요."
    assert args.chunk > 0 and args.limit >= 0
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_CONFIG_DIR"] = str(args.output / "ultralytics_settings")
    started = time.monotonic()
    report = {"status": "failed", "checked_at_utc": datetime.now(timezone.utc).isoformat(), "hef_created": False}
    try:
        if args.wait_for_quantization or args.wait_for_smoke:
            # 파일 생성만으로 성공을 판단하지 않고 SDK 완료 JSON을 확인한다.
            # 양자화 실패 기록이 생기면 평가를 강행하지 않는다. 시간 제한은
            # 유휴 프로세스가 무한히 남지 않도록 하는 운영상 보호 장치이다.
            deadline = time.monotonic() + 7200
            if args.wait_for_smoke:
                ready = args.reports / "hailo_yolo11s_int8_smoke_v1.json"
                wanted = "test_subset_evaluated"
            else:
                ready = args.reports / "hailo_yolo11s_optimize_cpu_v1.json"
                wanted = "actual_yolo_cpu_quantization_passed"
            print(f"WAITING_FOR {ready.name}", flush=True)
            while True:
                if ready.is_file():
                    try:
                        finished = json.loads(ready.read_text(encoding="utf-8"))
                    except json.JSONDecodeError:
                        # 보고서 기록 중인 찰나의 부분 JSON을 실패로 오인하지 않는다.
                        finished = {}
                    if finished.get("status") == wanted:
                        break
                    if finished.get("status") == "failed":
                        raise RuntimeError(finished.get("error", "이전 단계 실패"))
                if time.monotonic() >= deadline:
                    raise TimeoutError("선행 단계 완료 기록 대기 120분 초과")
                time.sleep(10)
        run(args, report)
    except Exception as exc:
        import traceback
        report.update(status="failed", error=str(exc), traceback=traceback.format_exc())
        print(report["traceback"], flush=True)
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        save_report(args.report, report)
        print(json.dumps({"status": report["status"], "report": str(args.report)}, ensure_ascii=False), flush=True)
    return 2 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
