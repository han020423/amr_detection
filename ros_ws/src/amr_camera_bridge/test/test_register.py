"""주행 카메라 토픽 계산 시험(ROS 없이): 시점 맞추기·빈 칸·NaN·짝 맞추기·보정값 파일."""
import json

import cv2
import numpy as np
import pytest

from amr_camera_bridge.protocol import CameraModel
from amr_camera_bridge.register import (DEFAULT_DEPTH_TO_COLOR_T_M, DepthModel, Extrinsic, Pairer, Registrar,
                                        check_extrinsic, color_model_from_info, depth_from_msg, depth_model_from_info,
                                        load_calibration)

# AMR-01 공장 보정값(주행 저장소 real_saved_map_rgb_calibration.json)과 같은 크기의 값
DEPTH = DepthModel(640, 480, 376.0555, 376.0555, 319.10, 243.5)
COLOR = CameraModel(640, 480, 367.0132, 367.1309, 316.394, 236.733)
EXTR = Extrinsic(translation_m=DEFAULT_DEPTH_TO_COLOR_T_M)
ENGINES = ["numpy"] + (["numba"] if Registrar(True).kernels else [])


def registrar(engine):
    r = Registrar(use_numba=engine == "numba")
    assert r.engine.startswith(engine)
    return r


def depth_rays(depth=DEPTH):
    u, v = np.meshgrid(np.arange(depth.width), np.arange(depth.height))
    return (u - depth.cx)/depth.fx, (v - depth.cy)/depth.fy


def scene_depth(t=DEFAULT_DEPTH_TO_COLOR_T_M, back_z=3.0, box=None):
    """컬러 좌표계로 정한 장면(뒤 벽 Z=back_z, 앞 상자 면 Z=box_z, X·Y 범위)을 깊이 렌즈로 본 깊이(m). R = I."""
    xn, yn = depth_rays()
    z = np.full(xn.shape, back_z - t[2], np.float64)       # 깊이 좌표계 Z = 컬러 Z − t_z
    if box:
        bz, x1, x2, y1, y2 = box
        s = bz - t[2]
        xc, yc = xn*s + t[0], yn*s + t[1]
        inside = (xc >= x1) & (xc <= x2) & (yc >= y1) & (yc <= y2)
        z[inside] = s
    return z.astype(np.float32)


@pytest.mark.parametrize("engine", ENGINES)
def test_plane_distance(engine):
    out = registrar(engine).register(scene_depth(back_z=2.0), DEPTH, COLOR, EXTR)
    assert out.shape == (480, 640) and out.dtype == np.uint16
    valid = out > 0
    assert (out[valid] == 2000).all()
    assert valid[20:-20, 20:-20].mean() > 0.995         # 가장자리 빼고 거의 다 참(빈 칸 메운 뒤)


@pytest.mark.parametrize("engine", ENGINES)
def test_box_position_and_distance(engine):
    """1m 상자(컬러 X −0.10~0.10m, Y −0.08~0.08m) 앞면이 컬러 화면의 계산한 자리에 1000mm로 찍히는지."""
    box = (1.0, -0.10, 0.10, -0.08, 0.08)
    out = registrar(engine).register(scene_depth(box=box), DEPTH, COLOR, EXTR)
    u1, u2 = COLOR.fx*box[1]/box[0] + COLOR.cx, COLOR.fx*box[2]/box[0] + COLOR.cx
    v1, v2 = COLOR.fy*box[3]/box[0] + COLOR.cy, COLOR.fy*box[4]/box[0] + COLOR.cy
    inner = out[int(v1) + 2:int(v2) - 1, int(u1) + 2:int(u2) - 1]
    assert (inner == 1000).all()
    row = out[int(COLOR.cy)]
    near = np.flatnonzero(row == 1000)
    assert abs(near[0] - u1) <= 1.5 and abs(near[-1] - u2) <= 1.5     # 상자 왼쪽·오른쪽 끝이 1.5픽셀 안(깊이 픽셀 간격)
    assert (out[int(COLOR.cy), 20:int(u1) - 12] == 3000).all()          # 상자 왼쪽 벽(가려진 그림자 빼고)
    # 위치 차이를 안 넣으면 상자가 fx·24mm/1m ≈ 8.7픽셀 옆으로 감 → 위치 차이가 실제로 쓰이는지
    wrong = registrar(engine).register(scene_depth(box=box), DEPTH, COLOR, Extrinsic(translation_m=(0, 0, 0)))
    shift = np.flatnonzero(wrong[int(COLOR.cy)] == 1000)[0] - near[0]
    assert 7 <= abs(shift) <= 10


