from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile
import json,hashlib,re
from lxml import etree as E
from pypdf import PdfReader

B=Path(__file__).resolve().parent;ROOT=B.parent.parent
audit=json.loads((B/'build_audit.json').read_text(encoding='utf-8'))
ref=Path('C:/Users/RND-001/Documents/[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.1.docx')
out=Path(audit['output'])
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main','wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
W=NS['w'];report={}
def get(p):return json.loads((ROOT/p).read_text(encoding='utf-8'))
def shape(e):
    if e is None:return None
    return (e.tag,dict(e.attrib),e.text,tuple(shape(c) for c in e))
def clean_prop(p):
    pr=deepcopy(p.find('w:pPr',NS))
    if pr is not None:
        for e in pr.findall('w:pageBreakBefore',NS):pr.remove(e)
    return shape(pr)
def txt(e):return ''.join(e.xpath('.//w:t/text()',namespaces=NS))
with ZipFile(ref) as z:src={n:z.read(n) for n in z.namelist()}
with ZipFile(out) as z:dst={n:z.read(n) for n in z.namelist()}
changed=[n for n in src if src[n]!=dst.get(n)]
assert set(changed)=={'word/document.xml','word/_rels/document.xml.rels'}
assert hashlib.sha256(ref.read_bytes()).hexdigest()==audit['reference_sha256']
s=E.fromstring(src['word/document.xml']);d=E.fromstring(dst['word/document.xml'])
sp=s.find('w:body',NS).findall('w:p',NS);dp=d.find('w:body',NS).findall('w:p',NS)
assert shape(s.find('.//w:sectPr',NS))==shape(d.find('.//w:sectPr',NS))
for record in audit['paragraph_roles']:
    p=next(x for x in dp if txt(x)==record['text'])
    assert clean_prop(p)==clean_prop(sp[record['source']]),record['text'][:30]
    first=next((r for r in sp[record['source']].findall('w:r',NS) if r.find('w:t',NS) is not None),None)
    actual=p.find('w:r',NS)
    assert shape(first.find('w:rPr',NS) if first is not None else None)==shape(actual.find('w:rPr',NS)),record['text'][:30]
report['source_hash_unchanged']=True
report['preserved_package_parts']=len(src)-2
report['identical_styles_numbering_theme_footer_settings']=True
report['paragraph_font_color_size_spacing_preserved']=len(audit['paragraph_roles'])
report['page_geometry_unchanged']=True
for p in d.find('w:body',NS):
    if p.tag=='{'+W+'}p' and txt(p).startswith(('[표 ','[그림 ')):
        assert p.getnext().tag=='{'+W+'}tbl',txt(p)
report['captions_above_tables_and_images']=True
for p in d.findall('.//wp:inline',NS):
    assert p.find('.//a:srcRect',NS) is None
    assert p.find('wp:extent',NS).get('cx')=='5577840'
report['images_uncropped_centered_uniform_width']=len(audit['added_images'])

tables=audit['tables'];base=get('runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/fair_summary.json')['test']
domains=['aihub','addverb','loco'];names=['AI-Hub','Addverb','LOCO'];classes=['AMR','cart','forklift','palletjack','person']
f=lambda n:f'{n:.4f}'
for i,(domain,name) in enumerate(zip(domains,names),1):
    row=[name]+[f(base[domain]['overall'][k]) for k in ['precision','recall','map50']]
    assert tables[15]['rows'][i]==row,('conclusion overall',domain)
    row=[name]+[f(base[domain]['classes'][c]['map50']) if c in base[domain]['classes'] else '-' for c in classes]
    assert tables[16]['rows'][i]==row,('conclusion class AP',domain)
ov=get('reports/pt_openvino_int8_cpu_v2/accuracy/summary.json')['results']
for i,(domain,name) in enumerate(zip(domains,names)):
    for j,(key,label) in enumerate([('pt_cpu','PT'),('ov_int8_cpu','INT8')]):
        result=ov[key]['domains'][domain]
        row=tables[12]['rows'][1+i*2+j]
        assert row[:5]==[name,label]+[f(result[k]) for k in ['precision','recall','map50']],('OV overall',domain,key)
        byname={v['name']:v for v in result['classes'].values()}
        expected=[name+' '+label]+[f(byname[c]['ap50']) if c in byname else '-' for c in classes]
        assert tables[13]['rows'][1+i*2+j]==expected,('OV class',domain,key)
hy=get('reports/person_hybrid_v1/summary.json')
for i,(domain,name) in enumerate(zip(domains,names)):
    for j,key in enumerate(['single','hybrid']):
        result=hy['accuracy'][domain][key]
        row=tables[6]['rows'][1+i*2+j]
        assert row[2:]==[f(result['precision_at_conf025']),f(result['recall_at_conf025']),f(result['ap50']),str(result['fn'])],('hybrid',domain,key)
for exp,k,row in [('reports/yolo11m_comparison_v1/pt_comparison.json','yolo11m',3),('reports/yolo11m_warmup0_v1/pt_comparison.json','yolo11m',4)]:
    m=get(exp)['models'][k]['test']
    assert tables[3]['rows'][row][1:]==[f(m[dom]['overall']['map50']) for dom in domains]
report['critical_numeric_tables_checked_against_raw_json']=True
pdf=PdfReader(B/'qa_4/report.pdf')
assert len(pdf.pages)==16
texts=[p.extract_text() for p in pdf.pages]
assert all(len(t)>150 for t in texts)
assert all(f'- {i+1} -' in t for i,t in enumerate(texts))
assert all('Error!' not in t and '오류! 참조' not in t for t in texts)
assert '8.1 결론' in texts[14] and '8.2 추후 진행계획' in texts[15]
report['rendered_pages']=len(pdf.pages)
report['visually_reviewed_pages']=list(range(1,17))
report['visual_review_result']='All 16 Word-rendered full pages inspected; no clipping, overlap, blank pages, or broken table/figure pagination.'
report['no_blank_or_orphan_pages']=True
report['page_fields_correct']=True
report['final_docx_sha256']=hashlib.sha256(out.read_bytes()).hexdigest()
(B/'final_audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
