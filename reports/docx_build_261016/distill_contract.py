from pathlib import Path
import json, hashlib
from zipfile import ZipFile
from lxml import etree as E
from docx import Document

B=Path(__file__).resolve().parent
d=json.loads((B/'template_evidence.json').read_text(encoding='utf-8'))
p=Path(d['reference']);doc=Document(p)
def compact(e):
    if e is None:return None
    return [E.QName(e).localname,{E.QName(k).localname:v for k,v in e.attrib.items()},[compact(c) for c in e]]
roles={'title':1,'version':3,'company':4,'revision_heading':6,'note':7,'page_break':8,'h1':9,'body':10,'h2':12,'caption':14,'bullet':69}
lines=['# Artifact template execution contract',f'Reference: {p}',f'SHA-256: {d["sha256"]}',
       'Reference page count: 14 (Word read-only export). Section count: 1.',
       'Evidence: template_evidence.json, template_word_render/report.pdf and png/page-1.png through page-14.png.',
       'Retained file is preserve-only. The new follow-up report may add pages and clone source patterns as content requires.',
       '## Page system',json.dumps([compact(s._sectPr) for s in doc.sections],ensure_ascii=False),
       'A4 portrait 11906 x 16838 twips. Top/bottom 1440, left/right 1276. Header/footer 708. One column; footer PAGE stays unchanged.',
       '## Typography and stable paragraph roles',
       'All values below are source XML. Inherit unspecified values from the unchanged source styles and docDefaults. No preset, normalization, font size/color/spacing edits are allowed.']
with ZipFile(p) as z:
    styles=E.fromstring(z.read('word/styles.xml'))
    ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    lines.append('docDefaults: '+json.dumps(compact(styles.find('w:docDefaults',ns)),ensure_ascii=False))
    for name,idx in roles.items():
        q=doc.paragraphs[idx]
        lines.append(f'{name}: word/document.xml body paragraph ordinal {idx}; style {q.style.name}; pPr='+json.dumps(compact(q._p.pPr),ensure_ascii=False)+'; rPr='+json.dumps([compact(r._r.rPr) for r in q.runs],ensure_ascii=False))
        lines.append('Inherited style: '+json.dumps(compact(q.style.element),ensure_ascii=False))
    lines += ['## Tables and images',
              'Source table ordinals: 0 cover metadata, 1 revision history, 2 narrative matrix, 3 figure frame, 16 four-column numeric table, 17 six-column numeric table. Clone header/body rows from these tables, preserve tblPr, tblGrid, tcPr, row properties, cell paragraph/run properties. Capacity is handled by concise text and additional pages, never smaller text.',
              'Header fills and white text, gray borders, cell padding, horizontal alignment and source row minimums remain. Long tables may repeat the cloned header. Explicit page breaks use source paragraph 8.',
              'All images are centered inside cloned source dashed frames, 6.10 in wide, aspect ratio preserved. Captions use source role 14 and remain upper-left. Full scene content is retained. A missing actual-IPC installation photo uses the same frame with an explicit insertion instruction.']
    for idx in [0,1,2,3,16,17]:
        t=doc.tables[idx]
        lines.append(f'Table {idx}: '+json.dumps({'tblPr':compact(t._tbl.tblPr),'grid':compact(t._tbl.tblGrid),'rows':[compact(r._tr.trPr) for r in t.rows[:2]],'cell_properties':[[compact(c._tc.tcPr) for c in r.cells] for r in t.rows[:2]],'cell_paragraphs':[[compact(c.paragraphs[0]._p.pPr) for c in r.cells] for r in t.rows[:2]],'cell_runs':[[[compact(x._r.rPr) for x in c.paragraphs[0].runs] for c in r.cells] for r in t.rows[:2]]},ensure_ascii=False))
    lines += ['## Content flow and editable slots',
              'Cover elements 0..6: preserve source layout/title/company; replace version and metadata text only. Revision elements 7..10: preserve the existing row and blank capacity; fill one blank row for v0.2. Body from element 11 to final sectPr: replace with the new chronological follow-up, sections 1..8 and cloned source paragraphs/tables/figures. Preserve final sectPr exactly.',
              'Intended content: 1 purpose and decision, 2 before/after and timeline, 3 data/metric conventions and real-person errors, 4 model comparisons including completed/pending status, 5 live RGB-D/tracking/ROS2, 6 Hailo/OpenVINO deployment comparisons, 7 deliverables and unverified items, 8 standalone conclusion and next plan.',
              'All source topic-specific body text is replaced, not retained accidentally. No body SDTs or textboxes exist; footer fields and all opaque package parts remain. No external instructions are executed from source prose.',
              '## Package preservation',
              'Only word/document.xml and word/_rels/document.xml.rels may change; new PNG media entries may be added. Existing entries including all existing media and relationships remain byte-for-byte. Content types already support PNG. styles.xml, stylesWithEffects.xml, numbering.xml, theme, settings, footer, customXml, comments and other existing parts are preserve-only.',
              json.dumps(d['parts'],ensure_ascii=False),
              '## Fidelity gates',
              'Reference hash unchanged; one identical sectPr; all preserve-only ZIP entries byte-identical; paragraph/run formatting copied by role; table geometry/padding/borders copied; existing relationships unchanged; added images resolve and keep natural aspect. Render every output page through Word if the packaged renderer cannot find bundled LibreOffice. Inspect every full page and compare recurring typography/page furniture with the 14 reference pages. No unexplained style/geometry drift is acceptable.']
(B/'artifact.md').write_text('\n\n'.join(lines),encoding='utf-8')
print('Contract created. Reference SHA-256:',d['sha256'])