@pytest.mark.parametrize("engine", ENGINES)
def test_color_distortion_matches_opencv(engine):
    """컬러 왜곡(rational 8개)으로 찍은 자리가 cv2.projectPoints와 같은지(점 몇 개)."""
    d = [-0.0316, 0.0349, -4.3e-05, -2.6e-4, -0.0123, 0.001, -0.002, 0.0005]
    color = CameraModel(640, 480, 367.0, 367.1, 316.4, 236.7, d)
    depth = np.full((480, 640), np.nan, np.float32)
    pts = [(40, 40), (600, 60), (320, 240), (80, 440), (620, 460)]
    for u, v in pts:
        depth[v, u] = 1.5
    out = registrar(engine).register(depth, DEPTH, color, EXTR)
    xn, yn = depth_rays()
    obj = np.array([[xn[v, u]*1.5 + EXTR.translation_m[0], yn[v, u]*1.5, 1.5] for u, v in pts])
    k = np.array([[color.fx, 0, color.cx], [0, color.fy, color.cy], [0, 0, 1]])
    proj, _ = cv2.projectPoints(obj, np.zeros(3), np.zeros(3), k, np.array(d))
    expect = {(int(round(p[0][1])), int(round(p[0][0]))) for p in proj}
    got = {tuple(x) for x in np.argwhere(out > 0)}
    assert got == expect and (out[out > 0] == 1500).all()


@pytest.mark.parametrize("engine", ENGINES)
def test_nan_empty_and_zero(engine):
    r = registrar(engine)
    assert not r.register(np.full((480, 640), np.nan, np.float32), DEPTH, COLOR, EXTR).any()
    assert not r.register(np.zeros((480, 640), np.float32), DEPTH, COLOR, EXTR).any()
    z = scene_depth(back_z=2.0)
    z[::2] = np.nan                                      # 한 줄 걸러 못 잼 → 메운 뒤에도 값은 2000만
    out = r.register(z, DEPTH, COLOR, EXTR)
    assert set(np.unique(out)) <= {0, 2000}
    with pytest.raises(ValueError):
        r.register(np.zeros((240, 320), np.float32), DEPTH, COLOR, EXTR)


@pytest.mark.parametrize("engine", ENGINES)
def test_hole_fill_rules(engine):
    """1픽셀 빈 칸은 메우고, 양옆 깊이가 많이 다르면(물체 가장자리) 안 메움, 2픽셀 빈 칸도 안 메움."""
    small = DepthModel(9, 5, 10.0, 10.0, 4.0, 2.0)
    color = CameraModel(9, 5, 10.0, 10.0, 4.0, 2.0)
    z = np.full((5, 9), 2.0, np.float32)
    z[2, 4] = np.nan            # 1칸 → 메움
    z[0, 2] = np.nan            # 맨 윗줄 1칸 → 양옆으로 메움
    z[4, 6:8] = np.nan          # 2칸 → 안 메움
    z[1, 1], z[1, 3], z[1, 2] = 1.0, 3.0, np.nan   # 양옆 1m·3m → 안 메움
    z[3, 0] = np.nan            # 맨 왼쪽 칸 → 위아래로 메움
    z[2, 6], z[2, 7], z[2, 8] = 2.04, np.nan, 2.0   # 양옆이 조금 다름(왼쪽이 더 큼) → 평균으로 메움
    z[3, 2], z[3, 3], z[3, 4] = 1.96, np.nan, 2.0   # 왼쪽이 더 작음(12/29 numba 부호 없는 뺄셈 버그로 안 메워졌던 경우)
    out = registrar(engine).register(z, small, color, Extrinsic(translation_m=(0, 0, 0)))
    assert out[2, 4] == 2000 and out[0, 2] == 2000 and out[3, 0] == 2000
    assert out[2, 7] == 2020 and out[3, 3] == 1980
    assert out[4, 6] == 0 and out[4, 7] == 0 and out[1, 2] == 0


