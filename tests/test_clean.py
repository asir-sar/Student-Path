"""P1.5 gate: words broken at line ends are rejoined with the right spelling, and cleaning
changes nothing but hyphens and whitespace."""

import re
from collections import Counter

import pytest

from student_path.ingestion.clean import (
    BREAK,
    CONJUNCTIONS,
    CleanModule,
    Decision,
    build_vocabulary,
    clean_modules,
    clean_text,
    decide,
)
from student_path.ingestion.fields import SOFT_HYPHEN, ModuleFields, assemble_all
from student_path.ingestion.segment import segment_modules
from student_path.settings import get_settings

VOCAB = build_vocabulary(["Analysis GDPR High-Performance Datenmodelle meta-heuristic metaheuristic"])


@pytest.fixture(scope="module")
def raw() -> list[ModuleFields]:
    pdf = get_settings().pdf_path
    return assemble_all(pdf, segment_modules(pdf))


@pytest.fixture(scope="module")
def result(raw) -> tuple[list[CleanModule], list[Decision]]:
    return clean_modules(raw)


@pytest.fixture(scope="module")
def cleaned(result) -> dict[str, CleanModule]:
    return {m.pn: m for m in result[0]}


@pytest.mark.parametrize(
    "left, right, action, rule",
    [
        ("Kurven", "und", "suspended", "conjunction"),
        ("SCA", "DA", "join", "override"),
        ("Analy", "sis", "join", "corpus"),
        ("High", "Performance", "hyphen", "corpus"),
        ("GD", "PR", "join", "corpus"),  # uppercase right half, exact spelling exists
        ("Daten", "Modelle", "hyphen", "uppercase"),  # "Datenmodelle" must not give "DatenModelle"
        ("meta", "heuristic", "join", "corpus"),  # both spellings exist equally often
        ("nicht", "funktionale", "hyphen", "nicht"),
        ("RFID", "basierten", "hyphen", "acronym"),
        ("IoT", "Plattform", "hyphen", "uppercase"),
        ("Netzwerksicher", "heit", "join", "default"),
    ],
)
def test_decision_rules(left, right, action, rule):
    assert decide(left, right, VOCAB) == (action, rule)


def test_a_hyphen_in_a_url_is_kept():
    assert clean_text(f"https://a.org/research{BREAK}data", VOCAB)[0] == "https://a.org/research-data"


def test_a_word_broken_twice_is_rejoined():
    assert clean_text(f"Ana{BREAK}ly{BREAK}sis", VOCAB)[0] == "Analysis"


def test_lines_are_kept_and_spaces_normalized():
    text = "Jedes  Sommersemester \n\nEvery summer semester\nB- tree, Vor- und Nachteile\nISBN 978-3-\n030"
    assert clean_text(text, VOCAB)[0].split("\n") == [
        "Jedes Sommersemester",
        "Every summer semester",
        "B-tree, Vor- und Nachteile",
        "ISBN 978-3-030",
    ]


def test_cleaning_changes_only_hyphens_and_whitespace(raw, cleaned):
    def skeleton(text: str) -> str:
        return re.sub(rf"[\s\-{SOFT_HYPHEN}]", "", text)

    for m in raw:
        c = cleaned[m.pn]
        assert list(c.fields) == list(m.fields)
        assert skeleton(c.header) == skeleton(m.header), m.pn
        for key, value in m.fields.items():
            assert skeleton(c.fields[key]) == skeleton(value), (m.pn, key)


def test_no_line_break_artifact_remains(cleaned):
    for m in cleaned.values():
        for text in (m.header, *m.fields.values()):
            assert SOFT_HYPHEN not in text, m.pn
            for match in re.finditer(r"\w- (\w+)", text):  # "x- y" only as a suspended hyphen
                assert match.group(1) in CONJUNCTIONS, (m.pn, match.group())


def test_every_break_is_decided_and_recorded(raw, result):
    breaks = sum(t.count(SOFT_HYPHEN) for m in raw for t in (m.header, *m.fields.values()))
    assert len(result[1]) == breaks == 3676
    rules = Counter(d.rule for d in result[1])
    assert rules["conjunction"] == 12
    assert rules["default"] < 600  # breaks with no evidence, joined by default; all read on 2026-12-01


@pytest.mark.parametrize(
    "pn, field, expected",
    [
        ("405143", "learning_outcomes", "reduction of academic principles to practical requirements"),
        ("405143", "content", "risk & threat analysis"),
        ("455320", "learning_outcomes", "Software-Engineering-Aufgaben"),
        ("455371", "content", "High-Performance"),
        ("455404", "learning_outcomes", "K-FMEDA"),
        ("462401", "content", "WinPEPSY"),
        ("455416", "content", "SCADA systems"),
        ("455381", "learning_outcomes", "hardware-security primitives"),
        ("455364", "content", "(nicht-kommutativen) Ringe"),
        ("455364", "content", "ring-linear coding theory"),
        ("455410", "learning_outcomes", "nicht-funktionale Aspekte"),
        ("482401", "learning_outcomes", "linear-quadratisches Problem"),
        ("405244", "literature", "CBMS-NSF Regional Conference"),
        ("422170", "literature", "BuildingDependable"),  # the catalogue's own missing space
        ("472215", "learning_outcomes", "Informationssystemen"),
        ("472780", "literature", "managing-research-data/18320206"),
        ("472780", "literature", "https://doi.org/10.1038/sdata.2016.18"),
        ("455399", "literature", "978-3-030-29413-7"),
    ],
)
def test_reviewed_spellings(cleaned, pn, field, expected):
    assert expected in cleaned[pn].fields[field]


def test_german_and_english_lines_stay_separate(cleaned):
    assert cleaned["405143"].fields["frequency"] == "Jedes Sommersemester\nEvery summer semester"
