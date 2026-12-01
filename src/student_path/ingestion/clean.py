"""P1.5: clean the raw field texts: rejoin words split at line ends, normalize whitespace.

pdfium marks almost every hyphen at a line end as a soft hyphen, whether it comes from the
layout ("Analy|sis") or is part of the word ("High|Performance", "Kurven|und Flächen"). The
marker therefore says where a break is, not what to do with it. Each break is decided by
the first rule that applies:

1. conjunction   "Kurven|und"         -> "Kurven- und"   (suspended hyphen)
2. override      "SCA|DA"             -> "SCADA"         (reviewed one-offs, OVERRIDES)
3. corpus        spelling used elsewhere in the catalogue, not at a line end
4. url           "...research|data"   -> "...research-data"
5. nicht         "nicht|funktionale"  -> "nicht-funktionale" (the catalogue's own style)
6. acronym       "RFID|basierten"     -> "RFID-basierten"
7. uppercase     "IoT|Plattform"      -> "IoT-Plattform"
8. default       "Analy|sis"          -> "Analysis"

Every decision is recorded with its rule (data/interim/hyphen_decisions.jsonl) so the ones
the corpus cannot decide can be reviewed. Line breaks are kept otherwise: they separate
German from English ("Jedes Sommersemester" / "Every summer semester"), bullets and
sections, which later steps need. Cleaning never changes a character other than hyphens
and whitespace (tests/test_clean.py).
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel

from student_path.ingestion.fields import SOFT_HYPHEN, ModuleFields

Action = Literal["join", "hyphen", "suspended"]
GLUE: dict[Action, str] = {"join": "", "hyphen": "-", "suspended": "- "}

BREAK = SOFT_HYPHEN + "\n"
WORD = r"[^\W_]+(?:[-/][^\W_]+)*"
WORD_RE = re.compile(WORD)
LEFT_RE = re.compile(rf"{WORD}[-/]?$")
RIGHT_RE = re.compile(WORD)
BROKEN_WORD_RE = re.compile(rf"(?:{WORD}[-/]?)?{BREAK}(?:{WORD})?")
URL_RE = re.compile(r"(?:https?:|www\.)\S*$")

CONJUNCTIONS = frozenset({"und", "oder", "bzw", "sowie", "and", "or"})
# Breaks no rule gets right, checked in context (all 527 corpus-undecided breaks were read, 2026-12-01).
OVERRIDES: dict[tuple[str, str], Action] = {
    ("SCA", "DA"): "join",
    ("hardware", "security"): "hyphen",
    ("linear", "quadratisches"): "hyphen",  # the catalogue writes "linear-quadratische"
    ("ring", "linear"): "hyphen",
    ("vehicle-to", "everything"): "hyphen",
    ("BigTable", "basierten"): "hyphen",
    ("MapReduce", "basierten"): "hyphen",
    ("Template", "basiertes"): "hyphen",
}
# A space after a hyphen inside a line ("B- tree"), unless it is a suspended hyphen ("Vor- und")
STRAY_SPACE_RE = re.compile(rf"(?<=\w)- (?!(?:{'|'.join(sorted(CONJUNCTIONS))})\b)(?=\w)")
NUMBER_BREAK_RE = re.compile(r"(?<=\d-)\n(?=\d)")  # an ISBN continued on the next line
SPACES_RE = re.compile(r"[^\S\n]+")


class Decision(BaseModel):
    left: str
    right: str
    action: Action
    rule: str


class CleanModule(BaseModel):
    pn: str
    module_id: str | None
    page_start: int
    page_end: int
    header: str
    fields: dict[str, str]
    field_pages: dict[str, list[int]]


class Vocabulary(NamedTuple):
    """Words of the catalogue that do not touch a line-end hyphen."""

    exact: Counter[str]
    lower: Counter[str]


def build_vocabulary(texts: Iterable[str]) -> Vocabulary:
    exact: Counter[str] = Counter()
    for text in texts:
        exact.update(WORD_RE.findall(BROKEN_WORD_RE.sub(" ", text)))
    lower: Counter[str] = Counter()
    for word, n in exact.items():
        lower[word.lower()] += n
    return Vocabulary(exact, lower)


def decide(left: str, right: str, vocab: Vocabulary, in_url: bool = False) -> tuple[Action, str]:
    """What to put between the two halves of a word broken at a line end, and which rule said so."""
    if right.lower() in CONJUNCTIONS:
        return "suspended", "conjunction"
    if (left, right) in OVERRIDES:
        return OVERRIDES[(left, right)], "override"
    upper = right[:1].isupper()
    # an uppercase right half only joins if that exact spelling exists ("WinPEPSY"), otherwise
    # "Daten|Modelle" would turn into "DatenModelle" because "datenmodelle" is a word
    joined = vocab.exact[left + right] if upper else vocab.lower[(left + right).lower()]
    hyphened = vocab.lower[f"{left}-{right}".lower()]
    if joined or hyphened:
        prefer_hyphen = hyphened > joined or (hyphened == joined and upper)
        return ("hyphen" if prefer_hyphen else "join"), "corpus"
    if in_url:
        return "hyphen", "url"
    if left.lower() == "nicht":
        return "hyphen", "nicht"
    last = re.split(r"[-/]", left.rstrip("-/"))[-1]
    if len(last) >= 2 and last.isupper() and not upper:
        return "hyphen", "acronym"
    if upper:
        return "hyphen", "uppercase"
    return "join", "default"


def dehyphenate(text: str, vocab: Vocabulary) -> tuple[str, list[Decision]]:
    first, *rest = text.split(BREAK)
    out, decisions = first, []
    for part in rest:
        left, right = LEFT_RE.search(out[-120:]), RIGHT_RE.match(part)
        if left is None or right is None:
            out += part  # nothing to rejoin (a marker next to punctuation)
            continue
        action, rule = decide(left.group(), right.group(), vocab, bool(URL_RE.search(out[-200:])))
        decisions.append(Decision(left=left.group(), right=right.group(), action=action, rule=rule))
        out += GLUE[action] + part
    return out, decisions


def clean_text(text: str, vocab: Vocabulary) -> tuple[str, list[Decision]]:
    text, decisions = dehyphenate(unicodedata.normalize("NFC", text), vocab)
    text = NUMBER_BREAK_RE.sub("", text.replace(SOFT_HYPHEN, ""))
    text = STRAY_SPACE_RE.sub("-", SPACES_RE.sub(" ", text))
    lines = (line.strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line), decisions


def clean_modules(modules: list[ModuleFields]) -> tuple[list[CleanModule], list[Decision]]:
    vocab = build_vocabulary(text for m in modules for text in (m.header, *m.fields.values()))
    cleaned: list[CleanModule] = []
    decisions: list[Decision] = []
    for m in modules:
        header, made = clean_text(m.header, vocab)
        decisions += made
        fields: dict[str, str] = {}
        for key, raw in m.fields.items():
            fields[key], made = clean_text(raw, vocab)
            decisions += made
        cleaned.append(
            CleanModule(
                pn=m.pn,
                module_id=m.module_id,
                page_start=m.page_start,
                page_end=m.page_end,
                header=header,
                fields=fields,
                field_pages=m.field_pages,
            )
        )
    return cleaned, decisions


def read_fields(path: Path) -> list[ModuleFields]:
    with path.open(encoding="utf-8") as f:
        return [ModuleFields.model_validate_json(line) for line in f if line.strip()]


def write_jsonl(records: Iterable[BaseModel], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(record.model_dump_json() + "\n")
