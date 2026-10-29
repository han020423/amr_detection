"""평가가 끝난 YOLO11s INT8 HAR을 Hailo-10H용 HEF로 컴파일한다.

이 단계는 기존 양자화 결과를 장치 실행 형식으로 배치하는 과정이다.
학습·calibration·양자화를 다시 수행하거나 원본 데이터와 가중치를 수정하지
않는다. 성공 기록과 실제 파일 해시를 함께 검사해 오래된 HAR 또는 다른
클래스의 모델을 잘못 컴파일하지 않도록 한다.

현재 모델은 DFL 박스 분포와 클래스 logit head 6개를 출력한다. HEF 생성이
박스 디코딩·NMS 구현이나 실기기 정확도·FPS 검증까지 완료했다는 의미는
아니다. 기존 evaluate_hailo_yolo.py의 복원 방식은 호스트 구현의 기준이다.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import sys
import time
import traceback

from prepare_hailo_yolo import class_names, digest, local_path


def save_report(path: Path, report: dict) -> None:
    """실행 중에도 단계가 남도록 JSON을 완성한 뒤 원자적으로 교체한다."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                    allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def head_contract(hn: dict, classes: list[str]) -> list[dict]:
    """실제 HN의 head 크기·채널을 검사하고 호스트 후처리 계약을 기록한다.

    공식 COCO 모델의 80개 클래스를 사용하지 않는다. 현재 YAML과 export
    기록에서 검증한 클래스 수, reg_max=16의 박스 채널 64개를 기준으로 한다.
    출력 순서도 임의로 바꾸지 않고 실제 HN의 output_layers_order를 보존한다.
    """
    outputs = []
    expected = {(size, channel) for size in (80, 40, 20)
                for channel in (64, len(classes))}
    actual = []
    for name in hn["net_params"]["output_layers_order"]:
        shape = hn["layers"][name]["output_shapes"][0]
        if len(shape) != 4 or shape[1] != shape[2]:
            raise ValueError(f"예상과 다른 NHWC 출력: {name}, {shape}")
        actual.append((shape[1], shape[3]))
        outputs.append({"name": name, "shape_nhwc": shape,
                        "stride": 640 // shape[1],
                        "kind": "box_distribution" if shape[3] == 64 else "class_logits"})
    if len(outputs) != 6 or set(actual) != expected:
        raise ValueError(f"현재 5-class YOLO11s의 6개 출력 head와 불일치: {actual}")
    return outputs


def verify_hef(path: Path, report: dict) -> None:
    """SDK의 HEF parser로 저장 파일을 다시 읽고 실제 payload 체크섬을 검사한다.

    HailoRT나 실기기는 설치/연결하지 않는다. 이 검사는 잘못된 파일 형식,
    손상된 payload 및 다른 네트워크의 출력을 구분하는 오프라인 검사이다.
    SDK 메타데이터의 예상 FPS는 실측 FPS가 아니므로 그대로 구분해 기록한다.
    """
    import xxhash
    from hailo_sdk_client.allocator.hef_wrapper import HefWrapper
    from hailo_sdk_client.allocator import hef_pb2

    assert digest(path) == report["hef_sha256"], "저장된 HEF의 SHA-256 불일치"
    raw = path.read_bytes()
    wrapper = HefWrapper(raw)
    header = wrapper.hef_header
    assert xxhash.xxh3_64(raw[header.size:]).intdigest() == header.hash, "HEF payload 체크섬 불일치"
    if header.version >= 3:
        proto = raw[header.size:header.size + header.proto_size]
        assert xxhash.xxh3_64(proto).intdigest() == header.hef_proto_signature, "HEF protobuf 서명 불일치"
    groups = []
    for group in wrapper.network_groups:
        names = list(group.sorted_outputs_order)
        assert names == [head["name"] for head in report["heads"]], (names, report["heads"])
        # DFC 5.4가 생성한 실제 HEF에서는 바깥 network_group_name이 빈 문자열이고,
        # 이름은 network_group_metadata에 저장된다. 추측한 필드나 파일명이 아니라
        # 실제 metadata 및 connected_components_names를 함께 대조한다.
        name = group.network_group_metadata.network_group_name
        assert list(group.connected_components_names) == ["amr_yolo11s"]
        groups.append({"name": name,
                       "contexts": len(group.contexts), "outputs_order": names,
                       "compiler_estimated_bottleneck_fps_not_measured": group.network_group_metadata.bottleneck_fps})
    assert len(groups) == 1 and groups[0]["name"] == "amr_yolo11s"
    report.update(hef_file_verified=True, hef_verification={
        "method": "SDK HefWrapper, SHA-256, payload xxhash3 and protobuf signature",
        "hef_version": header.version,
        "protobuf_hw_arch": hef_pb2.ProtoHEFHwArch.Name(wrapper.hef_proto.header.hw_arch),
        "network_groups": groups,
        "hardware_execution_verified": False,
    })


