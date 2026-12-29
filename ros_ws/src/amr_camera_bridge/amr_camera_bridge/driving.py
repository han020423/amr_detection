"""source=driving_topics: 주행 카메라 프로그램(주행 저장소 integrations/base_runtime/depth_camera.py)의 원본 토픽을 받는다.

  /camera/color/image_raw/compressed     JPEG(카메라 MJPG 그대로), camera_color_optical_frame, 15Hz
  /camera/depth/image_raw                32FC1 m, 0은 NaN, 깊이 렌즈 시점, camera_depth_optical_frame
  /camera/registered_color/camera_info   이름과 달리 깊이 내부값
  /camera/color/camera_info              컬러 내부값(지금은 안 나옴. 나오면 보정값 파일보다 먼저 씀)
  모두 하드웨어 시각, BEST_EFFORT, KEEP_LAST 5(주행 쪽 Cyclone lo 전용 → 다리 노드는 받는 버퍼를 키운 Fast DDS로 받음)

컬러마다 시각이 가장 가까운 깊이와 짝(차이 pair_slop_ms 넘으면 버림) → 깊이를 컬러 시점 mm로(register.py) →
node.publish()가 JPEG를 풀고 뒤집기(rotate_deg)·camera_info와 함께 /ai/camera/*로 낸다. 시각은 컬러 시각.
"""
import threading
import time
from collections import deque

from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, CompressedImage, Image

from .dds import MIN_RECEIVE_BUFFER, rmem_max
from .register import (Extrinsic, Pairer, Registrar, color_model_from_info, depth_from_msg, depth_model_from_info,
                       load_calibration)

INPUTS = (("color", "컬러", "driving_color_topic"), ("depth", "깊이", "driving_depth_topic"),
          ("depth_info", "깊이 내부값", "driving_depth_info_topic"))
TOPIC_INFO_FRESH_S = 5.0     # /camera/color/camera_info가 이만큼 안 오면 다시 파일 값을 씀


def stamp_ns(header):
    return header.stamp.sec*1_000_000_000 + header.stamp.nanosec


