from __future__ import annotations
from copy import deepcopy
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib, json
from lxml import etree as E
from PIL import Image, ImageDraw, ImageFont

BASE=Path(__file__).resolve().parent
ROOT=BASE.parent.parent
REFERENCE=Path('C:/Users/RND-001/Documents/[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.1.docx')
OUT=ROOT/'reports/[261020]AMR_객체탐지_AI_모델_개발_보고서_v0.2.docx'
FIG=BASE/'figures';FIG.mkdir(exist_ok=True)
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
WP='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
A='http://schemas.openxmlformats.org/drawingml/2006/main'
PIC='http://schemas.openxmlformats.org/drawingml/2006/picture'
NS={'w':W,'r':R,'wp':WP,'a':A,'pic':PIC}
def q(tag):return '{'+W+'}'+tag
def load(path):return json.loads((ROOT/path).read_text(encoding='utf-8'))
def sha(b):return hashlib.sha256(b).hexdigest()

# Exportable diagrams use the source navy/blue palette; photographs are never cropped.
NAVY='#1F3864';BLUE='#2F5597';LIGHT='#EEF2F7';GRAY='#595959'
def font(n,bold=False):return ImageFont.truetype('C:/Windows/Fonts/malgunbd.ttf' if bold else 'C:/Windows/Fonts/malgun.ttf',n)
def center(draw,xy,text,n=34,bold=False,fill=NAVY):
    draw.multiline_text(xy,text,font=font(n,bold),anchor='mm',align='center',fill=fill,spacing=15)
def arrow(d,x1,y1,x2,y2):
    d.line((x1,y1,x2,y2),fill=BLUE,width=7)
    d.polygon([(x2,y2),(x2-20,y2-14),(x2-20,y2+14)],fill=BLUE)
def timeline():
    im=Image.new('RGB',(1800,500),'white');d=ImageDraw.Draw(im)
    items=[('9월 30일','5종 기준 모델','실사·합성 혼합'),('10월 1~8일','모델·카메라 시험','사람 미탐 보완'),('10월 12~15일','ROS2·IPC 준비','거리·추적·변환'),('10월 16일','추가 후보 비교','11m·두 모델 분담')]
    for i,(date,title,sub) in enumerate(items):
        x=25+i*450
        d.rounded_rectangle((x,70,x+390,425),radius=15,fill=LIGHT,outline=BLUE,width=4)
        center(d,(x+195,130),date,34,True)
        center(d,(x+195,235),title,37,True)
        center(d,(x+195,330),sub,30,False,GRAY)
        if i<3:arrow(d,x+400,248,x+440,248)
    im.save(FIG/'timeline.png')
def ros_flow():
    im=Image.new('RGB',(1800,460),'white');d=ImageDraw.Draw(im)
    items=[('카메라 입력','컬러 RGB + 깊이 Depth'),('입력 확인','시각·정렬·깊이 단위'),('인식 처리','종류·위치·ID·깊이'),('ROS2 결과 전달','IPC의 다른 프로그램')]
    for i,(title,sub) in enumerate(items):
        x=20+i*450
        d.rounded_rectangle((x,60,x+390,355),radius=15,fill=LIGHT,outline=BLUE,width=4)
        center(d,(x+195,150),title,37,True)
        center(d,(x+195,255),sub,28,False,GRAY)
        if i<3:arrow(d,x+400,208,x+440,208)
    center(d,(900,415),'무효 거리 → N/A     입력 단절 → 상태 알림     오래된 결과 → 발행 보류',28,False,GRAY)
    im.save(FIG/'ros_flow.png')
def speed_plot():
    im=Image.new('RGB',(1800,590),'white');d=ImageDraw.Draw(im)
    d.text((50,25),'같은 개발 PC CPU에서 측정한 탐지 처리시간',font=font(39,True),fill=NAVY)
    d.text((50,90),'작을수록 빠름 · 전처리와 중복 박스 정리 포함',font=font(29),fill=GRAY)
    x=520; width=1090
    for y,title,value,color in [(190,'원본 PT',49.57,NAVY),(345,'OpenVINO INT8',16.50,BLUE)]:
        d.text((45,y+30),title,font=font(37,True),fill=NAVY)
        right=x+width*value/55
        d.rectangle((x,y,right,y+85),fill=color)
        d.text((right+22,y+20),f'{value:.2f} ms',font=font(34,True),fill=NAVY)
    d.text((50,515),'실사 150장 × 3회 · 모델별 450회 · 카메라·거리·추적·ROS·화면 제외',font=font(28),fill=GRAY)
    im.save(FIG/'cpu_speed.png')
timeline();ros_flow();speed_plot()

with ZipFile(REFERENCE) as z:
    original={n:z.read(n) for n in z.namelist()}
assert sha(REFERENCE.read_bytes())==load('reports/docx_build_261016/template_evidence.json')['sha256']
tree=E.fromstring(original['word/document.xml'])
body=tree.find('w:body',NS)
source=deepcopy(body)
paras=source.findall('w:p',NS);tables=source.findall('w:tbl',NS)
rels=E.fromstring(original['word/_rels/document.xml.rels'])
added={}; roles_used=[];table_roles=[];image_records=[]
pending_page=False

def set_text(p,text,bold=None):
    rs=p.findall('w:r',NS)
    rr=next((r for r in rs if r.find('w:t',NS) is not None),rs[0] if rs else None)
    rp=deepcopy(rr.find('w:rPr',NS)) if rr is not None and rr.find('w:rPr',NS) is not None else None
    for c in list(p):
        if c.tag!=q('pPr'):p.remove(c)
    r=E.SubElement(p,q('r'))
    if rp is not None:r.append(rp)
    if bold:
        rp=r.find('w:rPr',NS)
        if rp is None:rp=E.SubElement(r,q('rPr'))
        if rp.find('w:b',NS) is None:E.SubElement(rp,q('b'))
        if rp.find('w:bCs',NS) is None:E.SubElement(rp,q('bCs'))
    for i,line in enumerate(str(text).split('\n')):
        if i:E.SubElement(r,q('br'))
        t=E.SubElement(r,q('t'));t.text=line
        if line.startswith(' ') or line.endswith(' '):t.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
    return p
