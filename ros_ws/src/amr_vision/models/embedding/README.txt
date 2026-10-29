이 폴더에 VLM 프로젝트 PoC가 정한 임베딩 모델을 넣는다(현재 비어 있음).

넣을 파일
  embedding.json            모델 정보·전처리 (아래 형식)
  <모델>.xml + <모델>.bin    OpenVINO IR (또는 <모델>.onnx 하나)

embedding.json 형식
  {"schema_version": 1,
   "name": "MobileCLIP2-S0",                      // 모델 이름
   "version": "apple/MobileCLIP2-S0@3136ea5 fp32", // 저장소@revision 정밀도 등
   "model_file": "image_encoder.xml",
   "input_size": 256,                              // 입력 [1,3,S,S] 정적 크기
   "resize": "shortest_side_center_crop",          // 또는 "stretch"
   "interpolation": "area",                        // area / linear / cubic (OpenCV)
   "color_order": "RGB",                           // 또는 "BGR"
   "scale": 255.0, "mean": [0, 0, 0], "std": [1, 1, 1]}   // (x/scale - mean)/std
  출력은 (1, D). amr 쪽에서 L2 정규화 후 코사인 유사도로 비교한다.

주의
- 기준값(registry_threshold)은 vision.yaml에 넣는다. PoC 기준값은 위 전처리와
  "장애물 박스를 registry_crop_padding(기본 0.1)만큼 넓혀 자른 crop"으로 정해야 같은 값이 된다.
- 모델이나 embedding.json을 바꾸면 해시가 바뀌어 기존 갤러리 색인을 쓰지 않는다.
  registry_tool reindex로 색인을 다시 만든다.
- 파일을 넣은 뒤 colcon build(또는 bash install.sh)를 다시 실행해야 설치 경로에 반영된다.