def test_numpy_numba_same():
    if "numba" not in ENGINES:
        pytest.skip("numba 없음")
    rng = np.random.default_rng(1)
    z = scene_depth(box=(0.8, -0.2, 0.05, -0.1, 0.15)) + rng.normal(0, 0.01, (480, 640)).astype(np.float32)
    z[rng.random(z.shape) < 0.1] = np.nan
    color = CameraModel(640, 480, 367.0, 367.1, 316.4, 236.7, [-0.03, 0.035, 0, -0.0003, -0.012, 0, 0, 0])
    extr = Extrinsic((0.9999993, 0.0010676, 0.0005673, -0.0010686, 0.9999977, 0.0018527, -0.0005653, -0.0018533, 0.9999982),
                     (-0.0237969, 0.0001183, 0.0001675))
    a = registrar("numpy").register(z, DEPTH, color, extr)
    b = registrar("numba").register(z, DEPTH, color, extr)
    assert (a == b).mean() > 0.9999 and np.abs(a.astype(int) - b.astype(int)).max() <= 1


def test_depth_distortion_undistorted():
    """깊이 왜곡 계수가 있으면 광선을 펴서 씀(평면이 그대로 평면)."""
    dm = DepthModel(640, 480, 376.0, 376.0, 319.1, 243.5, (0.05, -0.02, 0.0, 0.0, 0.0))
    r = Registrar(use_numba=False)
    rx, ry, rz = r.rays(dm, Extrinsic().rotation)
    k = np.array([[dm.fx, 0, dm.cx], [0, dm.fy, dm.cy], [0, 0, 1]])
    proj, _ = cv2.projectPoints(np.stack([rx, ry, rz], 1).astype(np.float64)[[0, 1000, 150000]], np.zeros(3), np.zeros(3), k,
                                np.array(dm.d))
    idx = np.array([0, 1000, 150000])
    assert np.allclose(proj[:, 0, 0], idx % 640, atol=0.05) and np.allclose(proj[:, 0, 1], idx // 640, atol=0.05)


def test_depth_from_msg():
    z = np.array([[1.25, np.nan], [0.0, 3.5]], "<f4")
    out = depth_from_msg("32FC1", 0, 8, 2, 2, z.tobytes())
    assert out.dtype == np.float32 and out[0, 0] == 1.25 and np.isnan(out[0, 1]) and out[1, 1] == 3.5
    big = depth_from_msg("32FC1", 1, 8, 2, 2, z.astype(">f4").tobytes())
    assert big[1, 1] == 3.5
    padded = np.zeros((2, 3), "<f4")
    padded[:, :2] = z
    assert depth_from_msg("32FC1", 0, 12, 2, 2, padded.tobytes())[1, 1] == 3.5       # step에 여백
    mm = depth_from_msg("16UC1", 0, 4, 2, 2, np.array([[1250, 0], [0, 3500]], "<u2").tobytes())
    assert mm[0, 0] == pytest.approx(1.25) and np.isnan(mm[0, 1])
    with pytest.raises(ValueError):
        depth_from_msg("rgb8", 0, 6, 2, 2, b"\0"*12)
    with pytest.raises(ValueError):
        depth_from_msg("32FC1", 0, 8, 2, 2, b"\0"*10)


def test_models_from_info():
    m = color_model_from_info([367., 0, 316.4, 0, 367.1, 236.7, 0, 0, 1], [0.1, 0.2, 0.3, 0.4, 0.5], 640, 480, "plumb_bob")
    assert (m.fx, m.cy, m.d) == (367., 236.7, [0.1, 0.2, 0.3, 0.4, 0.5, 0, 0, 0])
    d = depth_model_from_info([376., 0, 319.1, 0, 376., 243.5, 0, 0, 1], [0.0]*5, 640, 480)
    assert d.key() == (640, 480, 376., 376., 319.1, 243.5, (0.0,)*5)
    with pytest.raises(ValueError):
        color_model_from_info([0.]*9, [], 640, 480)


DRIVING_FILE = {   # 주행 저장소 real_saved_map_rgb_calibration.json(8c84fa1)과 같은 모양
    "source": "Orbbec factory stream-profile calibration; unaligned 640x480 streams",
    "depth": {"width": 640, "height": 480, "fx": 376.0555114746094, "fy": 376.0555114746094, "cx": 319.1000061035156, "cy": 243.5},
    "color": {"width": 640, "height": 480, "fx": 367.0131530761719, "fy": 367.1308898925781, "cx": 316.39398193359375,
              "cy": 236.73306274414062},
    "color_distortion": [-0.03157626837491989, 0.034862302243709564, -4.2614705307642e-05, -0.00026288520894013345,
                         -0.012323000468313694, 0.0, 0.0, 0.0],
    "depth_to_color_rotation": [0.9999992847442627, 0.0010675943922251463, 0.0005672915722243488, -0.0010686437599360943,
                                0.9999977350234985, 0.0018527442589402199, -0.0005653123371303082, -0.0018533491529524326,
                                0.999998152256012],
    "depth_to_color_translation_m": [-0.023796892166137694, 0.00011828447133302688, 0.0001675487756729126]}


def test_load_calibration_driving_format(tmp_path):
    p = tmp_path / "amr01.json"
    p.write_text(json.dumps(DRIVING_FILE))
    color, extr, depth, raw = load_calibration(p)
    assert (color.width, color.fx, color.cy) == (640, 367.0131530761719, 236.73306274414062)
    assert color.d[0] == -0.03157626837491989 and len(color.d) == 8
    assert extr.translation_m[0] == pytest.approx(-0.0238, abs=1e-4) and "amr01.json" in extr.source
    assert depth.fx == pytest.approx(376.0555) and raw["source"].startswith("Orbbec")


def test_load_calibration_without_extrinsic(tmp_path):
    """AMR-02 /info 저장본처럼 컬러 값만 있으면 위치 차이는 None(→ 모델 공통값)."""
    data = {k: DRIVING_FILE[k] for k in ("color",)}
    data["color_distortion"] = DRIVING_FILE["color_distortion"][:5]
    p = tmp_path / "amr02.json"
    p.write_text(json.dumps(data))
    color, extr, depth, _ = load_calibration(p)
    assert extr is None and depth is None and color.d[5:] == [0.0, 0.0, 0.0]


@pytest.mark.parametrize("bad", [dict(color={"width": 640}), dict(color_distortion=[1, 2, 3]),
                                 dict(depth_to_color_rotation=[1, 0, 0, 0, 2, 0, 0, 0, 1]),
                                 dict(depth_to_color_translation_m=[-23.8, 0, 0])])
def test_load_calibration_bad(tmp_path, bad):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({**DRIVING_FILE, **bad}))
    with pytest.raises(ValueError):
        load_calibration(p)