def add_p(role,text):
    global pending_page
    idx={'h1':9,'h2':12,'body':10,'caption':14,'note':7,'bullet':69}[role]
    p=deepcopy(paras[idx]);set_text(p,text)
    if pending_page:
        pr=p.find('w:pPr',NS)
        if pr is None:pr=E.Element(q('pPr'));p.insert(0,pr)
        pb=E.Element(q('pageBreakBefore'));pr.insert(1 if pr.find('w:pStyle',NS) is not None else 0,pb)
        pending_page=False
    body.insert(len(body)-1,p)
    roles_used.append({'role':role,'source':idx,'text':text})
    return p
def h1(t):return add_p('h1',t)
def h2(t):return add_p('h2',t)
def text(t):return add_p('body',t)
def note(t):return add_p('note',t)
def cap(t):return add_p('caption',t)
def page():
    global pending_page
    pending_page=True
def set_cell(cell,text,bold=False):
    ps=cell.findall('w:p',NS)
    for p in ps[1:]:cell.remove(p)
    set_text(ps[0],text,bold)
def table(rows,kind=16,bold_rows=()):
    tbl=deepcopy(tables[kind]);trs=tbl.findall('w:tr',NS)
    header=deepcopy(trs[0]);data=deepcopy(trs[1])
    for tr in trs:tbl.remove(tr)
    for i,values in enumerate(rows):
        tr=deepcopy(header if i==0 else data)
        cells=tr.findall('w:tc',NS)
        assert len(cells)==len(values),(len(cells),len(values))
        pr=tr.find('w:trPr',NS)
        if pr is None:pr=E.Element(q('trPr'));tr.insert(0,pr)
        if pr.find('w:cantSplit',NS) is None:E.SubElement(pr,q('cantSplit'))
        if i==0 and pr.find('w:tblHeader',NS) is None:E.SubElement(pr,q('tblHeader'))
        for cell,value in zip(cells,values):set_cell(cell,str(value),i in bold_rows)
        tbl.append(tr)
    body.insert(len(body)-1,tbl)
    table_roles.append({'source':kind,'rows':rows,'bold_rows':list(bold_rows)})
    return tbl
def figure(path,caption,descr):
    cap(caption)
    path=Path(path);image=Image.open(path);width=5577840;height=round(width*image.height/image.width)
    rid=f'rIdFollowup{len(image_records)+1}';name=f'followup_{len(image_records)+1}.png'
    rel=E.SubElement(rels,'{http://schemas.openxmlformats.org/package/2006/relationships}Relationship')
    rel.set('Id',rid);rel.set('Type',R+'/image');rel.set('Target','media/'+name)
    # All selected source assets are PNG, so source content types stay unchanged.
    added['word/media/'+name]=path.read_bytes()
    tbl=deepcopy(tables[3]);inline=tbl.find('.//wp:inline',NS)
    inline.find('wp:extent',NS).set('cx',str(width));inline.find('wp:extent',NS).set('cy',str(height))
    ext=inline.find('.//a:xfrm/a:ext',NS);ext.set('cx',str(width));ext.set('cy',str(height))
    dp=inline.find('wp:docPr',NS);dp.set('id',str(100+len(image_records)));dp.set('name',name);dp.set('descr',descr)
    inline.find('.//pic:cNvPr',NS).set('name',name)
    inline.find('.//a:blip',NS).set('{'+R+'}embed',rid)
    body.insert(len(body)-1,tbl)
    image_records.append({'source':str(path),'name':name,'width':width,'height':height,'aspect':image.width/image.height})
def placeholder():
    cap('[그림 7-1] 실제 IPC 및 카메라 장착 사진 삽입란')
    tbl=deepcopy(tables[3]);cell=tbl.find('.//w:tc',NS)
    p=cell.find('w:p',NS);rp=deepcopy(tables[16].find('.//w:tr[2]/w:tc/w:p',NS))
    cell.remove(p)
    for line in ['','[사진 삽입] 실제 AMR의 IPC와 Gemini 335L 장착 모습',
                 '촬영 내용: 카메라 높이·방향, IPC 연결 상태, 실제 주행 시야',
                 '사진과 함께 시험일·장소·장비 사양 기입','']:
        cp=deepcopy(rp);set_text(cp,line);cell.append(cp)
    body.insert(len(body)-1,tbl)

# Keep source cover and revision page. Replace content only, with no style rewrite.
for e in list(body)[11:-1]:body.remove(e)
set_text(body[3],'Version 0.2')
cover=body[4]
for row,val in zip(cover.findall('w:tr',NS),[
    ('문서명','AMR 객체탐지 AI 모델 개발 보고서'),('버전','v0.2'),('문서 상태','검토 요청 / 확정 전'),
    ('작성일','2026-10-20'),('관련 산출물','학습 비교, 실카메라·ROS2 시험, IPC 변환 모델')]):
    for cell,v in zip(row.findall('w:tc',NS),val):set_cell(cell,v)
revision=body[8]
for cell,v in zip(revision.findall('w:tr',NS)[2].findall('w:tc',NS),['v0.2','2026-10-20','한재혁','9월 보고서 이후 모델 비교·실카메라·ROS2·IPC 변환 결과 추가']):set_cell(cell,v)

