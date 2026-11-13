# 앞 통로 막힘 판정(/amr/vision/path_block, 2026-11-13 VLM 합의). 장애물 점구름(/amr/vision/obstacle_points)과 같은 경로에서
# 점구름을 낼 때마다(기본 5Hz) 한 번씩 낸다. 장애물이 없어도 CLEAR로 계속 낸다(살아 있음 확인용).
# 통로 = 카메라 앞 ahead_m(0.8m)·폭 2×half_m(0.9m = 로봇 0.70m + 여유 0.1m씩), 앞·옆은 그 프레임 바닥 평면 기준.
# 장애물 점 = 점구름 점(벽 포함) 중 주변 10cm 안에 다른 점이 있는 점(외톨이 제외). 통로 안 min_points(5)개 이상이면 장애물 있음.
# CAUTION = 통로에 장애물 있음. BLOCKED = 장애물 있음 + 앞 ahead_m 띠의 보이는 범위에 need_gap_m(0.9m) 넘는 빈 틈이 없음이
# hold_s(1초) 이상. 막힘 중 장애물이 카메라 사각(바닥이 화면 밖인 앞 구간) 근처에서 사라지면 blind_keep_s(3초)까지 BLOCKED 유지.
uint8 CLEAR=0
uint8 CAUTION=1
uint8 BLOCKED=2

# stamp = 판정에 쓴 깊이 프레임(컬러 영상 헤더) 촬영 시각, frame_id = 카메라 광학 좌표
std_msgs/Header header
uint8 state
# CAUTION/BLOCKED 구간마다 1씩 늘어나는 번호. CLEAR가 아닌 상태가 이어지는 동안 같은 번호(0 = 아직 구간 없음).
uint32 block_id
# 지금 state가 이어진 시간(s)
float32 held_s
# 통로 안 가장 가까운 장애물의 앞 거리(m, 바닥 기준). 없으면 NaN.
float32 nearest_m
# 앞 ahead_m 띠에서 보이는 옆 범위 안 가장 넓은 빈 틈(m)
float32 widest_gap_m
# ahead_m 거리에서 카메라에 보이는 좌우 반폭(m, 가로 시야 기준)
float32 visible_half_m
# 카메라 사각: 바닥이 화면 밖인 앞 거리(m). 이보다 가까운 장애물은 볼 수 없다.
float32 blind_m
# 통로 안 장애물 점 수(외톨이 제외)
uint32 points
# 사각 유지 중이면 true(장애물이 사각 근처에서 사라져 BLOCKED를 유지하는 중)
bool blind_hold
# 통로 안 점 대부분(절반 넘게)이 벽(점구름 label 1)이면 true
bool wall
# 통로에 걸친 /amr/vision/detections id("무엇이 막았나" 설명용, 비어도 됨)
string[] object_ids
