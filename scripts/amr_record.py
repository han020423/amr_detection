#!/usr/bin/env python3
"""AMR 카메라 녹화·재생 (파일 하나). 객체탐지(amr_vision)와 VLM이 받는 카메라 입력을 30fps 그대로 담는다.

필요한 것: Ubuntu + ROS 2 Jazzy, ros-jazzy-orbbec-camera(Gemini 335L), ros-jazzy-rosbag2, ros-jazzy-rosbag2-storage-mcap.
카메라가 꽂힌 PC에서 실행한다. ROS 환경(source)은 스스로 불러온다.

  녹화   python3 amr_record.py                     Enter나 Ctrl+C로 끝냄
         python3 amr_record.py --seconds 50 --name demo1
         python3 amr_record.py --rotation 180      카메라를 뒤집어 단 경우(기본은 회전 없음)
  방향   python3 amr_record.py look                사진 한 장만 찍어 영상이 바로 서 있는지 본다(녹화 전에 한 번)
  확인   python3 amr_record.py check <녹화 폴더>
  보기   python3 amr_record.py video <녹화 폴더>    눈으로 볼 video.mp4(왼쪽 컬러, 오른쪽 깊이). 녹화가 끝나면 자동으로도 만든다
  재생   python3 amr_record.py play  <녹화 폴더>    카메라 대신 같은 토픽을 낸다(카메라는 꺼 둘 것)

담는 것: 컬러(rgb8)·깊이(컬러에 정렬, 16UC1 mm) 영상과 각 camera_info, /tf·/tf_static, 있으면 /odom·/cmd_vel·/imu.
영상은 압축하지 않는다(화소 값 그대로). 1분에 약 2.8GB.
카메라 노드가 이미 켜져 있으면 그 토픽을 녹화하고, 없으면 시연과 같은 설정으로 직접 켠다.
직접 켤 때는 로봇 통신(61)과 섞이지 않게 ROS_DOMAIN_ID 78을 쓴다. 카메라는 한 프로그램만 열 수 있어,
제어의 카메라 프로그램이 켜져 있으면 시작하지 않는다(그 프로그램을 끄지는 않는다).
재생은 촬영 시각을 지금으로 옮기고 간격·지연은 녹화 때 그대로 둔다(옛 시각이면 amr_vision이 버리기 때문).
"""
import argparse
import bisect
import json
import os
import queue
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

COLOR, DEPTH = '/camera/color/image_raw', '/camera/depth/image_raw'
COLOR_INFO, DEPTH_INFO = '/camera/color/camera_info', '/camera/depth/camera_info'
NEEDED = [COLOR, DEPTH, COLOR_INFO, DEPTH_INFO]
EXTRA = ['/tf', '/tf_static', '/odom', '/cmd_vel', '/imu', '/camera/depth_to_color']  # 켜져 있을 때만 담는다
PAIR_MS = 15.0        # amr_vision이 컬러·깊이를 같은 장면으로 보는 시각 차이
MAX_AGE_MS = 500.0    # amr_vision이 받는 가장 늦은 프레임
OWN_DOMAIN = 78       # 카메라를 직접 켤 때 쓰는 도메인(로봇 통신과 분리)
CAMERA_USERS = ('amr_openvino_camera', 'orbbec_camera', 'OrbbecViewer', 'camera_container')  # 카메라를 열고 있을 수 있는 프로그램
MB_PER_S = 47.0       # 640×480 컬러(0.92MB) + 깊이(0.61MB), 30fps
# 시연·운영과 같은 카메라 설정(VLM launch/vlm.launch.py의 CAMERA_ARGS)
CAMERA_ARGS = {'depth_registration': 'true', 'align_mode': 'SW', 'align_target_stream': 'COLOR',
               'enable_color': 'true', 'enable_depth': 'true', 'enable_frame_sync': 'true',
               'depth_colorizer_mode': 'none', 'enable_point_cloud': 'false', 'enable_color_undistortion': 'true',
               'color_width': '640', 'color_height': '480', 'color_fps': '30',
               'depth_width': '640', 'depth_height': '480', 'depth_fps': '30',
               'color_format': 'RGB', 'enable_temporal_filter': 'true'}
# 기본 공유 메모리(512KB)로는 컬러 한 장(0.92MB)을 못 보내 프레임이 빠진다. 직접 켤 때만 쓴다.
DDS_PROFILE = '''<?xml version="1.0" encoding="UTF-8"?>
<profiles xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
 <transport_descriptors>
  <transport_descriptor><transport_id>rec_shm</transport_id><type>SHM</type><segment_size>67108864</segment_size></transport_descriptor>
  <transport_descriptor><transport_id>rec_udp</transport_id><type>UDPv4</type><interfaceWhiteList><address>127.0.0.1</address></interfaceWhiteList></transport_descriptor>
 </transport_descriptors>
 <participant profile_name="rec" is_default_profile="true"><rtps>
  <userTransports><transport_id>rec_shm</transport_id><transport_id>rec_udp</transport_id></userTransports>
  <useBuiltinTransports>false</useBuiltinTransports>
 </rtps></participant>
</profiles>
'''


def say(text=''):
    print(text, flush=True)


def stop(text):
    say('중단: ' + text)
    sys.exit(1)


