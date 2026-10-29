# header는 원본 RGB 촬영 시각/optical frame을 그대로 사용한다.
std_msgs/Header header
builtin_interfaces/Time depth_stamp
string session_id
uint64 frame_sequence
uint32 image_width
uint32 image_height
float32 sync_delta_ms
float32 processing_ms
float32 source_age_ms
# 정상 처리했지만 검출이 없으면 빈 배열. 입력/추론 실패는 status 토픽으로 전달.
TrackedObject[] objects
