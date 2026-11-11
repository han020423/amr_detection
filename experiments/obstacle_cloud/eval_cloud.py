"""기록으로 장애물 점구름 확인: 시간·점 수·메시지 크기·되읽기, 몇 장은 그림(RGB 위 투영 | 위에서 본 그림).
인자: 출력 폴더, 세션 폴더들"""
import glob, json, os, sys, time
import cv2, numpy as np
from std_msgs.msg import Header
from sensor_msgs_py import point_cloud2
from amr_vision.node import VisionNode
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
ms, npts, nbytes, msg_ms, walls_frac, hs = [], [], [], [], [], []
pick = {"20261028_143024_1d7e823d": (21, 433, 460, 550), "20261028_131214_1fbe3595": ()}
tiles = []
for folder in sys.argv[2:]:
    folder = os.path.expanduser(folder); prior = None
    recs = sorted((json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json"))), key=lambda r: r["stamp_ns"])
    for r in recs:
        cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        res = obstacle_cloud(depth, r["camera_k"], cfg, 0.05, 4.0, seed=r["frame_sequence"], prior=prior, time_s=r["stamp_ns"] / 1e9)
        if res["floor"]["source"] in ("ransac", "tracked"):
            prior = dict(res["floor"]["plane"], time_s=r["stamp_ns"] / 1e9)
        t = time.perf_counter(); msg = VisionNode.cloud_message(Header(frame_id="camera_color_optical_frame"), res["points"], res["labels"], 0, res["heights"])
        msg_ms.append((time.perf_counter() - t) * 1000)
        back = np.array([[p[0], p[1], p[2], p[3], p[4]] for p in point_cloud2.read_points(msg, field_names=("x", "y", "z", "height", "label"))]) if msg.width else np.zeros((0, 5))
        assert len(back) == len(res["points"]) and (len(back) == 0 or (np.allclose(back[:, :3], res["points"], atol=1e-6) and np.allclose(back[:, 3], res["heights"], atol=1e-6) and (back[:, 4] == res["labels"]).all()))
        hs.append(res["heights"])
        ms.append(res["stats"]["cloud_ms"]); npts.append(len(res["points"])); nbytes.append(len(msg.data))
        walls_frac.append(float((res["labels"] == 1).mean()) if len(res["labels"]) else 0.0)
        if r["frame_sequence"] in pick.get(os.path.basename(folder.rstrip("/")), ()):
            rgb = cv2.imread(os.path.join(folder, r["rgb_file"])); k = r["camera_k"]
            P, L = res["points"], res["labels"]
            u = (P[:, 0] * k[0] / P[:, 2] + k[2]).astype(int); v = (P[:, 1] * k[4] / P[:, 2] + k[5]).astype(int)
            for (uu, vv, ll) in zip(u, v, L):
                if 0 <= uu < 640 and 0 <= vv < 480:
                    cv2.circle(rgb, (uu, vv), 2, (255, 160, 0) if ll else (0, 140, 255), -1)
            top = np.full((480, 480, 3), 30, np.uint8)  # 위에서 본 그림: 가로 ±3m, 앞 0~4m
            for m in range(1, 5):
                y = 470 - int(m * 110); cv2.line(top, (0, y), (480, y), (70, 70, 70), 1); cv2.putText(top, f"{m}m", (4, y - 3), 0, .4, (160, 160, 160), 1)
            for (x, z, ll) in zip(P[:, 0], P[:, 2], L):
                cv2.circle(top, (int(240 + x * 80), int(470 - z * 110)), 1, (255, 160, 0) if ll else (0, 140, 255), -1)
            cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
            cv2.putText(rgb, f"#{r['frame_sequence']} pts {len(P)} ({res['stats']['cloud_ms']:.0f}ms) orange=obstacle blue=wall", (5, 20), 0, .5, (255, 255, 255), 1)
            tiles.append(np.hstack([rgb, top]))
f = lambda v: f"중앙 {np.median(v):.1f}, p90 {np.percentile(v, 90):.1f}, 최대 {np.max(v):.1f}"
print(f"{len(ms)}장 | 계산 ms: {f(ms)} | 점 수: {f(npts)} | 메시지 KB: {f(np.array(nbytes) / 1024)} | 메시지 만들기 ms: {f(msg_ms)} | 벽 점 비율 중앙 {np.median(walls_frac):.0%}")
h = np.concatenate([x for x in hs if len(x)])
print(f"높이(바닥 위) 전체 점: 최소 {h.min():.2f}m, 중앙 {np.median(h):.2f}m, 최대 {h.max():.2f}m, 0.05m 미만 {(h < 0.05).mean():.1%}")
if tiles:
    cv2.imwrite(os.path.join(out, "cloud_frames.jpg"), np.vstack(tiles), [cv2.IMWRITE_JPEG_QUALITY, 82])
