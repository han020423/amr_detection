| 경우 | 모델 | 한 번(ms) 중앙/90%/최대 | 호출 수(10분) | 사건→결과 | 따로 대비 배수 | 젯슨 남은 메모리 올리기 전→올린 뒤→실행 중 최소(GB) | GPU 평균·최대(%) |
|---|---|---|---|---|---|---|---|
| ① VLM 2B만 | VLM 2B | 93 / 121 / 354 | 1534 | Frame→result (ms) 628 / 782 / 1716 | 1.00 | 12.25 → 9.77 → 9.23 | 29.4 · 99 |
| ② VLM 4B만 | VLM 4B | 2955 / 3791 / 4081 | 153 | Block start→description (s) 6.2 / 7.7 / 7.7 | 1.00 | 12.31 → 8.37 → 7.68 | 64.3 · 100 |
| ③ LLM 1.7B만 | LLM 1.7B | Control 834 / 1181 / 1561; voice 446 / 481 / 773; summary 1604 / 1674 / 1674 | Control 92, voice 18 | Event→voice (s) 0.7 / 2.1 / 2.2 (within 1.5 s: 10/14); control request→answer (s) 0.9 / 1.3 / 2.4 | 1.00 | 12.29 → 11.03 → 11.03 | 8.3 · 99 |
| ④ LLM 4B만 | LLM 4B | Control 1392 / 2167 / 2449; voice 717 / 750 / 825; summary 2695 / 2980 / 2980 | Control 85, voice 17 | Event→voice (s) 2.2 / 3.6 / 4.4 (within 1.5 s: 4/14); control request→answer (s) 1.6 / 2.3 / 4.8 | 1.00 | 12.28 → 9.49 → 9.49 | 18.2 · 100 |
| ⑤ VLM 2B+4B(지금 운영) | VLM 2B | 182 / 234 / 400 | 1079 | Frame→result (ms) 797 / 1072 / 1616 | 1.96 | 12.25 → 5.36 → 4.55 | 72.6 · 99 |
| ⑤ VLM 2B+4B(지금 운영) | VLM 4B | 3736 / 5154 / 6205 | 123 | Block start→description (s) 6.8 / 9.5 / 11.8 | 1.26 | 12.25 → 5.36 → 4.55 | 72.6 · 99 |
| ⑥ VLM 2B+4B+LLM 1.7B(배치안) | VLM 2B | 192 / 297 / 531 | 981 | Frame→result (ms) 762 / 1116 / 1935 | 2.06 | 12.28 → 2.96 → 2.19 | 75.4 · 100 |
| ⑥ VLM 2B+4B+LLM 1.7B(배치안) | VLM 4B | 4161 / 5820 / 8329 | 111 | Block start→description (s) 8.1 / 11.8 / 12.3 | 1.41 | 12.28 → 2.96 → 2.19 | 75.4 · 100 |
| ⑥ VLM 2B+4B+LLM 1.7B(배치안) | LLM 1.7B | Control 1593 / 2366 / 3188; voice 756 / 1080 / 1097; summary 3684 / 4403 / 4403 | Control 83, voice 18 | Event→voice (s) 2.3 / 4.4 / 4.8 (within 1.5 s: 5/14); control request→answer (s) 1.7 / 2.6 / 6.9 | 1.91 | 12.28 → 2.96 → 2.19 | 75.4 · 100 |
| ⑦ VLM 2B+4B+LLM 4B | VLM 2B+4B + LLM 4B | — (not measured) | — | 메모리 부족(Out of memory margin): LLM 4B는 VLM 둘과 같이 올라가고 보호 장치(300MB)는 안 걸렸으나 남은 메모리가 기준 1GB 이상에 빠듯(올린 뒤 1.49GB, 실행 중 최소 0.75GB; 12/03 v16 실행 중 최소 0.66GB). 사용자 결정으로 시간은 재지 않음. | — | 12.29 → 5.34(VLM 둘) → 1.46(LLM 4B까지) → 최소 0.75 | — |
