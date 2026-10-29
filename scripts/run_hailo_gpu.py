"""RTX 50 계열에서 기존 Hailo SDK를 Saitama GPU 경로로 실행한다.

TensorFlow GPU 커널을 억지로 교체하면 HSim의 바이너리 호환성이 깨진다.
따라서 SDK 5.4.0의 의존성을 그대로 유지하고 TensorFlow에서만 GPU를 숨긴다.
PyTorch는 CUDA를 계속 사용한다. 이 설정은 현재 프로세스에만 적용된다.

CLI 실행만으로 calibration이 GPU로 바뀌는 것은 아니다. optimize 단계에는
configs/hailo10h_saitama_gpu_v1.alls의 calibration/bias correction 설정을
적용해야 한다. TensorFlow 전용 QAT를 GPU에서 실행하는 해결책은 아니다.
"""

import argparse
import importlib.metadata as metadata
import os
from pathlib import Path
import platform
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("hailo", "hailomz", "smoke"))
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if platform.system() != "Linux":
        parser.error("WSL 전용 Hailo 환경에서 실행하세요. Windows 학습 환경용이 아닙니다.")
    if metadata.version("hailo-dataflow-compiler") != "5.4.0":
        parser.error("검증된 DFC 5.4.0 환경이 아닙니다.")
    if metadata.version("protobuf") != "3.20.3":
        parser.error("SDK 고정 의존성이 다른 시험 환경에서는 실행하지 않습니다.")
    arguments = args.arguments[1:] if args.arguments[:1] == ["--"] else args.arguments
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    if os.environ["CUDA_VISIBLE_DEVICES"] == "-1":
        parser.error("CUDA_VISIBLE_DEVICES=-1이면 PyTorch도 GPU를 사용할 수 없습니다.")
    os.environ["TF_FORCE_GPU_ALLOW_GROWTH"] = "true"
    os.environ.pop("HAILO_DFC_OPTIMIZE_FORCE_DEVICE", None)

    import tensorflow as tf
    import torch

    # GPU를 숨기는 시점이 중요하다. SDK import의 warm-up 연산보다 앞서 적용한다.
    tf.config.set_visible_devices([], "GPU")
    if not torch.cuda.is_available():
        parser.error("PyTorch CUDA를 사용할 수 없습니다. CPU 성공으로 대체하지 않습니다.")
    torch.set_num_threads(4)
    if args.command == "smoke":
        from check_hailo_gpu_smoke import main as smoke_main

        default_output = Path(__file__).resolve().parents[1] / "reports/hailo_gpu_saitama_smoke_v1.json"
        sys.argv = ["check_hailo_gpu_smoke", "--engine", "saitama", "--optimize",
                    "--output", str(default_output), *arguments]
        return smoke_main()

    # 같은 Python 프로세스에서 CLI를 호출해야 TF 장치 설정을 유지할 수 있다.
    # subprocess로 단순 hailo를 호출하면 새 프로세스가 GPU warm-up을 재시도한다.
    entries = metadata.entry_points(group="console_scripts")
    entry = next((item for item in entries if item.name == args.command), None)
    if entry is None:
        parser.error(f"현재 환경에 {args.command} CLI가 없습니다.")
    sys.argv = [args.command, *arguments]
    returned = entry.load()()
    return returned if isinstance(returned, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
