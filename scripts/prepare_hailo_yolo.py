"""선택된 사용자 YOLO 가중치를 ONNX로 변환·검증하고 Hailo-10H로 파싱한다.

export는 원본 .pt를 덮어쓰지 않고 별도 processed 폴더에 ONNX만 생성한다.
실제 데이터 YAML과 가중치의 클래스가 일치해야 한다. Train 이미지 일부에
동일한 letterbox/RGB/정규화를 적용해 PyTorch와 ONNX Runtime 출력을 비교한다.
이는 변환 동등성 검사이며 mAP 평가 또는 INT8 정확도 평가가 아니다.

parse는 설치된 공식 YOLO11s 설정의 종료 노드를 실제 ONNX 그래프와 대조한다.
YOLO의 박스 디코딩/DFL/NMS까지 무리하게 파싱하지 않고, 3개 크기의 박스·클래스
head 6개를 출력으로 사용한다. 이 단계에서는 calibration·양자화·HEF를 만들지
않는다. SDK의 TF 보조 처리는 CPU에 두며 기존 Windows 학습 환경은 사용하지 않는다.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import sys
import time


def digest(path: Path) -> str:
    """큰 가중치를 한 번에 메모리에 읽지 않고 원본 변경 여부를 확인한다."""
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def local_path(value: str, relative_to: Path) -> Path:
    """Windows에서 작성된 기존 manifest 경로를 WSL의 실제 파일로 연결한다.

    데이터 YAML이나 train.txt 자체는 수정하지 않는다. 현재 확인한 WSL의
    /mnt/<drive> 마운트 규칙을 이용하며 파일 존재 여부는 호출부에서 검사한다.
    """
    win = PureWindowsPath(value)
    if os.name != "nt" and win.drive:
        return Path("/mnt") / win.drive[0].lower() / Path(*win.parts[1:])
    result = Path(value)
    return result if result.is_absolute() else relative_to / result


def class_names(names) -> list[str]:
    """class ID가 0부터 연속인지 검증하고 실제 이름 순서를 보존한다."""
    if isinstance(names, list):
        return names
    indexed = {int(k): v for k, v in names.items()}
    assert sorted(indexed) == list(range(len(indexed))), "클래스 ID가 연속되지 않음"
    return [indexed[i] for i in range(len(indexed))]


def export_model(args, report: dict) -> None:
    """FP32·고정 크기 ONNX를 생성하고 실제 Train 입력의 출력 동등성을 검사한다."""
    import cv2
    import numpy as np
    import onnx
    import onnxruntime as ort
    import torch
    import yaml
    from ultralytics import YOLO
    from ultralytics.data.augment import LetterBox

    torch.set_num_threads(4)
    cv2.setNumThreads(1)
    assert not (args.output / "amr_yolo11s.onnx").exists(), "기존 변환 결과를 덮어쓰지 않습니다. 다른 --output 경로를 사용하세요."
    with args.dataset.open(encoding="utf-8") as handle:
        dataset = yaml.safe_load(handle)
    model = YOLO(str(args.checkpoint))
    names = class_names(model.names)
    assert names == class_names(dataset["names"]), "가중치와 데이터 YAML의 클래스 불일치"
    report["classes"] = names
    report["reg_max"] = int(model.model.model[-1].reg_max)
    report["checkpoint_sha256_before"] = digest(args.checkpoint)
    report["packages"] = {name: metadata.version(name) for name in ("torch", "ultralytics", "onnx", "onnxruntime")}

    # Ultralytics는 모델의 pt_path 옆에 export한다. 메모리에 로드된 모델의 출력
    # 기준 경로만 바꿔 원본 weights 폴더에 파일을 생성하거나 수정하지 않는다.
    model.model.pt_path = str(args.output / "amr_yolo11s.pt")
    exported = Path(model.export(format="onnx", imgsz=args.size, batch=1, device="cpu",
                                 half=False, dynamic=False, simplify=False, opset=args.opset, nms=False))
    graph = onnx.load(exported)
    onnx.checker.check_model(graph)
    assert len(graph.graph.input) == 1 and len(graph.graph.output) == 1
    input_shape = [v.dim_value for v in graph.graph.input[0].type.tensor_type.shape.dim]
    assert input_shape == [1, 3, args.size, args.size], input_shape
    report["onnx"] = str(exported)
    report["onnx_sha256"] = digest(exported)
    report["input_shape"] = input_shape
    report["export_settings"] = {"precision": "FP32", "opset": args.opset, "dynamic": False, "nms": False, "simplify": False}

    inferred = onnx.shape_inference.infer_shapes(graph)
    shapes = {v.name: [d.dim_value for d in v.type.tensor_type.shape.dim]
              for v in list(inferred.graph.value_info) + list(inferred.graph.output)}
    zoo_yaml = args.zoo_root / "hailo_model_zoo/cfg/networks/yolov11s.yaml"
    with zoo_yaml.open(encoding="utf-8") as handle:
        zoo_config = yaml.safe_load(handle)
    by_name = {node.name: node for node in graph.graph.node}
    heads = []
    for node_name in zoo_config["parser"]["nodes"][1]:
        assert node_name in by_name, f"공식 설정과 실제 그래프의 종료 노드 불일치: {node_name}"
        node = by_name[node_name]
        assert node.op_type == "Conv"
        shape = shapes[node.output[0]]
        assert len(shape) == 4 and shape[0] == 1 and shape[2] == shape[3]
        kind = "box_distribution" if "/cv2." in node_name else "class_logits"
        expected_channels = 4 * report["reg_max"] if kind == "box_distribution" else len(names)
        assert shape[1] == expected_channels, (node_name, shape)
        heads.append({"node_name": node_name, "tensor_name": node.output[0], "shape_nchw": shape,
                      "kind": kind, "stride": args.size // shape[2]})
    assert len(heads) == 6 and sorted({h["stride"] for h in heads}) == [8, 16, 32]
    report["heads"] = heads
    report["official_parser_config"] = {"path": str(zoo_yaml), "sha256": digest(zoo_yaml)}

    root = local_path(dataset["path"], args.dataset.parent)
    train_manifest = local_path(dataset["train"], root)
    paths = list(dict.fromkeys(train_manifest.read_text(encoding="utf-8").splitlines()))
    # Train 전체에 걸쳐 간격을 두고 입력을 선택한다. 이 단계는 변환 동등성
    # 검사이므로 합성 입력도 허용한다. 실제 calibration은 실사만 별도 선별한다.
    # 라벨을 편집하거나 Test에서 유리한 이미지를 골라내는 작업은 하지 않는다.
    indices = np.linspace(0, len(paths) - 1, args.samples, dtype=int)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(exported), options, providers=["CPUExecutionProvider"])
    model.model.float().cpu().eval()
    model.model.fuse(verbose=False)
    preprocess = LetterBox(new_shape=(args.size, args.size), auto=False, scaleup=True)
    comparisons = []
    for index in indices:
        path = local_path(paths[int(index)], train_manifest.parent)
        assert path.is_file(), path
        bgr = cv2.imread(str(path))
        assert bgr is not None, path
        rgb = preprocess(image=bgr)[:, :, ::-1]
        array = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
        with torch.inference_mode():
            prediction = model.model(torch.from_numpy(array))
        expected = prediction[0].numpy() if isinstance(prediction, tuple) else prediction.numpy()
        actual = session.run(None, {session.get_inputs()[0].name: array})[0]
        assert actual.shape == expected.shape and actual.shape[1] == 4 + len(names)
        delta = np.abs(actual - expected)
        boxes_error = float(delta[:, :4].max())
        scores_error = float(delta[:, 4:].max())
        # 좌표와 확률은 값의 규모가 달라 하나의 임계값으로 비교하지 않는다.
        # FP32 연산의 작은 반올림 오차만 허용하고 기준과 실제 오차를 기록한다.
        passed = bool(boxes_error <= 0.05 and scores_error <= 0.0002)
        comparisons.append({"image": str(path), "shape": list(actual.shape), "bbox_max_abs_error_px": boxes_error,
                            "score_max_abs_error": scores_error, "passed": passed})
        print(json.dumps(comparisons[-1], ensure_ascii=False), flush=True)
    report["output_comparisons"] = comparisons
    report["output_parity_passed"] = all(item["passed"] for item in comparisons)
    report["checkpoint_sha256_after"] = digest(args.checkpoint)
    assert report["checkpoint_sha256_before"] == report["checkpoint_sha256_after"], "원본 가중치 해시 변경"
    assert report["output_parity_passed"], "PyTorch와 ONNX 출력 차이가 허용 범위를 초과함"
    report["status"] = "onnx_export_and_parity_passed"


def parse_model(args, report: dict) -> None:
    """사용자 ONNX의 head를 파싱하고 실제 HN 출력 정보 및 비양자화 HAR를 저장한다."""
    import tensorflow as tf
    tf.config.set_visible_devices([], "GPU")
    # 절대 경로의 Python으로 실행해도 SDK가 호출하는 onnxsim 등의 자식 CLI는
    # 같은 venv에서 찾도록 한다. 시스템 Python이나 다른 환경에 의존하지 않는다.
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    from hailo_sdk_client import ClientRunner

    export_report = json.loads((args.reports / "hailo_yolo11s_export_v1.json").read_text(encoding="utf-8"))
    assert export_report["status"] == "onnx_export_and_parity_passed"
    assert export_report["checkpoint_sha256_after"] == digest(args.checkpoint)
    onnx_path = args.output / "amr_yolo11s.onnx"
    assert export_report["onnx_sha256"] == digest(onnx_path), "내보낸 ONNX 해시 불일치"
    assert not (args.output / "amr_yolo11s_parsed.har").exists(), "기존 HAR를 덮어쓰지 않습니다."
    runner = ClientRunner(hw_arch="hailo10h")
    hn, _ = runner.translate_onnx_model(str(onnx_path), net_name="amr_yolo11s",
                                      end_node_names=[h["node_name"] for h in export_report["heads"]],
                                      net_input_shapes={"images": [1, 3, args.size, args.size]})
    hn_object = json.loads(hn) if isinstance(hn, str) else hn
    hn_path = args.output / "amr_yolo11s_hn.json"
    hn_path.write_text(json.dumps(hn_object, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    har = args.output / "amr_yolo11s_parsed.har"
    runner.save_har(str(har))
    report.update(status="hailo10h_parse_passed", sdk_version=metadata.version("hailo-dataflow-compiler"),
                  onnx=str(onnx_path), onnx_sha256=digest(onnx_path), classes=export_report["classes"],
                  heads=export_report["heads"], parsed_har=str(har), parsed_har_sha256=digest(har),
                  hn=str(hn_path), runner_state=str(runner.state))


def verify_parsed_model(args, report: dict) -> None:
    """자동 단순화 그래프와 파싱된 FP32 head가 원래 ONNX와 동등한지 확인한다.

    파서 성공만으로 정확한 변환이라고 결론 내리지 않는다. 원본과 단순화된
    ONNX의 전체 출력, 단순화 ONNX와 SDK_NATIVE의 head 출력 6개를 비교한다.
    SDK는 NHWC, ONNX는 NCHW이므로 축 순서를 명시적으로 맞춘다. 이는 작은
    입력 집합의 변환 검증이며 실제 Test mAP 또는 양자화 평가를 대신하지 않는다.
    """
    import cv2
    import numpy as np
    import onnx
    import onnxruntime as ort
    import tensorflow as tf
    tf.config.set_visible_devices([], "GPU")
    tf.config.threading.set_intra_op_parallelism_threads(4)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    from hailo_sdk_client import ClientRunner, InferenceContext
    from ultralytics.data.augment import LetterBox

    exported = json.loads((args.reports / "hailo_yolo11s_export_v1.json").read_text(encoding="utf-8"))
    parsed = json.loads((args.reports / "hailo_yolo11s_parse_v1.json").read_text(encoding="utf-8"))
    assert parsed["status"] == "hailo10h_parse_passed"
    har = args.output / "amr_yolo11s_parsed.har"
    assert digest(har) == parsed["parsed_har_sha256"]
    original = args.output / "amr_yolo11s.onnx"
    assert digest(original) == exported["onnx_sha256"]
    simplified = args.output / "amr_yolo11s.sim.onnx"
    effective = simplified if simplified.is_file() else original
    graph = onnx.load(effective)
    onnx.checker.check_model(graph)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    options.inter_op_num_threads = 1
    original_session = ort.InferenceSession(str(original), options, providers=["CPUExecutionProvider"])
    simplified_session = ort.InferenceSession(str(effective), options, providers=["CPUExecutionProvider"])
    # 출력 head 추가는 메모리의 진단용 그래프에만 적용한다. 저장된 원본
    # ONNX와 HAR는 검증 입력으로만 읽고 수정하지 않는다.
    del graph.graph.output[:]
    for head in exported["heads"]:
        graph.graph.output.append(onnx.helper.make_tensor_value_info(head["tensor_name"], onnx.TensorProto.FLOAT, head["shape_nchw"]))
    head_session = ort.InferenceSession(graph.SerializeToString(), options, providers=["CPUExecutionProvider"])
    hn = json.loads((args.output / "amr_yolo11s_hn.json").read_text(encoding="utf-8"))
    outputs = hn["net_params"]["output_layers_order"]
    assert len(outputs) == len(exported["heads"]) == 6
    mapped = []
    for name, head in zip(outputs, exported["heads"]):
        layer = hn["layers"][name]
        assert head["node_name"] in layer["original_names"], (name, layer["original_names"])
        b, c, h, w = head["shape_nchw"]
        assert layer["output_shapes"][0][1:] == [h, w, c]
        mapped.append({"hailo_output": name, "onnx_node": head["node_name"], "shape_nhwc": layer["output_shapes"][0], "kind": head["kind"]})
    preprocess = LetterBox(new_shape=(args.size, args.size), auto=False, scaleup=True)
    inputs = []
    comparison = []
    reference_heads = []
    for sample in exported["output_comparisons"]:
        bgr = cv2.imread(sample["image"])
        assert bgr is not None, sample["image"]
        rgb = preprocess(image=bgr)[:, :, ::-1]
        nchw = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
        name = original_session.get_inputs()[0].name
        a = original_session.run(None, {name: nchw})[0]
        b = simplified_session.run(None, {name: nchw})[0]
        difference = np.abs(a - b)
        passed = bool(difference[:, :4].max() <= 0.05 and difference[:, 4:].max() <= 0.0002)
        comparison.append({"image": sample["image"], "simplified_bbox_max_abs_error_px": float(difference[:, :4].max()),
                           "simplified_score_max_abs_error": float(difference[:, 4:].max()), "simplified_passed": passed})
        inputs.append(np.ascontiguousarray(nchw.transpose(0, 2, 3, 1)))
        reference_heads.append(head_session.run(None, {name: nchw}))
    runner = ClientRunner(har=str(har))
    with tf.device("/CPU:0"), runner.infer_context(InferenceContext.SDK_NATIVE) as context:
        predictions = runner.infer(context, np.concatenate(inputs, axis=0), batch_size=1)
    # DFC 5.4의 InferenceModel.run은 배치 결과를 head별로 연결하여 반환한다.
    # 이미지 9개와 출력 6개를 혼동하지 않도록 실제 반환 차원을 확인한 뒤
    # 이미지별 비교용으로 재배열한다. SDK 내부 구현이나 원본 모델은 바꾸지 않는다.
    assert isinstance(predictions, (list, tuple)) and len(predictions) == len(outputs)
    report["sdk_return_shapes"] = [list(np.asarray(value).shape) for value in predictions]
    report["tensorflow_visible_gpus"] = [device.name for device in tf.config.get_visible_devices("GPU")]
    for value, mapping in zip(predictions, mapped):
        assert list(np.asarray(value).shape) == [len(inputs), *mapping["shape_nhwc"][1:]]
    image_predictions = [[np.asarray(value)[i] for value in predictions] for i in range(len(inputs))]
    for entry, expected, item in zip(image_predictions, reference_heads, comparison):
        assert len(entry) == 6
        head_comparison = []
        for index, (actual, reference) in enumerate(zip(entry, expected)):
            actual = np.asarray(actual)
            if actual.ndim == 3:
                actual = actual[None]
            actual = actual.transpose(0, 3, 1, 2)
            assert actual.shape == reference.shape
            error = float(np.abs(actual - reference).max())
            passed = bool(np.allclose(actual, reference, rtol=0.001, atol=0.001))
            head_comparison.append({"output": outputs[index], "max_abs_error": error, "passed": passed})
        item["sdk_native_heads"] = head_comparison
        item["sdk_native_passed"] = all(h["passed"] for h in head_comparison)
        print(json.dumps(item, ensure_ascii=False), flush=True)
    report.update(classes=exported["classes"], effective_onnx=str(effective), effective_onnx_sha256=digest(effective),
                  head_mapping=mapped, comparisons=comparison, inference_context="SDK_NATIVE",
                  inference_device="CPU", checkpoint_sha256_after=digest(args.checkpoint))
    assert report["checkpoint_sha256_after"] == exported["checkpoint_sha256_before"]
    assert all(x["simplified_passed"] and x["sdk_native_passed"] for x in comparison)
    assert digest(har) == parsed["parsed_har_sha256"], "검증 후 HAR 변경"
    report["status"] = "simplified_and_hailo_native_parity_passed"


def main() -> int:
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("export", "parse", "verify"))
    parser.add_argument("--checkpoint", type=Path, default=project / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt")
    parser.add_argument("--dataset", type=Path, default=project / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml")
    parser.add_argument("--output", type=Path, default=project / "data/processed/hailo_yolo11s_v1")
    parser.add_argument("--reports", type=Path, default=project / "reports")
    parser.add_argument("--zoo-root", type=Path, default=Path.home() / "amr-hailo/model_zoo")
    parser.add_argument("--size", type=int, default=640)
    parser.add_argument("--samples", type=int, default=9)
    parser.add_argument("--opset", type=int, default=13)
    args = parser.parse_args()
    if platform.system() != "Linux":
        parser.error("WSL Hailo 환경에서 실행하세요. Windows 학습 환경은 변경하지 않습니다.")
    if args.samples < 1:
        parser.error("검증 입력은 최소 1개가 필요합니다.")
    args.output.mkdir(parents=True, exist_ok=True)
    args.reports.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_AUTOINSTALL"] = "false"
    settings = args.output / "ultralytics_settings"
    settings.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_CONFIG_DIR"] = str(settings)
    started = time.monotonic()
    report = {"stage": args.stage, "checked_at_utc": datetime.now(timezone.utc).isoformat(),
              "checkpoint": str(args.checkpoint), "dataset": str(args.dataset), "hw_arch": "hailo10h",
              "status": "failed", "quantized": False, "hef_created": False}
    try:
        if args.stage == "export":
            export_model(args, report)
        elif args.stage == "parse":
            parse_model(args, report)
        else:
            verify_parsed_model(args, report)
    except Exception as exc:
        import traceback
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
        print(report["traceback"], flush=True)
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 2)
        report_path = args.reports / f"hailo_yolo11s_{args.stage}_v1.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": report["status"], "report": str(report_path)}, ensure_ascii=False), flush=True)
    return 2 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
