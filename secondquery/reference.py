"""Independent, local reference for the specified study only.

Read the four CSVs directly, without the product's parser, mappings, SQL or
date shifting. The return value contains source identifiers. Do not serialize,
print or expose it through an API. An oracle disagreement warrants investigation,
not tuning either path against a previously reported count.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

_DRUG = re.compile(r"\b(?:metformin|glucophage)\b", re.IGNORECASE)
_NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]{1,10})?|\.[0-9]{1,10})")
_ISO = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-]([0-9]{2}:[0-5][0-9]))?)?"
)
_LIMIT = Decimal("5.7")

# Frozen negative controls for this study. These are the supplied non-metformin
# product codes, not a copy of the production code-to-ingredient mapping.
# A label alone cannot turn one of these products into metformin.
_OTHER_PRODUCTS = frozenset(
    """
    1000126 1014676 1014678 1043400 1049221 1049630 1049635 105078 105585 106258
    106892 1091392 1094107 1100184 1114085 1190795 1234995 1359133 1362805 1363309
    1366343 1367439 1373463 141918 1534809 1599803 1601380 1605257 1650142 1652673
    1656354 1659149 1659263 1660014 1665227 1719286 1723208 1729584 1732136 1732186
    1734340 1734919 1735006 1736776 1736854 1740467 1790099 1803932 1804799 1808217
    1809104 1856546 1860154 1860480 1870230 1873983 1940648 1946840 197319 197361
    197378 197541 197591 197604 198014 198031 198240 198405 198767 200033 200064
    2001499 204892 205532 205923 2119714 2123111 235389 241834 243670 259255 308136
    308182 308192 308971 309043 309045 309097 309362 309845 310261 310325 310385
    310436 310798 310965 311372 311700 311989 311995 312615 312617 312938 312961
    313002 313185 313782 313820 313988 314076 314077 314231 389221 477045 483438
    542347 562251 562366 583214 596926 608139 665078 705129 727762 748856 748879
    748962 749762 749785 749882 751905 752899 757594 789980 807283 831533 833036
    833135 834061 834102 834357 849574 855332 856980 856987 857005 861467 865098
    895994 896209 897122 897718 904419 966222 978950 979492 996740 997223 997488 997501
