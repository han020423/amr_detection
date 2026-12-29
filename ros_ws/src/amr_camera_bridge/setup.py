from glob import glob

from setuptools import find_packages, setup

setup(name='amr_camera_bridge', version='0.1.0', packages=find_packages(exclude=['test']),
      data_files=[('share/ament_index/resource_index/packages', ['resource/amr_camera_bridge']),
                  ('share/amr_camera_bridge', ['package.xml']),
                  ('share/amr_camera_bridge/launch', glob('launch/*.launch.py')),
                  ('share/amr_camera_bridge/tools', glob('tools/*.py')),
                  ('share/amr_camera_bridge/config/calibration', glob('config/calibration/*.json'))],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='AMR Development Team', maintainer_email='dev@example.com',
      description='AMR-02 다리 노드: 제어 카메라 HTTP(8091 /pair 또는 8090 MJPEG) → /camera/* 토픽', license='Apache-2.0',
      entry_points={'console_scripts': ['camera_bridge = amr_camera_bridge.node:main']})