# Page 3
h1('1. 문서 목적')
text('본 문서는 2026년 9월 30일 보고서 이후의 객체탐지 모델 개발 및 적용 현황을 10월 20일 기준으로 정리한다. 객체탐지는 카메라 영상에서 물체의 종류와 위치를 찾는 기능이다. 기존 모델의 약점을 실제 카메라에서 확인하고 추가 학습을 비교했으며, 거리·추적 정보를 다른 프로그램에 전달하는 기능과 산업용 컴퓨터(IPC)용 실행 모델을 준비했다.')
text('현재 기본 모델은 실사·합성 데이터를 함께 학습한 YOLO11s를 유지한다. 이후의 주요 진전은 실카메라·ROS2 연결과 실행 속도 개선이다. ROS2는 로봇 내부 프로그램들이 영상과 인식 결과를 주고받는 소프트웨어 체계다. 새 학습 후보와 실행 최적화 후보는 각각의 시험 결과로 구분해 판단했다.')
h1('2. 이전 보고서 이후 변경사항')
h2('2.1 이전 단계와 현재 단계 비교')
cap('[표 2-1] 9월 30일 대비 개발 현황')
table([
 ['구분','9월 30일','현재 확인 결과','적용 판단'],
 ['기본 모델','YOLO11s 5종 선정','26s·11m·학습 옵션 비교','기존 11s 유지'],
 ['입력 영상','사진·영상 파일 시험','Gemini 335L 실카메라','연속 영상 기능 확인'],
 ['출력 정보','종류·위치·신뢰도','추적 번호·깊이·유효 여부 추가','IPC 후속 처리에 전달'],
 ['시스템 연결','ROS2 연동 예정','카메라부터 결과 수신까지 연결','실물 연결 시험 완료'],
 ['실행 최적화','목표 PC 검증 예정','Hailo 변환·OpenVINO INT8','실제 IPC 시험 필요'],
],kind=2)
note('※ 최신 완료 실험 및 프로그램 검증 기록은 10월 16일까지이며, 10월 20일 확인한 YOLO26m 상태는 일시정지다. [R0, R1, R3, R5, R7]')
note('※ s는 소형, m은 중형 탐지 모델을 뜻한다. 신뢰도는 개별 예측의 판단 점수다. CPU는 PC의 기본 연산장치, GPU는 영상·AI 계산을 병렬 처리하는 장치다. INT8은 8비트 정수 중심으로 계산량을 줄이는 모델 형식이다.')

# Page 4
page();h2('2.2 후속 개발의 진행 순서')
figure(FIG/'timeline.png','[그림 2-1] 이전 보고서 이후 주요 개발 흐름','9월 기준 모델에서 실카메라, ROS2, IPC 변환 및 후속 모델 비교로 진행한 일정')
text('10월 초의 모델·카메라 시험 후 거리·추적과 ROS2 연결을 추가했다. 15일에는 Intel 장치용 변환을, 16일에는 중형 모델과 사람 분담 방식을 비교했다. 기존 모델은 보존했다.')
h1('3. 데이터와 평가 기준')
h2('3.1 비교에 사용한 데이터')
text('탐지 대상은 AMR(자율주행 운반 로봇), cart(카트), forklift(지게차), palletjack(팔레트 운반기), person(사람) 5종이다. 아래 기준 목록을 유지해 모델과 학습 조건을 비교했다.')
cap('[표 3-1] 기준 학습 및 평가 데이터 구성')
table([
 ['구분','이미지 사용량','구성','사용 목적'],
 ['기준 Train','27,165회 노출','실사 22,305회 + 합성 4,860장','모델 학습'],
 ['고정 Test','총 2,616장','AI-Hub 195 / Addverb 1,992 / LOCO 429','학습 후 성능 확인'],
 ['사람 보강','COCO 1,000장','기존 목록에 추가한 별도 실험','근거리·가림 보완'],
])
note('※ Train은 고유 이미지 26,111장을 일부 반복해 27,165회 사용하는 목록이다.')
h2('3.2 성능 수치를 읽는 기준')
text('정밀도는 검출 중 정답의 비율, 재현율은 실제 물체 중 검출한 비율이다. AP@50은 정답·예측 박스가 50% 이상 겹치는 조건의 종류별 성능이며, mAP@50은 평가 가능한 종류별 AP의 평균이다. 0~1 범위로 높을수록 좋다.')
note('※ 검증셋(Validation)은 학습 시점 선택용, 시험셋(Test)은 최종 비교용이다.')

# Page 5
page();h2('3.3 실카메라에서 확인한 사람 미탐')
text('공개 Test의 평균 성능과 실제 카메라의 체감 품질은 같지 않았다. 근거리 상반신, 기울어진 자세, 모니터 뒤 가림 사람을 찍은 3장에서는 기존 모델이 표시 기준인 신뢰도 0.25 이상의 사람을 찾지 못했다. 같은 사진의 범용 COCO 사전학습 모델은 사람을 검출해, 사람 표현을 보완할 필요성을 확인했다. COCO는 일반적인 사람과 사물을 포함한 공개 학습 데이터다.')
figure(ROOT/'artifacts/gemini_depth_validation/person_capture_comparison_20261008/20261008_134402_421354_comparison.png','[그림 3-1] 같은 실카메라 사진의 기존 모델과 COCO 모델 비교','전체 원본 사진을 보존한 비교. 왼쪽 기존 epoch22 사람 미검출, 오른쪽 COCO YOLO11s 검출')
note('※ 왼쪽은 기존 모델, 오른쪽은 COCO 모델이다. 신뢰도 약 0.001과 0.935는 해당 사진의 예측 점수이며 전체 정확도가 아니다. 선별 실패 사진으로 AP나 현장 재현율을 계산하지 않았다. [R4]')
h2('3.4 사람 실사 보강 데이터 준비')
text('COCO 원본의 사람 정답을 사용해 1,000장·사람 박스 2,200개를 선별했다. 박스는 물체 위치를 표시한 사각형 정답이다. 자동 예측은 누락·다른 종류 혼입을 점검하는 데만 사용하고 정답으로 저장하지 않았다. 대표 100장은 직접 확인했으며, 1,000장 전체의 수동 검수를 완료한 것으로 표시하지 않았다.')
cap('[표 3-2] 사람 보강 사진의 구성')
table([
 ['조건','사진 수','선별 기준','사용 시 주의'],
 ['상반신','200장','머리·몸통 관절 정보','전신 사진만 보지 않도록 보강'],
 ['굽힌 다리','200장','무릎이 굽은 자세 후보','앉기 외 동작도 포함'],
 ['가림','200장','가려진 관절 정보','가림 사람의 학습 보완'],
 ['근거리','200장','화면에서 큰 사람','상체·부분 모습 보강'],
 ['일반','200장','일반 사람 장면','조건 편중 완화'],
])
note('※ 기존 데이터와 파일 내용이 완전히 같은 중복은 0장이었다. 이 자료는 학습 보강용이며 새 독립 현장 Test로 사용하지 않았다. AI-Hub 원본 4종 별도 학습의 Test mAP@50 0.4455는 분류 대상이 달라 본 보고서의 5종 모델과 직접 비교하지 않는다. [R4]')

