#!/usr/bin/env bash
# Ubuntu24.04/ROS2 Jazzy의 INT8 CPU + 사람 WBF 결합 + 깊이 장애물·등록 물체 검색 전달본 최초 설치.
# 기존 전달본(~/amr_vision_int8_ws, ~/amr_vision_int8_wbf_ws)과 패키지 이름이 같으므로 별도
# 워크스페이스를 쓴다. 가상환경 없이 실행 계정의 사용자 Python 경로를 사용한다. apt만 sudo로
# 실행하며 OS Python/다른 ROS 워크스페이스/기존 전달본은 덮어쓰지 않는다.
set -euo pipefail
bundle_root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
vision_workspace="${HOME}/amr_vision_int8_wbf_rag_ws"
vision_python=/usr/bin/python3
if [[ "$(id -u)" == 0 || $# -ne 0 ]]; then
  echo '일반 사용자로 bash install.sh를 실행하세요. sudo bash/추가 옵션은 사용하지 않습니다.' >&2; exit 1
fi
source /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 24.04 || "$(uname -m)" != x86_64 ]]; then
  echo 'Ubuntu24.04 x86_64용입니다.' >&2; exit 1
fi
if [[ ! -f /opt/ros/jazzy/setup.bash ]]; then
  echo 'ROS2 Jazzy를 먼저 설치해야 합니다.' >&2; exit 1
fi
# 설치 전에 이미 다른 소스를 가리키는 워크스페이스가 있으면 중단한다.
# 같은 전달본의 재설치는 가능하지만 다른 패키지를 임의 교체하지 않는다.
for vision_package in amr_vision_msgs amr_vision; do
  vision_target="${vision_workspace}/src/${vision_package}"
  if [[ -e "${vision_target}" || -L "${vision_target}" ]]; then
    if [[ "$(readlink -f "${vision_target}")" != "$(readlink -f "${bundle_root}/src/${vision_package}")" ]]; then
      echo "기존 다른 패키지를 덮어쓰지 않습니다: ${vision_target}" >&2; exit 1
    fi
  fi
done
sudo apt-get update
sudo apt-get install -y build-essential cmake python3-dev python3-pip \
  python3-colcon-common-extensions libgl1 libglib2.0-0t64 \
  ros-jazzy-cv-bridge ros-jazzy-message-filters ros-jazzy-diagnostic-msgs \
  ros-jazzy-rosidl-default-generators ros-jazzy-orbbec-camera ros-jazzy-orbbec-description \
  ros-jazzy-vision-msgs ros-jazzy-std-srvs python3-scipy python3-yaml
# 공식 카메라 접근 규칙만 설치하고, 이미 있으면 기존 규칙을 보존한다.
camera_rule=/etc/udev/rules.d/99-obsensor-libusb.rules
if [[ ! -e "${camera_rule}" ]]; then
  sudo cp /opt/ros/jazzy/share/orbbec_camera/udev/99-obsensor-libusb.rules "${camera_rule}"
fi
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=usb --attr-match=idVendor=2bc5
vision_user_site="$("${vision_python}" -m site --user-site)"
# CPU wheel을 명시하여 CUDA 런타임이 포함된 Torch를 받지 않는다. 사용자 패키지는 다른
# Python 프로그램과 공유되므로 충돌 시 아래 버전 검증에서 명시적으로 중단한다.
"${vision_python}" -m pip install --target "${vision_user_site}" \
  --extra-index-url https://download.pytorch.org/whl/cpu \
  -r "${bundle_root}/src/amr_vision/requirements-inference.txt"
set +u
source /opt/ros/jazzy/setup.bash
set -u
"${vision_python}" -c 'import sys, rclpy, cv_bridge, message_filters, ultralytics, lap, torch, torchvision, numpy, cv2, openvino as ov; assert sys.prefix == sys.base_prefix, "가상환경 실행 거부"; assert ultralytics.__version__ == "8.4.146" and torch.__version__ == "2.9.1+cpu" and torchvision.__version__ == "0.24.1+cpu" and numpy.__version__ == "1.26.4" and cv2.__version__ == "4.11.0" and ov.__version__.startswith("2026.2.1"), "기존 사용자 Python 패키지와 버전 충돌. 강제로 덮어쓰지 않고 중단합니다."; assert "CPU" in ov.Core().available_devices; print("OpenVINO INT8 CPU / Python", sys.executable, "/ venv=False")'
"${vision_python}" -c 'import scipy.ndimage, vision_msgs.msg, std_srvs.srv, yaml; print("장면 기능 의존성 확인: scipy", scipy.__version__)'
mkdir -p "${vision_workspace}/src"
for vision_package in amr_vision_msgs amr_vision; do
  vision_target="${vision_workspace}/src/${vision_package}"
  if [[ ! -e "${vision_target}" && ! -L "${vision_target}" ]]; then
    ln -s "${bundle_root}/src/${vision_package}" "${vision_target}"
  fi
done
cd "${vision_workspace}"
"${vision_python}" -m colcon build --symlink-install --packages-select amr_vision_msgs amr_vision \
  --cmake-force-configure --cmake-args "-DPython3_EXECUTABLE=${vision_python}"
# 임베딩 모델(VLM 프로젝트 PoC 결과)이 들어 있으면 열어서 확인한다. 없으면 등록 검색만 쓸 수 없다.
if [[ -f "${bundle_root}/src/amr_vision/models/embedding/embedding.json" ]]; then
  set +u
  source "${vision_workspace}/install/setup.bash"
  set -u
  ros2 run amr_vision registry_tool --no-reload --no-node check-model
else
  echo '임베딩 모델 없음(src/amr_vision/models/embedding). 등록 물체 검색(registry_enable)은 모델을 넣고 다시 설치한 뒤 사용합니다.'
fi
echo '설치 완료. 사용방법.txt의 실행 명령을 입력하세요. 설치 후 전달 폴더는 이동하지 마세요.'
