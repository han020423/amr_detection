"""source=driving_topics일 때 다리 노드에만 쓰는 Fast DDS 설정(launch가 켤 때 만듦). VLM·상태 안내 xml은 건드리지 않는다.

- 주행 카메라 프로그램은 Cyclone, 같은 PC 안(lo) 전용, 공유 메모리 없음 → 다리 노드는 UDP(127.0.0.1)로 받는다.
- 받는 버퍼(receiveBufferSize): 기본 약 208KB면 깊이(32FC1 640×480 = 1.2MB)가 96~99% 빠짐(12/22 개발 PC 시험),
  1MB 이상이면 빠짐 0. 여기서는 4MB를 요청한다. 리눅스 net.core.rmem_max가 이보다 작으면 그 값으로 잘린다
  (IPC 기본값 212,992면 부족 → sysctl로 올려야 함. 다리 노드가 켤 때 rmem_max를 읽어 경고한다).
- lo에는 멀티캐스트가 없어 처음 찾을 곳으로 127.0.0.1의 참가자 포트(인덱스 0~max_index)를 적는다.
  메타 유니캐스트 포트 = 7400 + 250·도메인 + 10 + 2·인덱스(Cyclone·Fast DDS 같음). 주행 Cyclone MaxAutoParticipantIndex 120.
- 공유 메모리(SHM, 16MB): 같은 PC의 객체탐지·VLM(Fast DDS, VLM xml도 SHM 16MB)에는 큰 영상을 UDP 대신 공유 메모리로 보낸다.
  알릴 주소 목록(defaultUnicastLocatorList 등)을 직접 적으면 SHM 주소가 빠지므로 적지 않는다.
"""
from pathlib import Path

NS = "http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles"
RECEIVE_BUFFER = 4_194_304
MIN_RECEIVE_BUFFER = 1_048_576
MAX_INDEX = 120


def peer_ports(domain_id, max_index=MAX_INDEX):
    base = 7400 + 250*int(domain_id) + 10
    return [base + 2*i for i in range(max_index + 1)]


def bridge_fastdds_xml(domain_id, receive_buffer=RECEIVE_BUFFER, max_index=MAX_INDEX):
    if not 0 <= int(domain_id) <= 232:
        raise ValueError(f"ROS 도메인은 0~232: {domain_id}")
    peers = "".join(f"<locator><udpv4><address>127.0.0.1</address><port>{p}</port></udpv4></locator>"
                    for p in peer_ports(domain_id, max_index))
    return (f'<?xml version="1.0" encoding="utf-8"?>\n'
            f'<!-- amr_camera_bridge camera_bridge.launch.py가 만든 파일(고치지 말 것). 도메인 {int(domain_id)} -->\n'
            f'<profiles xmlns="{NS}">\n'
            f'  <transport_descriptors>\n'
            f'    <transport_descriptor><transport_id>ai_bridge_udp</transport_id><type>UDPv4</type>'
            f'<sendBufferSize>{int(receive_buffer)}</sendBufferSize><receiveBufferSize>{int(receive_buffer)}</receiveBufferSize>'
            f'<interfaceWhiteList><address>127.0.0.1</address></interfaceWhiteList></transport_descriptor>\n'
            f'    <transport_descriptor><transport_id>ai_bridge_shm</transport_id><type>SHM</type>'
            f'<segment_size>16777216</segment_size></transport_descriptor>\n'
            f'  </transport_descriptors>\n'
            f'  <participant profile_name="ai_camera_bridge" is_default_profile="true"><rtps>\n'
            f'    <builtin><initialPeersList>{peers}</initialPeersList></builtin>\n'
            f'    <userTransports><transport_id>ai_bridge_shm</transport_id><transport_id>ai_bridge_udp</transport_id></userTransports>'
            f'<useBuiltinTransports>false</useBuiltinTransports>\n'
            f'  </rtps></participant>\n</profiles>\n')


def write_bridge_xml(directory, domain_id, receive_buffer=RECEIVE_BUFFER):
    path = Path(directory).expanduser()/f"fastdds_camera_bridge_d{int(domain_id)}.xml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bridge_fastdds_xml(domain_id, receive_buffer), encoding="utf-8")
    return path


def rmem_max():
    """리눅스 net.core.rmem_max(바이트). 못 읽으면 None."""
    try:
        return int(Path("/proc/sys/net/core/rmem_max").read_text().strip())
    except (OSError, ValueError):
        return None