""".split()
)

# Recognize an additional named component independently of its exact product
# or dose. An unrecognized component cannot certify a combination product.
_PARTNER = re.compile(
    r"\b(?:abemaciclib|acetaminophen|albuterol|alendronic acid|alfentanil|allopurinol|"
    r"alteplase|amiodarone|amlodipine|amoxicillin|ampicillin|aspirin|astemizole|"
    r"atomoxetine|atorvastatin|atropine|calcium carbonate|camila|canagliflozin|captopril|"
    r"carbamazepine|carvedilol|cefaclor|cefuroxime|cetirizine|chlorpheniramine|"
    r"cholecalciferol|ciprofloxacin|cisplatin|clavulanate|clonazepam|clopidogrel|"
    r"colchicine|cyclophosphamide|cyclosporine|desflurane|dextromethorphan|diazepam|"
    r"dienogest|digoxin|diphenhydramine|docetaxel|donepezil|dornase alfa|doxorubicin|"
    r"doxycycline|doxylamine|drospirenone|duloxetine|epinephrine|epirubicin|epoetin alfa|"
    r"errin|estradiol valerate|estrostep fe|ethinyl estradiol|etonogestrel|etoposide|"
    r"exemestane|fentanyl|ferrous sulfate|fexofenadine|fluoxetine|fluticasone propionate|"
    r"fulvestrant|furosemide|galantamine|heparin|hyaluronidase-oysk|hydrochlorothiazide|"
    r"hydrocodone|hydrocortisone|ibuprofen|insulin human isophane|insulin lispro|isoflurane|"
    r"jolivette|kyleena|letrozole|leucovorin|leuprolide|levonorgestrel|levora|levothyroxine|"
    r"liletta|liraglutide|lisinopril|loratadine|losartan|medroxyprogesterone|memantine|"
    r"meperidine|mestranol|methotrexate|methylphenidate|midazolam|milnacipran|mirena|"
    r"morphine|naproxen|natazia|neratinib|nicotine|nitrofurantoin|nitroglycerin|"
    r"norelgestromin|norethindrone|norethynodrel|norgestimate|norinyl|nuvaring|"
    r"ondansetron|ortho tri-cyclen|oxaliplatin|oxycodone|paclitaxel|palbociclib|pancreatin|"
    r"penicillin [gv]|phenazopyridine|piperacillin|prednisone|pregabalin|propofol|pulmozyme|"
    r"regular insulin human|remifentanil|ribociclib|rocuronium|sacubitril|salmeterol|"
    r"seasonique|sertraline|simvastatin|sitagliptin|sodium chloride|sufentanil|tacrine|"
    r"tamoxifen|tazobactam|terfenadine|trastuzumab|trinessa|valsartan|verapamil|verzenio|"
    r"vitamin (?:b ?12|k)|warfarin|yaz|zoledronic acid)\b"
)


def _dose_slash(label: str, position: int) -> bool:
    """Check the unit on each side of a slash independently of dosage amount."""
    before = re.search(r"([a-z]+)$", label[max(0, position - 7) : position].rstrip())
    after = re.match(
        r"(?:([0-9]+(?:\.[0-9]+)?) *)?([a-z][a-z0-9]*)\b", label[position + 1 :].lstrip()
    )
    if not before or not after:
        return False
    if before[1] not in {"mg", "unt", "mcg", "g", "meq", "ml", "unit", "units"}:
        return False
    if after[1]:
        return after[2] == "ml"
    return after[2] in {"ml", "hr", "day", "g", "gm", "actuat", "h", "liter", "m2"}


def _metformin(code: str, description: str) -> bool:
    if code in _OTHER_PRODUCTS or not re.fullmatch(r"[0-9]{1,18}", code):
        return False
    label = " ".join(description.casefold().split())
    if not label:
        return code == "860975"
    if not _DRUG.search(label):
        return False
    # Check words separately from the product recognizer. A denial, allergy
    # or discontinuation notice is not sufficient evidence of an exposure.
    if set(re.findall(r"\w+", label)).intersection(
        {
            "no",
            "not",
            "non",
            "never",
            "without",
            "free",
            "or",
            "unknown",
            "avoid",
            "allergic",
            "allergy",
            "hold",
            "held",
            "stop",
            "stopped",
            "discontinue",
            "discontinued",
            "discontinues",
            "contraindicated",
        }
    ):
        return False
    if code == "860975" and _PARTNER.search(label):
        return False
    # A concentration can name the volume explicitly, e.g. 500mg/5 mL.
    # Test each ingredient separately. Ignore ratios in numeric pack labels.
    start = 0
    for separator in re.finditer(r"\b(?:and|plus|with)\b|[&;|]|(?<!\d)[+/,]|[+/,](?!\d)", label):
        if separator.group() == "/" and _dose_slash(label, separator.start()):
            continue
        part = label[start : separator.start()]
        if not (_DRUG.search(part) or _PARTNER.search(part)):
            return False
        start = separator.end()
    return bool(_DRUG.search(label[start:]) or _PARTNER.search(label[start:]))


def _columns(fields: list[str]) -> list[str]:
    names = [name.strip().upper() for name in fields]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("Ambiguous columns in reference input")
    return names


def _day(raw: str) -> date | None:
    raw = raw.strip()
    match = _ISO.fullmatch(raw)
    # Python 3.14 may advance 24:00 to the following date. Such a timestamp
    # fails this study's strict clock contract and must never alter the day.
    if not match or raw[11:13] > "23" or (match[1] and match[1] > "14:00"):
        return None
    try:
        # Retain the date in its printed offset. Never convert to another zone.
        return datetime.fromisoformat(raw).date()
    except ValueError:
        return None


def _birthdays(folder: Path) -> dict[str, date]:
    birthdays: dict[str, date] = {}
    first: dict[str, list[str]] = {}
    with (folder / "patients.csv").open(encoding="utf-8-sig", newline="") as file:
        data = csv.reader(file, strict=True)
        fields = _columns(next(data))
        person, born = fields.index("ID"), fields.index("BIRTHDATE")
        for values in data:
            key = values[person].strip()
            if key in first:
                if values != first[key]:
                    birthdays.pop(key, None)
                continue
            first[key] = values
            birth = _day(values[born])
            if key and birth:
                birthdays[key] = birth
    return birthdays


def _first_exposure(folder: Path, births: dict[str, date]) -> dict[str, date]:
    first: dict[str, date] = {}
    with (folder / "medications.csv").open(encoding="utf-8-sig", newline="") as file:
        data = csv.reader(file, strict=True)
        fields = _columns(next(data))
        drug = fields.index("DESCRIPTION")
        code = fields.index("CODE")
        person, start = fields.index("PATIENT"), fields.index("START")
        for row in data:
            if not _metformin(row[code].strip(), row[drug]):
                continue
            key = row[person].strip()
            day = _day(row[start])
            if (
                key in births
                and day
                and day >= births[key]
                and (key not in first or day < first[key])
            ):
                first[key] = day
    return first


def _diabetes(folder: Path) -> set[str]:
    matches: set[str] = set()
    with (folder / "conditions.csv").open(encoding="utf-8-sig", newline="") as file:
        data = csv.reader(file, strict=True)
        fields = _columns(next(data))
        code, person, start = map(fields.index, ("CODE", "PATIENT", "START"))
        for row in data:
            if row[code].strip() == "44054006" and (not row[start].strip() or _day(row[start])):
                matches.add(row[person].strip())
    return matches


def _latest_high_test(folder: Path) -> dict[str, date]:
    # The latest qualifying observation is sufficient for an existential
    # "strictly after" predicate. No medication or diagnosis join is used.
    last: dict[str, date] = {}
    with (folder / "observations.csv").open(encoding="utf-8-sig", newline="") as file:
        data = csv.reader(file, strict=True)
        fields = _columns(next(data))
        code, units, kind, value, person, when = map(
            fields.index, ("CODE", "UNITS", "TYPE", "VALUE", "PATIENT", "DATE")
        )
        for row in data:
            if (
                row[code].strip() != "4548-4"
                or row[units].strip() != "%"
                or row[kind].strip().lower() != "numeric"
            ):
                continue
            raw = row[value].strip()
            if not _NUMERIC.fullmatch(raw):
                continue
            try:
                measured = Decimal(raw)
            except InvalidOperation:
                continue
            if not measured.is_finite() or measured.adjusted() >= 14 or measured <= _LIMIT:
                continue
            key = row[person].strip()
            day = _day(row[when])
            if day and (key not in last or last[key] < day):
                last[key] = day
    return last


def oracle(folder: Path) -> tuple[set[str], dict[str, date]]:
    """Return private qualifying keys and earliest starts, including underage starts.

    This is a second interpretation of the study over valid records in the
    supplied files. It never authorizes a release or replaces importer checks.
    """
    births = _birthdays(folder)
    first = _first_exposure(folder, births)
    diagnosed = _diabetes(folder)
    last = _latest_high_test(folder)
    selected = set()
    for person, day in first.items():
        birthday = births[person]
        # A February 29 birthday is reached on March 1 in non-leap years.
        adult = (day.year - 18, day.month, day.day) >= (birthday.year, birthday.month, birthday.day)
        if adult and person in diagnosed and person in last and last[person] > day:
            selected.add(person)
    return selected, first
