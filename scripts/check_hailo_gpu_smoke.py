"""격리된 Hailo 환경에서 GPU 커널과 작은 시험 그래프의 양자화를 검사한다.

기본 시험은 실제 AMR 모델이나 데이터셋을 사용하지 않는다. GPU 이름이 보이는
것만으로 준비 완료라고 판단하지 않기 위해 각 엔진의 합성곱과 역전파 등을
실제로 실행한다. --optimize는 임의 숫자로 만든 Conv 그래프만 양자화한다.
검사 대상 GPU 계산의 CPU 대체 실행을 막는다. SDK 관리 처리의 CPU 실행은
허용하며, 기본 시험에서 원본 이미지와 기존 가중치는 읽거나 수정하지 않는다.

tensorflow-xla 엔진은 기존 TF 버전의 CUDA 즉시 컴파일 경로를 별도로
검사한다. --har를 지정하면 실제 SDK_QUANTIZED 모델도 검사하지만,
SDK가 JIT를 지원하지 않는 모델은 강제 실행하거나 내부 플래그를 바꾸지 않는다.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone


def check_xla(args, result):
    """기존 TF 버전의 XLA GPU 커널과, 선택한 HAR의 적용 가능성을 구분한다.

    Blackwell에서 TF의 eager 커널은 실패해도 CUDA 12.8 ptxas로 즉시
    컴파일하는 XLA 함수는 실행될 수 있다. 이 검사는 SDK/패키지를 패치하지
    않으며, 작은 연산 성공을 실제 YOLO 성공으로 취급하지 않는다. HAR 검사도
    기존 CPU 양자화 결과를 읽는 추론 검사이지 GPU 재양자화가 아니다.
    """
    import numpy as np
    import tensorflow as tf

    tf.config.set_soft_device_placement(False)
    tf.config.threading.set_intra_op_parallelism_threads(1)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    devices = tf.config.list_physical_devices("GPU")
    assert devices, "TensorFlow GPU 없음"
    for device in devices:
        tf.config.experimental.set_memory_growth(device, True)
    result["build_info"] = tf.sysconfig.get_build_info()

    @tf.function(jit_compile=True)
    def probe(x, w):
        with tf.GradientTape() as tape:
            tape.watch(w)
            a = x + 1.0
            y = tf.nn.relu(tf.nn.conv2d(a, w, strides=1, padding="SAME"))
            loss = tf.reduce_mean(y * y)
        return a, y, loss, tape.gradient(loss, w)

    # 입력 생성 자체의 eager GPU 연산 실패와 XLA 함수 실행을 분리한다.
    # 입력만 CPU에서 만들고, 측정 대상의 출력/역전파는 GPU 배치를 요구한다.
    with tf.device("/CPU:0"):
        x = tf.constant(np.ones((1, 16, 16, 3), dtype=np.float32))
        w = tf.constant(np.ones((3, 3, 3, 4), dtype=np.float32) / 27)
    with tf.device("/GPU:0"):
        outputs = probe(x, w)
    for output in outputs:
        assert "GPU" in output.device and np.isfinite(output.numpy()).all()
    result["gpu_operations_passed"] = True
    result["gpu_device"] = outputs[0].device
    print("XLA_GPU_KERNELS_AND_GRADIENT_PASSED", flush=True)
    if args.har is None:
        return

    # SDK의 import warm-up과 변수/그래프 준비만 CPU에서 수행한다. GPU를
    # 숨기지는 않으며, 본 추론에는 명시적 GPU 장치와 CPU 대체 금지를 적용한다.
    assert args.calibration is not None, "HAR 검사에는 --calibration 필요"
    result["har"] = str(args.har.resolve())
    result["har_sha256"] = hashlib.sha256(args.har.read_bytes()).hexdigest()
    with tf.device("/CPU:0"):
        from hailo_sdk_client import ClientRunner, InferenceContext
        runner = ClientRunner(har=str(args.har))
    result["sdk_client_passed"] = True
    result["sdk_version"] = metadata.version("hailo-dataflow-compiler")
    calibration = np.load(args.calibration, mmap_mode="r")
    sample = np.asarray(calibration[:1], dtype=np.float32)
    assert sample.shape == (1, 640, 640, 3)
    with runner.infer_context(InferenceContext.SDK_QUANTIZED) as context:
        with tf.device("/CPU:0"):
            model = runner.get_keras_model(context)
            tensor = tf.constant(sample)
            # SDK의 build는 Keras의 shape 튜플이 아니라 batched Dataset을
            # 받는다. 공개 run API와 동일한 형태로 먼저 그래프를 준비한다.
            model.build(tf.data.Dataset.from_tensors((tensor, {})))
            reference = [v.numpy() for v in tf.nest.flatten(model(tensor, training=False))]
        result["sdk_model_jit_supported"] = bool(model.is_jit_compile_supported())
        assert result["sdk_model_jit_supported"], "SDK가 이 양자화 모델의 XLA/JIT를 지원하지 않음"

        @tf.function(jit_compile=True)
        def infer(data):
            return model(data, training=False)

        with tf.device("/GPU:0"):
            gpu_values = tf.nest.flatten(infer(tensor))
        assert len(gpu_values) == len(reference) == 6
        errors = []
        for actual, expected in zip(gpu_values, reference):
            assert "GPU" in actual.device, actual.device
            values = actual.numpy()
            assert values.shape == expected.shape and np.isfinite(values).all()
            errors.append(float(np.max(np.abs(values - expected))))
            np.testing.assert_allclose(values, expected, rtol=1e-4, atol=1e-4)
        result["raw_head_max_errors_vs_cpu"] = errors
        result["production_model_gpu_inference_passed"] = True
        result["parity_sample_count"] = 1
        print("ACTUAL_YOLO_INT8_XLA_GPU_ONE_SAMPLE_PASSED", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--optimize", action="store_true")
    parser.add_argument("--engine", choices=("tensorflow", "saitama", "tensorflow-xla"), default="tensorflow")
    parser.add_argument("--cuda-data-dir", type=Path, help="XLA가 사용할 ptxas/libdevice의 설치 루트")
    parser.add_argument("--har", type=Path, help="XLA 적용 가능성을 검사할 기존 양자화 HAR(읽기 전용)")
    parser.add_argument("--calibration", type=Path, help="HAR 추론 점검용 기존 Train calibration npy")
    args = parser.parse_args()
    if args.engine == "tensorflow-xla":
        if args.optimize or args.cuda_data_dir is None:
            parser.error("XLA 검사는 --cuda-data-dir이 필요하며 --optimize와 함께 사용하지 않습니다.")
        if not (args.cuda_data_dir / "bin/ptxas").is_file() or not (args.cuda_data_dir / "nvvm/libdevice/libdevice.10.bc").is_file():
            parser.error("CUDA 경로에서 ptxas 또는 libdevice 파일을 찾지 못했습니다.")
        if "XLA_FLAGS" in os.environ:
            parser.error("기존 XLA_FLAGS를 덮어쓰지 않습니다. 별도 프로세스에서 확인하세요.")
        os.environ["XLA_FLAGS"] = f"--xla_gpu_cuda_data_dir={args.cuda_data_dir.resolve()}"
    elif args.har is not None or args.calibration is not None:
        parser.error("--har/--calibration은 tensorflow-xla 검사 전용입니다.")
    os.environ["CUDA_VISIBLE_DEVICES"] = "0"
    os.environ["TF_FORCE_GPU_ALLOW_GROWTH"] = "true"
    # TF 직접 경로는 TF 연산을 GPU에 배치하고, Saitama 경로는 이를 해제한다.
    # 둘은 실행 엔진이 다르므로 같은 방식으로 GPU 성공을 판정하지 않는다.
    if args.engine == "tensorflow":
        os.environ["HAILO_DFC_OPTIMIZE_FORCE_DEVICE"] = "/GPU:0"
    else:
        os.environ.pop("HAILO_DFC_OPTIMIZE_FORCE_DEVICE", None)
    started = time.monotonic()
    result = {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "executable": sys.executable,
        "tensorflow_version": metadata.version("tensorflow"),
        "protobuf_version": metadata.version("protobuf"),
        "engine": args.engine,
        "gpu_operations_passed": False,
        "sdk_client_passed": False,
        "toy_gpu_optimization_passed": False,
        "production_model_quantized": False,
        "production_model_gpu_inference_passed": False,
    }
    try:
        if args.engine == "tensorflow-xla":
            check_xla(args, result)
            return 0
        import numpy as np
        import tensorflow as tf

        if args.engine == "saitama":
            # CUDA_VISIBLE_DEVICES=-1로 숨기면 PyTorch도 GPU를 잃는다. TF에서만
            # GPU를 숨겨 기존 SDK warm-up은 CPU, Saitama 계산은 CUDA로 분리한다.
            tf.config.set_visible_devices([], "GPU")
            import torch
            from torch.utils._python_dispatch import TorchDispatchMode

            assert torch.cuda.is_available(), "PyTorch CUDA 없음"
            x = torch.randn((2, 3, 32, 32), device="cuda")
            w = torch.ones((8, 3, 3, 3), device="cuda", requires_grad=True)
            y = torch.nn.functional.conv2d(x, w)
            y.square().mean().backward()
            torch.cuda.synchronize()
            assert y.is_cuda and w.grad.is_cuda
            result["gpu_operations_passed"] = True
            result["gpu_device"] = torch.cuda.get_device_name(0)
            result["tensorflow_gpu_hidden"] = not tf.config.get_visible_devices("GPU")
            result["torch_version"] = torch.__version__
            cuda_operations = Counter()

            class ObserveCudaOperations(TorchDispatchMode):
                """SDK 실행 중 CUDA 텐서의 실제 연산만 세는 시험용 관찰자."""

                def __torch_dispatch__(self, func, types, args=(), kwargs=None):
                    from torch.utils._pytree import tree_flatten
                    flat, _ = tree_flatten((args, kwargs or {}))
                    using_cuda = any(isinstance(v, torch.Tensor) and v.is_cuda for v in flat)
                    output = func(*args, **(kwargs or {}))
                    if using_cuda:
                        cuda_operations[str(func)] += 1
                    return output

            print("PYTORCH_GPU_KERNELS_AND_GRADIENT_PASSED", flush=True)
        else:
            result["build_info"] = tf.sysconfig.get_build_info()
            tf.config.set_soft_device_placement(False)
            devices = tf.config.list_physical_devices("GPU")
            assert devices, "TensorFlow GPU 없음"
            for device in devices:
                tf.config.experimental.set_memory_growth(device, True)
            with tf.device("/GPU:0"):
                a = tf.constant(0.0) + 1.0
                x = tf.random.normal([2, 32, 32, 3])
                w = tf.Variable(tf.ones([3, 3, 3, 8]))
                with tf.GradientTape() as tape:
                    y = tf.nn.relu(tf.nn.conv2d(x, w, strides=1, padding="SAME"))
                    loss = tf.reduce_mean(y * y)
                gradient = tape.gradient(loss, w)
                for value in (a, x, y, loss, gradient):
                    assert "GPU" in value.device, value.device
                    assert np.isfinite(value.numpy()).all()
                assert float(a.numpy()) == 1.0
            result["gpu_operations_passed"] = True
            result["gpu_device"] = y.device
            print("TENSORFLOW_GPU_KERNELS_AND_GRADIENT_PASSED", flush=True)
        if args.optimize:
            from hailo_sdk_client import ClientRunner
            import onnx
            from onnx import helper, numpy_helper

            runner = ClientRunner(hw_arch="hailo10h")
            result["sdk_version"] = metadata.version("hailo-dataflow-compiler")
            result["sdk_client_passed"] = True
            rng = np.random.default_rng(42)
            # 실제 영상의 라벨/크기를 추측하는 대신 독립된 시험 입력을 사용한다.
            # Hailo Conv 파서가 지원하는 NCHW ONNX, NHWC calibration을 구분한다.
            weights = [
                numpy_helper.from_array(rng.normal(0, 0.1, (8, 3, 3, 3)).astype("float32"), "w1"),
                numpy_helper.from_array(rng.normal(0, 0.1, (8, 8, 3, 3)).astype("float32"), "w2"),
            ]
            nodes = [
                helper.make_node("Conv", ["input", "w1"], ["c1"], name="conv1", pads=[1, 1, 1, 1], kernel_shape=[3, 3]),
                helper.make_node("Relu", ["c1"], ["r1"], name="relu1"),
                helper.make_node("Conv", ["r1", "w2"], ["c2"], name="conv2", pads=[1, 1, 1, 1], kernel_shape=[3, 3]),
                helper.make_node("Relu", ["c2"], ["output"], name="relu2"),
            ]
            graph = helper.make_graph(nodes, "hailo_gpu_smoke", [
                helper.make_tensor_value_info("input", onnx.TensorProto.FLOAT, [1, 3, 32, 32])
            ], [helper.make_tensor_value_info("output", onnx.TensorProto.FLOAT, [1, 8, 32, 32])], weights)
            model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
            model.ir_version = 8
            onnx.checker.check_model(model)
            work_dir = args.output.resolve().parent / f"hailo_gpu_smoke_artifacts_{args.engine}"
            work_dir.mkdir(parents=True, exist_ok=True)
            model_path = work_dir / "toy.onnx"
            onnx.save(model, model_path)
            runner.translate_onnx_model(str(model_path), "hailo_gpu_smoke")
            if args.engine == "saitama":
                config_path = Path(__file__).resolve().parents[1] / "configs/hailo10h_saitama_gpu_v1.alls"
                model_script = config_path.read_text(encoding="utf-8")
                result["model_script"] = model_script
                result["config_sha256"] = hashlib.sha256(config_path.read_bytes()).hexdigest()
                runner.load_model_script(model_script)
            else:
                runner.load_model_script("model_optimization_flavor(optimization_level=2, compression_level=0)\n")
            calibration = rng.uniform(0, 1, (1024, 32, 32, 3)).astype("float32")
            # Dataset/Shape 등 GPU 커널이 없는 관리 연산은 CPU에서 실행 가능해야
            # 한다. 위의 커널 시험은 CPU 대체를 금지했고, 아래 본 계산의 배치는
            # 각 엔진의 배치 로그/관찰자로 확인한다. 모든 관리 연산까지 GPU를 강제하면
            # GPU 호환성과 무관한 Iterator 배치 오류를 만들어낼 수 있다.
            tf.config.set_soft_device_placement(True)
            # Saitama는 CUDA 텐서 연산을 직접 관찰하고, TF 경로는 장치 배치
            # 로그를 남긴다. 초기 GPU 시험이 아닌 SDK 내부 실행 증거를 확보한다.
            if args.engine == "saitama":
                with ObserveCudaOperations():
                    runner.optimize(calibration)
                torch.cuda.synchronize()
                result["cuda_operations_during_sdk_optimize"] = dict(cuda_operations)
                # 시작 시의 Torch 시험이 아니라 SDK optimize 내부에서 Conv가
                # CUDA에 배치된 증거를 요구한다. 앞선 커널 시험만으로는 부족하다.
                assert any("convolution" in op and count > 0 for op, count in cuda_operations.items()), "SDK 내부의 CUDA Conv 실행 미확인"
            else:
                tf.debugging.set_log_device_placement(True)
                runner.optimize(calibration)
            runner.save_har(str(work_dir / "toy_quantized.har"))
            result["toy_gpu_optimization_passed"] = True
            result["toy_artifact"] = str(work_dir / "toy_quantized.har")
            result["runner_state"] = str(runner.state)
            print("HAILO_TOY_GPU_OPTIMIZATION_PASSED", flush=True)
    except Exception as exc:
        import traceback
        result["error_type"] = type(exc).__name__
        result["error"] = str(exc)
        result["traceback"] = traceback.format_exc()
        print(result["traceback"], file=sys.stderr, flush=True)
    finally:
        result["elapsed_seconds"] = round(time.monotonic() - started, 2)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, default=str), flush=True)
    success = (not result.get("error") and result["gpu_operations_passed"]
               and (not args.optimize or result["toy_gpu_optimization_passed"])
               and (args.har is None or result["production_model_gpu_inference_passed"]))
    return 0 if success else 2


if __name__ == "__main__":
    raise SystemExit(main())
