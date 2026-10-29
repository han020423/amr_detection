#!/usr/bin/env bash
# Linux 클릭 실행용. 패키지 설치/USB attach/권한 변경 없이 기존 SDK만 사용한다.
# 실패 이유가 사라지지 않도록 터미널 실행에서는 Enter를 기다린다.
set -u
set -o pipefail
har_project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd -- "$har_project_root" || exit 1

# 별도 Linux SDK를 쓰려면 HAR_PYTHON만 지정한다. Windows .venv는 선택하지 않는다.
har_python="${HAR_PYTHON:-}"
if [[ -z "$har_python" && -x "$har_project_root/.venv-hailo/bin/python" ]]; then
    har_python="$har_project_root/.venv-hailo/bin/python"
fi
if [[ -z "$har_python" ]] && command -v python3 >/dev/null 2>&1; then
    # 이 프로젝트의 실제 환경 조사 기록을 사용한다. 사용자 홈 경로를 추측하지 않는다.
    har_record_python="$(python3 -c 'import json, pathlib, sys; p=pathlib.Path(sys.argv[1]); print(json.loads(p.read_text()).get("executable", "") if p.is_file() else "")' "$har_project_root/reports/hailo_environment_cpu_v1.json" 2>/dev/null || true)"
    if [[ -n "$har_record_python" && -x "$har_record_python" ]]; then
        har_python="$har_record_python"
    else
        har_python="$(command -v python3)"
    fi
fi
har_exit=1
if [[ -z "$har_python" || ! -x "$har_python" ]]; then
    printf 'Linux Hailo SDK Python not found. Set HAR_PYTHON to its executable path.\n'
else
    printf 'HAR camera - Linux V4L2 - confidence 0.25\nPython: %s\n' "$har_python"
    "$har_python" -u "$har_project_root/scripts/predict_har.py" --transport direct "$@"
    har_exit=$?
fi
if [[ "$har_exit" -ne 0 && -t 0 ]]; then
    printf '\nHAR failed (exit %s). See the error above. Press Enter to close.\n' "$har_exit"
    read -r _har_acknowledge || true
fi
exit "$har_exit"
