from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Iterable

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches
from docx.table import Table


ROOT = Path(r"C:\Users\RND-001\prj\amr_detection")
REFERENCE = Path(r"C:\Users\RND-001\Documents\[260921]AMR_HW_IPC_AI_PC_개발환경_구성_보고서_v0.3.docx")
OUT = ROOT / "reports" / "[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.4.docx"
FIG = ROOT / "reports" / "docx_build_260930" / "figures"


def first_run_with_text(paragraph):
    for run in paragraph.runs:
        if run.text or run._r.rPr is not None:
            return run
    return paragraph.runs[0] if paragraph.runs else None


def replace_paragraph_text(paragraph, text: str) -> None:
    source = first_run_with_text(paragraph)
    source_rpr = deepcopy(source._r.rPr) if source is not None and source._r.rPr is not None else None
    for child in list(paragraph._p):
        if child.tag != qn("w:pPr"):
            paragraph._p.remove(child)
    run = paragraph.add_run(text)
    if source_rpr is not None:
        run._r.insert(0, source_rpr)


def replace_cell_text(cell, text: str) -> None:
    p = cell.paragraphs[0]
    source = first_run_with_text(p)
    source_rpr = deepcopy(source._r.rPr) if source is not None and source._r.rPr is not None else None
    for child in list(p._p):
        if child.tag != qn("w:pPr"):
            p._p.remove(child)
    run = p.add_run(text)
    if source_rpr is not None:
        run._r.insert(0, source_rpr)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def copy_paragraph_format(target, source) -> None:
    if source._p.pPr is not None:
        if target._p.pPr is not None:
            target._p.remove(target._p.pPr)
        target._p.insert(0, deepcopy(source._p.pPr))


def add_like(doc: Document, source, text: str):
    p = doc.add_paragraph(style=source.style)
    copy_paragraph_format(p, source)
    r = p.add_run(text)
    src_run = first_run_with_text(source)
    if src_run is not None and src_run._r.rPr is not None:
        r._r.insert(0, deepcopy(src_run._r.rPr))
    return p


def add_page_break(doc: Document) -> None:
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)


def add_table_from_template(
    doc: Document, template: Table, rows: Iterable[Iterable[str]], bold_rows: Iterable[int] = (), keep_together: bool = False
) -> Table:
    rows = [list(r) for r in rows]
    if not rows:
        raise ValueError("table requires at least one row")
    template_xml = deepcopy(template._tbl)
    template_rows = list(template_xml.tr_lst)
    header_row = deepcopy(template_rows[0])
    body_row = deepcopy(template_rows[1] if len(template_rows) > 1 else template_rows[0])
    for tr in list(template_xml.tr_lst):
        template_xml.remove(tr)
    template_xml.append(header_row)
    for _ in range(1, len(rows)):
        template_xml.append(deepcopy(body_row))
    doc._body._element.insert(-1, template_xml)
    table = Table(template_xml, doc._body)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r_idx, values in enumerate(rows):
        tr_pr = table.rows[r_idx]._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            tr_pr.append(OxmlElement("w:cantSplit"))
        if len(values) != len(table.rows[r_idx].cells):
            raise ValueError(f"row {r_idx} has {len(values)} values, expected {len(table.rows[r_idx].cells)}")
        for c_idx, value in enumerate(values):
            replace_cell_text(table.rows[r_idx].cells[c_idx], str(value))
    for r_idx in bold_rows:
        for cell in table.rows[r_idx].cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.bold = True
    if keep_together:
        for row in table.rows[:-1]:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = True
    return table


def add_figure(doc: Document, template: Table, path: Path, width=Inches(6.10)) -> Table:
    tbl_xml = deepcopy(template._tbl)
    doc._body._element.insert(-1, tbl_xml)
    table = Table(tbl_xml, doc._body)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    p = cell.paragraphs[0]
    for child in list(p._p):
        if child.tag != qn("w:pPr"):
            p._p.remove(child)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=width)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    return table


def add_heading1(doc, ex, text):
    return add_like(doc, ex, text)


def add_heading2(doc, ex, text):
    return add_like(doc, ex, text)


def add_body(doc, ex, text):
    return add_like(doc, ex, text)


def add_bullet(doc, ex, text):
    return add_like(doc, ex, text)


def add_caption(doc, ex, text):
    paragraph = add_like(doc, ex, text)
    paragraph.paragraph_format.keep_with_next = True
    return paragraph


