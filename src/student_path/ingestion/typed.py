"""P1.7: turn the short fields into typed values by rule, without an LLM.

The short fields have few distinct wordings (frequency 24, curriculum 18, language 7, ...), all
listed and read on 2026-12-01. Known wordings are mapped by tables and small grammars. A wording
no rule knows raises `UntypedValue`: it is never guessed, so a new catalogue version shows up as
an error instead of as wrong data.

The catalogue states most values twice, in German and in English. Both are typed on their own
and compared; a disagreement becomes a quality flag. Further flags compare the workload with
30 hours per ECTS credit (the catalogue's rule, p. 3) and contact hours with 15 weeks of SWS.
Flags report the catalogue's inconsistencies; values are never corrected silently.
"""

import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from student_path.domain.models import (
    Cadence,
    Certainty,
    Group,
    Instruction,
    InstructionMode,
    Language,
    Offering,
    People,
    Season,
    Teaching,
    Title,
    TypedModule,
    Workload,
)
from student_path.ingestion.clean import CleanModule
from student_path.ingestion.segment import Segment

HOURS_PER_ECTS = 30  # catalogue p. 3: "approx. 30 working hours" per credit
WEEKS_PER_SEMESTER = 15
NONE_STATED = "Keine\nNone"


class UntypedValue(ValueError):
    """A wording no rule knows."""

    def __init__(self, field: str, value: str):
        super().__init__(f"no rule for {field}: {value!r}")


# --- titles ---------------------------------------------------------------------------------

# bookmark: "5622 Software-SicherheitPN 405143  System Security" (second title is optional)
BOOKMARK_RE = re.compile(r"^(?:\d{4,5}\s+)?(?P<first>.+?)\s*PN\s*(?:\d{6}|x{6})\s*(?P<second>.*)$")
# Modules with one title only: these are German, and these two are the same in both languages.
GERMAN_TITLES = frozenset(
    {"471765", "451008", "405010", "405016", "485383", "456346", "451013", "451018", "455510"}
)
NEUTRAL_TITLES = frozenset({"471870", "450001"})  # "Wavelets", "Seminar"


def parse_title(pn: str, bookmark: str) -> Title:
    match = BOOKMARK_RE.match(" ".join(bookmark.split()))
    if match is None:
        raise UntypedValue("title", bookmark)
    first, second = match["first"], match["second"]
    if second:
        return Title(de=first, en=second)
    if pn in NEUTRAL_TITLES:
        return Title(de=first, en=first)
    return Title(de=first) if pn in GERMAN_TITLES else Title(en=first)


# --- ECTS, duration -------------------------------------------------------------------------


def parse_ects(value: str) -> int:
    if not re.fullmatch(r"\d{1,2}", value):
        raise UntypedValue("ects", value)
    return int(value)


def parse_duration(value: str) -> int:
    match = re.fullmatch(r"(\d) Semester", value)
    if match is None:
        raise UntypedValue("duration", value)
    return int(match[1])


# --- offering -------------------------------------------------------------------------------

CERTAINTY: dict[str, Certainty] = {
    "in der regel ": "usual",
    "normalerweise ": "usual",
    "usually ": "usual",
    "typically ": "usual",
    "mindestens ": "at_least",
    "at least ": "at_least",
    "wird vermutlich ": "probable",
    "probably ": "probable",
}
_W, _S = [Season.WINTER], [Season.SUMMER]
# the line in lower case, without the words in CERTAINTY
CADENCES: dict[str, tuple[Cadence, list[Season]]] = {
    "unregelmäßig": (Cadence.IRREGULAR, []),
    "irregular": (Cadence.IRREGULAR, []),
    "jedes semester": (Cadence.EVERY_SEMESTER, _W + _S),
    "every semester": (Cadence.EVERY_SEMESTER, _W + _S),
    "jedes sommersemester": (Cadence.YEARLY, _S),
    "every summer semester": (Cadence.YEARLY, _S),
    "jedes wintersemester": (Cadence.YEARLY, _W),
    "every winter semester": (Cadence.YEARLY, _W),
    "every winter semesters": (Cadence.YEARLY, _W),
    "jedes jahr": (Cadence.YEARLY, []),
    "every year": (Cadence.YEARLY, []),
    "jedes 2. semester": (Cadence.YEARLY, []),
    "every other semester": (Cadence.YEARLY, []),
    "jedes 2. sommersemester": (Cadence.EVERY_OTHER_YEAR, _S),
    "every other summer semester": (Cadence.EVERY_OTHER_YEAR, _S),
    "every 2nd summer semester": (Cadence.EVERY_OTHER_YEAR, _S),
    "jedes 2. wintersemester": (Cadence.EVERY_OTHER_YEAR, _W),
    "every other winter semester": (Cadence.EVERY_OTHER_YEAR, _W),
    "alle vier semester": (Cadence.EVERY_OTHER_YEAR, []),
    "every four semesters": (Cadence.EVERY_OTHER_YEAR, []),
    "every fourth semester": (Cadence.EVERY_OTHER_YEAR, []),
    "jedes zweite oder dritte semester": (Cadence.EVERY_2_TO_3_SEMESTERS, []),
    "every second or third semester": (Cadence.EVERY_2_TO_3_SEMESTERS, []),
    "every second or every third semester": (Cadence.EVERY_2_TO_3_SEMESTERS, []),
    "nicht mehr angeboten": (Cadence.DISCONTINUED, []),
    "not offered anymore": (Cadence.DISCONTINUED, []),
    "modul wird nicht mehr angeboten": (Cadence.DISCONTINUED, []),
    "module no longer offered": (Cadence.DISCONTINUED, []),
}
NOTE_START_RE = re.compile(r"^(?:Hinweis|Notice):\s*")
# a note that says another module replaces this one
REPLACED_RE = re.compile(r"wird durch .+ ersetzt|^Replaced by ")


