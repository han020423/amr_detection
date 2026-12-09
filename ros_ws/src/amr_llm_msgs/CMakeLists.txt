cmake_minimum_required(VERSION 3.16)
project(amr_llm_msgs)
# 상태 안내 LLM 액션(GenerateText) 정의만 담은 작은 패키지(12/09). amr_vision_msgs와 같은 방식으로
# IPC·젯슨에서 VLM 빌드(--base-paths)에 같이 넣는다. amr_vision_msgs(AI 운영)는 바꾸지 않으려고 따로 둔다.
find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(action_msgs REQUIRED)
rosidl_generate_interfaces(${PROJECT_NAME}
  "action/GenerateText.action"
  DEPENDENCIES action_msgs)
ament_export_dependencies(rosidl_default_runtime)
ament_package()