def run(args, report: dict) -> None:
    """성공한 선행 결과와 원본 해시를 확인한 후 SDK 공개 compile API만 호출한다."""
    import yaml

    exported = json.loads((args.reports / "hailo_yolo11s_export_v1.json").read_text(encoding="utf-8"))
    parsed = json.loads((args.reports / "hailo_yolo11s_parse_v1.json").read_text(encoding="utf-8"))
    quantized = json.loads((args.reports / "hailo_yolo11s_optimize_cpu_v1.json").read_text(encoding="utf-8"))
    accuracy = json.loads((args.reports / "hailo_yolo11s_int8_accuracy_v1.json").read_text(encoding="utf-8"))
    assert exported["status"] == "onnx_export_and_parity_passed"
    assert parsed["status"] == "hailo10h_parse_passed" and parsed["hw_arch"] == "hailo10h"
    assert quantized["status"] == "actual_yolo_cpu_quantization_passed"
    assert accuracy["status"] == "full_fixed_test_evaluated"
    assert metadata.version("hailo-dataflow-compiler") == "5.4.0"
    assert digest(args.har) == quantized["quantized_sha256"] == accuracy["quantized_sha256"]
    checkpoint = local_path(exported["checkpoint"], args.reports)
    dataset = local_path(exported["dataset"], args.reports)
    assert digest(checkpoint) == exported["checkpoint_sha256_after"]
    with dataset.open(encoding="utf-8") as handle:
        classes = class_names(yaml.safe_load(handle)["names"])
    assert classes == exported["classes"] == parsed["classes"]
    assert exported["reg_max"] == 16 and exported["input_shape"] == [1, 3, 640, 640]
    report.update(input_har=str(args.har), input_har_sha256=digest(args.har),
                  checkpoint=str(checkpoint), checkpoint_sha256=digest(checkpoint),
                  dataset=str(dataset), classes=classes, sdk_version="5.4.0",
                  input="640x640 RGB, 0..255; /255 normalization is inside the model",
                  host_postprocessing="DFL/grid decoding, sigmoid, NMS, original-image coordinate restoration",
                  test_images=sum(result["images"] for result in accuracy["evaluation"].values()),
                  hardware_execution_verified=False, hardware_fps_measured=False)

    # 컴파일에 GPU 추론은 필요하지 않다. 기존 TF Blackwell 커널 오류를 피하기
    # 위해 이 실행 프로세스에서만 GPU를 숨긴다. 시스템/다른 학습 환경은 그대로 둔다.
    import tensorflow as tf
    tf.config.set_visible_devices([], "GPU")
    tf.config.threading.set_intra_op_parallelism_threads(4)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    from hailo_sdk_client import ClientRunner

    runner = ClientRunner(hw_arch="hailo10h", har=str(args.har))
    assert runner.hw_arch == "hailo10h" and str(runner.state) == "quantized_model"
    report.update(actual_hw_arch=runner.hw_arch, state_before=str(runner.state),
                  heads=head_contract(runner.get_hn_dict(), classes), status="compilation_running",
                  pid=os.getpid(), compile_started_at_utc=datetime.now(timezone.utc).isoformat())
    save_report(args.report, report)
    print("HEF_COMPILE_START hailo10h, existing quantized HAR, no re-optimization", flush=True)
    started = time.monotonic()
    hef = runner.compile()
    assert isinstance(hef, bytes) and len(hef) > 0 and hef == runner.hef
    assert str(runner.state) == "compiled_model" and runner.hw_arch == "hailo10h"
    # 배타적 파일 생성으로 기존 HEF를 덮어쓰지 않는다. SDK가 끝까지 성공한
    # 경우에만 저장한다. 실기기 미연결 상태이므로 실행 정확도 검증과 구분한다.
    with args.hef.open("xb") as handle:
        handle.write(hef)
    report.update(hef_created=True, hef=str(args.hef))
    assert args.hef.read_bytes() == hef
    assert digest(args.har) == report["input_har_sha256"]
    assert digest(checkpoint) == report["checkpoint_sha256"]
    report.update(status="hailo10h_hef_compiled", hef_created=True, hef=str(args.hef),
                  hef_bytes=args.hef.stat().st_size, hef_sha256=digest(args.hef),
                  compile_seconds=round(time.monotonic() - started, 2),
                  state_after=str(runner.state), input_har_unchanged=True, checkpoint_unchanged=True)
    verify_hef(args.hef, report)


