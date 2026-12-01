"""P1.6: check the field boundaries of P1.4 against the table's ruled lines.

P1.4 decides by label text where a field starts. The PDF also draws a horizontal line across
the full table width between two rows, and that is independent evidence: a table row holds
exactly one field, and a field has one row per page. If text of one field had bled into the
next (finding F8), some row would hold lines of two fields or a field would reach into a
second row of the same page.
"""

from collections import defaultdict
from pathlib import Path
from typing import Literal

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from pydantic import BaseModel

from student_path.ingestion.fields import HEADER_MIN_Y, Line, assign_fields, page_lines
from student_path.ingestion.segment import Segment

# The table is 453-455 pt wide (x = 71 to 525); underlines in the text are far shorter.
RULE_MIN_WIDTH = 440.0
HEADER = "header"


class RowIssue(BaseModel):
    pn: str
    page: int
    kind: Literal["two_fields_in_one_row", "field_in_two_rows"]
    fields: list[str]


class RowReport(BaseModel):
    modules: int = 0
    rows: int = 0  # table rows with text, counted once per page
    rules: int = 0  # ruled lines, table frame included
    issues: list[RowIssue] = []


def page_rules(page: pdfium.PdfPage) -> list[float]:
    """Heights (y) of the full-width ruled lines of a page's table, without the page header's line."""
    heights: list[float] = []
    for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_PATH], max_depth=3):
        left, bottom, right, top = obj.get_bounds()
        y = (bottom + top) / 2
        if right - left >= RULE_MIN_WIDTH and y < HEADER_MIN_Y:
            heights.append(y)
    return heights


def module_rows(lines: list[Line], rules: dict[int, list[float]]) -> dict[tuple[int, int], set[str]]:
    """Table rows of one module, (page, row number from the top) -> the fields its lines were given to."""
    rows: dict[tuple[int, int], set[str]] = defaultdict(set)
    for key, line in assign_fields(lines):
        centre = (line.top + line.bottom) / 2
        row = sum(1 for y in rules[line.page] if y > centre)
        rows[(line.page, row)].add(key or HEADER)
    return rows


def row_issues(pn: str, rows: dict[tuple[int, int], set[str]]) -> list[RowIssue]:
    issues: list[RowIssue] = []
    rows_of_field: dict[tuple[int, str], int] = defaultdict(int)
    for (page, _), keys in sorted(rows.items()):
        if len(keys) > 1:
            issues.append(RowIssue(pn=pn, page=page, kind="two_fields_in_one_row", fields=sorted(keys)))
        for key in keys:
            rows_of_field[(page, key)] += 1
    for (page, key), n in rows_of_field.items():
        if n > 1:
            issues.append(RowIssue(pn=pn, page=page, kind="field_in_two_rows", fields=[key]))
    return issues


def check_rows(pdf_path: Path, segments: list[Segment]) -> RowReport:
    """Compare every module's field boundaries with the ruled lines (no issue = no bleed)."""
    report = RowReport()
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        for segment in segments:
            lines: list[Line] = []
            rules: dict[int, list[float]] = {}
            for page_no in range(segment.page_start, segment.page_end + 1):
                page = pdf[page_no - 1]
                textpage = page.get_textpage()
                lines.extend(page_lines(textpage, page_no))
                rules[page_no] = page_rules(page)
                textpage.close()
                page.close()
            rows = module_rows(lines, rules)
            report.modules += 1
            report.rows += len(rows)
            report.rules += sum(len(heights) for heights in rules.values())
            report.issues += row_issues(segment.pn, rows)
        return report
    finally:
        pdf.close()
