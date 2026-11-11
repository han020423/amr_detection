# Jetson 물체 판단 하나(2026-11-11 깊이 물체 IPC 일원화). amr_vision 노드가 장애물 추적 번호로 기억해 반영한다.
uint8 NAME=0
uint8 CLEAR_NAME=1
uint8 SPLIT=2
uint8 MERGE=3
uint8 action
string id                            # IPC 장애물 추적 번호 "o<n>"(나눈 조각 "o<n>-<k>"도 n으로 봄)
string name                          # NAME: 등록 이름(접두어 없음, 예 our_amr)
float32 score                        # NAME: 유사도
vision_msgs/BoundingBox2D[] parts    # SPLIT: 조각 상자(원본 영상 화소, /amr/vision/detections와 같은 좌표계), 2개 이상
string merge_with                    # MERGE: 합칠 상대 번호 "o<n>"
