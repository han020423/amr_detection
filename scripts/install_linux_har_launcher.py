"""Linux 파일 관리자에서 클릭할 HAR 카메라 실행 아이콘을 만든다.

표준 라이브러리만 사용하므로 SDK를 활성화하지 않아도 python3로 실행할 수 있다.
기본 생성 위치는 프로젝트 루트이다. --output으로 바탕화면 등 원하는 위치를
명시할 수 있으며 기존 파일은 덮어쓰지 않는다. USB attach/sudo/설치/권한 부여를
임의 수행하지 않는다. 데스크톱의 '실행 허용'은 사용자 보안 설정에 따라 한 번 필요하다.
"""

import argparse
from pathlib import Path
import sys


def desktop_argument(value: str) -> str:
    """Desktop Entry Exec 규칙으로 인자를 인용한다. shell 문자열 평가를 사용하지 않는다."""
    if "\n" in value or "\r" in value:
        raise ValueError("실행 경로에 줄바꿈을 사용할 수 없습니다.")
    # Desktop 파일은 문자열 escape와 Exec escape를 차례로 처리한다.
    value = value.replace("\\", "\\\\\\\\").replace('"', '\\\\"')
    value = value.replace("$", "\\\\$").replace("`", "\\\\`").replace("%", "%%")
    return '"' + value + '"'


def install(output: Path) -> Path:
    """새 아이콘만 생성한다. 이동한 프로젝트에서는 같은 설치기를 다시 실행한다."""
    if sys.platform != "linux":
        raise ValueError("Linux/WSL 터미널의 python3로 실행하세요.")
    root = Path(__file__).resolve().parents[1]
    launcher = root / "scripts/start_har_detection.sh"
    if not launcher.is_file():
        raise FileNotFoundError(launcher)
    output = output.expanduser().absolute()
    if not output.parent.is_dir():
        raise FileNotFoundError(f"아이콘을 놓을 폴더가 없습니다: {output.parent}")
    entry = ("[Desktop Entry]\nType=Application\nVersion=1.0\nName=HAR Camera Detection\n"
             "Name[ko]=HAR 카메라 객체탐지\nComment=Linux RGB camera with Hailo SDK CPU emulation\n"
             f"Exec=/bin/bash {desktop_argument(str(launcher))}\n"
             "Terminal=true\nIcon=camera-video\nCategories=Science;\nStartupNotify=false\n"
             "X-AMR-Launcher-Version=1\n")
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(entry)
    output.chmod(0o755)
    return output


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "HAR_Camera.desktop")
    args = parser.parse_args(argv)
    try:
        path = install(args.output)
        print(f"생성: {path}\nLinux 파일 관리자에서 실행하세요. 처음에는 '실행 허용'이 필요할 수 있습니다.")
        print("WSL은 Linux에 /dev/video*가 보여야 카메라를 사용할 수 있습니다.")
        return 0
    except (ValueError, OSError) as exc:
        print(f"아이콘 생성 실패: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
