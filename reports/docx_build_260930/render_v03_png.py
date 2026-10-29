from pathlib import Path

import pypdfium2 as pdfium


BASE = Path(r"C:\Users\RND-001\prj\amr_detection\reports\docx_build_260930\qa_v03")
PDF = BASE / "report.pdf"
OUT = BASE / "render"
OUT.mkdir(parents=True, exist_ok=True)

document = pdfium.PdfDocument(str(PDF))
for index in range(len(document)):
    page = document[index]
    bitmap = page.render(scale=150 / 72)
    bitmap.to_pil().save(OUT / f"page-{index + 1}.png")
print(len(document))