def test_check_extrinsic():
    r, t = check_extrinsic(DRIVING_FILE["depth_to_color_rotation"], DRIVING_FILE["depth_to_color_translation_m"])
    assert len(r) == 9 and len(t) == 3


# ---- 짝 맞추기 ----
MS = 1_000_000


def test_pair_nearest_within_slop():
    p = Pairer(slop_s=0.03, wait_s=0.15)
    base = 1_797_000_000_000_000_000
    p.add_depth(base - 40*MS, "d0")
    p.add_depth(base + 5*MS, "d1")
    p.add_color(base, "c0", now=0.0)
    assert p.ready(0.0) == [("c0", "d1", 5*MS)] and p.matched == 1


def test_pair_waits_for_later_depth():
    """컬러가 먼저 오고 짝 깊이는 나중에(주행 카메라는 컬러를 먼저 냄): 늦은 깊이가 올 때까지 기다림."""
    p = Pairer(slop_s=0.03, wait_s=0.15)
    base = 10**18
    p.add_depth(base - 66*MS, "old")
    p.add_color(base, "c", now=0.0)
    assert p.ready(0.01) == []                       # 아직 늦은 깊이 없음, 기다림
    p.add_depth(base + 2*MS, "new")
    assert p.ready(0.02) == [("c", "new", 2*MS)]


def test_pair_depth_slightly_before_color_decided_now():
    """깊이가 컬러보다 4ms 먼저 찍혔으면 다음 깊이(약 66ms 뒤)를 기다리지 않고 바로 짝."""
    p = Pairer(slop_s=0.03, wait_s=0.15)
    base = 10**18
    for i in range(4):
        p.add_depth(base - 4*MS - (3 - i)*66*MS, f"d{i}")
    p.add_color(base, "c", now=0.0)
    assert p.ready(0.0) == [("c", "d3", -4*MS)]
    assert p.period_ns() == 66*MS


def test_pair_drop_far_and_nodepth():
    p = Pairer(slop_s=0.03, wait_s=0.15)
    base = 10**18
    p.add_color(base, "c0", now=0.0)
    assert p.ready(0.2) == [] and p.dropped_nodepth == 1          # 깊이 없음 → 기다린 뒤 버림
    p.add_depth(base + 100*MS - 31*MS, "d")
    p.add_color(base + 100*MS, "c1", now=1.0)
    assert p.ready(1.2) == [] and p.dropped_far == 1                # 31ms 차이 → 버림
    p.add_depth(base + 200*MS + 30*MS, "d2")
    p.add_color(base + 200*MS, "c2", now=2.0)
    assert p.ready(2.0) == [("c2", "d2", 30*MS)]                     # 30ms는 받음


