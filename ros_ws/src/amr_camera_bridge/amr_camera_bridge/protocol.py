"""제어 카메라 프로그램이 내놓는 형식 읽기. ROS 없이 시험할 수 있게 numpy·cv2·표준 라이브러리만 쓴다.

/info(JSON) → CameraModel, /pair 응답(머리글+본문) → Pair, 8090 MJPEG(multipart) → JPEG 조각.
형식 세부는 experiments/camera_bridge/RESULT_20261218.md "제어팀에 알려 줄 형식"과 같다.
"""
import json
import math
from dataclasses import dataclass, field, replace

import numpy as np

# ROS rational_polynomial 순서. Orbbec ROS 드라이버도 8개를 이 순서로 낸다.
DISTORTION_KEYS = ("k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6")
ROTATIONS = (0, 180)


@dataclass
class CameraModel:
    """컬러 카메라 내부값. SW 정렬이라 깊이도 같은 값을 쓴다."""
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    d: list = field(default_factory=lambda: [0.0]*8)   # DISTORTION_KEYS 순서
    depth_scale_mm: float = 1.0                       # 깊이 raw 한 칸 = 몇 mm
    rotation_deg: int = 0                             # 제어 프로그램이 이미 돌려서 내놓은 각도(기록용)
    calibration_id: str = ""                          # 제어 구현: 보정값을 읽을 때마다(재시작 포함) 새 uuid
    source_distortion_model: str = ""                 # 제어 구현: SDK 왜곡 모델 이름(기록용)
    mirrored: bool = False                            # 제어 구현: SDK is_mirrored(다리 노드는 뒤집지 않음, 경고만)

    def scaled(self, width, height):
        """영상 크기가 /info와 다를 때 초점·중심을 비율로 맞춘 사본."""
        rx, ry = width/self.width, height/self.height
        return replace(self, width=width, height=height, fx=self.fx*rx, fy=self.fy*ry, cx=self.cx*rx, cy=self.cy*ry,
                       d=list(self.d))

    def rotated(self, rotation_deg):
        """영상을 180° 돌릴 때의 내부값. 중심은 반대쪽, 접선 왜곡(p1·p2)은 부호가 바뀐다."""
        if rotation_deg == 0:
            return self
        d = list(self.d)
        d[2], d[3] = -d[2], -d[3]
        return replace(self, cx=(self.width-1)-self.cx, cy=(self.height-1)-self.cy, d=d)

    def k(self):
        return [self.fx, 0.0, self.cx, 0.0, self.fy, self.cy, 0.0, 0.0, 1.0]

    def p(self):
        return [self.fx, 0.0, self.cx, 0.0, 0.0, self.fy, self.cy, 0.0, 0.0, 0.0, 1.0, 0.0]


def _number(data, key, positive=False):
    if key not in data:
        raise ValueError(f"/info에 {key}가 없습니다")
    value = float(data[key])
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"/info {key} 값이 잘못됐습니다: {data[key]!r}")
    return value


def parse_info(data):
    """/info JSON(dict 또는 bytes/str) → CameraModel.

    필수: width, height, fx, fy, cx, cy, depth_scale_mm(제어 구현 이름 depth_scale도 받음)
    선택: distortion({"k1":..,"p1":..} 또는 ROS 순서 8개 목록, 없으면 0), rotation_deg(제어 구현 rotation_degrees, 없으면 0),
          calibration_id, distortion_model, mirrored. 그 밖의 키(depth_unit 등)는 무시
    """
    if isinstance(data, (bytes, str)):
        data = json.loads(data)
    if not isinstance(data, dict):
        raise ValueError("/info는 JSON 객체여야 합니다")
    width, height = int(_number(data, "width", True)), int(_number(data, "height", True))
    fx, fy = _number(data, "fx", True), _number(data, "fy", True)
    cx, cy = _number(data, "cx"), _number(data, "cy")
    scale = _number(data, "depth_scale_mm" if "depth_scale_mm" in data else "depth_scale", True)
    raw = data.get("distortion") or {}
    if isinstance(raw, dict):
        unknown = set(raw) - set(DISTORTION_KEYS)
        if unknown:
            raise ValueError(f"/info distortion에 모르는 키: {sorted(unknown)}")
        d = [float(raw.get(key, 0.0)) for key in DISTORTION_KEYS]
    else:
        d = [float(v) for v in raw]
        if len(d) not in (5, 8):
            raise ValueError("/info distortion 목록은 5개 또는 8개여야 합니다")
        d += [0.0]*(8-len(d))
    if not all(math.isfinite(v) for v in d):
        raise ValueError("/info distortion 값이 잘못됐습니다")
    rotation = int(data.get("rotation_deg", data.get("rotation_degrees", 0)))
    if rotation not in ROTATIONS:
        raise ValueError(f"/info rotation_deg는 0 또는 180: {rotation}")
    return CameraModel(width, height, fx, fy, cx, cy, d, scale, rotation, str(data.get("calibration_id") or ""),
                       str(data.get("distortion_model") or ""), bool(data.get("mirrored", False)))


@dataclass
class Pair:
    seq: int
    stamp: float          # 제어 프로그램이 받은 시각(시스템 시계 초)
    color_jpeg: bytes
    depth_raw: object     # np.ndarray uint16 (h, w) 또는 None(깊이 없음)
    depth_scale_mm: object = None   # 머리글 X-Depth-Scale-Mm(제어 구현 X-Depth-Scale)가 있으면 그 값(/info보다 우선)
    calibration_id: str = ""        # 머리글 X-Calibration-Id(제어 구현). 바뀌면 /info를 다시 읽음


