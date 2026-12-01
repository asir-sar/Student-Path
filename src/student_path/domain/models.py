"""Typed values of the module catalogue. Every value keeps the catalogue's wording in `raw`."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Season(StrEnum):
    WINTER = "winter"
    SUMMER = "summer"


class Cadence(StrEnum):
    EVERY_SEMESTER = "every_semester"
    YEARLY = "yearly"
    EVERY_OTHER_YEAR = "every_other_year"
    EVERY_2_TO_3_SEMESTERS = "every_2_to_3_semesters"
    IRREGULAR = "irregular"
    DISCONTINUED = "discontinued"


class Group(StrEnum):
    ALGMATH = "AlgMath"
    PROGSOFT = "ProgSoft"
    INFKOMM = "InfKomm"
    ITS = "ITS"
    ITSECREL = "IT-SecRel"
    ALLGBER = "AllgBer"
    COMPULSORY = "Compulsory"


Language = Literal["de", "en"]
InstructionMode = Literal["fixed", "either", "mixed"]
Certainty = Literal["stated", "usual", "probable", "at_least"]


class Title(BaseModel):
    """A module has a German title, an English one, or both."""

    de: str | None = None
    en: str | None = None


class Offering(BaseModel):
    cadence: Cadence
    seasons: list[Season] = []  # empty: the catalogue does not say which semester
    # "usual": "In der Regel ..."; "probable": "vermutlich ..."; "at_least": "Mindestens ..."
    certainty: Certainty = "stated"
    notes: list[str] = []  # e.g. "replaces module X, cannot be credited twice"
    raw: str


class Instruction(BaseModel):
    """Language of instruction.

    "either" means German or English is chosen per course; by the catalogue's rule (p. 2) it
    is English as a rule once a non-German speaker attends. "mixed" means parts differ.
    """

    languages: list[Language]
    mode: InstructionMode
    raw: str


class Teaching(BaseModel):
    """Contact hours in semester hours per week (SWS): "2V + 1Ü" -> lecture 2, exercise 1."""

    lecture: int = 0  # V
    exercise: int = 0  # Ü
    seminar: int = 0  # S
    lab: int = 0  # P
    stated: bool = True  # False: the catalogue gives no SWS (internship, thesis, "-")
    note: str | None = None  # e.g. compulsory attendance and its reasons
    raw: str

    @property
    def total(self) -> int:
        return self.lecture + self.exercise + self.seminar + self.lab


class Workload(BaseModel):
    hours: int
    contact_hours: int | None = None  # the part named Präsenz / contact hours / supervised, if any
    raw: str


class People(BaseModel):
    names: list[str] = []
    all_lecturers: bool = False  # "Alle Dozierende"
    note: str | None = None  # e.g. the faculty in parentheses
    raw: str


class TypedModule(BaseModel):
    """P1.7 output: rule-typed values plus the cleaned texts for the next steps."""

    pn: str
    module_id: str | None
    page_start: int
    page_end: int
    title: Title
    ects: int = Field(ge=1, le=30)
    duration_semesters: int = Field(ge=1, le=2)
    offering: Offering
    instruction: Instruction
    groups: list[Group] = Field(min_length=1)
    teaching: Teaching
    workload: Workload
    convenors: People
    lecturers: People
    has_formal_prereq: bool
    quality_flags: list[str] = []
    fields: dict[str, str]
    field_pages: dict[str, list[int]]
