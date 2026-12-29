"""형식 읽기 단위 시험(ROS 없이). python3 -m pytest test/"""
import io
import json

import numpy as np
import pytest

from amr_camera_bridge.protocol import (CameraModel, MjpegReader, boundary_from_content_type, camera_info_fields,
                                        depth_to_mm, parse_info, parse_pair)

INFO = dict(width=640, height=480, fx=369.07, fy=368.93, cx=317.58, cy=239.91, depth_scale_mm=1.0,
            distortion=dict(k1=0.1, k2=-0.2, p1=0.01, p2=-0.02, k3=0.3, k4=0.4, k5=0.5, k6=0.6), rotation_deg=0)
JPEG = b"\xff\xd8" + b"jpegdata" + b"\xff\xd9"


def pair_headers(**over):
    h = {"X-Seq": "7", "X-Stamp": "1797000000.123456", "X-Color-Bytes": str(len(JPEG)),
         "X-Depth-Width": "4", "X-Depth-Height": "3"}
    h.update(over)
    return h


def test_info_full():
    m = parse_info(json.dumps(INFO).encode())
    assert (m.width, m.height, m.fx, m.cy, m.depth_scale_mm) == (640, 480, 369.07, 239.91, 1.0)
    assert m.d == [0.1, -0.2, 0.01, -0.02, 0.3, 0.4, 0.5, 0.6]   # ROS rational_polynomial 순서


def test_info_minimal_and_list():
    base = {k: v for k, v in INFO.items() if k not in ("distortion", "rotation_deg")}
    m = parse_info(base)
    assert m.d == [0.0]*8 and m.rotation_deg == 0
    m = parse_info(dict(base, distortion=[1, 2, 3, 4, 5]))
    assert m.d == [1, 2, 3, 4, 5, 0, 0, 0]


@pytest.mark.parametrize("bad", [dict(fx=0), dict(width=-1), dict(depth_scale_mm=0), dict(rotation_deg=90),
                                 dict(distortion=dict(q1=1)), dict(distortion=[1, 2, 3])])
def test_info_bad(bad):
    with pytest.raises(ValueError):
        parse_info(dict(INFO, **bad))


def test_info_missing_key():
    with pytest.raises(ValueError, match="fy"):
        parse_info({k: v for k, v in INFO.items() if k != "fy"})


def test_pair_ok():
    depth = np.arange(12, dtype="<u2").reshape(3, 4)
    p = parse_pair(pair_headers(), JPEG + depth.tobytes())
    assert p.seq == 7 and p.stamp == pytest.approx(1797000000.123456) and p.color_jpeg == JPEG
    assert p.depth_raw.dtype == np.uint16 and p.depth_raw.shape == (3, 4) and (p.depth_raw == depth).all()
    assert p.depth_scale_mm is None


def test_pair_header_case_and_scale():
    depth = np.ones((3, 4), "<u2")
    headers = {k.lower(): v for k, v in pair_headers(**{"X-Depth-Scale-Mm": "0.1"}).items()}
    p = parse_pair(headers, JPEG + depth.tobytes())
    assert p.depth_scale_mm == pytest.approx(0.1)


def test_pair_without_depth():
    p = parse_pair(pair_headers(**{"X-Depth-Width": "0", "X-Depth-Height": "0"}), JPEG)
    assert p.depth_raw is None


@pytest.mark.parametrize("headers,body,msg", [
    (pair_headers(), JPEG + b"\0"*23, "길이"),
    (pair_headers(**{"X-Color-Bytes": "3"}), JPEG + b"\0"*24, "길이"),
    ({k: v for k, v in pair_headers().items() if k != "X-Seq"}, JPEG + b"\0"*24, "X-Seq"),
    (pair_headers(**{"X-Stamp": "abc"}), JPEG + b"\0"*24, "X-Stamp"),
    (pair_headers(**{"X-Stamp": "0"}), JPEG + b"\0"*24, "X-Stamp"),
    (pair_headers(), b"\x00\x00" + JPEG[2:] + b"\0"*24, "JPEG")])
def test_pair_bad(headers, body, msg):
    with pytest.raises(ValueError, match=msg):
        parse_pair(headers, body)


def test_depth_scale():
    raw = np.array([[0, 1000, 10000, 65535]], np.uint16)
    assert depth_to_mm(raw, 1.0) is raw                       # 1이면 복사 없음
    assert depth_to_mm(raw, 0.1).tolist() == [[0, 100, 1000, 6554]]
    assert depth_to_mm(raw, 2.0).tolist() == [[0, 2000, 20000, 65535]]   # 넘치면 65535
    assert depth_to_mm(raw, 0.25).dtype == np.uint16
    with pytest.raises(ValueError):
        depth_to_mm(raw.astype(np.int32), 1.0)


def test_camera_info_fields():
    f = camera_info_fields(parse_info(INFO))
    assert f["width"] == 640 and f["height"] == 480 and f["distortion_model"] == "rational_polynomial"
    assert f["k"] == [369.07, 0, 317.58, 0, 368.93, 239.91, 0, 0, 1]
    assert f["p"] == [369.07, 0, 317.58, 0, 0, 368.93, 239.91, 0, 0, 0, 1, 0]
    assert f["r"] == [1, 0, 0, 0, 1, 0, 0, 0, 1] and len(f["d"]) == 8