def ensure_ros():
    """ROS 환경이 없으면 /opt/ros의 setup.bash를 불러와 다시 실행한다."""
    try:
        import rclpy, rosbag2_py  # noqa: F401,E401
        return
    except ImportError:
        pass
    setups = sorted(Path('/opt/ros').glob('*/setup.bash')) if Path('/opt/ros').is_dir() else []
    if not setups or os.environ.get('AMR_REC_SOURCED'):
        stop('ROS 2를 찾지 못했습니다. Ubuntu에 ROS 2 Jazzy와 rosbag2를 설치한 PC에서 실행하세요.')
    os.environ['AMR_REC_SOURCED'] = '1'
    os.execvp('bash', ['bash', '-c', 'source "$0" && exec python3 "$@"', str(setups[-1]), os.path.abspath(__file__), *sys.argv[1:]])


def dds_profile(shm_only=False):
    text = DDS_PROFILE
    if shm_only:
        # WSL에서는 127.0.0.1 탐색이 카메라보다 먼저 켠 프로그램에 안 닿았다(2026-11-25). 같은 PC라 공유 메모리만으로 찾고 받는다.
        text = ''.join(line + '\n' for line in text.splitlines() if 'rec_udp</transport_id><type>' not in line).replace('<transport_id>rec_udp</transport_id>', '')
    path = Path(tempfile.gettempdir()) / f'amr_record_dds_{os.getuid()}{"_shm" if shm_only else ""}.xml'
    path.write_text(text, encoding='utf-8')
    os.environ['FASTRTPS_DEFAULT_PROFILES_FILE'] = os.environ['FASTDDS_DEFAULT_PROFILES_FILE'] = str(path)


def restart():
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), *sys.argv[1:]])


def own_environment(domain):
    """카메라를 직접 켤 때의 통신 설정으로 다시 실행한다. 터미널의 DDS 설정(도메인·프로필·상대 주소)은 쓰지 않는다."""
    if os.environ.get('AMR_REC_OWN'):
        return
    os.environ['AMR_REC_OWN'] = '1'
    os.environ['RMW_IMPLEMENTATION'] = 'rmw_fastrtps_cpp'
    os.environ['ROS_DOMAIN_ID'] = str(OWN_DOMAIN if domain is None else domain)
    os.environ['ROS_AUTOMATIC_DISCOVERY_RANGE'] = 'SUBNET'  # 공유 메모리만 쓰므로 PC 밖으로 나가지 않는다
    for name in ('ROS_STATIC_PEERS', 'ROS_LOCALHOST_ONLY', 'FASTDDS_BUILTIN_TRANSPORTS', 'ROS_DISCOVERY_SERVER'):
        os.environ.pop(name, None)
    dds_profile(shm_only=True)
    restart()


def camera_problem(root='/sys/bus/usb/devices'):
    """Orbbec 카메라가 이 PC(WSL)에 보이고 이 계정이 열 수 있는지. 문제가 있으면 고치는 방법."""
    found = [d for d in Path(root).glob('*') if (d / 'idVendor').is_file() and (d / 'idVendor').read_text().strip() == '2bc5']
    if not found:
        text = '카메라가 안 보입니다. USB를 꽂았는지 확인하세요.'
        if 'microsoft' in os.uname().release.lower():
            text += ('\nWSL이면 Windows PowerShell에서 연결해야 합니다(BUSID는 usbipd list에서 Orbbec 줄).'
                     '\n  usbipd detach --busid <BUSID>\n  usbipd attach --wsl --busid <BUSID>'
                     '\n연결한 뒤 이 터미널에서 lsusb | grep 2bc5 에 나오면 다시 실행하세요.')
        return text
    for d in found:
        node = f'/dev/bus/usb/{int((d / "busnum").read_text()):03d}/{int((d / "devnum").read_text()):03d}'
        if not os.access(node, os.R_OK | os.W_OK):
            return f'카메라({node})를 열 권한이 없습니다. 아래를 실행한 뒤 다시 하세요(카메라를 다시 연결할 때마다 필요할 수 있음).\n  sudo chmod 666 {node}'
    return ''