# Page 6
page();h1('4. 모델 개선 실험 및 비교 결과');h2('4.1 모델 크기와 학습 조건 비교')
text('기준 학습은 입력 640, 30 epoch(전체 학습 목록을 반복하는 횟수), batch 32(한 번에 처리하는 이미지 수)다. 같은 실사·합성 목록과 학습 설정을 사용해 YOLO26s 및 더 큰 YOLO11m을 각각 새로 학습했다. 아래 표는 기존 보고서와 같은 GPU·batch 32 평가 결과다.')
text('Mosaic는 여러 사진을 하나로 합치는 학습용 변형이다. 적용 확률 0.5와 0.2를 비교했다. 또한 YOLO11m은 초반 bias 학습률을 0.1에서 0.0으로 시작하도록 바꾼 추가 실험도 수행했다. bias는 모델 출력의 기본값을 조절하는 내부 변수다.')
cap('[표 4-1] 모델 및 학습 옵션별 고정 Test mAP@50')
table([
 ['실험','AI-Hub','Addverb','LOCO'],
 ['현재 기준\nYOLO11s','0.6818','0.6645','0.7099'],
 ['YOLO26s','0.6784','0.6118','0.7181'],
 ['YOLO11m','0.6773','0.6291','0.7028'],
 ['11m 초기\nbias 0.0','0.6714','0.5685','0.7064'],
 ['Mosaic 0.5\nseed 43','0.6574','0.6592','0.6959'],
 ['Mosaic 0.2\nseed 43','0.6391','0.5548','0.7104'],
],bold_rows=(1,))
note('※ seed는 학습의 무작위 처리를 정하는 초기값이다. 기준 모델은 seed 42이며 Mosaic 효과는 같은 seed 43의 두 행끼리 비교한다. 한 번의 학습만으로 효과를 확정하지 않는다. [R2, R3]')
text('모델을 키워도 세 환경의 mAP@50이 함께 개선되지는 않았다. YOLO11m은 Addverb 사람 AP@50이 0.5635에서 0.7050으로 높아졌지만 카트는 0.5494에서 0.2895로 낮아졌다. 같은 개발 PC CPU의 대응 속도 비교에서도 기존 11s는 50.50 ms, 11m은 134.74 ms로 11m이 약 2.67배 오래 걸렸다.')
text('초기 bias 학습률 변경과 Mosaic 약화도 전체 모델 교체를 뒷받침하지 못했다. YOLO26m은 30회 계획 중 1회 학습 완료 후 사용자 요청으로 일시정지했으며, 최종 Test 결과는 아직 없다. 11m 및 26m의 새 INT8 변환은 보류 상태다.')

# Page 7
page();h2('4.2 사람 보완을 위한 추가 학습')
text('사람 개선은 두 방식으로 비교했다. 지식 증류는 범용 COCO 모델의 사람 응답을 학습 중 참고해 기존 모델에 전달하는 방법이다. 별도로 COCO 사람 사진 1,000장을 넣는 실사 보강도 수행했다. 두 실험 모두 기존 epoch22 모델에서 시작해 5회 추가 학습하고, 같은 학습량의 대조군을 함께 두었다.')
cap('[표 4-2] 사람 보완 학습 후 전체 mAP@50')
table([
 ['조건','AI-Hub','Addverb','LOCO'],
 ['현재 기준','0.6818','0.6645','0.7099'],
 ['일반 추가\n증류 대조','0.6650','0.6223','0.7107'],
 ['사람 증류','0.6393','0.6490','0.7092'],
 ['재노출\n사진 대조','0.6735','0.6006','0.7190'],
 ['COCO\n1,000장','0.6555','0.6158','0.6960'],
],bold_rows=(1,))
cap('[표 4-3] 같은 모델의 사람 AP@50')
table([
 ['조건','AI-Hub','Addverb','LOCO'],
 ['현재 기준','0.6942','0.5635','0.8312'],
 ['일반 추가\n증류 대조','0.6459','0.5648','0.8230'],
 ['사람 증류','0.6561','0.6723','0.8322'],
 ['재노출\n사진 대조','0.6481','0.5265','0.8243'],
 ['COCO\n1,000장','0.6828','0.5610','0.8368'],
],bold_rows=(1,))
text('증류는 Addverb 사람을 개선했지만 전체 성능의 일관된 개선은 없었다. COCO 사진 보강은 일부 근거리 상반신의 박스 범위를 개선했으나 가림 사람의 미탐은 남았다. Addverb 카트 AP도 보강군과 대조군 모두 약 0.275로 하락해, 사람 사진 추가만을 원인으로 단정할 수 없다.')
note('※ 증류 실험은 기존 Train 27,165회 노출을 유지했다. 사진 보강 실험은 양쪽을 28,165회로 맞췄으며, 대조군은 기존 사진을 1,000회 더 노출했다. 위 결과로 기존 배포 가중치를 교체하지 않았다. [R4]')

