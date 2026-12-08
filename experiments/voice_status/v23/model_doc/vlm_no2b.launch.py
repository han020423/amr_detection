"""12/08 모델 문서 측정용(시험 폴더에만 둠): 운영 vlm.launch.py를 그대로 불러 start()가 만든 노드 중 2B(jetson_vlm.py)만 뺀다.
4B 상황 판단(jetson_situation)과 물체 노드(jetson_objects, 4B 입력)는 운영과 같은 인자·환경으로 뜬다. 운영 파일은 읽기만 한다.
"""
import importlib.util
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import OpaqueFunction

_p = Path(get_package_share_directory('vlm_bridge')) / 'launch/vlm.launch.py'
_spec = importlib.util.spec_from_file_location('vlm_launch_ops', _p)
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


def start(context):
    nodes = M.start(context)
    keep = [n for n in nodes if getattr(n, 'node_executable', '') != 'jetson_vlm.py']
    print(f'[vlm_no2b] 노드 {len(nodes)}개 중 {len(nodes) - len(keep)}개(jetson_vlm.py) 뺌', flush=True)
    return keep


def generate_launch_description():
    ld = M.generate_launch_description()
    ents = [e for e in ld.entities if not isinstance(e, OpaqueFunction)]
    return LaunchDescription(ents + [OpaqueFunction(function=start)])
