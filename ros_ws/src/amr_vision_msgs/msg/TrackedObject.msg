# bbox는 YOLO 입력640이 아닌 원본 RGB 영상의 픽셀 xyxy이다.
int32 class_id
string class_name
float32 confidence
float32[4] bbox_xyxy
# pending 객체도 전달한다. ID 미확정은 -1이며 영구 신원 번호가 아니다.
int64 track_id
string track_status
# 전방축 Z의 중앙 ROI 추정. 직선거리/최단거리/범퍼 거리가 아니다.
# 유효하지 않으면 depth_z_m=NaN. 0m나 이전 측정값으로 채우지 않는다.
bool distance_valid
float32 depth_z_m
string depth_status
float32 depth_valid_fraction
uint32 depth_valid_pixels
float32 depth_iqr_m