def test_rotate_and_scale_model():
    m = parse_info(INFO)
    r = m.rotated(180)
    assert (r.cx, r.cy) == pytest.approx((639 - 317.58, 479 - 239.91))
    assert r.d[:4] == [0.1, -0.2, -0.01, 0.02] and r.d[4:] == m.d[4:]   # 접선(p1·p2)만 부호 바뀜
    back = r.rotated(180)
    assert (back.cx, back.cy, back.d) == pytest.approx((m.cx, m.cy, m.d))
    assert m.rotated(0) is m
    s = m.scaled(320, 240)
    assert (s.fx, s.cx, s.width) == pytest.approx((369.07/2, 317.58/2, 320))


def test_rotated_principal_point_matches_pixels():
    """180° 돌린 영상에서 (u,v) 점은 (w-1-u, h-1-v)로 간다. 같은 3D 점을 새 K로 투영해도 그 자리여야 한다."""
    m = CameraModel(640, 480, 400., 400., 300., 200.)
    X, Y, Z = 0.3, -0.2, 2.0
    u, v = m.fx*X/Z + m.cx, m.fy*Y/Z + m.cy
    r = m.rotated(180)
    u2, v2 = r.fx*(-X)/Z + r.cx, r.fy*(-Y)/Z + r.cy      # 카메라를 180° 돌리면 광학 좌표 x,y 부호가 바뀜
    assert (u2, v2) == pytest.approx((639 - u, 479 - v))


@pytest.mark.parametrize("ct,expected", [("multipart/x-mixed-replace; boundary=frame", b"frame"),
                                         ('multipart/x-mixed-replace;boundary="--myb"', b"myb")])
def test_boundary(ct, expected):
    assert boundary_from_content_type(ct) == expected


@pytest.mark.parametrize("ct", ["image/jpeg", "multipart/x-mixed-replace", None])
def test_boundary_bad(ct):
    with pytest.raises(ValueError):
        boundary_from_content_type(ct)


def mjpeg_stream(parts, with_length):
    out = b""
    for body in parts:
        out += b"--frame\r\nContent-Type: image/jpeg\r\n"
        if with_length:
            out += f"Content-Length: {len(body)}\r\n".encode()
        out += b"\r\n" + body + b"\r\n"
    return io.BytesIO(out)


@pytest.mark.parametrize("with_length", [True, False])
def test_mjpeg_reader(with_length):
    parts = [b"\xff\xd8one\n\r\nline\xff\xd9", b"\xff\xd8two\xff\xd9", b"\xff\xd8three\xff\xd9"]
    reader = MjpegReader(mjpeg_stream(parts, with_length), b"frame")
    got = [reader.next() for _ in range(2)]
    assert got == parts[:2]
    if with_length:
        assert reader.next() == parts[2]
    else:   # 길이가 없으면 다음 경계가 와야 끝을 안다 → 마지막 장은 스트림 끝에서 EOF
        with pytest.raises(EOFError):
            reader.next()


def test_mjpeg_reader_truncated():
    stream = io.BytesIO(b"--frame\r\nContent-Length: 100\r\n\r\n\xff\xd8short")
    with pytest.raises(EOFError):
        MjpegReader(stream, b"frame").next()


# 제어 실제 구현(12/18 amr_openvino_camera_depth_amr02.py read_rgbd_calibration + depth_scale) 형식
CONTROL_INFO = {"fx": 369.07, "fy": 368.93, "cx": 317.58, "cy": 239.91, "calibration_id": "a"*32,
                "distortion": {"k1": 0.1, "k2": -0.2, "p1": 0.01, "p2": -0.02, "k3": 0.3, "k4": 0.0, "k5": 0.0, "k6": 0.0},
                "distortion_model": "BROWN_CONRADY_K6", "width": 640, "height": 480, "depth_unit": "mm",
                "depth_scale_unit": "mm_per_raw_unit", "depth_format": "uint16", "depth_byte_order": "little-endian",
                "depth_layout": "row-major", "depth_aligned_to": "color", "rotated": False, "rotation_degrees": 0,
                "acs_rotation_degrees": 180, "mirrored": False, "depth_scale": 0.5}


def test_info_control_names():
    m = parse_info(json.dumps(CONTROL_INFO))
    assert m.depth_scale_mm == 0.5 and m.rotation_deg == 0 and m.calibration_id == "a"*32
    assert m.source_distortion_model == "BROWN_CONRADY_K6" and m.mirrored is False
    assert m.d == [0.1, -0.2, 0.01, -0.02, 0.3, 0.0, 0.0, 0.0]
    assert parse_info(dict(CONTROL_INFO, rotation_degrees=180)).rotation_deg == 180
    assert parse_info(dict(CONTROL_INFO, depth_scale_mm=1.0)).depth_scale_mm == 1.0   # 우리 이름이 있으면 그쪽
    r = parse_info(CONTROL_INFO).rotated(180)
    assert r.calibration_id == "a"*32 and r.source_distortion_model == "BROWN_CONRADY_K6"


def test_pair_control_headers():
    depth = np.ones((3, 4), "<u2")
    h = pair_headers(**{"X-Stamp": "1797000000.123456789", "X-Depth-Scale": "0.5", "X-Calibration-Id": "b"*32})
    p = parse_pair(h, JPEG + depth.tobytes())
    assert p.stamp == pytest.approx(1797000000.1234568, abs=1e-6) and p.depth_scale_mm == 0.5
    assert p.calibration_id == "b"*32
