"""P1.7 gate: every short field of all 201 modules is typed by rule, unknown wordings are refused,
and the German and English statements of the catalogue agree."""

from collections import Counter

import pytest

from student_path.domain.models import Cadence, Group, Season, TypedModule
from student_path.ingestion.clean import CleanModule, clean_modules
from student_path.ingestion.fields import assemble_all
from student_path.ingestion.segment import segment_modules
from student_path.ingestion.typed import (
    UntypedValue,
    parse_duration,
    parse_ects,
    parse_groups,
    parse_instruction,
    parse_offering,
    parse_people,
    parse_teaching,
    parse_title,
    parse_workload,
    type_modules,
)
from student_path.settings import get_settings


@pytest.fixture(scope="module")
def cleaned() -> list[CleanModule]:
    pdf = get_settings().pdf_path
    return clean_modules(assemble_all(pdf, segment_modules(pdf)))[0]


@pytest.fixture(scope="module")
def typed(cleaned) -> list[TypedModule]:
    return type_modules(cleaned, segment_modules(get_settings().pdf_path))


@pytest.fixture(scope="module")
def by_pn(typed) -> dict[str, TypedModule]:
    return {m.pn: m for m in typed}


# --- rules ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, cadence, seasons, certainty",
    [
        ("Unregelmäßig\nIrregular", Cadence.IRREGULAR, [], "stated"),
        ("Jedes Wintersemester\nEvery winter semesters", Cadence.YEARLY, [Season.WINTER], "stated"),
        ("Jedes Semester\nEvery semester", Cadence.EVERY_SEMESTER, [Season.WINTER, Season.SUMMER], "stated"),
        # every other semester is once a year, but the catalogue does not say in which semester
        ("In der Regel jedes 2. Semester\nUsually every other semester", Cadence.YEARLY, [], "usual"),
        ("Alle vier Semester\nEvery fourth semester", Cadence.EVERY_OTHER_YEAR, [], "stated"),
        (
            "Mindestens jedes 2. Sommersemester\nAt least every other summer semester",
            Cadence.EVERY_OTHER_YEAR,
            [Season.SUMMER],
            "at_least",
        ),
        (
            "Wird vermutlich nicht mehr angeboten\nProbably not offered anymore",
            Cadence.DISCONTINUED,
            [],
            "probable",
        ),
        ("Modul wird nicht mehr angeboten\nModule no longer offered", Cadence.DISCONTINUED, [], "stated"),
    ],
)
def test_offering(value, cadence, seasons, certainty):
    offering, flags = parse_offering(value)
    assert (offering.cadence, offering.seasons, offering.certainty) == (cadence, seasons, certainty)
    assert offering.raw == value
    assert flags == []


def test_offering_keeps_notes_apart():
    offering, flags = parse_offering(
        "Unregelmäßig\nHinweis: Das Modul ersetzt das alte Modul Deep Learning -\n"
        "keine Doppelanrechung möglich!\n"
        "Irregular\nNotice: Replacing Deep Learning, cannot be credited twice."
    )
    assert offering.cadence is Cadence.IRREGULAR
    assert offering.notes == [
        "Das Modul ersetzt das alte Modul Deep Learning - keine Doppelanrechung möglich!",
        "Replacing Deep Learning, cannot be credited twice.",
    ]
    assert flags == []


def test_a_contradiction_between_german_and_english_is_flagged():
    assert parse_offering("Jedes Sommersemester\nEvery winter semester")[1] == ["offering_de_en_differ"]
    assert parse_groups("Modulgruppe „ITS“\nFocus „AlgMath“")[1] == ["groups_de_en_differ"]
    assert parse_workload("60 Std. Präsenz + 90 Std. Übungen\n60 contact hours + 80 hrs exercises")[1] == [
        "workload_de_en_differ"
    ]


