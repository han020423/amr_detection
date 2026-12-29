"""AMR-02 다리 노드. 제어 카메라 프로그램이 같은 PC 안 HTTP로 내놓는 영상을 지금 AI 카메라 노드(orbbec_camera)와
같은 이름·형식의 토픽으로 낸다. 객체탐지(amr_vision)·VLM IPC는 코드 그대로 받는다.

source=pair  : 127.0.0.1:8091 /info·/pair → 컬러 rgb8, 깊이 16UC1(mm), 컬러·깊이 camera_info. 시각 = X-Stamp
source=mjpeg : 8090 /stream.mjpg → 컬러만. camera_info는 camera_info_file(/info와 같은 JSON)이 있을 때만. 시각 = 받은 시각
source=driving_topics : 주행 카메라 프로그램의 원본 토픽(driving.py) → 깊이를 컬러 시점 mm로 맞춰 /ai/camera/*로. 시각 = 컬러 시각.
               /camera/ 아래로는 아무것도 내지 않는다(주행 카메라 토픽과 이름이 겹치지 않게).

- 네 토픽은 같은 header(stamp·frame_id)를 쓴다. amr_vision은 frame_id·K·왜곡 계수가 컬러와 깊이에서 같아야 받는다.
- 새 영상이 stale_timeout_s 넘게 없으면 아무것도 내지 않고 경고(warn_interval_s마다 한 번).
- stats_interval_s마다 발행 수·영상 나이(받은 시각 − X-Stamp)·다리 지연(받기→발행)을 로그로 남긴다.
"""
import json
import signal
import threading
import time
import zlib
from collections import deque
from pathlib import Path

import cv2
import numpy as np
import rclpy
from builtin_interfaces.msg import Time
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image

from .client import LogLimiter, MjpegClient, PairClient
from .driving import DrivingInput
from .protocol import camera_info_fields, depth_to_mm, parse_info

DEFAULT_URLS = {"pair": "http://127.0.0.1:8091", "mjpeg": "http://127.0.0.1:8090/stream.mjpg", "driving_topics": ""}
DEFAULTS = dict(source="pair", url="", frame_id="camera_color_optical_frame",
                color_topic="/camera/color/image_raw", depth_topic="/camera/depth/image_raw",
                color_info_topic="/camera/color/camera_info", depth_info_topic="/camera/depth/camera_info",
                rotate_deg=0, camera_info_file="", qos="default", qos_depth=10,
                stale_timeout_s=1.0, max_age_s=1.0, warn_interval_s=10.0, stats_interval_s=10.0,
                timeout_s=3.0, retry_min_s=0.5, retry_max_s=1.0,
                # source=driving_topics
                driving_color_topic="/camera/color/image_raw/compressed", driving_depth_topic="/camera/depth/image_raw",
                driving_depth_info_topic="/camera/registered_color/camera_info",
                driving_color_info_topic="/camera/color/camera_info",
                calibration_file="", use_numba=True, pair_slop_ms=30.0, pair_wait_s=0.15, input_timeout_s=2.0,
                status_topic="/ai/camera/status")
# driving_topics에서 내는 이름(출력 토픽을 따로 주지 않았을 때)
AI_TOPICS = dict(color_topic="/ai/camera/color/image_raw", depth_topic="/ai/camera/depth/image_raw",
                 color_info_topic="/ai/camera/color/camera_info", depth_info_topic="/ai/camera/depth/camera_info")


def make_qos(name, depth):
    """default = Orbbec 드라이버 기본(color_qos:=default, RELIABLE·VOLATILE). sensor_data = BEST_EFFORT.
    받는 쪽(amr_vision·VLM)은 BEST_EFFORT라 어느 쪽이든 맞는다."""
    if name == "sensor_data":
        return qos_profile_sensor_data
    if name != "default":
        raise ValueError(f"qos는 default 또는 sensor_data: {name!r}")
    return QoSProfile(depth=depth, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.RELIABLE,
                      durability=DurabilityPolicy.VOLATILE)


