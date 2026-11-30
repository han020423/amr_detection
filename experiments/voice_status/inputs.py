"""입력 층: 토픽 이름 → 내부 칸 이름, 값마다 받은 시각, stale_s(3초) 넘게 안 오면 '모름'(None).

실제 메시지 형식은 아직 모른다. 토픽별 변환 함수(CONVERT)만 바꾸면 사실 정리 쪽은 그대로 쓴다.
ROS 노드로 옮길 때는 구독 콜백에서 Inputs.update(topic, msg, now)를 부르면 된다.
가칭 토픽(운행·리프트·AI)은 이름이 정해지면 TOPICS만 고친다.
"""

# 토픽 → (칸 이름, 설명). '가칭'은 아직 이름을 받지 못한 것.
TOPICS = {
    '/amr/lidar_front_distance': ('lidar_front_m', 'Float64, m'),
    '/amr/lidar_rear_distance': ('lidar_rear_m', 'Float64, m'),
    '/amr/lidar_obstacle': ('lidar_obstacle', 'Bool'),
    '/amr/depth_front_distance': ('depth_front_m', 'Float64, m'),
    '/amr/depth_obstacle': ('depth_obstacle', 'Bool'),
    '/amr/safety/deceleration_stopped': ('decel_stopped', 'Bool, 속도 0으로 완전히 멈췄을 때만 True'),
    '/amr/safety/emergency_stopped': ('estop_stopped', 'Bool, 속도 0으로 완전히 멈췄을 때만 True'),
    '/wheel_rpm_left': ('rpm_left', 'Float'),
    '/wheel_rpm_right': ('rpm_right', 'Float'),
    '/amr_motion_authorized': ('motion_authorized', 'Bool'),
    '/amr_motor_state': ('motor_state', '형식 모름. 가정: "ok" 또는 "error:<내용>"'),
    '/amr/acs_drive_command': ('drive_command', '형식 모름. 가정: "go" | "pause" | "idle"'),
    '/rpm_topic_timeout': ('rpm_timeout', 'Bool'),
    '/amr/depth_valid': ('depth_valid', 'Bool'),
    '/diagnostics': ('diagnostics', 'DiagnosticArray → [{name, level 0/1/2, message}]'),
    '/amr/imu/rpy': ('imu_rpy', 'Vector3 [roll, pitch, yaw], 단위는 설정 imu_unit'),
    # 가칭
    '/amr/battery': ('battery', '가칭. {percent, charging}'),
    '/amr/mission': ('mission', '가칭. {task, destination, remaining_m, planned_arrival_s}'),
    '/amr/pose': ('pose', '가칭. {x, y} 지도 좌표 m'),
    '/amr/lift_state': ('lift', '가칭. 1호기만. "down"|"up"|"raising"|"lowering"|"error"'),
    '/amr/vision/detections': ('detections', '[{cls, name, dist_m, x_m}] YOLO·등록 이름'),
    '/vlm_live/situation_ko': ('vlm_text', 'VLM 4B 막힘 설명 {en: 원문, ko: 번역본}'),
}

# 3초 기준을 적용할 칸(10Hz로 계속 오는 것). 사건성·느린 값은 따로 둔다.
STREAMING = {'lidar_front_m', 'lidar_rear_m', 'lidar_obstacle', 'depth_front_m', 'depth_obstacle', 'decel_stopped',
             'estop_stopped', 'rpm_left', 'rpm_right', 'motion_authorized', 'motor_state', 'drive_command',
             'rpm_timeout', 'depth_valid', 'imu_rpy', 'battery', 'mission', 'pose', 'lift', 'detections'}
# 느리게 와도 되는 값: 이 시간 안에 받은 것만 쓴다.
SLOW_STALE_S = {'diagnostics': 5.0, 'vlm_text': 10.0}


def _same(v):
    return v


CONVERT = {k: _same for k in TOPICS}  # 실제 메시지를 받으면 여기서 msg → 값으로 바꾼다.


class Inputs:
    def __init__(self, stale_s=3.0, lift_present=False):
        self.stale_s = stale_s
        self.lift_present = lift_present
        self.val = {}
        self.at = {}

    def update(self, topic, msg, now):
        key, _ = TOPICS[topic]
        self.val[key] = CONVERT[topic](msg)
        self.at[key] = now

    def get(self, key, now):
        """값, 또는 안 왔거나 오래됐으면 None(모름)."""
        if key not in self.at:
            return None
        lim = SLOW_STALE_S.get(key, self.stale_s)
        return self.val[key] if now - self.at[key] <= lim else None

    def missing(self, now):
        """끊긴(받은 적 있는데 기준 넘게 안 온) 칸 목록. 처음부터 안 온 것도 넣는다."""
        out = []
        for key in sorted(STREAMING):
            if key == 'lift' and not self.lift_present:
                continue
            if key == 'detections':
                continue  # AI 결과는 따로 표시(사람 수 모름)
            if self.get(key, now) is None:
                out.append(key)
        return out
