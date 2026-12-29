"""주행 카메라 토픽용 계산(ROS 없이 시험할 수 있게 numpy·cv2·표준 라이브러리만, numba는 있으면 씀).

- 깊이 시점 맞추기: 주행 카메라 깊이(깊이 렌즈 시점, 32FC1 m, 못 잰 곳 NaN)를 깊이 내부값으로 3D로 편 뒤
  깊이→컬러 위치 차이(R, t)만큼 옮기고, 컬러 내부값·왜곡으로 컬러 화면에 찍는다. 겹치면 가까운 점, 1픽셀 빈 칸은 메움.
  결과는 컬러 크기 uint16 mm(0 = 못 잰 곳). 값은 컬러 광학축 방향 거리(Z).
- 보정값: 컬러 내부값·왜곡(/camera/color/camera_info 또는 로봇별 파일), 깊이→컬러 위치 차이(파일, 없으면 모델 공통값).
- 시각 짝 맞추기: 컬러마다 시각이 가장 가까운 깊이, 차이가 slop 넘으면 버림.
"""
import json
import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .protocol import DISTORTION_KEYS, CameraModel

# Gemini 335L 모델 공통값: 깊이 렌즈 원점 → 컬러 렌즈 약 24mm(x 방향), 회전 없음.
# AMR-01 공장 보정(주행 저장소 real_saved_map_rgb_calibration.json)은 x −23.8mm, 회전 0.1° 안쪽.
DEFAULT_DEPTH_TO_COLOR_T_M = (-0.0238, 0.0, 0.0)
DEFAULT_DEPTH_TO_COLOR_R = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
HOLE_FILL_REL = 0.05     # 빈 칸 양옆(또는 위아래) 깊이 차이가 작은 쪽의 5% 안일 때만 메움(물체 가장자리는 안 메움)


@dataclass
class DepthModel:
    """깊이 렌즈 내부값(주행 /camera/registered_color/camera_info). d = plumb_bob 5개."""
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    d: tuple = (0.0, 0.0, 0.0, 0.0, 0.0)

    def key(self):
        return (self.width, self.height, self.fx, self.fy, self.cx, self.cy, tuple(self.d))


@dataclass
class Extrinsic:
    """깊이 → 컬러: X_color = R·X_depth + t (m)."""
    rotation: tuple = DEFAULT_DEPTH_TO_COLOR_R
    translation_m: tuple = DEFAULT_DEPTH_TO_COLOR_T_M
    source: str = "모델 공통값(약 24mm, 회전 없음)"

    def r(self):
        return np.asarray(self.rotation, np.float64).reshape(3, 3)

    def t(self):
        return np.asarray(self.translation_m, np.float64)


def check_extrinsic(rotation, translation):
    r = np.asarray(rotation, np.float64).reshape(3, 3)
    t = np.asarray(translation, np.float64).reshape(3)
    if not (np.isfinite(r).all() and np.isfinite(t).all()):
        raise ValueError("깊이→컬러 회전·위치에 숫자가 아닌 값")
    if not np.allclose(r @ r.T, np.eye(3), atol=1e-3) or abs(np.linalg.det(r) - 1.0) > 1e-3:
        raise ValueError("깊이→컬러 회전이 회전 행렬이 아님")
    if np.linalg.norm(t) > 0.2:
        raise ValueError(f"깊이→컬러 위치 차이가 너무 큼({np.linalg.norm(t)*1000:.0f}mm) — 단위(m) 확인")
    return tuple(r.reshape(-1).tolist()), tuple(t.tolist())


def _intrinsic(data, name):
    try:
        w, h = int(data["width"]), int(data["height"])
        fx, fy, cx, cy = (float(data[k]) for k in ("fx", "fy", "cx", "cy"))
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"보정값 파일 {name}에 width·height·fx·fy·cx·cy가 없음") from None
    if w <= 0 or h <= 0 or fx <= 0 or fy <= 0 or not all(map(math.isfinite, (fx, fy, cx, cy))):
        raise ValueError(f"보정값 파일 {name} 값이 잘못됨")
    return w, h, fx, fy, cx, cy