def camera_users():
    """카메라를 열고 있을 것으로 보이는 프로그램(읽기만 한다)."""
    out = []
    for d in Path('/proc').iterdir():
        if not d.name.isdigit() or int(d.name) in (os.getpid(), os.getppid()):
            continue
        try:
            cmd = (d / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
        except OSError:
            continue
        first = cmd.split(' ')[0].rsplit('/', 1)[-1]
        if first not in ('bash', 'sh', 'grep', 'tail', 'less', 'vi', 'vim', 'nano', 'code') and any(u in cmd for u in CAMERA_USERS):
            out.append(f'{d.name} {cmd[:110]}')
    return out


def msg_class(type_name):
    from rosidl_runtime_py.utilities import get_message
    return get_message(type_name)


def cdr_stamp(data):
    """header가 맨 앞인 메시지의 촬영 시각(ns). CDR 4바이트 머리 뒤에 sec(int32)·nanosec(uint32)."""
    sec, nsec = struct.unpack_from('<iI' if data[1] & 1 else '>iI', data, 4)
    return sec * 1_000_000_000 + nsec


def has_header(type_name):
    fields = msg_class(type_name).get_fields_and_field_types()
    return next(iter(fields.items())) == ('header', 'std_msgs/Header')


# ---------------------------------------------------------------- 입력 검사(amr_vision과 같은 조건)

def input_problems(color, depth, cinfo, dinfo):
    import numpy as np
    out = []
    if color.encoding not in ('rgb8', 'bgr8'):
        out.append(f'컬러 형식이 {color.encoding}입니다(rgb8이어야 함)')
    if depth.encoding != '16UC1':
        out.append(f'깊이 형식이 {depth.encoding}입니다(16UC1이어야 함)')
    if any((m.width, m.height) != (color.width, color.height) for m in (depth, cinfo, dinfo)):
        out.append('컬러·깊이·camera_info 크기가 다릅니다(깊이를 컬러에 정렬하지 않음)')
    if any(m.header.frame_id != color.header.frame_id for m in (depth, cinfo, dinfo)):
        out.append('컬러와 깊이의 frame_id가 다릅니다(depth_registration 꺼짐)')
    if not np.allclose(cinfo.k, dinfo.k, rtol=1e-3, atol=1e-3):
        out.append('컬러와 깊이의 camera_info K가 다릅니다')
    a, b = np.asarray(cinfo.d, float), np.asarray(dinfo.d, float)
    n = max(a.size, b.size)
    if not np.allclose(np.pad(a, (0, n - a.size)), np.pad(b, (0, n - b.size)), atol=1e-6):
        out.append('왜곡 계수가 다릅니다(enable_color_undistortion 꺼짐)')
    if (color.width, color.height) != (640, 480):
        out.append(f'해상도가 {color.width}×{color.height}입니다(지금까지 시험한 것은 640×480)')
    return out


# ---------------------------------------------------------------- 녹화

def disk_check(folder, seconds):
    folder.mkdir(parents=True, exist_ok=True)
    need = MB_PER_S * (seconds or 180) / 1000 + 1
    free = shutil.disk_usage(folder).free / 1e9
    if free < need:
        stop(f'저장 공간이 모자랍니다. 필요 약 {need:.0f}GB, 남은 {free:.0f}GB ({folder})')
    probe, block = folder / '.write_test', os.urandom(8 << 20)
    t = time.monotonic()
    with probe.open('wb') as f:
        for _ in range(64):  # 512MB
            f.write(block)
        f.flush()
        os.fsync(f.fileno())
    speed = 512 * 1.048576 / (time.monotonic() - t)
    probe.unlink()
    say(f'저장 속도 {speed:.0f}MB/s (필요 {MB_PER_S:.0f}), 남은 공간 {free:.0f}GB')
    if speed < MB_PER_S * 1.5:
        say('  주의: 저장이 느려 프레임이 빠질 수 있습니다. 내장 SSD에 저장하세요(--out).')
    return dict(write_mb_s=round(speed), free_gb=round(free))


class Monitor:
    """카메라 토픽을 받아 수와 시각을 세고, start_bag 뒤에는 받은 그대로 bag에 쓴다.
    ros2 bag record를 따로 켜지 않는다: WSL에서는 새로 켠 프로그램이 카메라 토픽을 못 찾아 빈 파일이 됐다(2026-11-25 시험 4번 중 4번)."""

    def __init__(self, topics):
        import rclpy
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import QoSProfile, ReliabilityPolicy
        rclpy.init(args=[]) if not rclpy.ok() else None
        self.node = rclpy.create_node('amr_record_monitor')
        self.times, self.last = {t: [] for t in topics}, {}
        self.subs = {}
        for t in topics:
            kind = 'sensor_msgs/msg/Image' if t.endswith('image_raw') else 'sensor_msgs/msg/CameraInfo'
            self.subs[t] = self.node.create_subscription(msg_class(kind), t, lambda m, t=t: self.on(t, m),
                                                         QoSProfile(depth=60, reliability=ReliabilityPolicy.BEST_EFFORT), raw=True)
        self.writer, self.lock, self.written, self.error = None, threading.Lock(), {}, None
        self.executor = SingleThreadedExecutor()
        self.executor.add_node(self.node)
        self.run = True
        self.thread = threading.Thread(target=self.spin, daemon=True)
        self.thread.start()

    def on(self, topic, data):
        self.times.setdefault(topic, []).append(time.monotonic())
        self.last[topic] = data
        with self.lock:
            if self.writer is None:
                return
            try:
                self.writer.write(topic, data, time.time_ns())
                self.written[topic] = self.written.get(topic, 0) + 1
            except Exception as e:  # 저장 실패는 녹화 루프가 보고 멈춘다
                self.error, self.writer = str(e), None

    def start_bag(self, path, extra):
        """extra: {토픽: 형식}. 카메라 네 토픽과 함께 bag에 쓰기 시작한다."""
        import rosbag2_py
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        writer = rosbag2_py.SequentialWriter()
        writer.open(rosbag2_py.StorageOptions(uri=str(path), storage_id='mcap', max_cache_size=1 << 30, storage_preset_profile='fastwrite'),
                    rosbag2_py.ConverterOptions('', ''))
        kinds = {t: 'sensor_msgs/msg/Image' if t.endswith('image_raw') else 'sensor_msgs/msg/CameraInfo' for t in NEEDED}
        for i, (t, kind) in enumerate({**kinds, **extra}.items()):
            writer.create_topic(rosbag2_py.TopicMetadata(id=i, name=t, type=kind, serialization_format='cdr'))
        with self.lock:
            self.writer = writer
        for t, kind in extra.items():
            static = t == '/tf_static'
            self.subs[t] = self.node.create_subscription(msg_class(kind), t, lambda m, t=t: self.on(t, m), QoSProfile(
                depth=100, reliability=ReliabilityPolicy.RELIABLE if static else ReliabilityPolicy.BEST_EFFORT,
                durability=DurabilityPolicy.TRANSIENT_LOCAL if static else DurabilityPolicy.VOLATILE), raw=True)

    def stop_bag(self):
        with self.lock:
            writer, self.writer = self.writer, None
        if writer is not None:
            writer.close()

    def spin(self):
        while self.run:
            self.executor.spin_once(timeout_sec=.1)

    def hz(self, topic, window=2.0):
        now = time.monotonic()
        return sum(1 for t in self.times[topic][-200:] if now - t <= window) / window

    def publishers(self, topic):
        return self.node.count_publishers(topic)

    def topics(self):
        return {n: kinds[0] for n, kinds in self.node.get_topic_names_and_types()}

    def close(self):
        if not self.run:
            return
        self.run = False
        self.thread.join(timeout=5)
        self.executor.shutdown()
        self.node.destroy_node()


def camera_running(wait_s=4.0):
    m = Monitor([COLOR_INFO])
    end = time.monotonic() + wait_s
    found = False
    while time.monotonic() < end and not found:
        time.sleep(.2)
        found = m.publishers(COLOR) > 0
    m.close()
    return found


def start_process(cmd, log):
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)


