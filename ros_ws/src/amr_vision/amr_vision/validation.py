"""ROS 환경이 없어도 검사 가능한 입력 검증. 사진을 모사해 기능 성공으로 보고하지 않음."""
import numpy as np

def stamp_ns(stamp):
    return int(stamp.sec)*1_000_000_000 + int(stamp.nanosec)

def depth_in_meters(array, encoding, scale):
    """16UC1=설정한 단위,32FC1=m. 무효0/NaN은 ROI 유효 픽셀에서 제외된다.

공식 Orbbec ROS 노드는 getValueScale을 원시 Y16에 이미 곱해 mm로 발행한다.
기존 SDK 프로그램과 달리 그 scale을 다시 곱하면 이중 적용이 된다.
색상/mono8 Depth를 실제 거리로 잘못 읽지 않도록 형식 불일치를 거부한다.
"""
    if encoding == "16UC1" and array.dtype == np.uint16:
        return array.astype(np.float32)*scale
    if encoding == "32FC1" and array.dtype == np.float32:
        return array.copy()
    raise ValueError("Depth는16UC1 또는32FC1 원시 거리 영상이어야 합니다")

def validate_pair(color, depth, color_info, depth_info, now_ns, max_age_ms, slop_ms):
    """해상도만 같다고 정렬을 인정하지 않는다. 좌표계/보정값/시각을 함께 검사.

RGB 보정값과 정렬된 Depth 보정값의 내부 파라미터가 맞지 않으면 거리 융합을
보류한다. 드라이버가 제공하지 않는 보정을 임의 resize/추정으로 대신하지 않는다.
"""
    cs, ds = stamp_ns(color.header.stamp), stamp_ns(depth.header.stamp)
    if min(cs, ds) <= 0 or abs(cs-ds)/1e6 > slop_ms:
        raise ValueError("RGB/Depth 촬영 시각 누락 또는 동기화 허용차 초과")
    age = (now_ns-cs)/1e6
    if age < -slop_ms or age > max_age_ms:
        raise ValueError("오래되거나 미래 시각의 RGB 프레임")
    if color_info is None or depth_info is None:
        raise ValueError("CameraInfo 수신 대기")
    dimensions = (color.width, color.height)
    if min(dimensions) <= 0 or any((obj.width, obj.height) != dimensions for obj in (depth, color_info, depth_info)):
        raise ValueError("정렬 영상/CameraInfo 크기가 RGB와 다름")
    frame = color.header.frame_id
    if not frame or any(obj.header.frame_id != frame for obj in (depth, color_info, depth_info)):
        raise ValueError("RGB와 Depth/CameraInfo optical frame이 다름; D2C 정렬 확인 필요")
    left, right = np.asarray(color_info.k), np.asarray(depth_info.k)
    if not np.isfinite(left).all() or not np.isfinite(right).all() or min(left[0], left[4], right[0], right[4]) <= 0:
        raise ValueError("유효한 카메라 보정값 없음")
    if not np.allclose(left, right, rtol=1e-3, atol=1e-3):
        raise ValueError("정렬된 Depth와 RGB의 내부 보정값 불일치")
    # SW D2C의 Depth는 왜곡 없는 격자로 나올 수 있다. 크기/frame/K만 같아도
    # RGB가 원시 왜곡 영상이면 같은 픽셀에서 다른 위치를 읽으므로 융합을 거부.
    # ROS 드라이버는 같은 0 계수를 길이5/8로 표현하기도 하므로 끝을 0으로 맞춘다.
    if color_info.distortion_model != depth_info.distortion_model:
        raise ValueError("RGB와 Depth 왜곡 모델 불일치")
    cd, dd = np.asarray(color_info.d), np.asarray(depth_info.d)
    size = max(cd.size, dd.size)
    cd, dd = np.pad(cd, (0, size-cd.size)), np.pad(dd, (0, size-dd.size))
    if not np.isfinite(cd).all() or not np.isfinite(dd).all() or not np.allclose(cd, dd, rtol=1e-3, atol=1e-6):
        raise ValueError("RGB/Depth 왜곡 보정 불일치; enable_color_undistortion 확인 필요")
    return abs(cs-ds)/1e6, age
