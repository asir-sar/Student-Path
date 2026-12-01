"""P1.6 gate: the field boundaries found by label text match the table's ruled lines exactly."""

import pypdfium2 as pdfium
import pytest

from student_path.ingestion.fields import Line, page_lines
from student_path.ingestion.rows import HEADER, check_rows, module_rows, page_rules, row_issues
from student_path.ingestion.segment import segment_modules
from student_path.settings import get_settings


@pytest.fixture(scope="module")
def segments():
    return segment_modules(get_settings().pdf_path)


@pytest.fixture(scope="module")
def system_security(segments):
    """Lines and ruled lines of PN 405143 (pp. 48-50), the module where F8 was found."""
    segment = next(s for s in segments if s.pn == "405143")
    lines: list[Line] = []
    rules: dict[int, list[float]] = {}
    pdf = pdfium.PdfDocument(str(get_settings().pdf_path))
    try:
        for page_no in range(segment.page_start, segment.page_end + 1):
            page = pdf[page_no - 1]
            textpage = page.get_textpage()
            lines += page_lines(textpage, page_no)
            rules[page_no] = page_rules(page)
            textpage.close()
            page.close()
    finally:
        pdf.close()
    return lines, rules


def test_no_field_bleeds_into_another_in_the_whole_catalogue(segments):
    report = check_rows(get_settings().pdf_path, segments)
    assert report.issues == []
    assert report.modules == 201
    assert report.rows == 3963
    assert report.rules >= 201 * 17  # every module's table has at least 17 lines between its 18 rows


def test_a_module_has_one_header_row_and_17_field_rows(system_security):
    lines, rules = system_security
    rows = module_rows(lines, rules)
    assert len(set.union(*rows.values())) == 18
    assert rows[min(rows)] == {HEADER}


def test_the_check_sees_a_missed_label(system_security):
    """Without its label, the content field would be added to the learning outcomes (as in F8)."""
    lines, rules = system_security
    starts = ("Inhalt", "Course content")
    broken = [ln for ln in lines if not (ln.column == "label" and ln.text.startswith(starts))]
    assert len(broken) < len(lines)
    issues = row_issues("405143", module_rows(broken, rules))
    assert ("field_in_two_rows", ["learning_outcomes"]) in [(i.kind, i.fields) for i in issues]


def test_the_check_sees_a_label_that_starts_too_late(system_security):
    """If a label sat one line lower, the field's first line would go to the previous field."""
    lines, rules = system_security
    late = [
        Line(page=ln.page, top=ln.top - 15, bottom=ln.bottom - 15, column=ln.column, text=ln.text)
        if ln.column == "label" and ln.text.startswith("Inhalt")
        else ln
        for ln in lines
    ]
    kinds = {i.kind for i in row_issues("405143", module_rows(late, rules))}
    assert "two_fields_in_one_row" in kinds
