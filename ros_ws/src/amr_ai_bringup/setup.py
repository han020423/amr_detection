from glob import glob

from setuptools import find_packages, setup

setup(name='amr_ai_bringup', version='0.1.0', packages=find_packages(exclude=['test']),
      data_files=[('share/ament_index/resource_index/packages', ['resource/amr_ai_bringup']),
                  ('share/amr_ai_bringup', ['package.xml', 'README.md']),
                  ('share/amr_ai_bringup/launch', glob('launch/*.launch.py')),
                  ('share/amr_ai_bringup/scripts', glob('scripts/*'))],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='AMR Development Team', maintainer_email='dev@example.com',
      description='AMR-02 IPC AI 묶음 실행(launch 하나)', license='Apache-2.0')
