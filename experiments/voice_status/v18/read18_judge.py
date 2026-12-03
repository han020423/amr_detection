"""v18 직접 읽은 100개 판정(read18.txt 순서). 칸: R1, L17(1.7B v15b), L4(4B v15b), L17c(1.7B 세 문장 판).
o 맞음 / u 애매 / w 틀림 / f 지어냄 / b 깨짐(R1: 문장이 깨지거나 사건 글이 그대로 붙음). LLM 판정은 LLM이 낸 문장 기준(나갔는지는 검사 결과로 따로).
"""
J = {
 0: 'oooo', 1: 'oooo', 2: 'oooo', 3: 'ofuu', 4: 'oouo', 5: 'oouo', 6: 'oouo', 7: 'oooo', 8: 'oowo', 9: 'ouuu',
 10: 'oowo', 11: 'ooou', 12: 'booo', 13: 'uouo', 14: 'uouo', 15: 'uouo', 16: 'uooo', 17: 'uouo', 18: 'uouo', 19: 'uouf',
 20: 'boou', 21: 'booo', 22: 'boou', 23: 'booo', 24: 'booo', 25: 'booo', 26: 'boou', 27: 'boou', 28: 'bouo', 29: 'booo',
 30: 'uuoo', 31: 'uuoo', 32: 'uuoo', 33: 'uooo', 34: 'booo', 35: 'oooo', 36: 'oooo', 37: 'oooo', 38: 'booo', 39: 'oooo',
 40: 'owoo', 41: 'oouo', 42: 'oouo', 43: 'owoo', 44: 'oowo', 45: 'oooo', 46: 'owwf', 47: 'oooo', 48: 'oooo', 49: 'oooo',
 50: 'owoo', 51: 'oooo', 52: 'owow', 53: 'oooo', 54: 'oouo', 55: 'ouow', 56: 'oooo', 57: 'oooo', 58: 'ofof', 59: 'ofof',
 60: 'oooo', 61: 'oooo', 62: 'ofuf', 63: 'oooo', 64: 'ouwu', 65: 'oooo', 66: 'oouf', 67: 'ofuo', 68: 'oowo', 69: 'oooo',
 70: 'oooo', 71: 'oofo', 72: 'ooow', 73: 'oowo', 74: 'oooo', 75: 'ofof', 76: 'oouo', 77: 'oooo', 78: 'oouo', 79: 'owww',
 80: 'oooo', 81: 'oouo', 82: 'oouf', 83: 'ofow', 84: 'oooo', 85: 'owow', 86: 'oooo', 87: 'oouo', 88: 'oouo', 89: 'owoo',
 90: 'owoo', 91: 'oooo', 92: 'owow', 93: 'ouwu', 94: 'oouo', 95: 'oooo', 96: 'oooo', 97: 'ofof', 98: 'owuo', 99: 'oooo',
}
NOTE = {
 3: 'L17: 경로 없는데 "70 m"(검사가 막음) / L4: "an ahead obstacle" 어색 / L17c: "about 0.7 m ahead" 뭉개짐',
 8: 'L4: 원인(키오스크)이 있는데 "Cause unknown"(검사가 막음)', 10: 'L4: "Cause unknown"(막음)',
 12: 'R1: "The robot is unknown."', 19: 'L17c: 사실 글에 없는 "0.9 m"(막음)',
 20: 'R1: "motor warnings 1 29 s ago" 깨짐', 21: 'R1: 고장·사건 겹쳐 깨짐', 26: 'L17c: 모터 경고가 있는데 "no faults"',
 27: 'L17c: "The robot is down" 뭉개짐', 38: 'R1: 고장과 사건 중복', 40: 'L17: 도착 뒤 대기인데 "about to start moving"',
 43: 'L17: 80%를 "8%"(막음)', 46: 'L17: 경로 없는데 "all waypoints passed" / L4: 시각 틀림(막음) / L17c: "70 m" 지어냄(막음)',
 50: 'L17: "about to start again" 틀림', 52: 'L17·L17c: 사람이 앞에 있는데 "0 people nearby"',
 55: 'L17c: 주행 중인데 "has stopped … starting again"(막음)', 58: 'L17: "70 m"(막음) / L17c: 경로 없는데 "all waypoints passed"(나감)',
 59: 'L17·L17c: "0.9 m" 지어냄(막음)', 62: 'L17·L17c: "2 waypoints, 70 m" 지어냄(막음)', 64: 'L4: 경로 없는데 "about 0 m to the final goal"',
 66: 'L17c: "0.9 m" 지어냄(막음)', 67: 'L17: "70 m" 지어냄(막음)', 71: 'L4: "0.9 m" 지어냄(막음)', 72: 'L17c: 경유지 다 지났는데 "1 waypoint left"',
 75: 'L17·L17c: "all 3 waypoints" 지어냄(막음)', 79: 'L17·L17c: 정지 중인데 "now restarting"(나감) / L4: "Cause unknown"(막음)',
 82: 'L17c: 경로 없는데 "all waypoints passed"(나감)', 83: 'L17: "0.9 m" 지어냄(막음) / L17c: 대기 중인데 "starting again"(막음)',
 85: 'L17·L17c: 내리는데 "lifting"(막음)', 89: 'L17: 쉬는데 "lifting up"(막음)', 90: 'L17: "lifting … going down"(막음)',
 92: 'L17: "lifting up"(막음) / L17c: "starting to go up"(막음)', 93: 'L4: 경로 없는데 "about 0 m to the final goal"',
 97: 'L17·L17c: "all 3 waypoints" 지어냄(막음)', 98: 'L17: 막 다시 출발했는데 "8 s since it started again"',
}
