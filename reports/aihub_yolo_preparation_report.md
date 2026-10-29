# AI-Hub YOLO 변환 및 시퀀스 분할 결과

> 원본: `C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터`  
> 변환본: `C:\Users\RND-001\prj\amr_detection\data\processed\aihub_v1`  
> 원본 이미지·JSON 수정 없음

## 분할 통계

| split | 시퀀스 | 이미지 | bbox | bbox 없는 이미지 |
| --- | ---: | ---: | ---: | ---: |
| train | 42 | 25,158 | 122,084 | 525 |
| valid | 6 | 3,606 | 17,859 | 10 |
| test | 6 | 3,656 | 21,548 | 63 |

## 클래스별 bbox

| split | door | fixed_object | moving_object | person |
| --- | ---: | ---: | ---: | ---: |
| train | 5,031 | 112,718 | 382 | 3,953 |
| valid | 759 | 16,095 | 100 | 905 |
| test | 939 | 19,751 | 46 | 812 |

- 범위를 벗어나거나 유효하지 않아 제외한 bbox: 3건
- 각 JSON의 category ID를 해당 파일의 categories로 해석한 뒤 이름 기준으로 통합
- 거의 같은 연속 프레임이 split 사이에 섞이지 않도록 시퀀스 단위 분할
- fixed/moving object는 세부 물체가 섞인 AI-Hub 원본 의미를 그대로 유지