def main() -> int:
    """WSL 전용 환경에서 실행하며 기존 HEF와 이전 실행 기록은 덮어쓰지 않는다."""
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--har", type=Path, default=project / "data/processed/hailo_yolo11s_v1/amr_yolo11s_quantized.har")
    parser.add_argument("--hef", type=Path, default=project / "data/processed/hailo_yolo11s_v1/amr_yolo11s_hailo10h.hef")
    parser.add_argument("--reports", type=Path, default=project / "reports")
    parser.add_argument("--report", type=Path, default=project / "reports/hailo_yolo11s_compile_v1.json")
    parser.add_argument("--verify-only", action="store_true", help="기존 성공 HEF의 형식·체크섬만 재검사; 컴파일 미실행")
    args = parser.parse_args()
    assert os.name != "nt", "기존 WSL Hailo 전용 환경에서 실행하세요."
    if args.verify_only:
        # 완료된 HEF를 다시 만들거나 실패 기록을 성공으로 덮어쓰지 않는다.
        report = json.loads(args.report.read_text(encoding="utf-8"))
        assert report["status"] == "hailo10h_hef_compiled"
        assert local_path(report["hef"], args.report.parent).resolve() == args.hef.resolve()
        verify_hef(args.hef, report)
        report["verified_at_utc"] = datetime.now(timezone.utc).isoformat()
        save_report(args.report, report)
        print(json.dumps(report["hef_verification"], ensure_ascii=False), flush=True)
        return 0
    assert args.har.is_file(), args.har
    assert not args.hef.exists(), "기존 HEF 보존: 다른 --hef 경로를 지정하세요."
    assert not args.report.exists(), "이전 실행 기록 보존: 다른 --report 경로를 지정하세요."
    assert args.hef.parent.is_dir() and args.report.parent.is_dir()
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", "")
    report = {"status": "preflight", "hef_created": False,
              "requested_hw_arch": "hailo10h", "started_at_utc": datetime.now(timezone.utc).isoformat()}
    started = time.monotonic()
    try:
        run(args, report)
    except Exception as exc:
        report.update(status="failed", error=str(exc), traceback=traceback.format_exc())
        print(report["traceback"], flush=True)
    finally:
        report.update(elapsed_seconds=round(time.monotonic() - started, 2),
                      finished_at_utc=datetime.now(timezone.utc).isoformat())
        save_report(args.report, report)
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "hailo10h_hef_compiled" else 2


if __name__ == "__main__":
    raise SystemExit(main())