def add_note(doc, ex, text):
    return add_like(doc, ex, text)


def set_update_fields(doc: Document) -> None:
    settings = doc.settings._element
    existing = settings.find(qn("w:updateFields"))
    if existing is None:
        existing = OxmlElement("w:updateFields")
        settings.append(existing)
    existing.set(qn("w:val"), "true")


def main() -> None:
    doc = Document(str(REFERENCE))

    # Capture visual patterns before removing the old topic-specific body.
    ex_h1 = doc.paragraphs[9]
    ex_h2 = doc.paragraphs[12]
    ex_body = doc.paragraphs[10]
    ex_bullet = doc.paragraphs[59]
    ex_caption = doc.paragraphs[17]
    ex_note = doc.paragraphs[66]
    ex_emphasis = doc.paragraphs[14]
    table_meta = doc.tables[0]
    table_revision = doc.tables[1]
    table_4col = doc.tables[2]
    table_3col = doc.tables[4]
    table_figure = doc.tables[3]

    # Cover and revision history text only; all source formatting remains.
    replace_paragraph_text(doc.paragraphs[1], "AMR 객체탐지 AI 모델 개발 보고서")
    replace_paragraph_text(doc.paragraphs[2], "데이터 감사·합성 데이터·실제 매체 검증")
    replace_paragraph_text(doc.paragraphs[3], "Version 0.4")
    replace_paragraph_text(doc.paragraphs[4], "하나AI (HANA AI)")

    cover_values = [
        ("문서명", "AMR 객체탐지 AI 모델 개발 보고서"),
        ("버전", "v0.4 (검토본)"),
        ("문서 상태", "검토 요청 / 확정 전"),
        ("작성일", "2026-09-30"),
        ("관련 산출물", "PROJECT_PLAN.md, reports/project_report.md, 모델 가중치, 실제 매체 시험 결과"),
    ]
    for row, values in zip(table_meta.rows, cover_values):
        replace_cell_text(row.cells[0], values[0])
        replace_cell_text(row.cells[1], values[1])

    revision_values = [
        ["버전", "개정일", "작성자", "주요 변경 내용"],
        ["v0.1", "2026-09-30", "하나AI", "데이터 감사·학습·합성 데이터·실제 매체 검증 과정 최초 정리"],
        ["v0.2", "2026-09-30", "하나AI", "최신 학습·타 연구·단일 데이터셋 비교 추가, 촬영 환경 그림 개선"],
        ["v0.3", "2026-09-30", "하나AI", "LOCO 연구 비교·mAP@50 통일, 최신 학습 4.3 통합"],
        ["v0.4", "2026-09-30", "하나AI", "데이터 재구성·합성 생성 통합, 학습 단계·그림 설명 개선"],
    ]
    for r_idx, values in enumerate(revision_values):
        for c_idx, value in enumerate(values):
            replace_cell_text(table_revision.rows[r_idx].cells[c_idx], value)

    # Keep cover, revision page and the body-start page break. Remove the old report body.
    blocks = list(doc.iter_inner_content())
    for block in blocks[11:]:
        block._element.getparent().remove(block._element)

    # 1. Purpose
    add_heading1(doc, ex_h1, "1. 문서 목적")
    add_body(
        doc,
        ex_body,
        "본 문서는 산업용 자율주행로봇(AMR)의 카메라 영상에서 사람과 운반 장비를 찾는 객체탐지 기술의 개발 과정을 정리한다. 객체탐지는 영상 속 물체의 위치를 사각형으로 표시하고 종류를 구분하는 AI 기능이다. 2026년 9월 9일부터 9월 30일까지 데이터 점검, 라벨 정제, 모델 학습, 합성 데이터 생성, 사진·영상 시험을 수행했다.",
    )
    add_like(
        doc,
        ex_emphasis,
        "현재 결론은 실사와 합성 데이터를 같은 학습 과정에 섞은 YOLO11s 640 모델이 세 데이터셋에서 가장 균형적인 후보라는 것이다. 다만 실제 AMR 카메라와 목표 AI PC에서의 속도·정확도 검증 전에는 양산 모델로 확정하지 않는다.",
    )

    # 2. Scope and process
    add_heading1(doc, ex_h1, "2. 개발 범위 및 추진 과정")
    add_heading2(doc, ex_h2, "2.1 탐지 대상과 적용 범위")
    add_body(
        doc,
        ex_body,
        "최종 탐지 대상은 AMR, cart, forklift, palletjack, person의 5개 클래스다. 클래스는 AI가 영상에서 구분하는 물체 종류를 뜻한다. 세 공개 실사 데이터셋을 같은 5개 이름으로 재구성하고, 부족한 장면은 합성 데이터로 보완해 각 촬영 환경에서 탐지 성능을 확인했다.",
    )
    add_caption(doc, ex_caption, "[표 2-1] 개발 단계별 입력과 확인 결과")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["단계", "입력", "수행 작업", "확인 결과"],
            ["데이터 준비", "3개 실사 데이터셋", "라벨 확인·5종 통일", "학습·평가용 정제본"],
            ["장면 보강", "실사에서 부족한 상황", "합성 장면 생성", "품질 확인한 합성 데이터"],
            ["모델 학습", "정제 실사와 합성", "조건별 학습", "고정 Test 성능 비교"],
            ["기능 확인", "창고 사진·영상", "예측 결과 저장", "정성 결과와 JSON"],
        ],
    )
    add_heading2(doc, ex_h2, "2.2 전체 개발 흐름")
    add_caption(doc, ex_caption, "[그림 2-1] AMR 객체탐지 모델 개발 흐름")
    add_figure(doc, table_figure, FIG / "workflow.png")
    add_body(doc, ex_body, "그림의 1~6번은 실제 작업 순서다. 원본 확인과 클래스 재구성 후 평가 이미지를 분리했고, 합성 장면을 만든 다음 학습 구성별 모델을 비교했다. 마지막으로 독립 Test와 실제 사진에서 결과를 확인했다.")

    # 3. Data
    add_heading1(doc, ex_h1, "3. 데이터 구축 및 품질 관리")
    add_heading2(doc, ex_h2, "3.1 원천 데이터 감사")
    add_body(
        doc,
        ex_body,
        "LOCO, Addverb Warehouse, AI-Hub 로봇 관점 주행 영상의 이미지와 라벨을 실제 파일 기준으로 다시 계산했다. 라벨은 영상에서 물체의 종류와 위치를 표시한 정답 정보이며, bbox는 물체를 둘러싼 사각형 경계 상자다. 선언 파일과 실제 폴더가 다른 문제, 라벨 없는 이미지, 중복 파일, 잘못된 좌표를 함께 확인했다.",
    )
    add_caption(doc, ex_caption, "[표 3-1] 원천 데이터 감사 결과")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["데이터셋", "이미지", "원본 bbox", "주요 역할과 확인 사항"],
            ["LOCO", "5,593장", "151,428개", "물류 장비·적재물 중심, 공식 분할 없음"],
            ["Addverb", "21,392장", "50,636개", "AMR·사람 포함, 원본 경로 오류와 중복 확인"],
            ["AI-Hub", "32,420장", "161,491개", "4K 로봇 시점, 시퀀스별 class ID 차이 확인"],
        ],
    )
    add_caption(doc, ex_caption, "[그림 3-1] 실사 3종과 합성 데이터의 대표 장면")
    add_figure(doc, table_figure, FIG / "dataset_samples.png")

    add_heading2(doc, ex_h2, "3.2 데이터셋별 클래스 재구성과 반자동 라벨링")
    add_body(
        doc,
        ex_body,
        "원본 클래스가 서로 달라 같은 물체를 같은 이름으로 맞추는 분류체계 통합이 필요했다. LOCO 원본 5종(small_load_carrier, forklift, pallet, stillage, pallet_truck)에서는 forklift와 pallet_truck을 각각 forklift·palletjack으로 옮겼다. Addverb 원본 7종(AMR, cart, forklift, ladder, pallet, palletjack, person)에서는 필요한 5종을 유지하고 ladder·pallet을 제외했다. AI-Hub 원본 4종(door, fixed object, moving object, person)에서는 person만 직접 보존했다. fixed/moving object는 여러 물체를 섞어 표시하므로 이름만 보고 지게차나 카트로 바꾸지 않았다.",
    )
    add_caption(doc, ex_caption, "[표 3-2] 최종 5개 탐지 클래스")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["클래스", "설명", "원본 라벨 출처", "검수로 추가한 출처"],
            ["AMR", "자율주행 운반 로봇", "Addverb", "해당 없음"],
            ["cart", "운반 카트", "Addverb", "LOCO·AI-Hub"],
            ["forklift", "지게차", "LOCO·Addverb", "AI-Hub"],
            ["palletjack", "팔레트 운반기", "LOCO·Addverb", "AI-Hub"],
            ["person", "작업자", "Addverb·AI-Hub", "LOCO"],
        ],
    )
    paragraph = add_body(
        doc,
        ex_body,
        "반자동 라벨링은 기존 라벨과 모델 예측으로 박스 후보를 만들고, 사람이 화면을 보며 추가·삭제·종류 수정을 하는 방식이다. CVAT는 그 검수 도구다. LOCO에서는 원본 장비 라벨을 변환한 뒤 빠진 cart·person 후보를 생성·검수했다. AI-Hub에서는 넓은 의미의 fixed/moving 라벨을 자동 변환하지 않고 장비별 후보를 사람 검수로 확정했다. Addverb는 원본 7종 중 5종의 이름을 유지하되 중복과 촬영 묶음을 정리했고, 오류 중심 300장도 추가 검수했다. 후보는 검수 전 학습 정답으로 사용하지 않았다.",
    )
    paragraph.paragraph_format.keep_together = True

    add_heading2(doc, ex_h2, "3.3 합성 데이터 생성과 품질 확인")
    add_body(
        doc,
        ex_body,
        "합성 데이터는 3차원 시뮬레이터에서 만든 학습용 이미지와 물체 위치 라벨이다. NVIDIA Isaac Sim에서 AMR·운반 장비가 놓인 창고를 만들고 조명, 거리, 가림 정도를 바꿔 촬영했다. 생성 뒤 이미지와 라벨의 연결, 박스 좌표, 정확 중복, 지나치게 작은 물체를 검사하고 여러 장을 한눈에 보는 모음 그림으로 사람이 확인했다. 그림 3-1 오른쪽 아래가 원본 화면 전체를 보존한 합성 장면이다.",
    )
    add_caption(doc, ex_caption, "[표 3-3] 합성 데이터 생성·채택 결과")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["생성 단계", "생성량", "품질 확인", "학습 반영"],
            ["기본 v1", "5,000장", "4,860장 채택", "실사 동시 혼합에 사용"],
            ["Hard v2", "3,300장", "저조도·가림·소형 대상", "난이도 보강 후보"],
            ["Ultra v8", "4,400장", "2,004장 채택, 중복 0건", "최신 추가 학습에 사용"],
        ],
    )
    add_body(doc, ex_body, "Ultra v8 채택본은 학습용 1,564장과 생성 품질 확인용 440장으로 관리했다. 후자는 독립 실사 Validation·Test가 아니다. 합성 데이터를 모델에 어떻게 넣었고 성능이 어떻게 달라졌는지는 4.3절에서 비교한다.")

    add_heading2(doc, ex_h2, "3.4 촬영 묶음별 학습·평가 분리")
    add_body(doc, ex_body, "연속 프레임이 학습과 시험에 함께 들어가면 점수가 높게 보일 수 있다. LOCO는 19개 촬영 세션으로 묶어 Train 4,407장, Validation 458장, Test 429장으로 나누고 미검수 299장은 보류했다. Addverb도 같은 카메라·시간대의 이미지를 그룹으로 재분할하고 중복 285장을 제거했다. AI-Hub는 로봇 주행 시퀀스 단위로 사람 검수 이미지를 분리했다. 세 데이터셋 모두 평가 이미지를 학습 목록에서 제외하고, 같은 원본·촬영 묶음의 교차 포함 여부를 확인했다.")

    # 4. Models
    add_heading1(doc, ex_h1, "4. 모델 학습 및 비교 결과")
    add_heading2(doc, ex_h2, "4.1 평가 지표와 기준선")
    add_body(
        doc,
        ex_body,
        "Fine-tuning은 일반 영상으로 먼저 학습한 모델을 창고 데이터에 추가 학습하는 과정이다. Precision(정밀도)은 모델이 찾았다고 표시한 물체 중 실제 정답의 비율이고, Recall(재현율)은 실제 물체 중 모델이 찾아낸 비율이다. 오탐이 많으면 Precision이, 놓친 물체가 많으면 Recall이 낮아진다. 모델 성능 표는 혼동을 줄이기 위해 mAP@50만 사용한다. 이는 예측 박스와 정답 박스의 겹침이 50% 이상일 때 클래스별 정확도와 재현율을 함께 고려해 평균한 값이다. 서로 다른 데이터셋의 점수는 클래스와 시험 이미지가 같을 때만 직접 비교할 수 있다.",
    )
    add_caption(doc, ex_caption, "[표 4-1] Addverb 단일 데이터셋 초기 모델 비교")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["모델", "학습 방식", "mAP@50", "추론시간 / 판단"],
            ["YOLO11n", "Addverb 미세조정", "0.5647", "0.97 ms/장 / 초기 기준"],
            ["YOLO11s", "Addverb 미세조정", "0.5890", "1.97 ms/장 / 이후 실험 모델"],
        ],
    )
    add_body(doc, ex_body, "이 초기 학습은 클래스 통합 전으로, Addverb 원본 7종(AMR, cart, forklift, ladder, pallet, palletjack, person)과 촬영 그룹별 Train 15,790장·Validation 2,069장·Test 1,992장을 사용했다. YOLO11s의 Test mAP@50은 0.5890으로 YOLO11n보다 0.0243 높았다. 이미지당 추론시간은 1.97 ms로 더 길었으므로 이후 실험은 정확도와 속도를 함께 확인할 YOLO11s로 진행했다.")

    add_heading2(doc, ex_h2, "4.2 단일 데이터셋과 통합 학습 비교")
    add_body(
        doc,
        ex_body,
        "이 절도 최종 5클래스 통합 이전의 초기 실험이다. Addverb 단독은 원본 7종의 Train을, LOCO 단독은 원본 5종의 Train 3,561장을 사용했다. 통합 학습에는 Addverb 학습 목록 16,696회 노출과 LOCO 선별 1,000장 또는 사용 가능 3,531장을 더했다. 두 데이터셋의 클래스 이름을 비교용으로 맞췄지만 최종 5클래스와 구성은 다르다. 표 4-2와 그림 4-1은 각 평가셋 안에서 단독 학습과 통합 학습의 차이만 보여준다.",
    )
    add_caption(doc, ex_caption, "[표 4-2] 과거 단일 데이터셋 학습과 통합 학습의 차이")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["평가셋", "한 데이터셋만 학습", "두 데이터셋 함께 학습", "mAP@50 차이"],
            ["Addverb 고정 Test", "Addverb만 0.6296", "Addverb+LOCO 1,000장 0.6587", "+0.0291"],
            ["LOCO 그룹 Test", "LOCO만 0.5507", "Addverb+LOCO 3,531장 0.5913", "+0.0406"],
        ],
    )
    add_body(
        doc,
        ex_body,
        "두 평가셋의 최고 점수는 통합 학습에서 나왔지만, 각각 LOCO 1,000장과 3,531장을 더한 서로 다른 모델의 결과다. 최종 5클래스 모델의 성능과 직접 비교하지 않는다.",
    )
    add_caption(doc, ex_caption, "[그림 4-1] 초기 단일 데이터 학습과 두 데이터 통합 학습 비교")
    add_figure(doc, table_figure, FIG / "model_comparison.png")

    add_heading2(doc, ex_h2, "4.3 다중 데이터셋 및 합성 데이터 학습")
    add_body(
        doc,
        ex_body,
        "최종 5클래스 실사 Train은 세 데이터셋의 고유 21,251장(22,305회 노출, LOCO 4,407장 포함)이다. 실사 단독은 이 목록만, 합성 선행은 합성 후 실사, 동시 혼합은 실사와 합성 4,860장을 함께 학습했다. 각 모델은 세 실사 Validation 평균으로 시점을 고르고 AI-Hub 195장·Addverb 1,992장·LOCO 429장의 고정 Test에서 평가했다.",
    )
    add_caption(doc, ex_caption, "[표 4-3] 주요 학습 경로의 고정 Test mAP@50")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["학습 경로", "AI-Hub", "Addverb", "LOCO / 판단"],
            ["실사만 640", "0.6351", "0.6370", "0.7069 / 직접 기준선"],
            ["합성 선행학습 후 실사", "0.6152", "0.5503", "0.6632 / 전 도메인 하락"],
            ["실사+합성 동시 혼합", "0.6818", "0.6645", "0.7099 / 현재 기준 모델"],
            ["장면 균형", "0.6637", "0.6297", "0.7157 / 전체 교체 보류"],
            ["검수 300장", "0.6673", "0.6437", "0.6929 / 전체 교체 보류"],
            ["초고난도 +2,004장", "0.6579", "0.6621", "0.6763 / 전체 교체 보류"],
        ],
        bold_rows=(3,),
    )
    paragraph = add_body(
        doc,
        ex_body,
        "합성 데이터를 먼저 30회 학습한 뒤 실사만 다시 학습하는 경로는 세 시험셋에서 모두 하락했다. 반면 실사 22,305회 노출과 합성 4,860장을 한 과정에서 섞은 모델은 AI-Hub +0.0467, Addverb +0.0275, LOCO +0.0030으로 실사 기준선을 웃돌았다. 이 결과로 합성 데이터는 별도 선행학습보다 실사와 동시 혼합하는 방식을 채택했다.",
    )
    paragraph.paragraph_format.keep_together = True

    add_body(
        doc,
        ex_body,
        "장면 노출 균형 조정은 세 실사 장면의 학습 비율을 바꾼 실험이며, '검수 300장 반영'은 실사 Train에서 오류 후보를 사람 검수해 라벨을 교정한 구성이다. 초고난도 합성 추가 학습은 기존 Train 30,303회 노출에 Isaac Sim 이미지 2,004장을 더해 총 32,307회 노출로 구성했다. 이 모델도 COCO 초기 가중치에서 시작해 640 입력, 30 epoch(학습 목록을 한 번씩 사용하는 단위), batch 32, seed 42로 학습하고 세 실사 Validation 평균이 가장 높은 epoch 21 가중치를 선택했다.",
    )
    add_body(
        doc,
        ex_body,
        "초고난도 합성 추가 학습은 직전 장면 균형 모델보다 Addverb에서 mAP@50이 0.0324 개선됐지만 AI-Hub와 LOCO는 각각 0.0059, 0.0394 하락했다. 세 환경 평균은 직전 0.6697에서 0.6654로 낮아졌고, 현재 기준 모델의 0.6854보다도 0.0200 낮다. 따라서 표에서 굵게 표시한 실사+합성 동시 혼합 모델을 현재 기준으로 유지하고, 새 가중치는 별도 후보로 보관한다.",
    )

    add_heading2(doc, ex_h2, "4.4 LOCO 관련 연구와 성능 비교")
    add_body(
        doc,
        ex_body,
        "LOCO는 여러 물류 창고에서 촬영한 공개 객체탐지 데이터셋이다. 아래 연구들은 본 개발에도 사용한 LOCO의 물류 장비를 대상으로 평가했으므로 참고할 수 있다. subset은 촬영 창고별로 나눈 데이터 묶음이다. 모든 수치는 mAP@50이지만, 본 개발은 원본 팔레트·운반함 대신 AMR·사람 등을 포함한 이동 대상 5개를 평가하고 촬영 세션을 새로 분리했으므로 같은 시험의 순위로 해석하지 않는다.",
    )
    add_caption(doc, ex_caption, "[표 4-4] LOCO 관련 연구의 mAP@50 참고 비교")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["연구·모델", "평가 대상", "mAP@50", "평가 조건"],
            ["본 개발 YOLO11s 640", "LOCO 재구성 5클래스", "0.7099", "세션별 고정 Test; 3환경 평균 0.6854"],
            ["Mayershofer 등 YOLOv4-608", "LOCO 원본 5클래스", "0.4100", "창고 subset 1·4 평가"],
            ["Savas 등 YOLOv4", "LOCO 원본 5클래스", "0.6454", "subset 1 평가; 학습 약 78%"],
        ],
        bold_rows=(1,),
        keep_together=True,
    )
    add_note(doc, ex_note, "※ 출처: Mayershofer et al., 'LOCO: Logistics Objects in Context', ICMLA 2020, mediatum.ub.tum.de/doc/1578845/1578845.pdf; Savas·Hinckeldeyn, 'Critical Evaluation of LOCO dataset with Machine Learning', 2022, arXiv:2209.13499.")
    paragraph = add_body(
        doc,
        ex_body,
        "원 논문 0.4100, 재평가 0.6454, 본 개발 0.7099는 학습 비율·평가 분할·대상 클래스가 다르다. 동일한 라벨·시험셋으로 재평가하기 전에는 점수만으로 모델의 우열을 판단할 수 없다.",
    )
    paragraph.paragraph_format.keep_together = True

    add_heading2(doc, ex_h2, "4.5 입력 해상도와 운영 후보")
    add_caption(doc, ex_caption, "[표 4-5] 입력 해상도별 고정 Test mAP@50 비교")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["조건", "AI-Hub", "Addverb", "LOCO / 운영 판단"],
            ["640 학습·640 추론", "0.6818", "0.6645", "0.7099 / 현재 기준 모델"],
            ["640 학습·960 추론", "0.6576", "0.6981", "0.7093 / 일부 클래스 개선"],
            ["960 학습·960 추론", "0.6846", "0.6324", "0.7130 / 비용 증가, 교체 보류"],
        ],
        bold_rows=(1,),
    )
    add_note(doc, ex_note, "※ 960 학습은 물리 batch가 16으로 달라 해상도만 바꾼 완전한 통제 실험은 아니다. 목표 장치의 처리 속도와 메모리를 측정한 뒤 최종 해상도를 정한다.")

    # 5. Interpretation of the model results; synthetic creation is fully in chapter 3.
    add_heading1(doc, ex_h1, "5. 모델 결과 해석과 적용 판단")
    add_heading2(doc, ex_h2, "5.1 데이터 구성에 따른 차이")
    add_body(doc, ex_body, "초기 단일·통합 학습은 클래스 통합 이전의 효과 확인이며, 최종 후보 판단에는 5클래스로 다시 만든 세 실사 Test 결과를 사용한다. 같은 YOLO11s라도 학습 데이터의 출처와 비율을 바꾸면 환경별 점수가 달라졌다. 실사와 합성을 동시 혼합한 모델은 실사만 학습한 모델보다 세 환경에서 모두 높았지만, 장면 균형 조정·추가 검수·초고난도 합성 실험은 일부 환경에서 상승하고 다른 환경에서는 하락했다.")
    add_heading2(doc, ex_h2, "5.2 현재 후보를 유지하는 이유")
    add_body(doc, ex_body, "현재 기준 모델의 세 Test mAP@50 평균은 0.6854다. 이후 실험 가운데 LOCO 점수만 더 높은 구성도 있으나 세 환경을 함께 보면 기준 모델을 교체할 근거가 부족하다. 특히 동시 혼합 모델의 Addverb person 점수는 실사 단독보다 낮아, 평균만 보지 않고 사람 누락과 카트 오검출을 별도로 점검해야 한다. 합성 혼합은 학습 이미지 수와 계산량도 늘렸으므로 점수 상승을 합성 장면만의 효과로 단정하지 않는다.")

    # 6. Real media
    heading = add_heading1(doc, ex_h1, "6. 실제 사진 및 영상 기능 확인")
    heading.paragraph_format.keep_with_next = True
    heading = add_heading2(doc, ex_h2, "6.1 추론 도구 구성")
    heading.paragraph_format.keep_with_next = True
    paragraph = add_body(
        doc,
        ex_body,
        "사진 한 장, 영상 파일, 폴더를 입력하면 탐지 박스를 그린 결과와 프레임별 클래스·신뢰도·좌표를 JSON으로 저장하는 predict_real_media.py를 작성했다. 그림 6-1은 창고 사진에 적용한 기능 확인 예시다. 이 예시의 가중치는 실사 데이터로 30 epoch 학습한 YOLO11s 640으로, 4.3절의 현재 기준 혼합 모델과는 다르다. confidence 0.25는 표시할 예측의 최소 신뢰도, NMS IoU 0.7은 서로 겹친 중복 박스를 정리하는 설정이다.",
    )
    paragraph.paragraph_format.keep_together = True
    add_caption(doc, ex_caption, "[그림 6-1] 창고 사진 객체탐지 정성 결과")
    add_figure(doc, table_figure, FIG / "real_detection.png")
    add_body(doc, ex_body, "그림 6-1에서는 사진 속 사람과 운반 장비에 박스와 이름·신뢰도가 표시되는지 확인했다. 다른 창고 사진과 영상에서도 결과 이미지·영상 및 JSON 저장 동작을 확인했다. 이 매체에는 사람이 확정한 정답 박스가 없으므로 표시된 물체 수로 정확도를 계산하지 않았고, 사진·영상 시험을 현장 성능 검증으로 해석하지 않았다.")

    # 7. Current status
    add_page_break(doc)
    add_heading1(doc, ex_h1, "7. 현재 결과와 한계")
    add_heading2(doc, ex_h2, "7.1 완료한 작업")
    for item in [
        "세 실사 원천 데이터셋 59,405장과 363,555개 원본 박스를 감사하고 클래스·경로·중복 문제를 확인했다.",
        "LOCO·Addverb·AI-Hub의 서로 다른 원본 클래스를 5개 클래스로 재구성하고, 모델 후보를 사람 검수로 확정하는 반자동 라벨링을 적용했다.",
        "세 데이터셋 모두 촬영 묶음에 따라 학습·평가 이미지를 나누고, 평가 이미지는 학습에서 제외했다.",
        "클래스 통합 전의 단일·통합 학습과 통합 후의 실사·합성 학습을 구분해 고정 Test mAP@50으로 비교했다.",
        "Isaac Sim 합성 장면을 생성·품질 검사하고 초고난도 합성 2,004장 추가 학습까지 평가했다.",
        "현재 기준 YOLO11s 640 모델을 선정하고, 사진·영상의 탐지 표시 및 JSON 저장 기능을 확인했다.",
    ]:
        add_bullet(doc, ex_bullet, item)

    add_heading2(doc, ex_h2, "7.2 남은 한계와 위험")
    add_caption(doc, ex_caption, "[표 7-1] 현재 한계와 대응 방향")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["한계", "현재 근거", "영향", "대응"],
            ["현장 정답 부재", "실제 AMR 카메라 라벨 없음", "현장 정확도 미확인", "독립 현장 Test 구축"],
            ["클래스 기준", "작거나 가린 person 판정 차이", "검수 일관성 저하", "검수 지침·재감사"],
            ["환경별 편차", "학습 비율 변경 때 다른 Test 하락", "한 환경 점수로 선정 곤란", "환경별 결과와 반복 실험"],
            ["배포 속도", "개발 PC 중심 평가", "목표 AI PC 지연 미확인", "변환 후 속도·메모리 측정"],
        ],
    )

    # 8. Conclusion and plan
    add_page_break(doc)
    add_heading1(doc, ex_h1, "8. 결론 및 추후 진행계획")
    add_heading2(doc, ex_h2, "8.1 결론")
    add_body(
        doc,
        ex_body,
        "이번 개발에서는 LOCO·Addverb·AI-Hub의 원본 클래스를 확인하고, 반자동 후보 생성과 사람 검수로 AMR·cart·forklift·palletjack·person의 5클래스 학습 데이터를 만들었다. 촬영 묶음별 평가셋을 분리하고 Isaac Sim 합성 이미지를 생성·검사했다. 클래스 통합 전 초기 실험과 통합 후 실사·합성 학습을 구분해 비교한 결과, 실사와 합성을 동시에 혼합한 YOLO11s 640 모델이 AI-Hub 0.6818, Addverb 0.6645, LOCO 0.7099의 mAP@50으로 세 환경 평균 0.6854를 기록했다.",
    )
    paragraph = add_like(
        doc,
        ex_emphasis,
        "마지막 초고난도 합성 2,004장 추가 학습은 Addverb만 개선하고 AI-Hub·LOCO는 하락해 평균 0.6654에 머물렀다. 따라서 현재 기준 모델은 실사+합성 동시 혼합 YOLO11s 640으로 유지한다. 사진·영상 결과는 출력 기능만 확인한 것이며, 실제 AMR 카메라의 정답 데이터와 목표 AI PC의 처리 속도는 아직 시험해야 한다.",
    )
    paragraph.paragraph_format.keep_together = True
    add_heading2(doc, ex_h2, "8.2 추후 진행계획")
    add_caption(doc, ex_caption, "[표 8-1] 단계별 추후 진행계획")
    add_table_from_template(
        doc,
        table_4col,
        [
            ["우선순위", "진행 항목", "완료 기준", "산출물"],
            ["1", "현장 카메라 영상 수집", "주·야간·가림 Test 확보", "독립 현장 평가셋"],
            ["2", "5클래스 라벨 재감사", "person·cart 기준과 검수 일치", "라벨 지침·정제본"],
            ["3", "후보 모델 반복 비교", "3회 이상 학습 후 환경별 평균·편차", "mAP@50 비교표"],
            ["4", "목표 AI PC 시험", "처리 지연·메모리·전력 기록", "배포 후보·측정표"],
            ["5", "ROS 2 연동 및 현장 확인", "영상 입력·탐지 결과 전달 확인", "연동 기록·현장 시험 결과"],
        ],
    )
    set_update_fields(doc)
    doc.core_properties.title = "AMR 객체탐지 AI 모델 개발 보고서"
    doc.core_properties.subject = "데이터 감사부터 합성 데이터 및 실제 매체 검증까지의 개발 결과"
    doc.core_properties.author = "하나AI"
    doc.core_properties.comments = "Reference-template-derived report v0.4"
    doc.save(str(OUT))
    print(OUT)


if __name__ == "__main__":
    main()