def stop_process(p, name, wait_s=20):
    if p is None or p.poll() is not None:
        return
    for sig, sec in ((signal.SIGINT, wait_s), (signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(p.pid, sig)
        except ProcessLookupError:
            return
        try:
            p.wait(sec)
            return
        except subprocess.TimeoutExpired:
            say(f'  {name} 종료 대기 중...')


def camera_state(text):
    """카메라 노드 기록에서 어디까지 켜졌는지."""
    if 'Initialize device cost' in text:
        return '카메라 켜짐, 영상 기다리는 중'
    if 'startDevice called' in text or 'Device Orbbec' in text:
        return '카메라 설정 중'
    return '카메라 찾는 중'


def wait_ready(m, timeout_s, camera, log_path):
    """네 토픽이 2초 동안 초당 27장 이상이면 준비 끝. 카메라가 켜졌는데 영상이 안 보이면 수신을 새로 만든다(WSL 탐색 문제).
    반환: (준비됨, Monitor)"""
    began = time.monotonic()
    last, on_since, again = '', None, 0
    while time.monotonic() - began < timeout_s:
        text = log_path.read_text(errors='replace') if camera is not None else ''
        if text.count('Failed to initialize device') >= 2:
            stop('카메라를 열지 못합니다. 카메라를 뽑았다 꽂고(WSL이면 다시 연결) 권한을 확인하세요.\n' + camera_problem() + '\n' + text[-600:])
        if camera is not None and camera.poll() is not None:
            stop(f'카메라 노드가 꺼졌습니다. USB 연결과 다른 프로그램의 카메라 사용을 확인하세요.\n{text[-1500:]}')
        rates = [m.hz(t) for t in NEEDED]
        if min(rates) >= 27:
            say()
            return True, m
        state = '영상 확인 중' if max(rates) > 0 else camera_state(text) if camera is not None else '영상 기다리는 중'
        line = f'  {time.monotonic() - began:3.0f}초 {state} {min(rates):.0f}Hz'
        print('\r' + line + ' ' * 8, end='', flush=True) if sys.stdout.isatty() else (say(line) if state != last else None)
        last = state
        if max(rates) == 0 and (camera is None or 'Initialize device cost' in text):
            on_since = on_since or time.monotonic()
            if time.monotonic() - on_since > 8 and again < 3:
                again, on_since = again + 1, None
                say(f'\n  영상이 안 보여 수신을 다시 만듭니다({again}번째)')
                m.close()
                import rclpy
                rclpy.shutdown()
                m = Monitor(NEEDED)
        else:
            on_since = None
        time.sleep(.3)
    say()
    return False, m


def record(a):
    ensure_ros()
    os.environ.setdefault('ROS_DOMAIN_ID', '61')
    if a.domain is not None:
        os.environ['ROS_DOMAIN_ID'] = str(a.domain)
    if not os.environ.get('AMR_REC_OWN'):
        if not camera_running():
            if a.no_camera:
                stop(f'카메라 토픽이 안 보입니다(ROS_DOMAIN_ID={os.environ["ROS_DOMAIN_ID"]}). 카메라 노드의 domain을 --domain으로 맞추세요.')
            own_environment(a.domain)
    own = bool(os.environ.get('AMR_REC_OWN'))

    if own and not os.environ.get('AMR_REC_NO_USB_CHECK'):
        problem = camera_problem()
        if problem:
            stop(problem)
    busy = camera_users() if own else []
    if busy:
        stop('다른 프로그램이 카메라를 쓰고 있어 열 수 없습니다. 그 프로그램을 끄고(제어라면 제어 담당이) 다시 실행하세요.\n'
             '카메라 노드가 켜져 있는 것이라면 그 노드와 같은 ROS_DOMAIN_ID의 터미널에서 실행하세요.\n  ' + '\n  '.join(busy))
    def ended(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGTERM, signal.SIGHUP):  # 창을 닫아도 카메라를 끄고 녹화를 마무리한다
        signal.signal(sig, ended)
    folder = Path(a.out).expanduser() / (datetime.now().strftime('%Y%m%d_%H%M%S') + (f'_{a.name}' if a.name else '_look' if a.look else ''))
    say(f'저장 위치 {folder}')
    disk = {} if a.look else disk_check(folder, a.seconds)
    folder.mkdir(parents=True, exist_ok=True)
    camera, m, log_path = None, None, folder / 'camera.log'
    log = log_path.open('w')
    args = dict(CAMERA_ARGS, color_rotation=a.rotation, depth_rotation=a.rotation)
    try:
        if own:
            say(f'카메라를 켭니다({"회전 없음" if a.rotation == "0" else "180° 회전"}). 보통 15초쯤 걸립니다. 기다려 주세요.')
            camera = start_process(['ros2', 'launch', 'orbbec_camera', 'gemini_330_series.launch.py'] + [f'{k}:={v}' for k, v in args.items()], log)
        else:
            say(f'이미 켜진 카메라 노드를 녹화합니다(ROS_DOMAIN_ID={os.environ["ROS_DOMAIN_ID"]})')
        m = Monitor(NEEDED)
        ready, m = wait_ready(m, 75, camera, log_path)
        rates = {t: round(m.hz(t), 1) for t in NEEDED}
        if any(t not in m.last for t in NEEDED):
            stop('받지 못한 토픽: ' + ', '.join(t for t in NEEDED if t not in m.last) + f'\n카메라 기록 {log_path}의 끝부분:\n' + log_path.read_text(errors='replace')[-1200:])
        if not ready:
            say('  주의: 30fps가 나오지 않습니다. USB 3 포트에 직접 꽂고 다른 프로그램을 끄세요. ' + str(rates))
        from rclpy.serialization import deserialize_message
        first = [deserialize_message(m.last[t], msg_class('sensor_msgs/msg/Image' if t.endswith('image_raw') else 'sensor_msgs/msg/CameraInfo')) for t in NEEDED]
        age = (time.time_ns() - cdr_stamp(m.last[COLOR])) / 1e6
        bad = input_problems(*first)
        if not -PAIR_MS <= age <= MAX_AGE_MS:
            bad.append(f'촬영 시각이 PC 시계와 {age:.0f}ms 다릅니다(time_domain·시계 확인)')
        for b in bad:
            say('  문제: ' + b)
        if a.look:
            save_preview(folder / 'look.jpg', first[0])
            say(f'사진 {folder / "look.jpg"}' if (folder / 'look.jpg').exists() else '사진을 저장하지 못했습니다(python3-opencv 없음)')
            say(f'{"회전 없이" if a.rotation == "0" else "180° 돌려"} 찍었습니다. 영상이 뒤집혀 있으면 --rotation {"0" if a.rotation == "180" else "180"}으로 녹화하세요.' if own
                else '이미 켜진 카메라 노드의 영상입니다. 방향은 그 노드의 설정을 따릅니다.')
            return
        if bad and not a.force:
            stop('카메라 설정이 객체탐지·VLM과 맞지 않습니다. 맞춘 뒤 다시 하거나, 그래도 녹화하려면 --force.')
        seen = m.topics()
        extra = {t: seen[t] for t in EXTRA if t in seen}
        data = folder / 'bag'
        m.start_bag(data, extra)
        began = time.monotonic()
        say('● 녹화 중. 처음 5초는 바닥이 보이는 평지에서 멈춰 있으세요. 끝내려면 Enter 또는 Ctrl+C.')
        done = threading.Event()
        if sys.stdin.isatty():
            threading.Thread(target=lambda: (sys.stdin.readline(), done.set()), daemon=True).start()
        try:
            while not done.wait(.5):
                t = time.monotonic() - began
                size = sum(f.stat().st_size for f in data.glob('*.mcap')) / 1e9
                print(f'\r  {t:5.1f}초  컬러 {m.hz(COLOR):4.1f}Hz  깊이 {m.hz(DEPTH):4.1f}Hz  {size:.2f}GB   ', end='', flush=True)
                if m.error:
                    say(f'\n  저장하지 못해 멈춥니다: {m.error}')
                    break
                if t > 3 and min(m.hz(COLOR), m.hz(DEPTH)) == 0:
                    say('\n  카메라 영상이 끊겨 멈춥니다. USB 연결을 확인하세요.')
                    break
                if a.seconds and t >= a.seconds:
                    break
                if shutil.disk_usage(folder).free < 1e9:
                    say('\n  저장 공간이 1GB 아래라 멈춥니다.')
                    break
        except KeyboardInterrupt:
            pass
        say('\n녹화를 마무리합니다(끄지 마세요)')
    except KeyboardInterrupt:
        say('\n멈춥니다.')
    finally:
        if m is not None:
            m.stop_bag()
            m.close()
        stop_process(camera, '카메라')
        log.close()
    if not (folder / 'bag' / 'metadata.yaml').exists():
        stop(f'녹화가 저장되지 않았습니다: {folder}')
    (folder / 'session.json').write_text(json.dumps(dict(
        started=datetime.now().astimezone().isoformat(timespec='seconds'), host=os.uname().nodename, own_camera=own,
        camera_args=args if own else None, ros_domain_id=os.environ.get('ROS_DOMAIN_ID'), ready_hz=rates, problems=bad, disk=disk,
        extra_topics=list(extra)), ensure_ascii=False, indent=1), encoding='utf-8')
    check(folder)
    video(folder)


# ---------------------------------------------------------------- 읽기·확인

def bag_path(folder):
    folder = Path(folder).expanduser()
    path = folder / 'bag' if (folder / 'bag').is_dir() else folder
    if not (path / 'metadata.yaml').exists():
        stop(f'녹화 폴더가 아닙니다: {folder}')
    return path


def open_bag(path):
    import rosbag2_py
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=str(path), storage_id='mcap'), rosbag2_py.ConverterOptions('', ''))
    return r, {t.name: t for t in r.get_all_topics_and_types()}


