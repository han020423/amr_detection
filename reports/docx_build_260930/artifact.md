# Retained template execution contract

## Reference

- Absolute path: `C:\Users\RND-001\Documents\[260921]AMR_HW_IPC_AI_PC_개발환경_구성_보고서_v0.3.docx`
- SHA-256: `78AC6AF44F0327ABAE3AB9E6E897455C879F9FCE75DBA2BBE8652AD3DBE599CB`
- Page count verified by Word PDF export: 11
- Section count: 1
- Reference render: `C:\Users\RND-001\prj\amr_detection\reports\docx_build_260930\template-reference-render`
- Style evidence: `C:\Users\RND-001\prj\amr_detection\reports\docx_build_260930\template-style-evidence.json`

## Page system

- A4 portrait, 8.27 x 11.69 in.
- Margins: left 0.89 in, right 0.89 in, top 1.00 in, bottom 1.00 in.
- One column. One section. No distinct first-page or odd/even header.
- Footer contains a centered PAGE field displayed as `- n -`.
- Cover is page 1, revision history is page 2, body starts after an explicit page break.

## Typography and paragraph roles

- Document defaults: Malgun Gothic (`맑은 고딕`) for ASCII, East Asian, high ANSI, and complex script text; black body text.
- Cover title: Normal paragraph, centered, 22 pt bold, #1F3864, 2.33 line spacing.
- Cover subtitle: Normal paragraph, centered, 22 pt bold, #1F3864.
- Cover version: Normal paragraph, centered, 11 pt, #2F5597.
- Company line: Normal paragraph, centered, bold, #1F3864.
- Heading 1 source pattern: 14 pt bold, #1F3864, bottom border #1F3864, 18 pt before and 9 pt after, keep with next.
- Heading 2 source pattern: 12 pt bold, #2F5597, 15 pt before and 7 pt after, keep with next.
- Body source pattern: Normal, 1.25 line spacing, 7 pt after; inherited Malgun Gothic.
- List source pattern: List Paragraph, template bullet numbering, 1.25 line spacing, 7 pt after.
- Caption source pattern: Normal, 9.5 pt bold, #1F3864, 12 pt before and 5 pt after, keep with next.
- Note source pattern: Normal, 8 pt, #595959.
- Emphasis paragraph source pattern: Normal, 9.5 pt bold, #2F5597, pale gray-blue shading with a blue left border.
- Titles and headings use the source's punctuation and numbering convention because the user explicitly requires the supplied format unchanged.

## Tables

- Cover metadata: 2 columns, gray label cells, thin gray borders, fixed source widths.
- Revision history: 4 columns, dark navy #1F3B67 header with white bold text, thin gray grid, centered short fields.
- Body tables: source 4-column pattern with dark navy header, white bold text, thin gray grid, centered short fields and left-aligned narrative fields.
- Alternative 3-column pattern exists for compact comparison tables.
- Cell text uses Malgun Gothic and vertically centered alignment. Rows expand to fit; no fixed clipping heights.

## Figures and captions

- Figure captions appear above the figure, left aligned, using the caption source pattern.
- Figures are inline and centered, normally inside a one-cell table with the template's light dotted outline.
- Reused and generated images will be fitted to a common maximum width of 6.10-6.20 in while preserving aspect ratio.
- No image may be stretched independently in width and height.

## Content flow and slot map

- Cover slots: title, subtitle, version, five metadata values, company line. Rewrite text only; preserve block order and formatting.
- Revision slots: header row and revision records. Rewrite values; preserve table design and explanatory note.
- Body: remove the old topic-specific body after the page-2 break and add a new report using cloned Heading 1, Heading 2, body, list, caption, note, emphasis, body-table, and figure-table source patterns.
- Required body coverage: purpose and conclusion, scope and terms, chronological development process, dataset audit and split controls, taxonomy and manual review, model comparisons, synthetic data, real media checks, limitations, conclusion, and future plan.

## Package preservation

- Preserve without semantic change: `word/styles.xml`, `word/theme/*`, `word/numbering.xml`, section geometry, footer content and PAGE field, custom XML, document settings, and existing style identifiers.
- Editable: `word/document.xml`, document relationships, media, core properties, and cover/revision text slots.
- Existing topic images may remain as unused package media if removal risks rewriting unrelated relationships; they must not appear in the final document.

## Fidelity gates

- The retained reference remains byte-for-byte unchanged and is rehashed before delivery.
- Final document retains one A4 portrait section and the same margins and footer page-number treatment.
- Cover, revision page, heading ladder, table colors, caption placement, body font, and image alignment remain recognizably identical to the reference.
- Every page is rendered through Microsoft Word because the bundled runtime has no LibreOffice executable; every resulting PNG is inspected at 100 percent.
- No clipping, overlap, broken table, unexpected font substitution, or malformed page break is acceptable.