def parse_offering(value: str) -> tuple[Offering, list[str]]:
    """The offering and its quality flags."""
    stated: list[tuple[Cadence, list[Season], Certainty]] = []
    notes: list[str] = []
    in_note = False
    for line in value.split("\n"):
        wording = line.lower()
        certainty: Certainty = "stated"
        for prefix, level in CERTAINTY.items():
            if wording.startswith(prefix):
                certainty, wording = level, wording.removeprefix(prefix)
                break
        if wording in CADENCES:
            stated.append((*CADENCES[wording], certainty))
            in_note = False
        elif NOTE_START_RE.match(line):
            notes.append(NOTE_START_RE.sub("", line))
            in_note = True
        elif in_note:
            notes[-1] += " " + line
        else:
            raise UntypedValue("frequency", value)
    flags: list[str] = []
    if not stated:
        if not any(REPLACED_RE.search(note) for note in notes):
            raise UntypedValue("frequency", value)
        # PN 455380: the field only says that another module replaces this one
        stated = [(Cadence.DISCONTINUED, [], "probable")]
        flags.append("offering_only_implied")
    if any(other != stated[0] for other in stated):
        flags.append("offering_de_en_differ")
    cadence, seasons, certainty = stated[0]
    return Offering(cadence=cadence, seasons=seasons, certainty=certainty, notes=notes, raw=value), flags


# --- language of instruction ----------------------------------------------------------------

_DE: list[Language] = ["de"]
_EN: list[Language] = ["en"]
INSTRUCTION: dict[str, tuple[list[Language], InstructionMode]] = {
    "Englisch English": (_EN, "fixed"),
    "Deutsch German": (_DE, "fixed"),
    "Deutsch oder Englisch German or English": (_DE + _EN, "either"),
    "Deutsch oder English German or English": (_DE + _EN, "either"),
    "Deutsch oder Englisch nach Abstimmung mit dem jeweiligen Dozenten"
    " German or English in consultation with the respective lecturer": (_DE + _EN, "either"),
    "Vorlesung: Englisch; Übung: Deutsch/Englisch Lecture: English; Tutorial: German/English": (
        _DE + _EN,
        "mixed",
    ),
    "Die Masterarbeit ist in deutscher oder englischer Sprache abzufassen. Auf Antrag gemäß §21(5) AStuPO"
    " auch in einer anderen Sprache. The master’s thesis shall be written in German or English. By request"
    " as per § 21 para. 5 AStuPO also in another language.": (_DE + _EN, "either"),
}


def parse_instruction(value: str) -> Instruction:
    key = " ".join(value.split())
    if key not in INSTRUCTION:
        raise UntypedValue("language", value)
    languages, mode = INSTRUCTION[key]
    return Instruction(languages=languages, mode=mode, raw=value)


# --- module groups --------------------------------------------------------------------------

ALL_GROUPS = [g for g in Group if g is not Group.COMPULSORY]
GROUP_TYPOS = {"IT-SecRl": Group.ITSECREL}  # PN 422170; the overview table (p. 15) has IT-SecRel
GROUPS_RE = re.compile(r"^(Modulgruppe|Focus)\b", re.IGNORECASE)