def load_calibration(path):
    """로봇별 보정값 파일(JSON) → (컬러 CameraModel, Extrinsic 또는 None, DepthModel 또는 None, 원본 dict).

    형식은 주행 저장소 real_saved_map_rgb_calibration.json과 같다:
      color{width,height,fx,fy,cx,cy}, color_distortion[k1,k2,p1,p2,k3,k4,k5,k6],
      depth_to_color_rotation[9](선택), depth_to_color_translation_m[3](선택), depth{...}(선택, 확인용)
    """
    data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    w, h, fx, fy, cx, cy = _intrinsic(data.get("color") or {}, "color")
    d = [float(v) for v in data.get("color_distortion") or []]
    if len(d) not in (0, 5, 8) or not all(map(math.isfinite, d)):
        raise ValueError("보정값 파일 color_distortion은 5개 또는 8개(k1,k2,p1,p2,k3[,k4,k5,k6])")
    d += [0.0]*(8 - len(d))
    model = CameraModel(w, h, fx, fy, cx, cy, d, 1.0, 0, str(data.get("calibration_id") or ""),
                        str(data.get("color_distortion_model") or ""))
    extr = None
    if data.get("depth_to_color_translation_m") is not None:
        rot, tr = check_extrinsic(data.get("depth_to_color_rotation") or DEFAULT_DEPTH_TO_COLOR_R,
                                  data["depth_to_color_translation_m"])
        extr = Extrinsic(rot, tr, f"파일 {Path(path).name}")
    depth = None
    if data.get("depth"):
        dw, dh, dfx, dfy, dcx, dcy = _intrinsic(data["depth"], "depth")
        depth = DepthModel(dw, dh, dfx, dfy, dcx, dcy)
    return model, extr, depth, data


def color_model_from_info(k, d, width, height, distortion_model=""):
    """sensor_msgs/CameraInfo 값(k 9개, d 5·8개) → CameraModel(d는 ROS rational_polynomial 8개 순서)."""
    k = [float(v) for v in k]
    d = [float(v) for v in d]
    if len(d) not in (0, 4, 5, 8) or len(k) != 9 or k[0] <= 0 or k[4] <= 0:
        raise ValueError("컬러 camera_info K·D가 잘못됨")
    d += [0.0]*(8 - len(d))
    return CameraModel(int(width), int(height), k[0], k[4], k[2], k[5], d, 1.0, 0, "", distortion_model)


def depth_model_from_info(k, d, width, height):
    k = [float(v) for v in k]
    if len(k) != 9 or k[0] <= 0 or k[4] <= 0 or width <= 0 or height <= 0:
        raise ValueError("깊이 camera_info K가 잘못됨")
    d = tuple(float(v) for v in d) + (0.0,)*max(0, 5 - len(d))
    return DepthModel(int(width), int(height), k[0], k[4], k[2], k[5], d[:5])


# ---------------- 시점 맞추기 ----------------

def _splat_numpy(z, rx, ry, rz, t, cam, dist, width, height):
    """점 찍기(가까운 점 남김). z: 깊이 m(평평한 배열, NaN·0 = 없음), r*: 컬러 쪽 방향(R·광선). 반환 uint16 (H*W)."""
    valid = np.isfinite(z) & (z > 0)
    z = z[valid].astype(np.float64)            # numba 쪽과 같은 정밀도(float64)로 계산
    X = z*rx[valid] + t[0]
    Y = z*ry[valid] + t[1]
    Z = z*rz[valid] + t[2]
    keep = Z > 1e-3
    X, Y, Z = X[keep], Y[keep], Z[keep]
    x, y = X/Z, Y/Z
    fx, fy, cx, cy = cam
    if dist is not None:
        k1, k2, p1, p2, k3, k4, k5, k6 = dist
        r2 = x*x + y*y
        radial = (1 + r2*(k1 + r2*(k2 + r2*k3)))/(1 + r2*(k4 + r2*(k5 + r2*k6)))
        x, y = x*radial + 2*p1*x*y + p2*(r2 + 2*x*x), y*radial + p1*(r2 + 2*y*y) + 2*p2*x*y
    u = np.rint(fx*x + cx).astype(np.int64)
    v = np.rint(fy*y + cy).astype(np.int64)
    mm = np.rint(Z*1000.0)
    inside = (u >= 0) & (u < width) & (v >= 0) & (v < height) & (mm >= 1) & (mm <= 65535)
    idx = (v*width + u)[inside]
    mm = mm[inside].astype(np.uint16)
    out = np.zeros(width*height, np.uint16)
    if idx.size:
        order = np.argsort(mm, kind="stable")              # 가까운 것부터
        idx_s = idx[order]
        _, first = np.unique(idx_s, return_index=True)       # 칸마다 첫 번째 = 가장 가까운 점
        out[idx_s[first]] = mm[order][first]
    return out


