from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile
from lxml import etree as E
from pypdf import PdfReader
import json, hashlib

B=Path(__file__).resolve().parent;ROOT=B.parent.parent
audit=json.loads((B/'build_audit_v03.json').read_text(encoding='utf-8'))
out=Path(audit['output'])
ref=Path('C:/Users/RND-001/Documents/[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.1.docx')
attachment=Path('C:/Users/RND-001/Documents/[261015] AMR_객체인식_프로그램_산출물_v2.docx')
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main','wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
def parts(path):
    with ZipFile(path) as z:return {n:z.read(n) for n in z.namelist()}
def shape(e):
    return None if e is None else (e.tag,dict(e.attrib),e.text,tuple(shape(c) for c in e))
def pprop(p):
    e=deepcopy(p.find('w:pPr',NS))
    if e is not None:
        for x in e.findall('w:pageBreakBefore',NS):e.remove(x)
    return shape(e)
def rprop(p):
    r=next((r for r in p.findall('w:r',NS) if r.find('w:t',NS) is not None),None)
    e=deepcopy(r.find('w:rPr',NS)) if r is not None else None
    return e
def txt(p):return ''.join(p.xpath('.//w:t/text()',namespaces=NS))
s=parts(ref);d=parts(out);att=parts(attachment)
assert [n for n in s if s[n]!=d.get(n)]==['word/document.xml','word/_rels/document.xml.rels']
assert hashlib.sha256(ref.read_bytes()).hexdigest()==audit['reference_sha256']
sx=E.fromstring(s['word/document.xml']);dx=E.fromstring(d['word/document.xml'])
assert shape(sx.find('.//w:sectPr',NS))==shape(dx.find('.//w:sectPr',NS))
sp=sx.find('w:body',NS).findall('w:p',NS);dp=dx.find('w:body',NS).findall('w:p',NS)
bold_count=0
for r in audit['paragraph_roles']:
    p=next(p for p in dp if txt(p)==r['text'])
    orig=sp[r['source']]
    assert pprop(p)==pprop(orig)
    actual=rprop(p);expected=rprop(orig)
    if shape(actual)!=shape(expected):
        assert r['text'].startswith('현재 기준 모델은')
        for x in list(actual):
            assert E.QName(x).localname in ['b','bCs']
        assert expected is None
        bold_count+=1
assert bold_count==2
alltext=txt(dx)
for term in ['·','YOLO26','YOLO11m','Mosaic','COCO','증류','사람 미탐','학습 조건','warmup','두 모델']:
    assert term not in alltext,term
assert len(audit['added_images'])==6
for i in range(1,6):
    assert d[f'word/media/followup_{i}.png']==att[f'word/media/image{i}.png']
for drawing in dx.findall('.//wp:inline',NS):
    assert drawing.find('.//a:srcRect',NS) is None
    assert drawing.find('wp:extent',NS).get('cx')=='5577840'
    p=drawing.getparent()
    while p.tag!='{'+NS['w']+'}p':p=p.getparent()
    assert p.find('w:pPr/w:jc',NS).get('{'+NS['w']+'}val')=='center'
for p in dp:
    if txt(p).startswith(('[표 ','[그림 ')):assert p.getnext().tag=='{'+NS['w']+'}tbl'
tables=audit['tables'];domains=['aihub','addverb','loco'];names=['AI-Hub','Addverb','LOCO'];classes=['AMR','cart','forklift','palletjack','person']
def get(p):return json.loads((ROOT/p).read_text(encoding='utf-8'))
f=lambda n:f'{n:.4f}'
base=get('runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/fair_summary.json')['test']
for i,(domain,name) in enumerate(zip(domains,names),1):
    assert tables[9]['rows'][i]==[name]+[f(base[domain]['overall'][k]) for k in ['precision','recall','map50']]
    assert tables[10]['rows'][i]==[name]+[f(base[domain]['classes'][c]['map50']) if c in base[domain]['classes'] else '-' for c in classes]
ov=get('reports/pt_openvino_int8_cpu_v2/accuracy/summary.json')['results']
for i,(domain,name) in enumerate(zip(domains,names)):
    for j,(key,label) in enumerate([('pt_cpu','PT'),('ov_int8_cpu','INT8')]):
        result=ov[key]['domains'][domain]
        assert tables[5]['rows'][1+i*2+j][:5]==[name,label]+[f(result[k]) for k in ['precision','recall','map50']]
        byname={v['name']:v for v in result['classes'].values()}
        assert tables[6]['rows'][1+i*2+j]==[name+' '+label]+[f(byname[c]['ap50']) if c in byname else '-' for c in classes]
pdf=PdfReader(B/'v03_qa_3/report.pdf');texts=[p.extract_text() for p in pdf.pages]
assert len(pdf.pages)==12
assert all(len(t)>150 for t in texts)
assert all(f'- {i+1} -' in t for i,t in enumerate(texts))
assert '7. 결론' in texts[-1]
report={'pages':12,'removed_experiment_topics':True,'middle_dots_remaining':0,'attachment_images_byte_identical':5,'uniform_uncropped_images':6,'preserved_original_package_parts':len(s)-2,'paragraph_formats_verified':len(audit['paragraph_roles']),'numeric_tables_match_raw_records':True,'reference_unchanged':True,'output_sha256':hashlib.sha256(out.read_bytes()).hexdigest()}
(B/'final_audit_v03.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
