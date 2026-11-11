"""바닥에 낮게 튀어나온 물체가 점구름에 나오는지: 실제 카메라 K·장착값(높이 0.355m, 위로 3°) + 깊이 흔들림(σ = 0.0012·z²).
물체: 폭 0.3m 상자, 높이 2~15cm, 앞 0.7·1·2·3m. 잡음 5번씩."""
import sys
import numpy as np
sys.path.insert(0, r"C:\Users\RND-001\prj\amr_detection\ros_ws\src\amr_vision")
from amr_vision import obstacles
K = [369.07, 0.0, 317.58, 0.0, 368.93, 239.91, 0.0, 0.0, 1.0]
CAM_H, PITCH = 0.355, -3.0


def render(top, forward, rng):
    h, w = 480, 640
    v, u = np.mgrid[0:h, 0:w].astype(np.float64)
    rays = np.stack([(u - K[2]) / K[0], (v - K[5]) / K[4], np.ones_like(u)], -1)
    level = rays @ obstacles.level_rotation(PITCH, 0.0).T
    with np.errstate(divide="ignore", invalid="ignore"):
        t_floor = np.where(level[..., 1] > 0, CAM_H / level[..., 1], np.inf)
        t = np.where(level[..., 2] > 0, forward / level[..., 2], np.inf)  # 상자 앞면
        hx, hy = level[..., 0] * t, level[..., 1] * t
        t_box = np.where((np.abs(hx) <= 0.15) & (hy >= CAM_H - top) & (hy <= CAM_H), t, np.inf)
        # 상자 윗면(앞면에서 0.3m 깊이까지)
        t2 = np.where(level[..., 1] > 0, (CAM_H - top) / level[..., 1], np.inf)
        hx2, hz2 = level[..., 0] * t2, level[..., 2] * t2
        t_top = np.where((np.abs(hx2) <= 0.15) & (hz2 >= forward) & (hz2 <= forward + 0.3), t2, np.inf)
    t = np.minimum(np.minimum(t_floor, t_box), t_top)
    z = np.where(np.isfinite(t) & (t < 20), t, 0.0)
    z = np.where(z > 0, z + rng.normal(0, 0.0012 * z ** 2), 0.0)
    return z.astype(np.float32)


cfg = obstacles.ObstacleConfig(stride=2, camera_height_m=CAM_H, camera_pitch_deg=PITCH, max_height_m=1.0,
                               min_height_m=0.05, wall_enable=True, split_enable=True).validate()
first = (CAM_H) / np.tan(np.arctan(240 / 368.93) + np.radians(PITCH))
print(f"바닥이 처음 보이는 거리(화면 아래 끝): {first:.2f}m")
print("높이\거리 | " + " | ".join(f"{d}m" for d in (0.7, 1, 2, 3)))
for top in (0.02, 0.04, 0.06, 0.08, 0.10, 0.15):
    cells = []
    for forward in (0.7, 1.0, 2.0, 3.0):
        hits, npts, hmax, floor_pts = 0, [], [], 0
        for seed in range(5):
            rng = np.random.default_rng(seed)
            res = obstacles.obstacle_cloud(render(top, forward, rng), K, cfg, 0.05, 4.0, seed=seed)
            P, H = res["points"], res["heights"]
            on = (np.abs(P[:, 0]) <= 0.25) & (P[:, 2] >= forward - 0.15) & (P[:, 2] <= forward + 0.4)
            floor_pts += int((~on).sum())
            if on.sum() >= 3:
                hits += 1; npts.append(int(on.sum())); hmax.append(float(H[on].max()))
        cell = f"{hits}/5" + (f" ({int(np.median(npts))}점, 최고 {np.median(hmax) * 100:.0f}cm)" if hits else "")
        cells.append(cell + (f" 헛점 {floor_pts}" if floor_pts else ""))
    print(f"{top * 100:.0f}cm | " + " | ".join(cells))