def _group_names(line: str) -> list[str]:
    """Names in quotes, if the line holds nothing else than names, the group word and separators."""
    names = re.findall(r"„([^“]+)“", line)
    rest = re.sub(r"„[^“]+“|\b(?:Modulgruppe|Focus|oder|or)\b|[,\s]", "", line, flags=re.IGNORECASE)
    return [] if rest else names


def parse_groups(value: str) -> tuple[list[Group], list[str]]:
    """The module groups and their quality flags."""
    if value == "Pflichtmodul\nCompulsory module":
        return [Group.COMPULSORY], []
    if value == "Alle Modulgruppen\nAll focus areas":
        return list(ALL_GROUPS), ["groups_all"]
    flags: set[str] = set()
    per_language: list[list[Group]] = []
    for line in value.split("\n"):
        names = _group_names(line)
        if not names or not GROUPS_RE.match(line):
            raise UntypedValue("curriculum", value)
        groups: list[Group] = []
        for name in names:
            if name in GROUP_TYPOS:
                flags.add("group_typo")
                groups.append(GROUP_TYPOS[name])
            elif name in {g.value for g in ALL_GROUPS}:
                groups.append(Group(name))
            else:
                raise UntypedValue("curriculum", value)
        per_language.append(groups)
    if any(groups != per_language[0] for groups in per_language):
        flags.add("groups_de_en_differ")
    return per_language[0], sorted(flags)


# --- contact hours (SWS) --------------------------------------------------------------------

SWS_KIND = {"V": "lecture", "Ü": "exercise", "S": "seminar", "P": "lab"}
SWS_RE = re.compile(r"^(\d{1,2}[VÜSP](?:\s*\+\s*\d{1,2}[VÜSP])*)(?:\s+(.+))?$", re.DOTALL)
NO_SWS = frozenset(
    {
        "-",
        "Praktikum\nInternship",
        "Eigenständige Bearbeitung eines komplexen Themas und Erstellung einer wissenschaftlichen"
        " Ausarbeitung\nThe goal is to research a complex topic and to write a scientific work",
    }
)


def parse_teaching(value: str) -> Teaching:
    if value in NO_SWS:
        return Teaching(stated=False, raw=value)
    match = SWS_RE.match(value)
    if match is None:
        raise UntypedValue("contact_hours", value)
    hours: Counter[str] = Counter()
    for n, kind in re.findall(r"(\d{1,2})([VÜSP])", match[1]):
        hours[SWS_KIND[kind]] += int(n)
    return Teaching(
        lecture=hours["lecture"],
        exercise=hours["exercise"],
        seminar=hours["seminar"],
        lab=hours["lab"],
        note=match[2],
        raw=value,
    )


# --- workload -------------------------------------------------------------------------------


class Hours(NamedTuple):
    total: int
    contact: int | None
    stated_total: int | None


# 6 weeks of 40 hours; the other numbers in the value are not parts of a sum
WORKLOAD_REVIEWED = {"Mindestens 6 Wochen in Vollzeit (40h/Woche) = 240 Stunden": Hours(240, None, None)}
ENGLISH_HOURS_RE = re.compile(r"\b(?:contact|hours?|hrs|lecture|practical course)\b", re.IGNORECASE)
TOTAL_RE = re.compile(r"\(?(?:Gesamt|Total|Overall|Summe|In sum)\b:?\s*(\d+)", re.IGNORECASE)
# what follows explains the parts of the sum
EXPLANATION_RE = re.compile(r"•|\bCalculation basis\b|\bLaborarbeit:|\bLaboratory work:")
# any number that is not a count of something else
NUMBER_RE = re.compile(r"\b\d+(?!\d|\s*(?:SWS|weeks?|Wochen|%))")
# "60 + 30 Std. Präsenz", "90 hours supervised laboratory work", "30 h attendance"
CONTACT_RE = re.compile(
    r"((?:\d+\s*\+\s*)*\d+)\s*(?:(?:Std\.?|h|hrs\.?|hours)\s+)?(?:of\s+)?"
    r"(?:Präsenz|contact|presence|attendance|class instruction|betreute|supervised)"
)


def _sum_hours(text: str) -> Hours:
    total = TOTAL_RE.search(text)
    parts = EXPLANATION_RE.split(text[: total.start()] if total else text)[0]
    contact = [int(n) for group in CONTACT_RE.findall(parts) for n in re.findall(r"\d+", group)]
    return Hours(
        total=sum(int(n) for n in NUMBER_RE.findall(parts)),
        contact=sum(contact) if contact else None,
        stated_total=int(total[1]) if total else None,
    )


