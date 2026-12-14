from glob import glob

from setuptools import find_packages, setup

# amr_status_voice/engine_v6/는 experiments/voice_status 엔진(v2~v9)·문장 판(v12~v23) 복사본(tools/sync_engine.py). 고치지 않는다.
setup(name='amr_status_voice', version='0.28.0', packages=find_packages(exclude=['test']),
      package_data={'amr_status_voice': ['engine_v6/*/*.py', 'engine_v6/*/*.json', 'voice_seeds.json', 'ko_glossary.json']},
      data_files=[('share/ament_index/resource_index/packages', ['resource/amr_status_voice']),
                  ('share/amr_status_voice', ['package.xml', 'README.md', 'INSTALL_AMR.md', 'CONTROL_HANDOFF.md']),
                  ('share/amr_status_voice/launch', glob('launch/*.launch.py')),
                  ('share/amr_status_voice/config', glob('config/*.yaml')),
                  ('share/amr_status_voice/ipc', glob('tools/ipc/*')),
                  ('share/amr_status_voice/systemd', glob('tools/systemd/*'))],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='AMR Development Team', maintainer_email='dev@example.com',
      description='AMR 상태 안내(WBS 4.2.4): v6·v8 엔진 사실 정리 + v23 B′ 문장 만들기로 관제 상태·요약·주변 안내 문장을 낸다', license='Apache-2.0',
      entry_points={'console_scripts': ['status_voice_node = amr_status_voice.node:main',
                                          'replay = amr_status_voice.replay:main',
                                          'replay_check = amr_status_voice.replay:check_main',
                                          'preflight = amr_status_voice.preflight:main']})
