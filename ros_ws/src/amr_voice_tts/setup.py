from glob import glob

from setuptools import find_packages, setup

setup(name='amr_voice_tts', version='0.1.0', packages=find_packages(exclude=['test']),
      data_files=[('share/ament_index/resource_index/packages', ['resource/amr_voice_tts']),
                  ('share/amr_voice_tts', ['package.xml']),
                  ('share/amr_voice_tts/launch', glob('launch/*.launch.py')),
                  ('share/amr_voice_tts/config', glob('config/*'))],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='AMR Development Team', maintainer_email='dev@example.com',
      description='상태 안내 음성(TTS): MeloTTS 한국어 + OpenVINO', license='Apache-2.0',
      entry_points={'console_scripts': ['voice_tts_node = amr_voice_tts.node:main']})