def stamp_msg(seconds):
    ns = int(round(seconds*1e9))
    return Time(sec=ns//1_000_000_000, nanosec=ns % 1_000_000_000)


class CameraBridge(Node):
    def __init__(self, **overrides):
        super().__init__("camera_bridge")
        s = {key: self.declare_parameter(key, overrides.get(key, value)).value for key, value in DEFAULTS.items()}
        if s["source"] not in DEFAULT_URLS:
            raise ValueError(f"source는 pair / mjpeg / driving_topics: {s['source']!r}")
        if s["source"] == "driving_topics":
            for key, name in AI_TOPICS.items():
                if s[key] == DEFAULTS[key]:
                    s[key] = name
            clash = [s[k] for k in (*AI_TOPICS, "status_topic") if s[k].startswith("/camera/")]
            if clash:
                raise ValueError(f"driving_topics에서는 /camera/ 아래로 내지 않음(주행 카메라 토픽과 겹침): {clash}")
        if int(s["rotate_deg"]) not in (0, 180):
            raise ValueError(f"rotate_deg는 0 또는 180: {s['rotate_deg']}")
        if min(s["stale_timeout_s"], s["max_age_s"], s["warn_interval_s"], s["stats_interval_s"]) <= 0:
            raise ValueError("stale_timeout_s·max_age_s·warn_interval_s·stats_interval_s는 0보다 커야 합니다")
        s["url"] = s["url"] or DEFAULT_URLS[s["source"]]
        s["rotate_deg"] = int(s["rotate_deg"])
        self.settings = s
        qos = make_qos(s["qos"], int(s["qos_depth"]))
        self.color_pub = self.create_publisher(Image, s["color_topic"], qos)
        self.color_info_pub = self.create_publisher(CameraInfo, s["color_info_topic"], qos)
        self.depth_pub = self.depth_info_pub = None
        if s["source"] in ("pair", "driving_topics"):
            self.depth_pub = self.create_publisher(Image, s["depth_topic"], qos)
            self.depth_info_pub = self.create_publisher(CameraInfo, s["depth_info_topic"], qos)
        self.say = LogLimiter(self._log, s["warn_interval_s"])
        self.model, self.model_note = None, None
        if s["camera_info_file"]:
            self.model = parse_info(Path(s["camera_info_file"]).expanduser().read_bytes())
        self.lock = threading.Lock()
        self.started = time.monotonic()
        self.last_frame, self.stalled_since, self.last_stall_warn = None, None, None
        self.published, self.stale_dropped, self.errors = 0, 0, 0
        self.last_jpeg, self.repeated = None, 0     # mjpeg: 직전 장(길이, crc32)과 같은 장 건너뛴 수
        self.samples = deque(maxlen=10000)     # (받은 시각, 영상 나이 ms, 다리 지연 ms, 디코드 ms, 받은 단조 시각) — 시험 도구도 읽음
        self.window = []                       # stats_interval_s 동안의 같은 값
        log = lambda level, text: self._log(level, text)
        common = dict(timeout_s=s["timeout_s"], retry_min_s=s["retry_min_s"], retry_max_s=s["retry_max_s"],
                      log_interval_s=s["warn_interval_s"])
        if s["source"] == "pair":
            self.client = PairClient(s["url"], self.on_info, self.on_pair, log, **common)
        elif s["source"] == "driving_topics":
            self.client = DrivingInput(self, s)
        else:
            self.client = MjpegClient(s["url"], self.on_jpeg, log, **common)
        self.create_timer(0.25, self.watchdog)
        self.create_timer(s["stats_interval_s"], self.log_stats)
        self.get_logger().info(
            f"source={s['source']} url={s['url'] or '-'} frame_id={s['frame_id']} rotate={s['rotate_deg']}° qos={s['qos']} "
            f"토픽: {s['color_topic']}" + (f", {s['depth_topic']}" if self.depth_pub else "") +
            (f", camera_info({'파일 ' + s['camera_info_file'] if s['camera_info_file'] else '/info'})"
             if (self.model or s['source'] == 'pair') else ", camera_info 없음" if s['source'] == 'mjpeg' else
             f", {s['color_info_topic']}, {s['depth_info_topic']}, 상태 {s['status_topic']}"))
        if hasattr(self.client, "start"):
            self.client.start()

    def _log(self, level, text):
        # rclpy 로거는 같은 호출 위치에서 수준을 바꾸면 ValueError를 낸다(12/18 시험에서 받기 스레드가 죽었음). 수준마다 따로 부른다.
        logger = self.get_logger()
        if level == "info":
            logger.info(text)
        elif level == "warn":
            logger.warning(text)
        else:
            logger.error(text)

    # 받기 스레드에서 부름
    def on_info(self, model):
        with self.lock:
            self.model, self.model_note = model, None
        if model.mirrored:
            self.say("warn", "/info mirrored=true — 다리 노드는 좌우를 뒤집지 않음. 영상 방향 확인 필요", key="mirrored")

    def on_pair(self, pair, recv_wall, recv_perf):
        with self.lock:
            model = self.model
        scale = pair.depth_scale_mm or (model.depth_scale_mm if model else 1.0)
        self.publish_safely(pair.stamp, pair.color_jpeg, pair.depth_raw, scale, model, recv_wall, recv_perf)

    def on_jpeg(self, jpeg, recv_wall, recv_perf):
        # 제어 8090은 새 장면이 없어도 1/TARGET_FPS마다 latest_frame을 그대로 다시 보낸다(12/18 제어 코드 확인).
        # 직전 장과 바이트가 같으면(길이+crc32) 새 시각으로 다시 내지 않는다. 같은 장만 1초 넘게 오면
        # 발행이 멈추므로 감시(watchdog)가 '새 영상 없음'으로 경고한다.
        key = (len(jpeg), zlib.crc32(jpeg))
        if key == self.last_jpeg:
            with self.lock:
                self.repeated += 1
            return
        self.last_jpeg = key
        self.publish_safely(recv_wall, jpeg, None, 1.0, self.model, recv_wall, recv_perf)

    def publish_safely(self, *args):
        """끄는 중(ROS가 먼저 닫힘)에 받은 마지막 한 장은 오류로 세지 않고 버린다."""
        if not self.context.ok():
            return
        try:
            self.publish(*args)
        except Exception:
            if self.context.ok():
                raise

    def publish(self, stamp, jpeg, depth_raw, depth_scale_mm, model, recv_wall, recv_perf, exact_stamp=None):
        """exact_stamp: 받은 header 시각 그대로 낼 때(주행 토픽). 없으면 stamp(초)로 만든다."""
        s = self.settings
        age_ms = (recv_wall - stamp)*1000.
        if abs(age_ms) > s["max_age_s"]*1000.:
            with self.lock:
                self.stale_dropped += 1
            self.say("warn", f"영상 시각이 받은 시각과 {age_ms/1000.:.2f}초 차이 — 버림(max_age_s {s['max_age_s']})", key="age")
            return
        t0 = time.perf_counter()
        bgr = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            with self.lock:
                self.errors += 1
            self.say("error", "컬러 JPEG를 풀지 못함 — 버림", key="jpeg")
            return
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        if s["rotate_deg"]:
            rgb = cv2.rotate(rgb, cv2.ROTATE_180)
        decode_ms = (time.perf_counter() - t0)*1000.
        h, w = rgb.shape[:2]
        depth = None
        if depth_raw is not None:
            if depth_raw.shape != (h, w):
                with self.lock:
                    self.errors += 1
                self.say("error", f"깊이 {depth_raw.shape[1]}x{depth_raw.shape[0]}가 컬러 {w}x{h}와 다름 — 깊이는 내지 않음", key="size")
            else:
                depth = depth_to_mm(depth_raw, depth_scale_mm)
                if s["rotate_deg"]:
                    depth = cv2.rotate(depth, cv2.ROTATE_180)
        header_stamp = exact_stamp if exact_stamp is not None else stamp_msg(stamp)
        info = None
        if model is not None:
            if (model.width, model.height) != (w, h):
                if self.model_note != (w, h):
                    self.model_note = (w, h)
                    self.get_logger().warning(f"camera_info {model.width}x{model.height}가 영상 {w}x{h}와 달라 비율로 맞춤")
                model = model.scaled(w, h)
            info = CameraInfo(**camera_info_fields(model.rotated(s["rotate_deg"])))
            info.header.stamp, info.header.frame_id = header_stamp, s["frame_id"]
        color = Image(height=h, width=w, encoding="rgb8", is_bigendian=0, step=w*3, data=rgb.tobytes())
        color.header.stamp, color.header.frame_id = header_stamp, s["frame_id"]
        # camera_info → 깊이 → 컬러 순서: 받는 쪽이 컬러를 받을 때 짝이 이미 와 있게
        if info is not None:
            self.color_info_pub.publish(info)
            if depth is not None:
                self.depth_info_pub.publish(info)
        if depth is not None:
            depth_msg = Image(height=h, width=w, encoding="16UC1", is_bigendian=0, step=w*2, data=depth.tobytes())
            depth_msg.header.stamp, depth_msg.header.frame_id = header_stamp, s["frame_id"]
            self.depth_pub.publish(depth_msg)
        self.color_pub.publish(color)
        bridge_ms = (time.perf_counter() - recv_perf)*1000.
        sample = (recv_wall, age_ms, bridge_ms, decode_ms, time.monotonic())
        with self.lock:
            self.published += 1
            self.last_frame = time.monotonic()
            self.samples.append(sample)
            self.window.append(sample)

    # ROS 타이머
    def watchdog(self):
        s, now = self.settings, time.monotonic()
        with self.lock:
            last = self.last_frame
        idle = now - (last if last is not None else self.started)
        if idle > s["stale_timeout_s"]:
            if self.stalled_since is None:
                self.stalled_since = now - idle
            if self.last_stall_warn is None or now - self.last_stall_warn >= s["warn_interval_s"]:
                self.last_stall_warn = now
                state = self.client.state_text()
                what = "아직 영상 없음" if last is None else f"새 영상이 {idle:.1f}초째 없음"
                self.get_logger().warning(f"{what} — 아무것도 내지 않음. {s['url'] or ''} {state}".replace(".  ", ". "))
        elif self.stalled_since is not None:
            self.get_logger().info(f"영상 다시 들어옴({now - self.stalled_since:.1f}초 끊겼음)")
            self.stalled_since = self.last_stall_warn = None

    def log_stats(self):
        with self.lock:
            window, self.window = self.window, []
            stale, errors, repeated = self.stale_dropped, self.errors, self.repeated
        c = self.client
        if self.settings["source"] == "driving_topics":
            tail = c.stats_text() + f", 오래돼 버림 {stale}, 오류 {errors}"
            self._log_window(window, tail)
            return
        tail = f"빈 응답 {c.empty_polls}, 연결 {c.connects}회, 끊김 {c.failures}, 형식 오류 {c.bad_frames}, 오래돼 버림 {stale}, 오류 {errors}"
        if self.settings["source"] == "mjpeg":
            tail += f", 같은 장 반복 건너뜀 {repeated}"
        else:
            tail += f", TCP 연결 {c.tcp_connects}, /info 503 {c.info_waits}, 보정 번호 바뀜 {c.calibration_changes}"
        self._log_window(window, tail)

    def _log_window(self, window, tail):
        if not window:
            self.get_logger().info(f"최근 {self.settings['stats_interval_s']:.0f}초 발행 0장. 누적: {tail}")
            return
        arr = np.array([x[1:4] for x in window])
        span = max(window[-1][4] - window[0][4], 1e-6)   # WSL 등에서 시스템 시계가 튀어도 주기는 단조 시계로
        rate = (len(window) - 1)/span if len(window) > 1 else 0.
        self.get_logger().info(
            f"최근 {len(window)}장 {rate:.1f}Hz | 영상 나이 평균 {arr[:, 0].mean():.1f}ms 최대 {arr[:, 0].max():.1f}ms | "
            f"다리 지연(받기→발행) 평균 {arr[:, 1].mean():.1f}ms 최대 {arr[:, 1].max():.1f}ms (디코드 {arr[:, 2].mean():.1f}ms) | 누적: {tail}")

    def close(self):
        self.client.stop(timeout=2.0)

    def status(self):
        """시험 도구용 요약."""
        c = self.client
        if self.settings["source"] == "driving_topics":
            with self.lock:
                base = dict(published=self.published, stale_dropped=self.stale_dropped, errors=self.errors)
            return {**base, **c.status()}
        with self.lock:
            return dict(published=self.published, stale_dropped=self.stale_dropped, errors=self.errors, repeated=self.repeated,
                        connected=c.connected, connects=c.connects, failures=c.failures, empty_polls=c.empty_polls,
                        bad_frames=c.bad_frames, seq_resets=c.seq_resets, tcp_connects=c.tcp_connects,
                        info_waits=c.info_waits, calibration_changes=c.calibration_changes, duplicates=c.duplicates)


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = CameraBridge()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        # launch의 SIGINT와 터미널 Ctrl+C가 겹쳐 두 번 오면 정리 중에 KeyboardInterrupt가 난다(amr_vision과 같은 처리).
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if node is not None:
            node.close()
            print(json.dumps(node.status(), ensure_ascii=False), flush=True)
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
