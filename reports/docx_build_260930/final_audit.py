from __future__ import annotations

import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

from docx import Document
from lxml import etree


SOURCE = Path(r"C:\Users\RND-001\Documents\[260921]AMR_HW_IPC_AI_PC_개발환경_구성_보고서_v0.3.docx")
OUTPUT = Path(r"C:\Users\RND-001\prj\amr_detection\reports\[260930]AMR_객체탐지_AI_모델_개발_보고서_v0.4.docx")
EXPECTED_SOURCE_SHA256 = "78AC6AF44F0327ABAE3AB9E6E897455C879F9FCE75DBA2BBE8652AD3DBE599CB"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def canonical_xml(zf: zipfile.ZipFile, member: str) -> bytes:
    root = etree.fromstring(zf.read(member))
    return etree.tostring(root, method="c14n", exclusive=False, with_comments=False)


def iter_table_text(table):
    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                yield paragraph.text
            for nested in cell.tables:
                yield from iter_table_text(nested)


def main() -> int:
    doc = Document(OUTPUT)
    text_parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        text_parts.extend(iter_table_text(table))
    full_text = "\n".join(text_parts)

    prohibited = ["YOLOE", "mAP@50-95", "mAP50-95", "Cheng", "Cai", "Gann", "TODO", "PLACEHOLDER", "{{", "}}", "Lorem ipsum", "citation needed"]
    prohibited_hits = {token: len(re.findall(re.escape(token), full_text, flags=re.IGNORECASE)) for token in prohibited}
    current_model_rows = {}
    for table in doc.tables:
        for row in table.rows:
            first_cell = row.cells[0].text.strip()
            if first_cell in {"실사+합성 동시 혼합", "본 개발 YOLO11s 640", "640 학습·640 추론"}:
                runs = [run for cell in row.cells for paragraph in cell.paragraphs for run in paragraph.runs if run.text.strip()]
                current_model_rows[first_cell] = bool(runs) and all(run.bold is True for run in runs)
    required = {
        "version_v0.4": "v0.4" in full_text,
        "latest_training_2004": "2,004" in full_text,
        "latest_training_32307": "32,307" in full_text,
        "single_dataset_comparison": "단일 데이터셋" in full_text,
        "loco_research": "LOCO 관련 연구와 성능 비교" in full_text and "0.4100" in full_text and "0.6454" in full_text,
        "future_plan": "추후 진행계획" in full_text,
        "conclusion": "결론" in full_text,
        "synthetic_generation_in_chapter_3": "3.3 합성 데이터 생성과 품질 확인" in full_text,
        "early_training_before_five_class": "최종 5클래스 통합 이전" in full_text,
        "precision_and_recall_explained": "Precision(정밀도)" in full_text and "Recall(재현율)" in full_text,
        "figure_6_only": "[그림 6-1]" in full_text and "[표 6-1]" not in full_text,
        "synthetic_sample_in_figure_3": "실사 3종과 합성 데이터의 대표 장면" in full_text,
    }

    with zipfile.ZipFile(SOURCE) as source_zip, zipfile.ZipFile(OUTPUT) as output_zip:
        members = [
            "word/styles.xml",
            "word/numbering.xml",
            "word/theme/theme1.xml",
            "word/footer1.xml",
        ]
        package_equal = {
            member: canonical_xml(source_zip, member) == canonical_xml(output_zip, member)
            for member in members
        }
        output_members = set(output_zip.namelist())
        media_count = sum(name.startswith("word/media/") for name in output_members)
        missing_relationship_targets = []
        for rels_name in [name for name in output_members if name.endswith(".rels")]:
            rels_root = etree.fromstring(output_zip.read(rels_name))
            rels_dir = Path(rels_name).parent
            if rels_dir.name == "_rels":
                owner_dir = rels_dir.parent
            else:
                owner_dir = rels_dir
            for rel in rels_root:
                if rel.get("TargetMode") == "External":
                    continue
                target = rel.get("Target", "")
                if not target or target.startswith("/"):
                    continue
                combined = (owner_dir / target).as_posix()
                normalized = str(Path(combined)).replace("\\", "/")
                while "/../" in normalized:
                    normalized = re.sub(r"(^|/)[^/]+/\.\./", r"\1", normalized, count=1)
                if normalized not in output_members:
                    missing_relationship_targets.append({"rels": rels_name, "target": target, "resolved": normalized})

    result = {
        "source_sha256": sha256(SOURCE),
        "source_unchanged": sha256(SOURCE) == EXPECTED_SOURCE_SHA256,
        "output_sha256": sha256(OUTPUT),
        "paragraphs": len(doc.paragraphs),
        "tables": len(doc.tables),
        "inline_shapes": len(doc.inline_shapes),
        "sections": len(doc.sections),
        "media_parts": media_count,
        "current_model_rows_bold": current_model_rows,
        "package_parts_equal_to_template": package_equal,
        "missing_relationship_targets": missing_relationship_targets,
        "prohibited_hits": prohibited_hits,
        "required_content": required,
        "all_checks_pass": (
            sha256(SOURCE) == EXPECTED_SOURCE_SHA256
            and all(package_equal.values())
            and not missing_relationship_targets
            and not any(prohibited_hits.values())
            and all(required.values())
            and len(current_model_rows) == 3
            and all(current_model_rows.values())
        ),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_checks_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
