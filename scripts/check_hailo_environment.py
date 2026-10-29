"""Hailo-10H 변환 환경을 점검하고 실제 준비 상태를 JSON으로 기록한다.

Windows 학습용 PyTorch 환경과 Linux Hailo 환경은 목적이 다르다. 따라서 이
파일은 학습이나 데이터 변환을 수행하지 않으며, WSL의 독립 가상환경에서
실행한다. NVIDIA 드라이버가 GPU를 표시하는 것과 Hailo SDK가 GPU 양자화를
수행하는 것은 다른 조건이므로 각각 따로 기록한다.

공식 Model Zoo 소스를 내려받았다는 사실만으로 SDK 설치 완료라고 판정하지
않는다. SDK 패키지/CLI 및 TensorFlow의 실제 GPU 연산은 별도 검증 대상이다.
--gpu-test는 SDK 설치 뒤 실행한다. SDK 미설치와 실제 초기화 실패를 구분한다.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from datetime import datetime, timezone


EXPECTED_VERSION = "5.4.0"
EXPECTED_MODEL_ZOO_COMMIT = "49039700f5c1aff9063e028c3bc55ef174371b36"


def run_command(argv: list[str], timeout: int = 30) -> dict:
    """쉘 확장 없이 검사 명령을 실행하고 실패 상태도 그대로 기록한다."""
    # 인수를 리스트로 전달해 경로의 공백 등이 쉘 명령으로 해석되지 않게 한다.
    try:
        result = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
        return {
            "ok": result.returncode == 0,
            "returncode": result.returncode,
            "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip(),
        }
    except subprocess.TimeoutExpired as exc:
        # 첫 GPU 연산은 PTX JIT 때문에 늦어질 수 있다. 시간 초과를 호환성
        # 실패로 단정하지 않고, 그때까지 출력된 진단 내용을 보존한다.
        def decode(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else value

        return {"ok": False, "timed_out": True, "error": str(exc),
                "stdout": decode(exc.stdout), "stderr": decode(exc.stderr)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def package_version(name: str) -> str | None:
    """미설치 상태를 임의의 버전으로 채우지 않고 None으로 기록한다."""
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def check_onnx() -> dict:
    """메모리에 작은 연산 그래프를 만들어 ONNX 도구의 실제 동작을 확인한다."""
    # 실제 모델 export는 다음 단계다. 여기서는 기존 가중치에 손대지 않고
    # ONNX 검사기와 CPU 런타임이 정상 설치됐는지만 작은 덧셈으로 확인한다.
    try:
        import numpy as np
        import onnx
        from onnx import TensorProto, helper
        import onnxruntime as ort

        graph = helper.make_graph(
            [helper.make_node("Add", ["x", "y"], ["z"])],
            "environment_smoke_test",
            [helper.make_tensor_value_info(n, TensorProto.FLOAT, [1]) for n in ("x", "y")],
            [helper.make_tensor_value_info("z", TensorProto.FLOAT, [1])],
        )
        model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
        model.ir_version = 8
        onnx.checker.check_model(model)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(
            model.SerializeToString(), options, providers=["CPUExecutionProvider"]
        )
        actual = session.run(None, {"x": np.array([1], np.float32), "y": np.array([2], np.float32)})
        np.testing.assert_array_equal(actual[0], np.array([3], np.float32))
        return {"ok": True, "output": actual[0].tolist(), "provider": "CPUExecutionProvider"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def check_tensorflow_gpu(enabled: bool) -> dict:
    """GPU에서 연산을 실행해 검사하고 CPU 대체 실행은 성공으로 처리하지 않는다."""
    if not enabled:
        return {"tested": False, "reason": "SDK 설치 후 --gpu-test로 실제 연산 검사 필요"}
    if importlib.util.find_spec("tensorflow") is None:
        return {"tested": False, "reason": "TensorFlow 미설치; SDK에 맞는 의존성 설치 필요"}
    # 별도 프로세스로 실행해 검사가 멈추거나 CUDA 오류가 나도 기본 환경 보고를
    # 남길 수 있게 한다. TensorFlow 검사는 DFC 전체 optimize 검증을 대체하지 않는다.
    code = (
        "import tensorflow as tf, json; "
        "tf.config.set_soft_device_placement(False); "
        "g=tf.config.list_physical_devices('GPU'); assert g, 'No TensorFlow GPU'; "
        "[tf.config.experimental.set_memory_growth(d, True) for d in g]; "
        # cuBLAS/cuDNN 합성곱만 통과해도 TensorFlow 자체의 Add/Random 커널은
        # Blackwell에서 실패할 수 있다. SDK 초기화와 같은 커널도 검사한다.
        "exec(\"with tf.device('/GPU:0'):\\n a=tf.constant([[1.,2.]])\\n b=tf.constant([[3.],[4.]])\\n c=tf.matmul(a,b)\\n d=tf.nn.conv2d(tf.ones([1,8,8,3]),tf.ones([3,3,3,4]),strides=1,padding='VALID')\\n e=tf.constant(0.0)+1.0\\n f=tf.random.normal([1,4,4,2])\"); "
        "assert all('GPU' in x.device for x in (c,d,e,f)); "
        "assert float(c.numpy()[0,0]) == 11.; "
        "assert float(d.numpy()[0,0,0,0]) == 27.; "
        "assert float(e.numpy())==1.; f.numpy(); "
        "print(json.dumps({'version':tf.__version__,'device':c.device,'result':c.numpy().tolist(),'conv_shape':d.shape.as_list()}))"
    )
    return {"tested": True, **run_command([sys.executable, "-c", code], timeout=60)}


def check_torch_gpu(enabled: bool) -> dict:
    """DFC 5.4.0이 요구하는 PyTorch에서 실제 CUDA·cuDNN 연산을 확인한다."""
    if not enabled:
        return {"tested": False, "reason": "--gpu-test 지정 시 실제 GPU 연산 검사"}
    if importlib.util.find_spec("torch") is None:
        return {"tested": False, "reason": "PyTorch 미설치"}
    code = (
        "import torch,json; assert torch.cuda.is_available(); "
        "a=torch.ones((1,3,8,8),device='cuda'); "
        "w=torch.ones((4,3,3,3),device='cuda'); "
        "c=torch.nn.functional.conv2d(a,w); torch.cuda.synchronize(); "
        "assert c.is_cuda and float(c[0,0,0,0])==27.; "
        "print(json.dumps({'version':torch.__version__,'cuda':torch.version.cuda,"
        "'cudnn':torch.backends.cudnn.version(),'gpu':torch.cuda.get_device_name(0),"
        "'capability':torch.cuda.get_device_capability(0),'conv_shape':list(c.shape)}))"
    )
    return {"tested": True, **run_command([sys.executable, "-c", code], timeout=60)}


def main() -> int:
    """실제 설치/실행 결과를 저장하고, SDK 준비 부족 시 종료 코드 2를 반환한다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--env-root", type=Path, default=Path.home() / "amr-hailo")
    parser.add_argument("--output", type=Path, default=Path("reports/hailo_environment_v1.json"))
    parser.add_argument("--gpu-test", action="store_true")
    parser.add_argument("--gpu-engine", choices=("tensorflow", "saitama"), default="tensorflow",
                        help="Saitama는 TF를 CPU 보조 처리에만 사용하고 calibration/보정은 PyTorch CUDA로 실행")
    parser.add_argument("--sdk-device", choices=("auto", "gpu", "cpu"), default="auto",
                        help="CPU 지정은 이 검사 프로세스에만 적용하며 GPU 호환성 성공으로 기록하지 않음")
    parser.add_argument("--dataset", type=Path, default=Path("data/processed/final_five_coco_synthetic_mixed_v1/data.yaml"))
    parser.add_argument("--checkpoint", type=Path, default=Path("runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt"))
    args = parser.parse_args()
    if args.sdk_device == "cpu" and args.gpu_test:
        parser.error("--sdk-device cpu와 --gpu-test는 함께 지정하지 마세요.")
    if args.sdk_device == "cpu" and args.gpu_engine == "saitama":
        parser.error("Saitama GPU 경로는 CUDA_VISIBLE_DEVICES=-1을 사용하지 않습니다.")
    # SDK 초기화 전에만 장치를 선택한다. Windows 학습 프로세스나 전역 환경은
    # 바꾸지 않는다. CPU 성공을 GPU 양자화 성공으로 잘못 기록하지 않도록 구분한다.
    if args.sdk_device == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    elif args.sdk_device == "gpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = "0"
    project = args.project_root.resolve()
    env_root = args.env_root.resolve()
    zoo = env_root / "model_zoo"
    packages = {
        name: package_version(name)
        for name in ("pip", "setuptools", "numpy", "onnx", "onnxruntime", "PyYAML",
                     "hailo-dataflow-compiler", "hailo-model-zoo", "hailort", "tensorflow", "torch", "torchvision")
    }
    commit = run_command(["git", "-C", str(zoo), "rev-parse", "HEAD"])
    pip_check = run_command([sys.executable, "-m", "pip", "check"])
    sdk_present = importlib.util.find_spec("hailo_sdk_client") is not None
    # 별도 검사 프로세스에도 TF만 GPU에서 제외한다. CUDA 전역을 숨기는 CPU
    # 모드와 다르며, PyTorch CUDA calibration은 계속 사용할 수 있다.
    sdk_prefix = (
        "import tensorflow as tf; tf.config.set_visible_devices([], 'GPU'); "
        if args.gpu_engine == "saitama" else ""
    )
    sdk_client = (
        run_command([
            sys.executable, "-c",
            sdk_prefix + "from hailo_sdk_client import ClientRunner; "
            "r=ClientRunner(hw_arch='hailo10h'); print('HAILO10H_CLIENT_INITIALIZED')",
        ], timeout=60)
        if sdk_present else {"ok": False, "reason": "SDK 미설치"}
    )
    cli_checks = {}
    # CLI가 PATH의 다른 Python을 가리키는 일을 막기 위해 현재 venv/bin만 검사한다.
    for name in ("hailo", "hailomz", "hailortcli"):
        executable = Path(sys.executable).parent / name
        argv = [str(executable), "--help"]
        if args.gpu_engine == "saitama" and name in ("hailo", "hailomz"):
            argv = [sys.executable, str(project / "scripts/run_hailo_gpu.py"), name, "--", "--help"]
        cli_checks[name] = (
            run_command(argv, timeout=60)
            if executable.is_file() else {"ok": False, "reason": "현재 venv에 CLI 없음"}
        )
    sdk_ready = (
        platform.system() == "Linux"
        and sdk_present
        and packages["hailo-dataflow-compiler"] == EXPECTED_VERSION
        and packages["hailo-model-zoo"] == EXPECTED_VERSION
        and commit.get("stdout") == EXPECTED_MODEL_ZOO_COMMIT
        and pip_check["ok"]
        and sdk_client["ok"]
        and cli_checks["hailo"]["ok"]
        and cli_checks["hailomz"]["ok"]
    )
    import yaml

    # 현재 학습 데이터 YAML에서 class ID를 읽는다. 과거 taxonomy 또는 COCO 80개
    # 클래스 목록을 Hailo 변환 설정에 잘못 사용하는 것을 예방한다.
    dataset_yaml = args.dataset if args.dataset.is_absolute() else project / args.dataset
    with dataset_yaml.open(encoding="utf-8") as handle:
        dataset = yaml.safe_load(handle)
    checkpoint = args.checkpoint if args.checkpoint.is_absolute() else project / args.checkpoint
    onnx_smoke = check_onnx()
    base_ready = (
        platform.system() == "Linux"
        and sys.prefix != sys.base_prefix
        and commit.get("stdout") == EXPECTED_MODEL_ZOO_COMMIT
        and pip_check["ok"]
        and onnx_smoke["ok"]
        and checkpoint.is_file()
    )
    tensorflow_gpu = (
        {"tested": False, "deliberately_disabled": True,
         "reason": "Blackwell에서 TF GPU는 사용하지 않으며 SDK 보조 처리는 CPU, Saitama는 PyTorch CUDA 사용"}
        if args.gpu_engine == "saitama" else check_tensorflow_gpu(args.gpu_test)
    )
    torch_gpu = check_torch_gpu(args.gpu_test)
    gpu_checks_passed = bool(torch_gpu.get("ok") and (
        args.gpu_engine == "saitama" or tensorflow_gpu.get("ok")
    ))
    # 기본 연산 검사와 SDK 실제 양자화 검사를 분리한다. 별도 smoke 결과를
    # 읽되 실행 환경·SDK 버전·설정 해시가 모두 같을 때만 시험 성공을 인정한다.
    optimization_report_path = project / "reports/hailo_gpu_saitama_smoke_v1.json"
    optimization_verified = False
    optimization_report = None
    if args.gpu_engine == "saitama" and optimization_report_path.is_file():
        try:
            optimization_report = json.loads(optimization_report_path.read_text(encoding="utf-8"))
            config_hash = hashlib.sha256((project / "configs/hailo10h_saitama_gpu_v1.alls").read_bytes()).hexdigest()
            optimization_verified = bool(
                sdk_ready and gpu_checks_passed
                and optimization_report.get("toy_gpu_optimization_passed")
                and optimization_report.get("engine") == "saitama"
                and optimization_report.get("executable") == sys.executable
                and optimization_report.get("sdk_version") == packages["hailo-dataflow-compiler"]
                and optimization_report.get("tensorflow_version") == packages["tensorflow"]
                and optimization_report.get("protobuf_version") == package_version("protobuf")
                and optimization_report.get("torch_version", "").split("+")[0] == packages["torch"].split("+")[0]
                and optimization_report.get("config_sha256") == config_hash
            )
        except (OSError, ValueError, AttributeError):
            optimization_verified = False
    status = "base_prepared_sdk_pending" if base_ready else "base_incomplete"
    if sdk_present and not sdk_ready:
        status = "sdk_installed_runtime_incomplete"
    if base_ready and sdk_ready:
        status = "sdk_cli_ready_gpu_checks_passed" if gpu_checks_passed else "sdk_cli_ready_gpu_unverified"
        if args.gpu_engine == "saitama" and gpu_checks_passed:
            status = "sdk_saitama_gpu_checks_passed"
            if optimization_verified:
                status = "sdk_saitama_gpu_ptq_verified_on_toy"
        if os.environ.get("CUDA_VISIBLE_DEVICES") == "-1":
            status = "sdk_cli_ready_cpu_only"
    report = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "base_ready": base_ready,
        "hw_arch": "hailo10h",
        "sdk_device": args.sdk_device,
        "gpu_engine": args.gpu_engine,
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "system": platform.platform(),
        "architecture": platform.machine(),
        "python": sys.version,
        "executable": sys.executable,
        "env_root": str(env_root),
        "target_sdk_version": EXPECTED_VERSION,
        "packages": packages,
        "installed_packages": dict(sorted(
            (dist.metadata["Name"], dist.version) for dist in metadata.distributions()
            if dist.metadata["Name"]
        )),
        "pip_check": pip_check,
        "model_zoo": {"path": str(zoo), "git": commit, "expected_commit": EXPECTED_MODEL_ZOO_COMMIT},
        "nvidia_driver_visibility": run_command(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv"]),
        "cuda_toolkit": run_command(["nvcc", "--version"]),
        "onnx_smoke_test": onnx_smoke,
        "sdk_module_present": sdk_present,
        "sdk_client_initialization": sdk_client,
        "sdk_cli_ready": sdk_ready,
        "cli_checks": cli_checks,
        "tensorflow_gpu": tensorflow_gpu,
        "torch_gpu": torch_gpu,
        "gpu_basic_operations_passed": gpu_checks_passed,
        "dfc_gpu_optimization_verified": optimization_verified,
        "dfc_gpu_optimization_scope": "toy_conv_only" if optimization_verified else "unverified",
        "dfc_gpu_optimization_report": str(optimization_report_path) if optimization_report else None,
        "checkpoint": {"path": str(checkpoint), "exists": checkpoint.is_file()},
        "dataset_yaml": str(dataset_yaml),
        "classes_from_dataset": dataset["names"],
        "model_exported": False,
        "quantization_started": False,
        "limitations": [
            "SDK CLI 준비는 실제 사용자 모델 parse/optimize/compile 성공을 보장하지 않음",
            "nvidia-smi의 CUDA Version은 드라이버 지원 버전이며 Toolkit 설치 증거가 아님",
            "WSL GPU 인식만으로 Blackwell의 SDK GPU 양자화 호환성을 확정하지 않음",
            "Hailo 실기기 및 PCIe 연결 상태는 아직 검사하지 않음",
            "Saitama 시험 성공은 YOLO 전체 그래프·INT8 정확도·HEF 성공을 보장하지 않음",
            "TensorFlow GPU QAT가 아닌 PyTorch calibration/bias correction 경로의 시험 결과",
        ],
    }
    output = args.output if args.output.is_absolute() else project / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "report": str(output),
                      "onnx_ok": report["onnx_smoke_test"]["ok"], "sdk_cli_ready": sdk_ready}, ensure_ascii=False))
    return 0 if base_ready and sdk_ready and (not args.gpu_test or gpu_checks_passed) else 2


if __name__ == "__main__":
    raise SystemExit(main())
