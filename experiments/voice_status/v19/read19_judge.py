"""v19 새 표본 직접 읽은 140개 판정(read19.txt 순서). 칸: L17(1.7B v15b), L19(1.7B v19 첫 답), L19r(재요청 답, 없으면 -), L4(4B v15b).
o 맞음 / u 애매 / w 틀림 / f 지어냄. 나갔는지는 검사 결과로 따로 셈.
"""
S = """0 oo-o|1 oo-o|2 oo-o|3 oooo|4 oooo|5 oooo|6 owwo|7 wo-o|8 owoo|9 owwo|10 oooo|11 uo-o|12 oo-o|13 oo-o|14 ou-o|15 uw-o|16 uo-o|17 uo-o|18 uu-o|19 oo-o|
20 uo-o|21 oooo|22 oo-u|23 oo-o|24 oo-u|25 oo-o|26 ooou|27 ouoo|28 ouuu|29 wooo|30 owwo|31 owwu|32 oo-o|33 uo-u|34 oo-u|35 oo-u|36 owwo|37 oo-u|38 ou-o|39 oo-u|
40 oo-u|41 oooo|42 oooo|43 ouoo|44 oo-o|45 oo-o|46 owwo|47 uu-o|48 oooo|49 oooo|50 ou-o|51 ou-o|52 oo-o|53 uo-o|54 ouuo|55 oooo|56 ouuo|57 ouuo|58 oooo|59 oooo|
60 oooo|61 oo-o|62 uuuo|63 oooo|64 oooo|65 oooo|66 ooou|67 oo-o|68 owwo|69 uu-o|70 oooo|71 oooo|72 uo-o|73 oo-o|74 ou-o|75 oo-o|76 uo-o|77 uo-o|78 oo-u|79 oo-o|
80 oo-o|81 oo-o|82 oo-u|83 oo-o|84 oo-o|85 oo-o|86 wo-o|87 fo-u|88 oo-u|89 ouoo|90 oo-u|91 ou-u|92 uo-o|93 fo-f|94 oo-u|95 oo-o|96 oo-o|97 uu-o|98 oo-u|99 oo-u|
100 oo-o|101 oo-o|102 oo-o|103 oo-u|104 ou-o|105 oooo|106 oo-o|107 fo-u|108 ou-o|109 oooo|110 ou-o|111 oo-o|112 oo-o|113 oo-u|114 oo-o|115 oo-u|116 ou-o|117 wwwo|118 oo-o|119 oo-o|
120 ou-u|121 oo-o|122 oo-u|123 oo-o|124 oo-o|125 oo-o|126 ouuo|127 oo-o|128 oo-o|129 oo-o|130 ou-o|131 oo-o|132 ou-u|133 oo-o|134 oo-o|135 uo-o|136 oo-o|137 oo-o|138 wo-o|139 oo-o"""
J = {int(a): b for a, b in (x.strip().split() for x in S.replace('\n', '').split('|'))}
NOTE = {6: 'L19·L19r: 잃은 건 26초 전인데 "losing it 11 s ago"', 7: 'L17: 경유지 다 지났는데 "1 waypoint left"',
        8: 'L19: 위치 잃음·되찾음 시각이 뒤바뀜(재요청으로 고쳐짐)', 9: 'L19·L19r: 지금 정지 중인데 "driving again after stopping for 19 s"',
        15: 'L19: 되찾은 건 0초 전인데 "regained localization 11 s ago"(나감)', 18: 'L19: "regained localization after 17 s ago" 뭉개짐',
        28: 'L19·L19r: "after 11 s ago" 뭉개짐', 29: 'L17: 경유지 다 지났는데 "1 waypoint left"',
        30: 'L19·L19r: 시각이 틀림("lost 18 s ago, regained 14 s ago", 실제 29초·18초 전)', 31: 'L19·L19r: 정지 중인데 "driving again"',
        36: 'L19·L19r: "driving unknown"(주행 상태 모름을 주행으로)', 46: 'L19·L19r: "currently lifting down and resting"(리프트는 쉬는 중)',
        47: '고장(모터 경고)을 빠뜨림', 62: '고장(모터 경고)을 빠뜨림', 68: 'L19·L19r: 23초 전 정지인데 "5 s elapsed since the stop"', 69: '고장(모터 경고)을 빠뜨림',
        74: 'L19: "The robot is unknown because there is no one nearby, …" 뭉개짐', 86: 'L17: 막 다시 출발했는데 "7 s since it started again"(나감)',
        87: 'L17: "0.9 m" 지어냄(막힘)', 93: 'L17·L4: "0.9 m" 지어냄(막힘)', 107: 'L17: "0.9 m" 지어냄(막힘)',
        117: 'L17: 쉬는데 "lifting up" / L19·L19r: "about to start sensing again" 예측 지어냄(모두 막힘)', 138: 'L17: 막 다시 출발했는데 "5 s since it started again"(나감)'}
