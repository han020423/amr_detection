from pathlib import Path
import json
from docx import Document
from lxml import etree
BASE=Path(__file__).resolve().parent
data=json.loads((BASE/'template_evidence.json').read_text(encoding='utf-8'))
def compact(xml):
    r=etree.fromstring(xml.encode())
    def walk(e):
        return [etree.QName(e).localname,{etree.QName(k).localname:v for k,v in e.attrib.items()},[walk(c) for c in e]]
    return walk(r)
print('SECTIONS',[compact(x) for x in data['sections']])
for p in data['paragraphs']:
    print('P',p['index'],p['style'],p['text'][:75])
    if p['index'] in [0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,24,27,48,72,75,76,77,78,79,80,81,82,83]:
        root=etree.fromstring(p['xml'].encode());ns=root.nsmap
        print('FORMAT',compact(etree.tostring(root.find('w:pPr',ns),encoding='unicode')) if root.find('w:pPr',ns) is not None else '',*[compact(etree.tostring(r,encoding='unicode')) for r in root.findall('w:r/w:rPr',ns)][:1])
for t in data['tables']:
    print('TABLE',t['index'],t['rows'],t['cols'],t['texts'][0])

root=BASE.parent.parent
for name in ['person_distill_pilot_v1','coco_person_pilot_v1','yolo11m_warmup0_v1']:
    for f in (root/'runs'/name).glob('*.json'):
        if any(x in f.name for x in ['status','summary','result']):
            d=json.loads(f.read_text(encoding='utf-8'));print('RUN',str(f.relative_to(root)),str(d)[:800])
f=root/'reports/hailo_yolo11s_int8_accuracy_v1.json'
d=json.loads(f.read_text(encoding='utf-8'))
for k,v in d['evaluation'].items():
    print('HAILO',k,[(k2,v2.get('overall')) for k2,v2 in v.items() if isinstance(v2,dict) and 'overall' in v2])