@pytest.mark.parametrize(
    "value, lecture, exercise, seminar, lab, note",
    [
        ("4V + 2Ü", 4, 2, 0, 0, None),
        ("2Ü+4P", 0, 2, 0, 4, None),
        ("4Ü Blockveranstaltung", 0, 4, 0, 0, "Blockveranstaltung"),
        ("6S\nParticipation by all\ngroup members", 0, 0, 6, 0, "Participation by all\ngroup members"),
    ],
)
def test_teaching(value, lecture, exercise, seminar, lab, note):
    t = parse_teaching(value)
    assert (t.lecture, t.exercise, t.seminar, t.lab, t.note) == (lecture, exercise, seminar, lab, note)
    assert t.stated


def test_teaching_without_hours():
    assert not parse_teaching("-").stated


@pytest.mark.parametrize(
    "value, hours, contact",
    [
        ("60 + 30 Std. Präsenz, 90 + 90 Std. Eigenarbeitszeit", 270, 90),
        (
            "45 Std. Präsenz Vorlesung + 30 Std. Präsenz Übung + 75\nStd. Übungsaufgaben, Gesamt: 150 Std.",
            150,
            75,
        ),
        ("90 Std. betreute Laborarbeit + 110 Std. nicht betreute Laborarbeit + 160 Nachbearbeitung", 360, 90),
        ("60h Präsenz + 50h Übungslösungen + 70h für Vorlesungsthemen", 180, 60),
        ("Lecture 4 SWS (60 h attendance and 90 h own work)\nCalculation basis: 15 weeks", 150, 60),
        ("30 hrs. team meeting + 120 hrs. project\nOverall: 150 hrs.", 150, None),
    ],
)
def test_workload(value, hours, contact):
    workload, flags = parse_workload(value)
    assert (workload.hours, workload.contact_hours) == (hours, contact)
    assert flags == []


def test_a_wrong_total_in_the_catalogue_is_flagged():
    value = "30 Std. Präsenz + 120 Std. Nachbereitung\nGesamt: 160 Std."
    assert parse_workload(value)[1] == ["workload_total_differs_from_parts"]


def test_people():
    p = parse_people("lecturer", "Schröder, Lewinski (Juristische Fakultät / Faculty of Law)")
    assert p.names == ["Schröder", "Lewinski"]
    assert p.note == "Juristische Fakultät / Faculty of Law"
    assert parse_people("convenor", "Alle Doziernde\nAll lecturers").all_lecturers


def test_titles():
    two = parse_title("405143", "5622 Software-SicherheitPN 405143  System Security")
    assert (two.de, two.en) == ("Software-Sicherheit", "System Security")
    english = parse_title("455320", "5487 AI-Driven Software DevelopmentPN 455320")
    assert (english.de, english.en) == (None, "AI-Driven Software Development")


@pytest.mark.parametrize(
    "parse, value",
    [
        (parse_offering, "Nach Bedarf\nOn demand"),
        (parse_offering, "Hinweis: Anmeldung erforderlich"),  # a note alone does not say when
        (parse_instruction, "Französisch\nFrench"),
        (parse_groups, "Modulgruppe „Quantum“\nFocus „Quantum“"),
        (parse_groups, "Modulgruppe „ITS“ ab 2027\nFocus „ITS“ from 2027"),
        (parse_teaching, "2X + 1Ü"),
        (parse_workload, "Nach Absprache\nTo be agreed"),
        (parse_ects, "5-7"),
        (parse_duration, "ein Semester"),
        (lambda v: parse_people("lecturer", v), "wechselnde Dozenten"),
    ],
)
def test_an_unknown_wording_is_refused_and_not_guessed(parse, value):
    with pytest.raises(UntypedValue):
        parse(value)


# --- the whole catalogue --------------------------------------------------------------------


def test_all_201_modules_are_typed_and_keep_their_texts(typed, cleaned):
    assert [m.pn for m in typed] == [m.pn for m in cleaned]
    assert len({m.pn for m in typed}) == 201
    assert all(t.fields == c.fields for t, c in zip(typed, cleaned, strict=True))