def test_pair_old_depth_counts_as_nodepth():
    """깊이가 끊겨 1초 넘게 오래된 깊이만 남으면 '깊이 없음'으로 셈."""
    p = Pairer(slop_s=0.03, wait_s=0.15)
    base = 10**18
    p.add_depth(base, "d")
    p.add_color(base + 1_500*MS, "c", now=0.0)
    assert p.ready(0.2) == [] and p.dropped_nodepth == 1 and p.dropped_far == 0


def test_pair_queue_bounded():
    p = Pairer(keep=5)
    for i in range(30):
        p.add_color(i*66*MS, i, now=0.0)
    assert len(p.colors) == 10 and p.dropped_nodepth == 20


# ---- 보정값 도구 ----
import sys as _sys                       # noqa: E402
import types as _types                   # noqa: E402

import save_amr02_calibration as _save   # noqa: E402
from test_protocol import CONTROL_INFO   # noqa: E402


def test_save_amr02_from_info(tmp_path):
    """제어 /info(12/18 구현 형식) → 보정값 파일 → 다리 노드가 읽음(위치 차이는 없음 → 공통값)."""
    info = tmp_path / "info.json"
    info.write_text(json.dumps(CONTROL_INFO))
    out = tmp_path / "amr02.json"
    _sys.argv = ["x", "--info-json", str(info), "--out", str(out)]
    _save.main()
    color, extr, depth, raw = load_calibration(out)
    assert (color.fx, color.cx, color.d[:5]) == (369.07, 317.58, [0.1, -0.2, 0.01, -0.02, 0.3])
    assert extr is None and raw["robot"] == "AMR-02" and raw["calibration_id"] == "a"*32
    assert raw["color_distortion_model"] == "BROWN_CONRADY_K6"


def test_read_orbbec_with_fake_sdk(tmp_path, monkeypatch):
    """가짜 pyorbbecsdk로 AMR-01 읽기 도구 형식 확인(실제 카메라에서는 사용자가 실행)."""
    ns = _types.SimpleNamespace
    intr = lambda fx: ns(width=640, height=480, fx=fx, fy=fx, cx=320.0, cy=240.0)
    dist = ns(k1=-0.03, k2=0.03, p1=0.0, p2=-0.0003, k3=-0.012, k4=0.0, k5=0.0, k6=0.0, model=ns(name="BROWN_CONRADY_K6"))
    extr = ns(rot=np.eye(3), transform=np.array([-23.8, 0.1, 0.2]))
    depth_p = ns(get_intrinsic=lambda: intr(376.0), get_extrinsic_to=lambda other: extr)
    color_p = ns(get_intrinsic=lambda: intr(367.0), get_distortion=lambda: dist)
    profiles = {"D": ns(get_video_stream_profile=lambda *a: depth_p), "C": ns(get_video_stream_profile=lambda *a: color_p)}

    class Pipeline:
        def get_device(self):
            return ns(get_device_info=lambda: ns(get_name=lambda: "Orbbec Gemini 335L", get_serial_number=lambda: "CP000"))

        def get_stream_profile_list(self, sensor):
            return profiles[sensor]
    fake = _types.ModuleType("pyorbbecsdk")
    fake.Pipeline, fake.OBSensorType, fake.OBFormat = Pipeline, ns(DEPTH_SENSOR="D", COLOR_SENSOR="C"), ns(Y16=1, MJPG=2)
    monkeypatch.setitem(_sys.modules, "pyorbbecsdk", fake)
    import read_orbbec_calibration as tool
    out = tmp_path / "amr01.json"
    monkeypatch.setattr(_sys, "argv", ["x", "--out", str(out)])
    tool.main()
    color, extr, depth, raw = load_calibration(out)
    assert color.fx == 367.0 and depth.fx == 376.0 and extr.translation_m == pytest.approx((-0.0238, 0.0001, 0.0002))
    assert raw["serial_number"] == "CP000" and raw["robot"] == "AMR-01"


def test_shipped_amr01_file_loads():
    from pathlib import Path
    color, extr, depth, raw = load_calibration(Path(__file__).parents[1]/"config/calibration/amr01_driving_repo_8c84fa1.json")
    assert color.fx == pytest.approx(367.0131530761719) and extr.translation_m[0] == pytest.approx(-0.0238, abs=1e-4)
