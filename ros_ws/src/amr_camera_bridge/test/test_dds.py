"""다리 노드용 Fast DDS 설정(ROS 없이): 받는 버퍼·포트·공유 메모리."""
import xml.etree.ElementTree as ET

import pytest

from amr_camera_bridge.dds import MIN_RECEIVE_BUFFER, bridge_fastdds_xml, peer_ports, write_bridge_xml

NS = {"f": "http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles"}


def test_xml_contents(tmp_path):
    path = write_bridge_xml(tmp_path, 31)
    root = ET.parse(path).getroot()
    udp = root.find("f:transport_descriptors/f:transport_descriptor[f:type='UDPv4']", NS)
    assert int(udp.find("f:receiveBufferSize", NS).text) >= MIN_RECEIVE_BUFFER
    assert [a.text for a in udp.findall("f:interfaceWhiteList/f:address", NS)] == ["127.0.0.1"]
    shm = root.find("f:transport_descriptors/f:transport_descriptor[f:type='SHM']", NS)
    assert int(shm.find("f:segment_size", NS).text) == 16777216
    ports = [int(p.text) for p in root.iter("{%s}port" % NS["f"])]
    assert ports[0] == 7400 + 250*31 + 10 and ports[-1] == ports[0] + 2*120 and len(ports) == 121
    rtps = root.find("f:participant/f:rtps", NS)
    assert rtps.find("f:defaultUnicastLocatorList", NS) is None          # 주소 목록을 적으면 SHM이 빠짐
    assert rtps.find("f:useBuiltinTransports", NS).text == "false"
    assert path.name == "fastdds_camera_bridge_d31.xml"


def test_ports_by_domain():
    assert peer_ports(61)[:2] == [22660, 22662] and peer_ports(31, 2) == [15160, 15162, 15164]
    with pytest.raises(ValueError):
        bridge_fastdds_xml(300)
