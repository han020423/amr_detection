from glob import glob
from setuptools import setup, find_packages

# models/embedding/에는 VLM 프로젝트 PoC가 정한 임베딩 모델(embedding.json + IR)을 넣는다.
# 모델을 넣거나 바꾼 뒤에는 colcon build를 다시 실행해야 설치 경로에 반영된다.
setup(name="amr_vision", version="0.2.0", packages=find_packages(exclude=["test"]),
      data_files=[("share/ament_index/resource_index/packages", ["resource/amr_vision"]),
                  ("share/amr_vision", ["package.xml"]),
                  ("share/amr_vision/launch", glob("launch/*.launch.py")),
                  ("share/amr_vision/config", glob("config/*.yaml")),
                  ("share/amr_vision/models", glob("models/*.pt")),
                  ("share/amr_vision/models/embedding", glob("models/embedding/*.*"))]
                 + [("share/amr_vision/" + folder, glob(folder + "/*"))
                    for folder in glob("models/*_openvino_model")],
      install_requires=["setuptools"], zip_safe=True,
      maintainer="AMR Development Team", maintainer_email="dev@example.com",
      description="기존 객체·깊이·추적 로직의 ROS2 입력/출력 어댑터 + 깊이 장애물·등록 물체 검색", license="Apache-2.0",
      entry_points={"console_scripts": ["vision_node = amr_vision.node:main",
                                          "check_results = amr_vision.check_results:main",
                                          "check_openvino = amr_vision.inference:main",
                                          "registry_tool = amr_vision.registry_tool:main",
                                          "measure_load = amr_vision.measure_load:main"]})