class DrivingInput:
    def __init__(self, node, s):
        self.node, self.s = node, s
        log = node.get_logger()
        self.registrar = Registrar(use_numba=bool(s["use_numba"]))
        self.pairer = Pairer(float(s["pair_slop_ms"])/1000., float(s["pair_wait_s"]))
        self.file_model = self.file_extr = self.file_depth = None
        self.file_note = "보정값 파일 없음"
        if s["calibration_file"]:
            try:
                self.file_model, self.file_extr, self.file_depth, raw = load_calibration(s["calibration_file"])
                self.file_note = f"파일 {s['calibration_file']}({raw.get('source', '출처 안 적힘')})"
            except (OSError, ValueError) as exc:
                self.file_note = f"보정값 파일 오류({s['calibration_file']}: {exc})"
                log.error(self.file_note)
        self.extrinsic = self.file_extr or Extrinsic()
        self.topic_model, self.depth_model = None, None
        self.started = time.monotonic()
        self.last = dict(color=None, depth=None, depth_info=None, color_info=None)
        self.counts = dict(color=0, depth=0, depth_info=0, color_info=0)
        self.down = set()
        self.depth_bad = self.no_calibration = self.no_depth_info = 0
        self.reg_ms, self.window_reg = deque(maxlen=2000), []
        self.lock = threading.Lock()
        self.connected, self.last_error = False, "아직 주행 카메라 토픽 없음"
        qos = QoSProfile(depth=5, history=HistoryPolicy.KEEP_LAST, reliability=ReliabilityPolicy.BEST_EFFORT,
                         durability=DurabilityPolicy.VOLATILE)
        node.create_subscription(CompressedImage, s["driving_color_topic"], self.on_color, qos)
        node.create_subscription(Image, s["driving_depth_topic"], self.on_depth, qos)
        node.create_subscription(CameraInfo, s["driving_depth_info_topic"], self.on_depth_info, qos)
        node.create_subscription(CameraInfo, s["driving_color_info_topic"], self.on_color_info, qos)
        self.status_pub = node.create_publisher(DiagnosticArray, s["status_topic"], 10)
        node.create_timer(0.02, self.poll)               # 늦은 깊이를 기다리던 컬러를 시간 넘으면 정리
        node.create_timer(0.25, self.check_inputs)
        node.create_timer(1.0, self.publish_status)
        log.info(f"주행 카메라 토픽 입력: {s['driving_color_topic']}, {s['driving_depth_topic']}, {s['driving_depth_info_topic']} "
                 f"(컬러 내부값 {s['driving_color_info_topic']}가 오면 그것, 아니면 {self.file_note}) | "
                 f"깊이→컬러 {self.extrinsic.source} t={tuple(round(v*1000, 1) for v in self.extrinsic.translation_m)}mm | "
                 f"짝 {s['pair_slop_ms']}ms 안 | 계산 {self.registrar.engine}")
        rmem = rmem_max()
        if rmem is not None and rmem < MIN_RECEIVE_BUFFER:
            log.warning(f"net.core.rmem_max {rmem}바이트 < {MIN_RECEIVE_BUFFER} — Fast DDS 받는 버퍼가 잘려 깊이 영상이 거의 다 빠질 수 있음"
                        f"(sudo sysctl -w net.core.rmem_max=4194304 필요)")
        if self.registrar.engine == "numpy" and s["use_numba"]:
            log.info("numba가 없거나 불러오지 못해 numpy로 계산(한 장 약 10~20ms)")

    # ---- 받기(ROS 콜백, 단일 스레드) ----
    def on_color(self, msg):
        now = time.monotonic()
        self._seen("color", now)
        self.pairer.add_color(stamp_ns(msg.header), (msg, time.time(), time.perf_counter()), now)
        self.poll()

    def on_depth(self, msg):
        self._seen("depth", time.monotonic())
        self.pairer.add_depth(stamp_ns(msg.header), msg)
        self.poll()

    def on_depth_info(self, msg):
        self._seen("depth_info", time.monotonic())
        try:
            self.depth_model = depth_model_from_info(msg.k, msg.d, msg.width, msg.height)
        except ValueError as exc:
            self.node.say("error", f"깊이 내부값 토픽 오류: {exc}", key="depth_info")

    def on_color_info(self, msg):
        first = self.last["color_info"] is None
        self._seen("color_info", time.monotonic())
        try:
            model = color_model_from_info(msg.k, msg.d, msg.width, msg.height, msg.distortion_model)
        except ValueError as exc:
            self.node.say("error", f"컬러 내부값 토픽 오류: {exc}", key="color_info")
            return
        if first:
            self.node.get_logger().info(f"컬러 내부값: {self.s['driving_color_info_topic']} 토픽을 씀(보정값 파일보다 먼저) "
                                        f"fx={model.fx:.1f} cx={model.cx:.1f} cy={model.cy:.1f}")
        self.topic_model = model

    def _seen(self, key, now):
        self.last[key] = now
        self.counts[key] += 1

    # ---- 짝 → 시점 맞추기 → 발행 ----
    def poll(self):
        for color_item, depth_msg, _dt in self.pairer.ready(time.monotonic()):
            self.handle(color_item, depth_msg)

    def color_model(self):
        last = self.last["color_info"]
        if self.topic_model is not None and last is not None and time.monotonic() - last < TOPIC_INFO_FRESH_S:
            return self.topic_model, "토픽"
        return self.file_model, ("파일" if self.file_model else "없음")

    def handle(self, color_item, depth_msg):
        cmsg, recv_wall, recv_perf = color_item
        node = self.node
        model, _ = self.color_model()
        if model is None:
            self.no_calibration += 1
            node.say("error", f"컬러 보정값 없음 — {self.s['driving_color_info_topic']}도 안 오고 {self.file_note}. 아무것도 내지 않음",
                     key="nocal")
            return
        depth = self.depth_model or self.file_depth
        if depth is None:
            self.no_depth_info += 1
            node.say("warn", "깊이 내부값이 아직 없음(깊이 camera_info 기다림)", key="nodepthinfo")
            return
        try:
            depth_m = depth_from_msg(depth_msg.encoding, depth_msg.is_bigendian, depth_msg.step, depth_msg.width,
                                     depth_msg.height, bytes(depth_msg.data))
            t0 = time.perf_counter()
            aligned = self.registrar.register(depth_m, depth, model, self.extrinsic)
            reg = (time.perf_counter() - t0)*1000.
        except ValueError as exc:
            self.depth_bad += 1
            node.say("error", f"깊이 처리 못 함 — 이 장은 버림: {exc}", key="depthbad")
            return
        with self.lock:
            self.reg_ms.append(reg)
            self.window_reg.append(reg)
        stamp = cmsg.header.stamp.sec + cmsg.header.stamp.nanosec*1e-9
        node.publish_safely(stamp, bytes(cmsg.data), aligned, 1.0, model, recv_wall, recv_perf, cmsg.header.stamp)

    # ---- 끊김 알림·상태 ----
    def check_inputs(self):
        now = time.monotonic()
        limit = float(self.s["input_timeout_s"])
        changed = False
        for key, name, topic in INPUTS:
            last = self.last[key]
            idle = now - (last if last is not None else self.started)
            if idle > limit and key not in self.down:
                self.down.add(key)
                changed = True
                what = "아직 한 번도 안 옴" if last is None else f"{idle:.1f}초째 안 옴"
                self.node.get_logger().warning(f"주행 카메라 {name} 토픽({self.s[topic]}) {what} — 주행 카메라 프로그램·통신 확인")
            elif idle <= limit and key in self.down:
                self.down.discard(key)
                changed = True
                self.node.get_logger().info(f"주행 카메라 {name} 토픽 다시 들어옴")
        self.connected = not self.down and all(self.last[k] is not None for k in ("color", "depth"))
        self.last_error = ("안 오는 토픽: " + ", ".join(n for k, n, _ in INPUTS if k in self.down)) if self.down else ""
        if changed:
            self.publish_status()

    def ages(self):
        now = time.monotonic()
        return {k: (None if v is None else now - v) for k, v in self.last.items()}

    def publish_status(self):
        ages = self.ages()
        model, source = self.color_model()
        level, message = DiagnosticStatus.OK, "정상"
        if model is None:
            level, message = DiagnosticStatus.ERROR, "컬러 보정값 없음"
        elif self.down:
            level, message = DiagnosticStatus.WARN, self.last_error
        with self.lock:
            reg = sum(self.reg_ms)/len(self.reg_ms) if self.reg_ms else 0.0
        p = self.pairer
        values = dict(color_age_s=ages["color"], depth_age_s=ages["depth"], depth_info_age_s=ages["depth_info"],
                      color_info_age_s=ages["color_info"], color_calibration=source, extrinsic=self.extrinsic.source,
                      engine=self.registrar.engine, paired=p.matched, dropped_far=p.dropped_far,
                      dropped_nodepth=p.dropped_nodepth, last_pair_dt_ms=round(p.last_dt_ms, 1), register_ms_mean=round(reg, 2),
                      published=self.node.published, received_color=self.counts["color"], received_depth=self.counts["depth"])
        st = DiagnosticStatus(level=level, name="amr_camera_bridge", message=message, hardware_id="driving_topics",
                              values=[KeyValue(key=k, value="" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v)))
                                      for k, v in values.items()])
        msg = DiagnosticArray(status=[st])
        msg.header.stamp = self.node.get_clock().now().to_msg()
        self.status_pub.publish(msg)

    def state_text(self):
        ages = self.ages()
        fmt = lambda a: "없음" if a is None else f"{a:.1f}초 전"
        return (f"주행 카메라 토픽: 컬러 {fmt(ages['color'])}, 깊이 {fmt(ages['depth'])}, 깊이 내부값 {fmt(ages['depth_info'])}"
                f", 짝 버림 {self.pairer.dropped_far + self.pairer.dropped_nodepth}")

    def stats_text(self):
        with self.lock:
            window, self.window_reg = self.window_reg, []
        p = self.pairer
        reg = f"{sum(window)/len(window):.1f}ms" if window else "-"
        _, source = self.color_model()
        return (f"받음 컬러 {self.counts['color']}·깊이 {self.counts['depth']}, 짝 {p.matched}, 버림(시각 차 넘음) {p.dropped_far}, "
                f"버림(깊이 없음) {p.dropped_nodepth}, 시점 맞추기 평균 {reg}({self.registrar.engine}), 컬러 보정 {source}, "
                f"깊이 처리 오류 {self.depth_bad}, 보정값 없음 {self.no_calibration}")

    def status(self):
        p = self.pairer
        with self.lock:
            reg = sorted(self.reg_ms)
        summary = dict(n=len(reg), mean=round(sum(reg)/len(reg), 2), p95=round(reg[int(0.95*(len(reg) - 1))], 2),
                       max=round(reg[-1], 2)) if reg else None
        return dict(received_color=self.counts["color"], received_depth=self.counts["depth"],
                    received_depth_info=self.counts["depth_info"], received_color_info=self.counts["color_info"],
                    paired=p.matched, dropped_far=p.dropped_far, dropped_nodepth=p.dropped_nodepth,
                    depth_bad=self.depth_bad, no_calibration=self.no_calibration, no_depth_info=self.no_depth_info,
                    engine=self.registrar.engine, register_ms=summary, inputs_down=sorted(self.down))

    def stop(self, timeout=None):
        pass