def test_distributions(typed):
    assert Counter(m.ects for m in typed) == {
        6: 83,
        9: 45,
        5: 33,
        7: 19,
        3: 8,
        12: 4,
        8: 4,
        10: 2,
        4: 2,
        27: 1,
    }
    assert Counter(m.offering.cadence for m in typed) == {
        Cadence.IRREGULAR: 111,
        Cadence.YEARLY: 46,
        Cadence.DISCONTINUED: 17,
        Cadence.EVERY_SEMESTER: 15,
        Cadence.EVERY_OTHER_YEAR: 10,
        Cadence.EVERY_2_TO_3_SEMESTERS: 2,
    }
    assert Counter((m.instruction.mode, *m.instruction.languages) for m in typed) == {
        ("fixed", "en"): 106,
        ("either", "de", "en"): 77,
        ("fixed", "de"): 17,
        ("mixed", "de", "en"): 1,
    }
    assert sum(m.has_formal_prereq for m in typed) == 6
    assert [m.pn for m in typed if m.duration_semesters == 2] == [
        m.pn for m in typed if m.fields["duration"] == "2 Semester"
    ]


def test_the_compulsory_modules_give_35_ects(typed):
    """Catalogue p. 18: seminar 5, thesis 27, presentation 3."""
    compulsory = {m.pn: m.ects for m in typed if Group.COMPULSORY in m.groups}
    assert compulsory == {"450001": 5, "459900": 27, "458999": 3}


def test_titles_hold_every_character_of_the_printed_header(typed, cleaned):
    def characters(*texts: str | None) -> Counter[str]:
        return Counter(c for t in texts if t for c in t if not c.isspace() and c != "-")

    for m, c in zip(typed, cleaned, strict=True):
        pn = "xxxxxx" if m.pn.startswith("new-") else m.pn
        second = m.title.en if m.title.en != m.title.de else None
        assert characters(m.module_id, m.title.de, second, "PN", pn) == characters(c.header), m.pn


def test_the_catalogues_inconsistencies_are_flagged(typed):
    """Every flagged module was read against its text (2026-12-01): all are in the catalogue itself."""
    flagged: dict[str, list[str]] = {}
    for m in typed:
        for flag in m.quality_flags:
            flagged.setdefault(flag, []).append(m.pn)
    assert {flag: sorted(pns) for flag, pns in flagged.items()} == {
        "workload_differs_from_ects": [
            "266502", "401814", "401816", "405069", "405167", "407680",
            "422140", "451014", "455342", "455358", "455371", "479610",
        ],
        "contact_hours_differ_from_sws": [
            "401816", "405016", "405157", "405167", "451014", "455366", "455430", "479551", "479810",
        ],
        "offering_only_implied": ["455380"],
        "group_typo": ["422170"],
        "groups_all": ["407680"],
    }  # fmt: skip


@pytest.mark.parametrize(
    "pn, hours, contact",
    [
        ("459900", 810, None),
        ("407680", 240, None),
        ("455422", 270, None),
        ("413152", 180, None),
        ("405215", 150, None),
    ],
)
def test_unusual_workloads(by_pn, pn, hours, contact):
    assert (by_pn[pn].workload.hours, by_pn[pn].workload.contact_hours) == (hours, contact)


def test_one_spelling_per_name(typed):
    names = {n for m in typed for p in (m.convenors, m.lecturers) for n in p.names}
    assert len(names) == len({n.lower() for n in names}) == 84
    assert "de Meer" in names and "De Meer" not in names


def test_special_modules(by_pn):
    crypto = by_pn["401816"]
    assert crypto.groups == [Group.ITSECREL, Group.ALGMATH]
    assert len(by_pn["407680"].groups) == 6
    assert by_pn["459900"].lecturers.names == [] and by_pn["459900"].lecturers.note
    assert by_pn["455380"].offering.cadence is Cadence.DISCONTINUED
    assert by_pn["471870"].title.de == by_pn["471870"].title.en == "Wavelets"