def _header(headers, name, kind=int, default=None):
    """http.client 머리글은 대소문자를 가리지 않는다. dict도 받게 소문자로 한 번 더 찾는다."""
    value = headers.get(name)
    if value is None and isinstance(headers, dict):
        value = {k.lower(): v for k, v in headers.items()}.get(name.lower())
    if value is None:
        if default is not None:
            return default
        raise ValueError(f"/pair 머리글 {name}가 없습니다")
    try:
        return kind(value)
    except ValueError:
        raise ValueError(f"/pair 머리글 {name} 값이 잘못됐습니다: {value!r}") from None


def parse_pair(headers, body):
    """/pair 200 응답 → Pair. 본문 = 컬러 JPEG(X-Color-Bytes) + 깊이 uint16 little-endian(행 순서, 여백 없음)."""
    seq, stamp = _header(headers, "X-Seq"), _header(headers, "X-Stamp", float)
    color_bytes = _header(headers, "X-Color-Bytes")
    w, h = _header(headers, "X-Depth-Width", default=0), _header(headers, "X-Depth-Height", default=0)
    scale = _header(headers, "X-Depth-Scale-Mm", float, default=-1.0)
    if scale <= 0:
        scale = _header(headers, "X-Depth-Scale", float, default=-1.0)
    calibration_id = _header(headers, "X-Calibration-Id", str, default="")
    if not math.isfinite(stamp) or stamp <= 0:
        raise ValueError(f"X-Stamp가 잘못됐습니다: {stamp}")
    if color_bytes <= 0 or w < 0 or h < 0:
        raise ValueError("X-Color-Bytes/X-Depth-Width/X-Depth-Height가 잘못됐습니다")
    expected = color_bytes + w*h*2
    if len(body) != expected:
        raise ValueError(f"/pair 본문 길이 {len(body)} ≠ 컬러 {color_bytes} + 깊이 {w}x{h}x2 = {expected}")
    view = memoryview(body)
    color = bytes(view[:color_bytes])
    if color[:2] != b"\xff\xd8":
        raise ValueError("/pair 컬러가 JPEG가 아닙니다(FFD8로 시작하지 않음)")
    depth = None
    if w and h:
        depth = np.frombuffer(body, dtype="<u2", count=w*h, offset=color_bytes).reshape(h, w)
    return Pair(seq, stamp, color, depth, scale if scale > 0 else None, calibration_id)


def depth_to_mm(raw, scale_mm):
    """raw × scale_mm → uint16 mm(드라이버 16UC1과 같은 단위). scale 1이면 복사하지 않는다. 0(무효)은 0 그대로."""
    if raw.dtype != np.uint16:
        raise ValueError("깊이는 uint16이어야 합니다")
    if abs(scale_mm - 1.0) < 1e-9:
        return raw
    return np.clip(np.rint(raw.astype(np.float32)*np.float32(scale_mm)), 0, 65535).astype(np.uint16)


def camera_info_fields(model):
    """sensor_msgs/CameraInfo에 넣을 값(dict). ROS 없이 시험하려고 메시지와 분리했다."""
    return dict(width=model.width, height=model.height, distortion_model="rational_polynomial",
                d=[float(v) for v in model.d], k=model.k(),
                r=[1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0], p=model.p())


def boundary_from_content_type(content_type):
    """multipart/x-mixed-replace; boundary=frame → b"frame"(앞의 --는 뗌)."""
    if not content_type or "multipart" not in content_type.lower():
        raise ValueError(f"MJPEG 응답이 multipart가 아닙니다: {content_type!r}")
    for part in content_type.split(";"):
        key, _, value = part.strip().partition("=")
        if key.lower() == "boundary" and value:
            value = value.strip().strip('"')
            return (value[2:] if value.startswith("--") else value).encode("latin-1")
    raise ValueError(f"MJPEG 응답에 boundary가 없습니다: {content_type!r}")


class MjpegReader:
    """multipart 스트림에서 JPEG를 한 장씩 꺼낸다. stream은 readline/read가 있는 파일 같은 것(HTTPResponse 등).

    각 부분에 Content-Length가 있으면 그만큼 읽고, 없으면 다음 경계 줄까지 읽는다.
    스트림이 끝나면 EOFError.
    """

    def __init__(self, stream, boundary, max_bytes=8_000_000):
        self.stream, self.marker, self.max_bytes = stream, b"--" + boundary, max_bytes
        self.at_part = False          # 앞 부분을 경계 줄까지 읽어서 이미 다음 부분 머리글 앞에 있음

    def _line(self):
        line = self.stream.readline(65536)
        if not line:
            raise EOFError("MJPEG 스트림이 끝났습니다")
        return line

    def next(self):
        if not self.at_part:
            while not self._line().startswith(self.marker):
                pass
        self.at_part = False
        length = None
        while True:                                  # 부분 머리글
            line = self._line()
            if not line.strip():
                break
            key, _, value = line.decode("latin-1").partition(":")
            if key.strip().lower() == "content-length":
                length = int(value.strip())
        if length is not None:
            if not 0 < length <= self.max_bytes:
                raise ValueError(f"MJPEG Content-Length가 잘못됐습니다: {length}")
            data = self.stream.read(length)
            if len(data) != length:
                raise EOFError("MJPEG 부분이 중간에 끊겼습니다")
            return data
        chunks, size = [], 0                         # Content-Length 없음: 다음 경계까지
        while True:
            line = self._line()
            if line.startswith(self.marker):
                self.at_part = True
                data = b"".join(chunks)
                return data[:-2] if data.endswith(b"\r\n") else data[:-1] if data.endswith(b"\n") else data
            chunks.append(line)
            size += len(line)
            if size > self.max_bytes:
                raise ValueError("MJPEG 부분이 너무 큽니다(경계를 못 찾음)")