# Page 8
page();h2('4.3 두 모델의 사람과 물류 객체 분담')
text('추가 학습과 별개로, 기존 YOLO11s가 AMR·카트·지게차·팔레트 운반기를 담당하고 COCO YOLO11s가 사람만 담당하는 비교 프로그램을 만들었다. 같은 컬러 영상에 두 모델을 실행하고 사람 결과를 하나로 통일했다. 사람 외 4종의 박스와 점수가 기존과 같은지도 전체 Test에서 확인했다.')
cap('[표 4-4] 사람 탐지의 단일 모델과 두 모델 분담 비교')
table([
 ['평가셋','방식','정밀도','재현율','사람\nAP@50','미탐 수'],
 ['AI-Hub','기존 단일','0.6935','0.6719','0.7054','21'],
 ['AI-Hub','두 모델','0.5634','0.6250','0.5959','24'],
 ['Addverb','기존 단일','0.6457','0.6477','0.6102','340'],
 ['Addverb','두 모델','0.5560','0.8694','0.7786','126'],
 ['LOCO','기존 단일','0.7934','0.7706','0.8339','64'],
 ['LOCO','두 모델','0.7564','0.7455','0.8118','71'],
],kind=17)
note('※ 이 표의 정밀도·재현율·미탐 수는 신뢰도 0.25, 박스 겹침 50% 기준이다. AP는 신뢰도 기준을 바꿔가며 계산한다. batch 1·정사각형 입력으로 새로 비교했으므로 앞 절의 곡선상 정밀도·재현율과 직접 섞지 않는다. [R5]')
text('Addverb에서는 사람 미탐이 340개에서 126개로 줄었지만 오탐은 343개에서 670개로 늘었다. AI-Hub와 LOCO에서는 사람 AP·정밀도·재현율이 모두 낮아졌다. 따라서 사람을 범용 모델에 맡기는 방식이 모든 환경에서 우수한 것은 아니다.')
cap('[표 4-5] 같은 개발 PC CPU에서의 탐지 처리 비용')
table([
 ['방식','평균 시간','상위 지연 P95','초당 처리량'],
 ['기존 단일','52.48 ms','58.20 ms','19.05 FPS'],
 ['두 모델','102.15 ms','112.24 ms','9.79 FPS'],
])
note('※ P95는 측정값의 95%가 이 시간 안에 끝났다는 뜻이며, FPS는 초당 처리 가능한 이미지 수다. 같은 실사 150장을 3회 측정했다. 카메라·거리·추적·ROS2·화면은 제외했다.')
text('별도 실카메라 프로그램에서 저장 컬러·깊이 영상 5쌍의 사람 검출 수도 비교했다. 기존 0·0·0·2·2개가 두 모델에서는 1·1·1·3·2개로 바뀌었다. 다만 선별 사진의 기능 확인이며, 연속 영상의 오탐·누락·속도를 확인한 뒤 채택 여부를 판단해야 한다.')

# Page 9
page();h1('5. 실카메라 프로그램 및 ROS2 연동');h2('5.1 영상에서 깊이와 추적 결과 확인')
text('Gemini 335L의 RGB(일반 컬러 영상)와 Depth(픽셀별 깊이 영상)를 함께 받아 화면에 표시하도록 확장했다. 탐지 대상에 연속 프레임의 같은 물체를 연결하는 BoT-SORT 추적 방식을 적용하고, 추적 번호 ID와 화면상의 이동 궤적을 표시했다. 이 내용은 10월 15일 중간 보고서의 프로그램 기능에 해당한다.')
figure(ROOT/'reports/vision_demo_20261015/captures/04s.png','[그림 5-1] 실제 RGB·Depth 화면과 ROS2 결과 수신','실제 녹화 화면 전체. 사람 ID3, 신뢰도0.77, 깊이약1.74m 및 아래 수신 메시지')
text('예시의 person ID:3 0.77 | Z~1.74m는 사람으로 인식한 대상의 추적 번호가 3이고, 예측 신뢰도가 약 0.77이며, 카메라 앞 방향 깊이가 약 1.74 m라는 뜻이다. 아래 수신 화면에서도 같은 종류·ID·깊이 값을 확인할 수 있다.')
note('※ 전체 화면을 자르지 않고 삽입했다. Depth의 색은 깊이 표시이며 위험 등급이나 실제 물체 색이 아니다. 검정은 유효한 깊이값이 없는 부분이다. 녹화 영상의 30 fps를 AI 처리속도로 해석하지 않는다. [R1, R6]')

# Page 10
page();h2('5.2 깊이 추정과 추적 정보의 처리')
text('탐지 박스 중앙 영역의 유효한 깊이값을 모아 카메라 전방축 깊이 Z를 추정한다. 영상 시각·정렬·단위를 검사하고 깊이 표본이 부족하거나 서로 다른 깊이가 크게 섞이면 N/A(유효값 없음)를 표시한다. Z는 객체의 최단거리나 로봇 범퍼 기준 거리가 아니며, 줄자 정답과 비교한 거리 오차는 아직 평가하지 않았다.')
text('ID는 실행 중 같은 대상을 연결하기 위한 임시 번호다. 미탐이나 가림으로 탐지가 끊기면 번호가 바뀔 수 있다. 이전 프레임의 깊이나 예측 위치를 현재 관측값처럼 발행하지 않도록 구성했다.')
h2('5.3 ROS2를 통한 IPC 프로그램 연결')
figure(FIG/'ros_flow.png','[그림 5-2] 카메라 입력에서 IPC 결과 전달까지','컬러와 깊이 입력 확인 후 객체·추적·거리 정보를 ROS2로 발행하는 흐름')
text('Ubuntu 24.04·ROS2 Jazzy용 amr_vision(인식 처리)과 amr_vision_msgs(결과 형식) 패키지를 구성했다. 토픽은 프로그램 간 데이터를 주고받는 통로다. 컬러·깊이 영상과 카메라 보정 정보를 구독하고 아래 결과를 발행한다.')
cap('[표 5-1] ROS2 주요 출력과 확인 사항')
table([
 ['출력','주요 내용','토픽 끝 이름','확인 결과'],
 ['객체 결과','종류·신뢰도·박스·ID·깊이','objects','별도 수신 프로그램에서 확인'],
 ['실행 상태','영상 대기·오류·처리 상태','status','입력 중단 시 경고 확인'],
 ['확인 영상','탐지 박스를 표시한 RGB','image_annotated','외부 확인 및 로컬 창 표시'],
],kind=2)
note('※ 위 토픽의 공통 앞 경로는 /amr/vision/ 이다. 카메라 입력은 /camera/color/image_raw 및 /camera/depth/image_raw와 각각의 camera_info를 사용한다.')
text('실물 카메라부터 GPU 추론·거리·추적·ROS2 발행·별도 수신까지 연결했다. 보정 설정을 확인한 60프레임의 짧은 시험에서 평균 처리시간 11.67 ms, 촬영부터 발행까지 47.73 ms, 관측 출력 24.33 FPS를 기록했다. 이는 개발 PC의 기능 연결 시험이며 실제 IPC의 장시간 성능이나 거리 정확도를 뜻하지 않는다. [R6]')