def put_stamp(data, ns):
    buf = bytearray(data)
    struct.pack_into('<iI' if data[1] & 1 else '>iI', buf, 4, *divmod(ns, 1_000_000_000))
    return bytes(buf)


class ClockFix:
    """녹화 중 PC 시계가 뒤로 튄 곳(WSL 시각 맞춤, 노트북 실측 -0.68초)을 이어 붙인다. 파일에 든 값은 그대로 두고 읽을 때만 고친다.
    받은 시각은 모든 토픽이, 촬영 시각은 토픽마다 앞 프레임보다 줄면 튄 것으로 보고 한 프레임(33.3ms) 뒤로 잇는다."""
    STEP, BACK = 33_333_333, 50_000_000

    def __init__(self):
        self.rec_last, self.rec_add, self.last, self.add, self.jumps = None, 0, {}, {}, []

    def __call__(self, topic, data, t_rec, stamped):
        if self.rec_last is not None and t_rec < self.rec_last - self.BACK:
            self.jumps.append((t_rec - self.rec_last) / 1e6)
            self.rec_add += self.rec_last - t_rec + self.STEP
        self.rec_last = t_rec
        if stamped:
            raw = cdr_stamp(data)
            if topic in self.last and raw < self.last[topic] - self.BACK:
                self.add[topic] = self.add.get(topic, 0) + self.last[topic] - raw + self.STEP
            self.last[topic] = raw
            if self.add.get(topic):
                data = put_stamp(data, raw + self.add[topic])
        return data, t_rec + self.rec_add