def parse_workload(value: str) -> tuple[Workload, list[str]]:
    """The workload (German wording first) and its quality flags."""
    for start, hours in WORKLOAD_REVIEWED.items():
        if value.startswith(start):
            return Workload(hours=hours.total, contact_hours=hours.contact, raw=value), []
    lines = value.split("\n")
    first_english = next((i for i, ln in enumerate(lines) if ENGLISH_HOURS_RE.search(ln)), len(lines))
    texts = [" ".join(part) for part in (lines[:first_english], lines[first_english:]) if part]
    per_language = [_sum_hours(text) for text in texts]
    if any(hours.total == 0 for hours in per_language):
        raise UntypedValue("workload", value)
    flags: set[str] = set()
    contacts = {hours.contact for hours in per_language if hours.contact is not None}
    if len({hours.total for hours in per_language}) > 1 or len(contacts) > 1:
        flags.add("workload_de_en_differ")
    if any(hours.stated_total not in (None, hours.total) for hours in per_language):
        flags.add("workload_total_differs_from_parts")
    contact = next((h.contact for h in per_language if h.contact is not None), None)
    return Workload(hours=per_language[0].total, contact_hours=contact, raw=value), sorted(flags)


# --- people ---------------------------------------------------------------------------------

ALL_LECTURERS = {"Alle Dozierende\nAll lecturers", "Alle Doziernde\nAll lecturers"}
THESIS_SUPERVISOR = "Erstbetreuer der Masterarbeit"
NAME_RE = re.compile(r"(?:(?:von|de|De) )?[A-ZÄÖÜŠ][^\W\d_]+(?:-[A-ZÄÖÜ][^\W\d_]+)?")


def parse_people(field: str, value: str) -> People:
    text = " ".join(value.split())
    if value in ALL_LECTURERS:
        return People(all_lecturers=True, raw=value)
    if text.startswith(THESIS_SUPERVISOR):
        return People(note=text, raw=value)
    notes = re.findall(r"\(([^)]*)\)", text)
    names = [n.strip() for n in re.split(r"[,;]", re.sub(r"\([^)]*\)", "", text))]
    if not all(NAME_RE.fullmatch(name) for name in names):
        raise UntypedValue(field, value)
    return People(names=names, note="; ".join(notes) or None, raw=value)


def unify_spelling(people: list[People]) -> None:
    """Use one spelling per name ("De Meer", "de Meer"): the most frequent one."""
    spellings: dict[str, Counter[str]] = {}
    for p in people:
        for name in p.names:
            spellings.setdefault(name.lower(), Counter())[name] += 1
    best = {key: counts.most_common(1)[0][0] for key, counts in spellings.items()}
    for p in people:
        p.names = [best[name.lower()] for name in p.names]


# --- module ---------------------------------------------------------------------------------


def type_module(module: CleanModule, segment: Segment) -> TypedModule:
    f = module.fields
    ects = parse_ects(f["ects"])
    offering, flags = parse_offering(f["frequency"])
    groups, group_flags = parse_groups(f["curriculum"])
    workload, workload_flags = parse_workload(f["workload"])
    teaching = parse_teaching(f["contact_hours"])
    flags = flags + group_flags + workload_flags
    if workload.hours != ects * HOURS_PER_ECTS:
        flags.append("workload_differs_from_ects")
    if (
        teaching.stated
        and workload.contact_hours is not None
        and workload.contact_hours != teaching.total * WEEKS_PER_SEMESTER
    ):
        flags.append("contact_hours_differ_from_sws")
    return TypedModule(
        pn=module.pn,
        module_id=module.module_id,
        page_start=module.page_start,
        page_end=module.page_end,
        title=parse_title(module.pn, segment.title_raw),
        ects=ects,
        duration_semesters=parse_duration(f["duration"]),
        offering=offering,
        instruction=parse_instruction(f["language"]),
        groups=groups,
        teaching=teaching,
        workload=workload,
        convenors=parse_people("convenor", f["convenor"]),
        lecturers=parse_people("lecturer", f["lecturer"]),
        has_formal_prereq=f["prereq_formal"] != NONE_STATED,
        quality_flags=flags,
        fields=f,
        field_pages=module.field_pages,
    )


def type_modules(modules: list[CleanModule], segments: list[Segment]) -> list[TypedModule]:
    by_pn = {s.pn: s for s in segments}
    typed = [type_module(m, by_pn[m.pn]) for m in modules]
    unify_spelling([p for m in typed for p in (m.convenors, m.lecturers)])
    return typed


def read_clean(path: Path) -> list[CleanModule]:
    with path.open(encoding="utf-8") as fh:
        return [CleanModule.model_validate_json(line) for line in fh if line.strip()]