# Page 11
page();h1('6. IPC용 모델 변환 및 속도 검증');h2('6.1 Hailo 변환 경로와 확인 범위')
text('기존 PyTorch 학습 가중치인 PT 파일을 Hailo-10H에서 사용할 수 있는 형식으로 변환했다. ONNX는 다른 실행 도구로 모델 구조를 전달하는 중간 형식이고, HAR는 Hailo 개발 도구의 모델 보관 형식, HEF는 Hailo 장치 실행용으로 컴파일한 파일이다.')
cap('[표 6-1] Hailo 변환 단계별 결과')
table([
 ['단계','생성 결과','완료한 확인','남은 확인'],
 ['구조 변환','ONNX·파싱 HAR','PT와 출력 차이 검사','전체 운영 품질'],
 ['INT8 변환','양자화 HAR','실사 Train 1,024장 보정','현장 장면 품질'],
 ['파일 생성','Hailo-10H HEF','2026-10-07 컴파일 완료','실물 장치 로딩'],
 ['장치 실행','실기기 미검증','개발 도구 모사','Hailo 실제 속도·안정성'],
],kind=2)
text('양자화는 계산에 쓰는 수치를 더 작은 정밀도로 근사하는 과정이다. INT8은 8비트 정수 중심으로 계산해 속도·메모리를 줄이는 방식이다. 보정은 변환 과정에서 대표 학습 사진을 입력해 수치 범위를 정하는 단계이며, 새 정답을 학습하거나 Test 사진을 추가하는 과정이 아니다.')
cap('[표 6-2] Hailo 개발 도구에서의 변환 전후 mAP@50')
table([
 ['평가셋','32비트 원본 경로','INT8 모사','차이'],
 ['AI-Hub','0.6715','0.6410','-0.0305'],
 ['Addverb','0.6567','0.6730','+0.0163'],
 ['LOCO','0.7117','0.6914','-0.0204'],
])
note('※ 총 2,616장의 같은 Test, 입력 640·batch 1·정사각형 입력 기준이다. FP32는 32비트 부동소수점 계산이다. Hailo INT8 수치는 개발 도구의 CPU 모사 결과이며 HEF 실기기 성능이 아니다. [R8]')
text('Hailo용 파일 생성은 완료했지만 실제 Hailo 장치의 처리속도는 측정하지 않았다. 이후 Intel 기반 IPC 적용을 위해 별도의 OpenVINO 실행 경로를 준비했다. 두 경로의 INT8은 변환 도구와 보정 방식이 달라 같은 모델 파일이나 같은 실행 결과로 취급하지 않는다.')

# Page 12
page();h2('6.2 Intel IPC용 OpenVINO 최적화')
text('OpenVINO는 Intel CPU·GPU에서 AI 모델을 실행하는 도구다. 기존 YOLO11s를 FP32, FP16(16비트 부동소수점), INT8 형식으로 변환했다. INT8 보정에는 기존 Train에서 고른 1,000장을 사용했으며 평가셋과 경로·파일 내용이 완전히 같은 중복은 0장이었다. 재학습이나 기존 라벨 변경은 하지 않았다.')
cap('[표 6-3] 개발 PC에서의 실행 방식별 탐지 속도')
table([
 ['실행 방식','평균 시간','P95 시간','초당 처리량'],
 ['PT\nCPU','48.88 ms','51.59 ms','20.46 FPS'],
 ['FP32\nCPU','40.96 ms','44.63 ms','24.42 FPS'],
 ['FP16\nIntel GPU','26.22 ms','27.07 ms','38.13 FPS'],
 ['INT8\nCPU','16.94 ms','19.71 ms','59.04 FPS'],
 ['INT8\nIntel GPU','17.20 ms','18.15 ms','58.12 FPS'],
])
note('※ Windows 개발 PC Core Ultra 5 225에서 같은 실사 150장을 3회 측정했다. 실제 IPC의 Core Ultra 5 225H·Arc 130T 실측이 아니다. 전처리·중복 박스 정리는 포함하고 카메라·거리·추적·ROS2·화면은 제외했다. [R7]')
figure(FIG/'cpu_speed.png','[그림 6-1] PT CPU와 INT8 CPU의 후속 재측정','별도 재측정의 PT49.57ms와 OpenVINO INT8 CPU16.50ms 비교')
text('두 CPU 경로만 다시 측정해도 PT 49.57 ms·20.17 FPS, INT8 16.50 ms·60.60 FPS로 약 3.00배 처리율을 확인했다. INT8 가중치 파일은 FP32의 약 37.76 MB에서 9.63 MB로 약 74.5% 줄었다. 다만 이 수치는 실제 카메라 화면의 FPS나 IPC 장시간 성능을 의미하지 않는다.')

