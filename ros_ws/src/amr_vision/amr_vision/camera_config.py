"""Gemini 335L 드라이버 설정. 원본은 VLM 프로젝트 launch/vlm.launch.py의 CAMERA_ARGS 한 곳이다.

VLM(vlm_bridge)이 설치된 PC(IPC·테스트 PC)에서는 그 파일의 CAMERA_ARGS를 읽어 쓴다(VLM 코드는 실행하지 않음).
VLM이 없는 PC(노트북 등)에서만 아래 FALLBACK을 쓴다. FALLBACK은 VLM 값의 복사본이며, 개발 PC 시험
(tests/test_amr_vision_rag.py)이 VLM 원본과 같은지 확인한다. 카메라 설정은 VLM 쪽에서 바꾼다.
"""
import ast
from pathlib import Path

FALLBACK = {
    "depth_registration": "true", "align_mode": "SW", "align_target_stream": "COLOR",
    "enable_color": "true", "enable_depth": "true", "enable_frame_sync": "true",
    "depth_colorizer_mode": "none", "enable_point_cloud": "false",
    "enable_color_undistortion": "true",
    "color_width": "640", "color_height": "480", "color_fps": "30",
    "depth_width": "640", "depth_height": "480", "depth_fps": "30",
    "color_format": "RGB", "color_rotation": "180", "depth_rotation": "180",
    "enable_temporal_filter": "true",
}


def read_camera_args(path):
    """vlm.launch.py에서 CAMERA_ARGS 딕셔너리 값만 읽는다. 없으면 ValueError."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CAMERA_ARGS" for t in node.targets):
            return {str(k): str(v) for k, v in ast.literal_eval(node.value).items()}
    raise ValueError(f"CAMERA_ARGS를 찾지 못했습니다: {path}")


def vlm_launch_path():
    """설치된 vlm_bridge의 vlm.launch.py 경로. 설치돼 있지 않으면 None."""
    try:
        from ament_index_python.packages import get_package_share_directory, PackageNotFoundError
    except ImportError:
        return None
    try:
        path = Path(get_package_share_directory("vlm_bridge")) / "launch" / "vlm.launch.py"
    except PackageNotFoundError:
        return None
    return path if path.exists() else None


ROTATIONS = ("0", "180")  # 카메라 장착 방향: 0 = 바로 닮, 180 = 뒤집어 닮(드라이버가 컬러·깊이를 같이 돌림)


def camera_args(rotation=None):
    """반환: (설정 dict, 출처 문자열). rotation("0"/"180")을 주면 컬러·깊이 회전만 그 값으로 바꾼다."""
    path = vlm_launch_path()
    args, source = (dict(FALLBACK), "amr_vision 복사본(VLM 미설치)") if path is None else (read_camera_args(path), str(path))
    if rotation is not None:
        if str(rotation) not in ROTATIONS:
            raise ValueError(f"카메라 회전은 {ROTATIONS} 중 하나여야 합니다: {rotation!r}")
        args.update(color_rotation=str(rotation), depth_rotation=str(rotation))
    return args, source