def _fill_numpy(out):
    """1픽셀 빈 칸 메우기: 양옆(먼저) 또는 위아래가 다 있고 차이가 작으면 평균. 메울지는 메우기 전 영상으로 정함."""
    o = out.astype(np.int32)
    res = out.copy()
    c = o[:, 1:-1]
    l, r = o[:, :-2], o[:, 2:]
    hm = (c == 0) & (l > 0) & (r > 0) & (np.abs(l - r) <= HOLE_FILL_REL*np.minimum(l, r))
    res[:, 1:-1][hm] = ((l + r)//2)[hm]
    c = o[1:-1, :]
    t_, b = o[:-2, :], o[2:, :]
    vm = (c == 0) & (t_ > 0) & (b > 0) & (np.abs(t_ - b) <= HOLE_FILL_REL*np.minimum(t_, b))
    vm &= res[1:-1, :] == 0
    res[1:-1, :][vm] = ((t_ + b)//2)[vm]
    return res


def _make_numba():
    """numba가 있으면 같은 계산을 반복문으로 컴파일. 불러오기·컴파일이 어떤 이유로든 실패하면 None(→ numpy)."""
    try:
        import numba
    except Exception:          # 없음, 또는 시스템 coverage 모듈이 옛 판이라 import 중 AttributeError(12/29 WSL에서 봄)
        return None, ""

    @numba.njit(cache=False, nogil=True)
    def splat(z, rx, ry, rz, t0, t1, t2, fx, fy, cx, cy, k1, k2, p1, p2, k3, k4, k5, k6, use_dist, width, height, out):
        for i in range(z.size):
            d = np.float64(z[i])         # numpy 쪽과 같게 float64로(float32끼리 곱하면 결과가 달라짐)
            if not (d > 0.0):          # NaN도 여기서 걸러짐
                continue
            Z = d*np.float64(rz[i]) + t2
            if Z <= 1e-3:
                continue
            x = (d*np.float64(rx[i]) + t0)/Z
            y = (d*np.float64(ry[i]) + t1)/Z
            if use_dist:
                r2 = x*x + y*y
                radial = (1.0 + r2*(k1 + r2*(k2 + r2*k3)))/(1.0 + r2*(k4 + r2*(k5 + r2*k6)))
                xd = x*radial + 2.0*p1*x*y + p2*(r2 + 2.0*x*x)
                yd = y*radial + p1*(r2 + 2.0*y*y) + 2.0*p2*x*y
                x, y = xd, yd
            u = int(np.rint(fx*x + cx))
            v = int(np.rint(fy*y + cy))
            if u < 0 or u >= width or v < 0 or v >= height:
                continue
            mm = np.rint(Z*1000.0)
            if mm < 1.0 or mm > 65535.0:
                continue
            m = np.uint16(mm)
            j = v*width + u
            if out[j] == 0 or m < out[j]:
                out[j] = m

    @numba.njit(cache=False, nogil=True)
    def fill(src, dst, rel):
        h, w = src.shape
        for v in range(h):
            for u in range(w):
                if src[v, u] != 0:
                    continue
                if 0 < u < w - 1:
                    a, b = np.int64(src[v, u - 1]), np.int64(src[v, u + 1])   # int()는 부호 없는 채로 남아 뺄셈이 넘침
                    if a > 0 and b > 0 and abs(a - b) <= rel*min(a, b):
                        dst[v, u] = (a + b)//2
                        continue
                if 0 < v < h - 1:
                    a, b = np.int64(src[v - 1, u]), np.int64(src[v + 1, u])
                    if a > 0 and b > 0 and abs(a - b) <= rel*min(a, b):
                        dst[v, u] = (a + b)//2

    try:   # 처음 부를 때 컴파일(1~3초). 켤 때 한 번 해 둔다
        z = np.array([1.0, np.nan], np.float32)
        r = np.zeros(2, np.float32)
        out = np.zeros(4, np.uint16)
        splat(z, r, r, r + 1, 0., 0., 0., 1., 1., 0.5, 0.5, 0., 0., 0., 0., 0., 0., 0., 0., False, 2, 2, out)
        img = np.zeros((3, 3), np.uint16)
        fill(img, img.copy(), HOLE_FILL_REL)
    except Exception:
        return None, ""
    return (splat, fill), numba.__version__


class Registrar:
    """깊이 → 컬러 시점. use_numba=True여도 numba가 없거나 실패하면 numpy로 돈다(engine에 어느 쪽인지)."""

    def __init__(self, use_numba=True):
        self.kernels, version = _make_numba() if use_numba else (None, "")
        self.engine = f"numba {version}" if self.kernels else "numpy"
        self._rays_key, self._rays = None, None

    def rays(self, depth, rotation):
        """깊이 픽셀마다 컬러 좌표계 방향 R·(x, y, 1). 깊이 왜곡이 있으면 cv2.undistortPoints로 편다. 내부값이 같으면 다시 안 셈."""
        key = (depth.key(), tuple(np.asarray(rotation).reshape(-1).tolist()))
        if key != self._rays_key:
            u, v = np.meshgrid(np.arange(depth.width, dtype=np.float64), np.arange(depth.height, dtype=np.float64))
            if any(abs(c) > 0 for c in depth.d):
                k = np.array([[depth.fx, 0, depth.cx], [0, depth.fy, depth.cy], [0, 0, 1]], np.float64)
                pts = np.stack([u.reshape(-1), v.reshape(-1)], 1).reshape(-1, 1, 2)
                xy = cv2.undistortPoints(pts, k, np.asarray(depth.d, np.float64)).reshape(-1, 2)
                x, y = xy[:, 0], xy[:, 1]
            else:
                x = ((u - depth.cx)/depth.fx).reshape(-1)
                y = ((v - depth.cy)/depth.fy).reshape(-1)
            r = np.asarray(rotation, np.float64).reshape(3, 3)
            ray = r @ np.stack([x, y, np.ones_like(x)])
            self._rays = tuple(np.ascontiguousarray(a, np.float32) for a in ray)
            self._rays_key = key
        return self._rays

    def register(self, depth_m, depth, color, extrinsic=None):
        """depth_m: (H_d, W_d) float32 m(NaN·0 = 없음), depth: DepthModel, color: CameraModel → (H_c, W_c) uint16 mm."""
        extrinsic = extrinsic or Extrinsic()
        if depth_m.shape != (depth.height, depth.width):
            raise ValueError(f"깊이 {depth_m.shape[1]}x{depth_m.shape[0]}가 깊이 내부값 {depth.width}x{depth.height}와 다름")
        rx, ry, rz = self.rays(depth, extrinsic.rotation)
        z = np.ascontiguousarray(depth_m, np.float32).reshape(-1)
        t = extrinsic.t()
        dist = [float(v) for v in color.d] if any(abs(v) > 0 for v in color.d) else None
        w, h = color.width, color.height
        if self.kernels:
            splat, fill = self.kernels
            out = np.zeros(w*h, np.uint16)
            dd = dist or [0.0]*8
            splat(z, rx, ry, rz, t[0], t[1], t[2], color.fx, color.fy, color.cx, color.cy, *dd, dist is not None, w, h, out)
            src = out.reshape(h, w)
            dst = src.copy()
            fill(src, dst, HOLE_FILL_REL)
            return dst
        out = _splat_numpy(z, rx, ry, rz, t, (color.fx, color.fy, color.cx, color.cy), dist, w, h)
        return _fill_numpy(out.reshape(h, w))


def depth_from_msg(encoding, is_bigendian, step, width, height, data):
    """32FC1 깊이 메시지 → (H, W) float32 m. 16UC1(mm)도 받는다(0 → NaN)."""
    if encoding == "32FC1":
        dtype, size = np.dtype(">f4" if is_bigendian else "<f4"), 4
    elif encoding in ("16UC1", "mono16"):
        dtype, size = np.dtype(">u2" if is_bigendian else "<u2"), 2
    else:
        raise ValueError(f"깊이 형식 {encoding!r}는 못 씀(32FC1 m 또는 16UC1 mm)")
    if step < width*size or len(data) < step*height:
        raise ValueError("깊이 메시지 크기가 맞지 않음")
    rows = np.frombuffer(data, np.uint8, count=step*height).reshape(height, step)
    arr = rows[:, :width*size].copy().view(dtype).reshape(height, width)
    if size == 2:
        out = arr.astype(np.float32)/1000.0
        out[arr == 0] = np.nan
        return out
    return arr.astype(np.float32)


# ---------------- 시각 짝 맞추기 ----------------

@dataclass
class Pairer:
    """컬러마다 시각이 가장 가까운 깊이를 고른다. 차이가 slop_s를 넘으면 그 컬러는 버린다.

    주행 카메라는 컬러를 먼저 내고 깊이는 필터를 거친 뒤 낸다. 그래서 받은 깊이 중 가장 늦은 것이
    - 컬러 시각보다 늦거나, 컬러 시각보다 깊이 주기의 반 안쪽으로 앞서면(다음 깊이가 더 가까울 수 없음) 바로 정하고,
    - 아니면 다음 깊이를 기다리다 wait_s가 지나면 있는 것 중에서 정한다.
    """
    slop_s: float = 0.03
    wait_s: float = 0.15
    keep: int = 10
    depths: deque = field(default_factory=deque)
    colors: deque = field(default_factory=deque)
    matched: int = 0
    dropped_far: int = 0        # 가장 가까운 깊이도 slop 넘게 차이
    dropped_nodepth: int = 0    # 깊이가 하나도 없음
    last_dt_ms: float = 0.0
    gaps: deque = field(default_factory=lambda: deque(maxlen=15))

    def period_ns(self):
        """깊이 주기(최근 간격 가운데값). 모르면 15Hz."""
        return sorted(self.gaps)[len(self.gaps)//2] if self.gaps else int(1e9/15)

    def add_depth(self, stamp_ns, item):
        if self.depths and 0 < int(stamp_ns) - self.depths[-1][0] < 1_000_000_000:
            self.gaps.append(int(stamp_ns) - self.depths[-1][0])
        self.depths.append((int(stamp_ns), item))
        while len(self.depths) > self.keep:
            self.depths.popleft()

    def add_color(self, stamp_ns, item, now):
        # 컬러보다 1초 넘게 오래된 깊이는 버림(깊이가 끊겼을 때 "시각 차 넘음"이 아니라 "깊이 없음"으로 세게)
        while self.depths and self.depths[0][0] < int(stamp_ns) - 1_000_000_000:
            self.depths.popleft()
        self.colors.append((int(stamp_ns), now, item))
        while len(self.colors) > 2*self.keep:      # 깊이가 오래 안 오면 쌓이지 않게
            self.colors.popleft()
            self.dropped_nodepth += 1

    def ready(self, now):
        """정해진 짝 목록 [(컬러, 깊이, 시각 차 ns)]. 버린 것은 세기만 한다."""
        out = []
        slop = int(self.slop_s*1e9)
        half = self.period_ns()//2
        while self.colors:
            cs, arrived, citem = self.colors[0]
            latest = max((ds for ds, _ in self.depths), default=None)
            settled = latest is not None and (latest >= cs or cs - latest <= half)
            if not settled and now - arrived < self.wait_s:
                break
            self.colors.popleft()
            best = min(self.depths, key=lambda d: abs(d[0] - cs), default=None)
            if best is None:
                self.dropped_nodepth += 1
            elif abs(best[0] - cs) > slop:
                self.dropped_far += 1
                self.last_dt_ms = (best[0] - cs)/1e6
            else:
                self.matched += 1
                self.last_dt_ms = (best[0] - cs)/1e6
                out.append((citem, best[1], best[0] - cs))
        return out