# Page 13
page();h2('6.3 INT8 CPU의 정밀도와 재현율')
text('변환 효과는 PT와 INT8을 같은 CPU·입력 640·batch 1·정사각형 입력으로 새로 평가해 비교했다. 아래 정밀도·재현율은 두 값을 함께 고려한 F1 점수가 가장 높은 지점의 값이다. 프로그램 표시 기준 0.25에서의 고정 정밀도·재현율과는 다르다.')
cap('[표 6-4] 동일 CPU 조건의 PT와 OpenVINO INT8 성능')
table([
 ['평가셋','실행','정밀도','재현율','mAP@50','mAP 차이'],
 ['AI-Hub','PT','0.8791','0.6121','0.6715','기준'],
 ['AI-Hub','INT8','0.8046','0.6292','0.6656','-0.0059'],
 ['Addverb','PT','0.7188','0.6596','0.6567','기준'],
 ['Addverb','INT8','0.7060','0.6660','0.6585','+0.0018'],
 ['LOCO','PT','0.7289','0.6717','0.7117','기준'],
 ['LOCO','INT8','0.7155','0.6735','0.7077','-0.0041'],
],kind=17)
h2('6.4 객체별 변환 영향')
cap('[표 6-5] 동일 CPU 조건의 객체별 AP@50')
table([
 ['평가·실행','AMR','카트','지게차','팔레트\n운반기','사람'],
 ['AI-Hub PT','-','0.5229','0.8185','0.6391','0.7053'],
 ['AI-Hub INT8','-','0.5120','0.8214','0.6278','0.7011'],
 ['Addverb PT','0.5371','0.3932','0.8731','0.8720','0.6080'],
 ['Addverb INT8','0.5194','0.3872','0.8694','0.8756','0.6410'],
 ['LOCO PT','-','0.6957','0.7064','0.6128','0.8321'],
 ['LOCO INT8','-','0.6925','0.6991','0.6041','0.8350'],
],kind=17)
text('전체 mAP@50 변화는 작았지만 객체별 성능은 동일하지 않았다. Addverb의 AMR AP는 약 0.0178 낮아졌고 사람 AP는 약 0.0329 높아졌다. INT8을 IPC 시험 후보로 유지하되, 실제 운영 기준에서 AMR 누락과 사람 오탐을 함께 확인해야 한다.')
note('※ 같은 가중치도 입력 여백 처리와 batch 조건에 따라 수치가 달라질 수 있다. 4장·8장의 기존 GPU 평가와 직접 차이를 계산하지 않는다. AI-Hub·LOCO에 AMR 정답이 없어 해당 AP는 비워 두었다. 실제 INT8 합성곱 실행도 확인했다. [R7]')

# Page 14
page();h1('7. 현재 산출물과 남은 검증');h2('7.1 산출물별 적용 상태')
cap('[표 7-1] 기존 기준 모델과 후속 산출물의 관계')
table([
 ['구분','산출물','현재 상태','다음 판단'],
 ['기준 모델','YOLO11s epoch22.pt','5종 기준 가중치 유지','현장 Test로 지속 점검'],
 ['ROS2 실행','amr_vision·메시지 패키지','실물 카메라·별도 수신 확인','실제 IPC 연속 시험'],
 ['INT8 CPU','AMR_IPC_INT8_Test','별도 전달본·빌드·추론 확인','IPC 속도·발열 확인'],
 ['사람 분담','두 PT 비교 프로그램','개별 카메라 시험본 준비','미탐·오탐·속도 대조'],
 ['Hailo','HAR·HEF','파일 변환·컴파일 완료','실물 장치 실행'],
],kind=2)
h2('7.2 남은 한계와 검증 항목')
text('공개 Test를 여러 실험에서 반복 사용했으므로 작은 성능 차이를 새로운 현장 일반화로 단정하기 어렵다. 근거리·가림·작은 사람의 라벨 기준과 카트 박스 품질도 계속 점검해야 한다. 깊이는 실측 거리 오차, 추적은 가림 뒤 ID 유지와 번호 변경 빈도의 정량 평가가 남아 있다.')
text('목표 IPC는 TOP800B·Core Ultra 5 225H·RAM 16 GB·Arc 130T 사양이다. 개발 PC의 속도 결과를 이 장비의 실측으로 바꾸어 쓰지 않는다. 실제 IPC의 장시간 동작·동시 부하·발열·전력과 보고된 재부팅 현상의 원인 확인이 필요하며, 현재 변환 결과로 원인이 해결됐다고 판단하지 않는다.')
placeholder()
note('※ 이 삽입란은 목표 장비의 실제 장착·현장 시야를 기록하기 위한 자리다. 위 성능표의 개발 PC 캡처를 실제 IPC 설치 사진으로 대체하지 않는다.')

