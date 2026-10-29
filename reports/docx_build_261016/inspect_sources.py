from pathlib import Path
import hashlib
import json
from zipfile import ZipFile
from lxml import etree
from docx import Document
from pypdf import PdfReader
import pypdfium2 as pdfium

BASE = Path(__file__).resolve().parent
BASE.mkdir(parents=True, exist_ok=True)
DOCX = Path('C:/Users/RND-001/Documents/[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.1.docx')
PDF = Path('C:/Users/RND-001/Downloads/[261015] AMR_객체인식_프로그램_산출물_v2.pdf')
NS = {'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
doc = Document(DOCX)
lines=[]
for i, element in enumerate(doc.element.body):
    tag = etree.QName(element).localname
    txt = '|'.join(element.xpath('.//w:t/text()'))
    lines.append(f'{i:03d} [{tag}] {txt}')
(BASE/'source_docx_text.txt').write_text('\n'.join(lines),encoding='utf-8')
evidence={'reference':str(DOCX),'sha256':hashlib.sha256(DOCX.read_bytes()).hexdigest(),'sections':[], 'paragraphs':[], 'tables':[], 'parts':[]}
for s in doc.sections:
    evidence['sections'].append(s._sectPr.xml)
for i,p in enumerate(doc.paragraphs):
    evidence['paragraphs'].append({'index':i,'text':p.text,'style':p.style.name,'xml':p._p.xml})
for i,t in enumerate(doc.tables):
    evidence['tables'].append({'index':i,'rows':len(t.rows),'cols':len(t.columns),'texts':[[c.text for c in r.cells] for r in t.rows], 'xml':t._tbl.xml})
with ZipFile(DOCX) as z:
    for name in z.namelist():
        data=z.read(name)
        evidence['parts'].append({'name':name,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
    evidence['fields']=etree.fromstring(z.read('word/document.xml')).xpath('//w:instrText/text()',namespaces=NS)
(BASE/'template_evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
reader=PdfReader(PDF)
(BASE/'interim_pdf_text.txt').write_text('\n\n'.join(f'PAGE {i+1}\n'+p.extract_text() for i,p in enumerate(reader.pages)),encoding='utf-8')
render=BASE/'interim_render';render.mkdir(exist_ok=True)
pdf=pdfium.PdfDocument(PDF)
for i,p in enumerate(pdf):
    p.render(scale=1.5).to_pil().save(render/f'page-{i+1}.png')
print(json.dumps({'docx_paragraphs':len(doc.paragraphs),'tables':[(i,len(t.rows),len(t.columns)) for i,t in enumerate(doc.tables)],'sections':len(doc.sections),'pdf_pages':len(reader.pages),'fields':evidence['fields']},ensure_ascii=False))