def save_preview(path, msg):
    try:
        import cv2
        import numpy as np
        img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3].reshape(msg.height, msg.width, 3)
        cv2.imwrite(str(path), img[:, :, ::-1] if msg.encoding == 'rgb8' else img)
    except ImportError:
        pass


def check(folder):
    ensure_ros()
    import numpy as np
    from rclpy.serialization import deserialize_message
    folder = Path(folder).expanduser()
    path = bag_path(folder)
    r, topics = open_bag(path)
    stamps, recv, first, valid, n_color = {t: [] for t in NEEDED}, {t: [] for t in NEEDED}, {}, [], 0
    others, fix = {}, ClockFix()
    while r.has_next():
        topic, data, t_rec = r.read_next()
        data, t_rec = fix(topic, data, t_rec, topic in stamps)
        if topic not in stamps:
            others[topic] = others.get(topic, 0) + 1
            continue
        stamps[topic].append(cdr_stamp(data))
        recv[topic].append(t_rec)
        if topic not in first or (topic == DEPTH and len(stamps[topic]) % 60 == 0):
            msg = deserialize_message(data, msg_class(topics[topic].type))
            first.setdefault(topic, msg)
            if topic == DEPTH:
                valid.append(float((np.frombuffer(msg.data, np.uint16) > 0).mean()))
        if topic == COLOR:
            if n_color % 300 == 0:
                save_preview(folder / f'preview_{n_color:05d}.jpg', deserialize_message(data, msg_class(topics[topic].type)))
            n_color += 1
    rows, problems = [], []
    for t in NEEDED:
        s, q = stamps[t], recv[t]
        if len(s) < 2:
            problems.append(f'{t}: 프레임이 없습니다')
            continue
        gap = [(b - a) / 1e6 for a, b in zip(s, s[1:])]
        fps = (len(s) - 1) / ((s[-1] - s[0]) / 1e9)
        late = [(b - a) / 1e6 for a, b in zip(s, q)]
        lost = sum(max(0, round(g / 33.33) - 1) for g in gap)
        rows.append(f'{t:28s} {len(s):5d}장 {fps:5.2f}fps  빠짐 약 {lost}장  가장 긴 간격 {max(gap):.0f}ms  지연 중앙 {statistics.median(late):.0f}·최대 {max(late):.0f}ms')
        if fps < 28 and t in (COLOR, DEPTH):
            problems.append(f'{t}: {fps:.1f}fps (28 이상이어야 함)')
        if max(gap) > 200:
            problems.append(f'{t}: 프레임이 {max(gap):.0f}ms 끊긴 곳이 있습니다')
        if min(gap) <= 0:
            problems.append(f'{t}: 촬영 시각이 거꾸로 가거나 같은 프레임이 있습니다')
        if max(late) > MAX_AGE_MS:
            problems.append(f'{t}: 지연이 {max(late):.0f}ms입니다({MAX_AGE_MS:.0f}ms 넘으면 amr_vision이 버림)')
        if t in (COLOR, DEPTH) and statistics.median(late) < 0:
            problems.append(f'{t}: 촬영 시각이 받은 시각보다 늦습니다(카메라 시계 설정)')
    pair = 0.0
    if stamps[COLOR] and stamps[DEPTH]:
        d = sorted(stamps[DEPTH])
        ok = 0
        for s in stamps[COLOR]:
            i = bisect.bisect_left(d, s)
            ok += min(abs(s - x) for x in d[max(0, i - 1):i + 1]) <= PAIR_MS * 1e6
        pair = ok / len(stamps[COLOR])
        if pair < .99:
            problems.append(f'컬러와 깊이가 짝지어진 프레임이 {pair * 100:.1f}%입니다(99% 이상이어야 함)')
    if all(t in first for t in NEEDED):
        problems += input_problems(*(first[t] for t in NEEDED))
    size = sum(f.stat().st_size for f in path.glob('*.mcap')) / 1e9
    lines = [f'녹화 확인: {folder}', f'길이 {(stamps[COLOR][-1] - stamps[COLOR][0]) / 1e9:.1f}초, {size:.2f}GB' if len(stamps[COLOR]) > 1 else '길이 0초', *rows,
             f'컬러·깊이 짝 {pair * 100:.1f}% ({PAIR_MS:.0f}ms 안)',
             f'깊이 유효 화소 중앙 {statistics.median(valid) * 100:.0f}%' if valid else '깊이 없음',
             '같이 담긴 것: ' + (', '.join(f'{k} {v}건' for k, v in sorted(others.items())) or '없음'),
             '결과: ' + ('정상. 객체탐지·VLM 입력으로 쓸 수 있습니다' if not problems else '문제 있음')]
    lines += ['  - ' + p for p in problems]
    if fix.jumps:
        lines.append(f'참고: 녹화 중 PC 시계가 {len(fix.jumps)}번 뒤로 튐({", ".join(f"{j / 1000:.2f}초" for j in fix.jumps[:5])}). 재생할 때 이어 붙이므로 다시 찍지 않아도 됩니다.')
    lines.append('preview_*.jpg로 영상이 바로 서 있는지 확인하세요(뒤집혀 있으면 --rotation을 바꿔 다시 촬영).')
    text = '\n'.join(lines)
    say('\n' + text)
    (folder / 'report.txt').write_text(text + '\n', encoding='utf-8')
    return not problems