# Page 15
page();h1('8. 결론 및 추후 진행계획');h2('8.1 결론')
text('9월 보고서 이후에는 기존 객체탐지 모델을 실카메라에서 시험하고, 사람 미탐 보완 학습과 다른 모델을 비교했다. Gemini 335L의 컬러·깊이 입력, BoT-SORT 추적, ROS2 결과 전달을 연결해 종류·위치뿐 아니라 추적 번호와 깊이도 다른 프로그램에서 받을 수 있게 했다. 현재 기본 가중치는 실사·합성 혼합 YOLO11s epoch22.pt를 유지한다.')
cap('[표 8-1] 현재 기준 YOLO11s의 종합성능')
table([
 ['평가셋','정밀도','재현율','mAP@50'],
 ['AI-Hub','0.8674','0.6050','0.6818'],
 ['Addverb','0.7076','0.6681','0.6645'],
 ['LOCO','0.7677','0.6500','0.7099'],
])
cap('[표 8-2] 현재 기준 YOLO11s의 객체별 AP@50')
table([
 ['평가셋','AMR','카트','지게차','팔레트\n운반기','사람'],
 ['AI-Hub','-','0.5194','0.8548','0.6588','0.6942'],
 ['Addverb','0.4770','0.5494','0.8887','0.8439','0.5635'],
 ['LOCO','-','0.6868','0.7064','0.6151','0.8312'],
],kind=17)
note('※ 기존 보고서와 같은 GPU·batch 32 평가 기준이며 재평가로 재현했다. 정밀도·재현율은 F1 최대 지점의 값이다. ‘-’는 AMR 정답 부재로 평가할 수 없음을 뜻한다. [R0, R3]')
text('YOLO11m은 일부 사람 성능을 높였지만 카트·AMR과 CPU 처리시간에서 손해가 있어 전체 교체 이점이 없었다. 사람 사진 보강과 증류도 개선 범위가 제한적이었다. 두 모델 분담은 Addverb 사람 미탐을 줄이는 대신 오탐과 처리시간을 늘려 비교 후보로 유지한다.')
text('IPC용으로는 OpenVINO INT8 CPU 후보를 준비했다. 같은 개발 PC에서 원본 PT 49.57 ms 대비 16.50 ms로 약 3배 빨랐고, 같은 조건의 Test mAP@50은 AI-Hub 0.6656·Addverb 0.6585·LOCO 0.7077이었다. 실제 IPC의 장시간 성능과 현장 정확도는 후속 검증 항목이다. 즉, 이번 단계는 기본 모델을 유지하면서 실시간 기능 연결과 배포 준비를 진전시킨 결과다.')

# Page 16
page();h2('8.2 추후 진행계획')
cap('[표 8-3] 단계별 후속 계획과 완료 기준')
table([
 ['우선순위','진행 항목','완료 기준','산출물'],
 ['1','실제 IPC에서 INT8 CPU 시험','전체 지연·발열·연속 동작 기록','IPC 실측표·오류 로그'],
 ['2','실제 카메라 독립 Test 구축','거리·조명·가림별 정답 확보','현장 정밀도·재현율·AP'],
 ['3','사람·카트·AMR 보완','기존 5종 유지하며 동일 조건 비교','보완 데이터·채택 판단'],
 ['4','거리 및 추적 정량 평가','실측 거리 오차·ID 변경 측정','거리·추적 평가표'],
 ['5','보류 후보 재검토','26m 재개 여부와 계산 자원 검토','재개 조건·비교 결과'],
],kind=18)
text('실제 IPC에서 카메라·인식·거리·추적·ROS2·화면을 모두 켠 상태의 지연을 먼저 확인한다. 이후 같은 녹화 영상과 독립 정답을 사용해 단일 모델·두 모델·INT8 후보를 비교하고, 현장 품질과 처리 여유를 함께 충족하는 구성을 선정한다.')
h2('8.3 주요 근거 자료')
note('[R0] 2026-09-30 AMR 객체탐지 AI 모델 개발 보고서 v0.1. 이전 단계와 기준 모델 성능. [R1] 2026-10-15 AMR 객체인식 프로그램 산출물 v2. RGB·Depth·추적·ROS2 기능 및 실제 시연.')
note('[R2] reports/mosaic_strength_v1.md, yolo26s_comparison_v1.md. [R3] reports/yolo11m_comparison_v1/결과.txt, yolo11m_warmup0_v1/결과.txt, runs/yolo26m_comparison_v1/status.json. 모델·학습 옵션 비교와 일시정지 상태.')
note('[R4] runs/person_distill_pilot_v1/comparison.json, runs/coco_person_pilot_v1/comparison.json, reports/aihub_original_20261007_training_report.md. [R5] reports/person_hybrid_v1/결과.txt, gemini_hybrid_camera_v1/검증.txt. 사람 보완 학습·두 모델 비교·실카메라 검증.')
note('[R6] ROS 프로젝트 tmp/vision_ros_aligned_check.json 및 reports/vision_demo_20261015/captures/04s.png. 실물 ROS2 입력·결과 수신 증거.')
note('[R7] reports/pt_openvino_int8_cpu_v2/결과.txt, accuracy/summary.json, openvino_int8_benchmark_v1.json. OpenVINO 변환 정확도·속도. [R8] reports/hailo_yolo11s_int8_accuracy_v1.json, hailo_yolo11s_compile_v1.json. Hailo 모사 평가·HEF 생성.')

# Generate unique para IDs for clones without changing formatting.
for i,p in enumerate(tree.findall('.//w:p',NS)):
    if '{http://schemas.microsoft.com/office/word/2010/wordml}paraId' in p.attrib:
        p.set('{http://schemas.microsoft.com/office/word/2010/wordml}paraId',f'{0x10000000+i:08X}')
new_parts=dict(original)
new_parts['word/document.xml']=E.tostring(tree,xml_declaration=True,encoding='UTF-8',standalone=True)
new_parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
new_parts.update(added)
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for name,data in new_parts.items():z.writestr(name,data)
changed=[n for n,b in original.items() if new_parts[n]!=b]
assert set(changed)=={'word/document.xml','word/_rels/document.xml.rels'},changed
def structure(e):
    return (e.tag,dict(e.attrib),e.text,[(structure(c),c.tail) for c in e])
assert structure(body[-1])==structure(source[-1])
assert sha(REFERENCE.read_bytes())==load('reports/docx_build_261016/template_evidence.json')['sha256']
audit={'output':str(OUT),'reference_sha256':sha(REFERENCE.read_bytes()),'output_sha256':sha(OUT.read_bytes()),'changed_existing_parts':changed,'preserved_existing_parts':len(original)-len(changed),'added_images':image_records,'paragraph_roles':roles_used,'tables':table_roles}
(BASE/'build_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'output':str(OUT),'changed':changed,'images':len(image_records),'tables':len(table_roles)},ensure_ascii=False))
