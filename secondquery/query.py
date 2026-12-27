"""The small public question language and its patient-level evaluation."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal, Self

import duckdb
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .catalog import LABS
from .normalize import INGREDIENTS

# Static vocabulary is independent of prevalence. Never populate menus by
# inspecting the current set of people, their measurements or their histories.
DIAGNOSES = {
    "44054006": "Diabetes",
    "15777000": "Prediabetes",
    "59621000": "Hypertension",
    "55822004": "Hyperlipidemia",
    "195967001": "Asthma",
    "271737000": "Anemia",
    "162864005": "Obesity",
    "433144002": "Chronic kidney disease, stage 3",
}
DRUGS = sorted(
    {drug for ingredients in INGREDIENTS.values() for drug in ingredients} | {"sitagliptin"}
)
OPERATORS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "="}


class Question(BaseModel):
    """A conjunction of one or more predicates. No free expressions or identifiers."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    diagnosis: str | None = Field(default=None, pattern=r"^[1-9][0-9]{5,17}$")
    drug: str | None = Field(default=None, min_length=2, max_length=100)
    min_age: int | None = Field(default=None, ge=0, le=130)
    lab: str | None = Field(default=None, pattern=r"^[0-9]{1,7}-[0-9]$")
    op: Literal["gt", "gte", "lt", "lte", "eq"] | None = None
    threshold: str | None = None
    unit: str | None = Field(default=None, max_length=40)
    after: bool = False
    min_days: int | None = Field(default=None, ge=1, le=36500)
    max_days: int | None = Field(default=None, ge=1, le=36500)

    @field_validator("drug")
    @classmethod
    def ingredient(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.strip().lower().split())
        if v not in DRUGS:
            raise ValueError("Invalid ingredient")
        return v

    @field_validator("threshold", mode="before")
    @classmethod
    def exact_threshold(cls, v: object) -> str | None:
        if v is None:
            return None
        if type(v) is Decimal:
            # JSON numbers may arrive as 1E-10. Check the fixed-point bounds
            # before formatting so a huge exponent cannot expand in memory.
            if not v.is_finite() or v.adjusted() > 13 or v.as_tuple().exponent < -10:
                raise ValueError("Outside decimal precision")
            text = format(v, "f")
        elif type(v) in (str, int):
            text = str(v)
        else:
            raise ValueError("Expected decimal")
        if not re.fullmatch(r"-?[0-9]{1,14}(?:\.[0-9]{1,10})?", text):
            raise ValueError("Expected decimal")
        n = Decimal(text)
        if not n:
            return "0"
        # Decimal.normalize() applies the ambient context and can round a threshold.
        canonical = format(n, "f")
        return canonical.rstrip("0").rstrip(".") if "." in canonical else canonical

    @model_validator(mode="after")
    def combination(self) -> Self:
        if not (self.diagnosis or self.drug or self.lab):
            raise ValueError("Empty question")
        if self.min_age is not None and not self.drug:
            raise ValueError("Age requires a drug")
        if self.after and not (self.drug and self.lab):
            raise ValueError("Evidence after start requires a drug and a lab")
        if (self.min_days is not None or self.max_days is not None) and not self.after:
            raise ValueError("Day window requires after")
        if self.min_days and self.max_days and self.min_days > self.max_days:
            raise ValueError("Invalid follow-up interval")
        lab_fields = (self.lab, self.unit, self.threshold, self.op)
        if any(x is not None for x in lab_fields):
            if not all(lab_fields) or self.lab not in LABS or LABS[self.lab][1] != self.unit:
                raise ValueError("Incomplete or incompatible laboratory predicate")
        return self

    @property
    def custom_code(self) -> str | None:
        """Unreviewed matching code. Never copy caller-supplied digits into a label."""
        return self.diagnosis if self.diagnosis not in DIAGNOSES else None

    def definition(self) -> str:
        parts = []
        if self.diagnosis:
            name = DIAGNOSES.get(self.diagnosis, "Custom SNOMED diagnosis")
            parts.append(f"{name} at any time")
        if self.drug:
            phrase = f"First {self.drug} start"
            if self.min_age is not None:
                phrase += f" at age {self.min_age}+"
            parts.append(phrase)
        if self.lab:
            label = LABS[self.lab][0]
            if self.lab != "4548-4":
                label = f"{label} ({self.lab})"
            phrase = f"{label} {OPERATORS[self.op]} {self.threshold} {self.unit}"
            if self.after:
                first = self.min_days or 1
                if self.max_days:
                    phrase += f" on days {first}–{self.max_days} after start"
                elif first > 1:
                    phrase += f" at least {first} days after start"
                else:
                    phrase += " on a later day"
            parts.append(phrase)
        return " · ".join(parts)


OFFICIAL = Question(
    diagnosis="44054006",
    drug="metformin",
    min_age=18,
    lab="4548-4",
    op="gt",
    threshold="5.7",
    unit="%",
    after=True,
)


def members(con: duckdb.DuckDBPyConnection, question: Question) -> set[str]:
    """Internal only. Start from unique people and use semi-joins to avoid multiplication."""
    q = question
    args = []
    terms = []
    sql = "SELECT p.pid FROM patients p"
    if q.drug:
        # Index first, THEN filter by age. A refill at age 20 cannot undo a start at 17.
        sql += """
            JOIN (
                SELECT pid, min(start_day) AS anchor,
                       arg_min(age_years, start_day) AS start_age
                FROM medications WHERE ingredient = ? GROUP BY pid
            ) AS first_drug ON first_drug.pid = p.pid
        """
        args.append(q.drug)
        if q.min_age is not None:
            terms.append("first_drug.start_age >= ?")
            args.append(q.min_age)
    if q.diagnosis:
        terms.append("EXISTS (SELECT 1 FROM conditions c WHERE c.pid=p.pid AND c.code=?)")
        args.append(q.diagnosis)
    if q.lab:
        # The operator is a constant selected by an enum. All inputs are bound values.
        lab = f"""EXISTS (SELECT 1 FROM observations o WHERE o.pid=p.pid
            AND o.code=? AND o.unit=? AND o.value_num {OPERATORS[q.op]} CAST(? AS DECIMAL(24,10))"""
        args.extend((q.lab, q.unit, q.threshold))
        if q.after:
            lab += " AND (o.day - first_drug.anchor) >= ?"
            args.append(q.min_days or 1)
            if q.max_days is not None:
                lab += " AND (o.day - first_drug.anchor) <= ?"
                args.append(q.max_days)
        terms.append(lab + ")")
    if terms:
        sql += " WHERE " + " AND ".join(terms)
    return {row[0] for row in con.execute(sql, args).fetchall()}