def video(folder):
    """사람이 볼 mp4. 화질을 줄인 것이라 AI 시험에는 쓰지 않는다(시험은 play로 원본을 재생)."""
    ensure_ros()
    try:
        import cv2
        import numpy as np
    except ImportError:
        say('mp4는 만들지 못했습니다(python3-opencv 없음).')
        return False
    from rclpy.serialization import deserialize_message
    folder = Path(folder).expanduser()
    folder = folder.parent if folder.name == 'bag' else folder
    r, topics = open_bag(bag_path(folder))
    out, part, writer, shot, n = folder / 'video.mp4', folder / 'video_part.mp4', None, None, 0
    say('볼 수 있는 영상을 만듭니다...')
    while r.has_next():
        topic, data, _ = r.read_next()
        if topic not in (COLOR, DEPTH):
            continue
        msg = deserialize_message(data, msg_class(topics[topic].type))
        if topic == DEPTH:
            mm = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.step // 2)[:, :msg.width]
            shot = cv2.applyColorMap(255 - (np.clip(mm, 0, 5000) * (255 / 5000)).astype(np.uint8), cv2.COLORMAP_JET)
            shot[mm == 0] = 0
            continue
        img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3].reshape(msg.height, msg.width, 3)
        img = img[:, :, ::-1] if msg.encoding == 'rgb8' else img
        right = shot if shot is not None and shot.shape == img.shape else np.zeros_like(img)
        if writer is None:
            writer = cv2.VideoWriter(str(part), cv2.VideoWriter_fourcc(*'mp4v'), 30, (msg.width * 2, msg.height))
            if not writer.isOpened():
                say('mp4를 만들지 못했습니다.')
                return False
        writer.write(np.ascontiguousarray(np.hstack([img, right])))
        n += 1
    if writer is None:
        say('컬러 영상이 없어 mp4를 만들지 않았습니다.')
        return False
    writer.release()
    part.replace(out)
    say(f'영상 {out} ({n}장, 왼쪽 컬러 / 오른쪽 깊이: 빨강 가까움, 파랑 멂, 검정 값 없음)')
    return True


# ---------------------------------------------------------------- 재생

