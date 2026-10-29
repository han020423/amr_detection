"""카메라를 광학축 기준 180° 뒤집어 단 경우의 영상·K·좌표 변환. ROS 없이 검사 가능.

노드는 받은 RGB·깊이를 image_rotation_deg만큼 돌려 내부 처리(YOLO·추적·깊이·장애물·
임베딩 crop·화면·기록)를 정방향 영상으로 한다. 발행하는 박스·위치는 원본 카메라 영상
픽셀과 원본 광학 좌표계(header.frame_id)로 되돌린다. 따라서 토픽 규격은 그대로다.

180° 회전: 픽셀 u' = W-1-u, v' = H-1-v. 연속 박스 경계는 x' = W-x.
광학 좌표 (x, y, z) → (-x, -y, z). K는 cx' = W-1-cx, cy' = H-1-cy.
"""
import cv2

SUPPORTED = (0, 180)


def check(rotation):
    if rotation not in SUPPORTED:
        raise ValueError(f"image_rotation_deg는 {SUPPORTED} 중 하나여야 합니다: {rotation}")
    return rotation


def rotate_image(image, rotation):
    """원본 영상 → 내부(정방향) 영상. 컬러·16비트 깊이·float 깊이 모두 지원."""
    return image if rotation == 0 else cv2.rotate(image, cv2.ROTATE_180)


def rotate_k(k, width, height, rotation):
    """원본 컬러 K(9개) → 내부 영상 K."""
    k = [float(v) for v in k]
    if rotation == 180:
        k[2], k[5] = (width - 1) - k[2], (height - 1) - k[5]
    return k


def box_to_source(box, width, height, rotation):
    """내부 영상 박스 xyxy → 원본 영상 박스 xyxy. 180° 변환은 자기 자신이 역변환이다."""
    x1, y1, x2, y2 = (float(v) for v in box)
    if rotation == 180:
        return [width - x2, height - y2, width - x1, height - y1]
    return [x1, y1, x2, y2]


def point_to_source(point, rotation):
    """내부 광학 좌표 점 → 원본 광학 좌표 점(NaN은 그대로)."""
    x, y, z = (float(v) for v in point)
    return [-x, -y, z] if rotation == 180 else [x, y, z]
