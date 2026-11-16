# Jetson 물체 판단 하나(2026-11-11 깊이 물체 IPC 일원화). amr_vision 노드가 장애물 추적 번호로 기억해 반영한다.
uint8 NAME=0
uint8 CLEAR_NAME=1
uint8 SPLIT=2
uint8 MERGE=3
uint8 action
# id: IPC 장애물 id "o<n>" 또는 나눈 조각 "o<n>-<k>". NAME·CLEAR_NAME은 YOLO 추적 id "t<n>"(사람 제외)도 된다(2026-11-16):
#   amr은 그 YOLO 항목의 results[0]을 registered:<이름>으로, results[1]을 원래 YOLO 종류로 낸다.
#   NAME/CLEAR_NAME은 id 그대로(조각 단위, 2026-11-13)로 기억한다. 조각 o<n>-<k>에는 그 조각 이름만 붙고 부모 o<n> 이름은 물려주지 않는다.
#   SPLIT/MERGE는 추적 번호 n으로 기억한다(조각 id를 보내도 n). 기한(나누기·합치기 2초)이 지나면 풀리므로,
#   나눈 상태를 유지하려면 조각이 보이는 동안 부모 o<n>으로 SPLIT을 계속 다시 보낸다.
# MERGE: amr은 id 쪽을 남기고 merge_with 쪽을 흡수한다(남는 id = id).
string id
string name                          # NAME: 등록 이름(접두어 없음, 예 our_amr)
float32 score                        # NAME: 유사도
vision_msgs/BoundingBox2D[] parts    # SPLIT: 조각 상자(원본 영상 화소, /amr/vision/detections와 같은 좌표계), 2개 이상
string merge_with                    # MERGE: 흡수될 상대 "o<n>"