def play(a):
    ensure_ros()
    os.environ.setdefault('ROS_DOMAIN_ID', '61')
    if a.domain is not None:
        os.environ['ROS_DOMAIN_ID'] = str(a.domain)
    if not (os.environ.get('FASTRTPS_DEFAULT_PROFILES_FILE') or os.environ.get('FASTDDS_DEFAULT_PROFILES_FILE')):
        dds_profile()  # 기본 공유 메모리로는 컬러 한 장을 못 보낸다
        restart()
    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    from rclpy.serialization import deserialize_message, serialize_message
    path = bag_path(a.folder)
    _, topics = open_bag(path)
    rclpy.init(args=[])
    node = rclpy.create_node('amr_record_play')
    for t in (COLOR, DEPTH):
        time.sleep(.5)
        if node.count_publishers(t):
            stop(f'{t}을 이미 다른 노드가 내고 있습니다. 카메라 노드를 끄고 재생하세요.')
    pubs, header = {}, {}
    for name, t in topics.items():
        static = name == '/tf_static'
        pubs[name] = node.create_publisher(msg_class(t.type), name, QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE,
                                           durability=DurabilityPolicy.TRANSIENT_LOCAL if static else DurabilityPolicy.VOLATILE))
        header[name] = has_header(t.type)
    say(f'재생 {path} (ROS_DOMAIN_ID={os.environ["ROS_DOMAIN_ID"]}). Ctrl+C로 끝냄')
    time.sleep(1.0)  # 구독이 붙을 때까지

    def shifted(name, data, shift):
        """촬영 시각만 shift(ns)만큼 옮긴 메시지."""
        if header[name]:
            return put_stamp(data, cdr_stamp(data) + shift)
        if topics[name].type == 'tf2_msgs/msg/TFMessage':
            msg = deserialize_message(data, msg_class(topics[name].type))
            for tr in msg.transforms:
                ns = tr.header.stamp.sec * 1_000_000_000 + tr.header.stamp.nanosec + shift
                tr.header.stamp.sec, tr.header.stamp.nanosec = divmod(ns, 1_000_000_000)
            return serialize_message(msg)
        return data

    def feed(q, quit_):
        r, _ = open_bag(path)
        while r.has_next() and not quit_.is_set():
            item = r.read_next()
            while not quit_.is_set():
                try:
                    q.put(item, timeout=.5)
                    break
                except queue.Full:
                    pass
        q.put(None)

    quit_ = threading.Event()
    turn = 0
    try:
        while True:
            turn += 1
            q = queue.Queue(maxsize=240)  # 약 2초 미리 읽기
            threading.Thread(target=feed, args=(q, quit_), daemon=True).start()
            while q.qsize() < 60:
                time.sleep(.05)
                if q.qsize() and q.queue[-1] is None:
                    break
            t0 = None
            fix, prev, shift, moved = ClockFix(), None, 0, 0
            sent, late, worst = 0, 0, 0.0
            while True:
                item = q.get()
                if item is None:
                    break
                name, data, t_rec = item
                data, t_rec = fix(name, data, t_rec, header[name] and name != '/tf_static')
                if t0 is None:
                    t0, mono0 = t_rec, time.monotonic_ns()
                    shift = time.time_ns() - t0 - int(a.start * 1e9)
                if (t_rec - t0) / 1e9 < a.start and name != '/tf_static':
                    continue
                due = mono0 + (t_rec - t0) - int(a.start * 1e9)
                wait = due - time.monotonic_ns()
                if wait > 0:
                    time.sleep(wait / 1e9)
                elif -wait > 20e6:
                    late += 1
                    worst = max(worst, -wait / 1e6)
                # 재생하는 동안 PC 시계가 튀면 새 시계에 맞춘다. 한 프레임의 네 토픽은 같은 값을 쓰도록 프레임 사이에서만 바꾼다.
                if prev is None or t_rec - prev > 10_000_000:
                    now = time.time_ns() - t_rec
                    if abs(now - shift) > 100_000_000 and wait > 0:
                        shift, moved = now, moved + 1
                prev = t_rec
                pubs[name].publish(shifted(name, data, shift))
                sent += 1
                if sent % 300 == 0:
                    print(f'\r  {(t_rec - t0) / 1e9:6.1f}초  보낸 {sent}건  늦은 {late}건   ', end='', flush=True)
            say(f'\n{turn}번째 재생 끝: 보낸 {sent}건, 20ms 넘게 늦은 {late}건(최대 {worst:.0f}ms)' + (f', PC 시계 튐 {moved}번' if moved else ''))
            if not a.loop:
                break
        time.sleep(.5)
    except KeyboardInterrupt:
        say('\n멈춥니다.')
    finally:
        quit_.set()
        node.destroy_node()
        rclpy.shutdown()


def main():
    argv = sys.argv[1:]
    mode = argv[0] if argv and argv[0] in ('record', 'look', 'check', 'video', 'play') else 'record'
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    if argv and argv[0] == mode:
        p.add_argument('mode', choices=('record', 'look', 'check', 'video', 'play'))
    if mode in ('record', 'look'):
        p.add_argument('--seconds', type=float, help='이 시간이 지나면 끝냄(없으면 Enter까지)')
        p.add_argument('--name', default='', help='폴더 이름 뒤에 붙일 말')
        p.add_argument('--out', default='~/amr_record', help='저장 위치')
        p.add_argument('--rotation', choices=('0', '180'), default='0', help='회전 없음 0(기본), 카메라를 뒤집어 달았으면 180')
        p.add_argument('--domain', type=int, help=f'ROS_DOMAIN_ID(기본: 켜진 카메라 노드는 환경값 또는 61에서 찾고, 직접 켤 때는 {OWN_DOMAIN})')
        p.add_argument('--no-camera', action='store_true', help='카메라를 켜지 않고 켜져 있는 것만 녹화')
        p.add_argument('--force', action='store_true', help='설정 문제가 있어도 녹화')
    else:
        p.add_argument('folder', help='녹화 폴더')
        if mode == 'play':
            p.add_argument('--loop', action='store_true', help='반복')
            p.add_argument('--start', type=float, default=0.0, help='이 초부터')
            p.add_argument('--domain', type=int, help='ROS_DOMAIN_ID(기본: 환경값, 없으면 61)')
    a = p.parse_args(argv)
    if sys.platform != 'linux':
        stop('카메라가 꽂힌 Ubuntu(ROS 2) PC에서 실행하세요.')
    if mode == 'check':
        sys.exit(0 if check(a.folder) else 1)
    if mode == 'video':
        sys.exit(0 if video(a.folder) else 1)
    a.look = mode == 'look'
    {'record': record, 'look': record, 'play': play}[mode](a)


if __name__ == '__main__':
    main()
