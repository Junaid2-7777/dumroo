"""Reviewable terminology policy. Only clinical vocabulary, never source rows.

The code groups follow the four-file subset. See docs/ingest.md for the
scope of this vocabulary and the treatment of unseen products.
"""

from __future__ import annotations

import re


def _expand(groups: dict[str, str]) -> dict[str, str]:
    result = {}
    for label, codes in groups.items():
        for code in codes.split():
            if code in result:
                raise ValueError("Ambiguous terminology policy.")
            result[code] = label
    return result


UNITS = _expand(
    {
        "%": "10230-1 19926-5 20570-8 2502-3 2708-6 30385-9 4544-3 4548-4 59576-9 66519-0 66524-0 66529-9 66534-9 77606-2 788-0",
        "g/L": "10834-0",
        "mg/g": "14959-1",
        "U/L": "1742-6 1920-8 6768-6",
        "g/dL": "1751-7 2885-2 718-7 786-4",
        "mg/dL": "17861-6 18262-6 19123-9 1975-2 20505-4 2085-9 2093-3 2160-0 2339-0 2345-7 2571-8 3094-0 38483-4 42719-5 49765-1 5792-7 5797-6 5804-0 6299-2",
        "mmol/L": "2028-9 20565-8 2069-3 2075-0 2823-3 2947-0 2951-2 33037-3 6298-4",
        "fL": "21000-5 30428-7 32207-3 32623-1 787-2",
        "ug/L": "2276-4",
        "ug/dL": "2498-4 2500-7",
        "10*6/uL": "26453-1 789-8",
        "K/uL": "26464-8 26515-7",
        "ng/mL": "2857-1 57905-2",
        "kg": "29463-7 74006-8",
        "m[IU]/L": "3016-3",
        "ng/dL": "3024-7",
        "cm": "33728-7 8302-2 9843-4",
        "mm": "33756-8",
        "pg/mL": "33762-6 89579-7",
        "mL/min/{1.73_m2}": "33914-3",
        "{T-score}": "38265-5",
        "kg/m2": "39156-5",
        "{count}": "46240-8",
        "pH": "5803-2",
        "{nominal}": "5811-5 75443-2 84215-3",
        "kU/L": "6075-6 6082-2 6085-5 6095-4 6106-9 6158-0 6189-5 6206-7 6246-3 6248-9 6273-7 6276-0 6833-8 6844-5 7258-7",
        "10*3/uL": "6690-2 777-3",
        "units": "71970-8 71972-4",
        "{score}": "72106-8 72514-3 QOLS",
        "pg": "785-6",
        "Cel": "8310-5",
        "mm[Hg]": "8462-4 8480-6",
        "{#}": "85343-2 85344-0 85352-3",
        "/min": "8867-4 9279-1",
        "a": "DALY QALY",
    }
)

TEXT_CODES = frozenset(
    """
    10480-2 20454-5 21905-5 21906-3 21907-1 21908-9 21924-6
    2514-8 25428-4 28245-9 29303009 32167-9 32465-7 417181009
    44667-4 46288-7 55277-8 5767-9 5770-3 5778-6 5794-3 5799-2
    5802-4 59557-9 63513-6 69453-9 71802-3 72166-2 75325-1
    76690-7 80271-0 85318-4 85319-2 85337-4 85339-0 88020-3
    88021-1 88040-1
""".split()
)
# Text observations never need a unit. Where the source supplies one, only
# that exact marker is meaningful. "null" here is the original literal label.
TEXT_UNITS = _expand(
    {
        "{nominal}": (
            "20454-5 2514-8 25428-4 28245-9 32167-9 32465-7 46288-7 55277-8 "
            "5767-9 5770-3 5778-6 5794-3 5799-2 5802-4 63513-6 71802-3 76690-7"
        ),
        "null": "69453-9",
        "ratio": "85318-4",
    }
)


# Each product contributes one fact per active ingredient. Strength, route,
# package quantity and release duration are deliberately not ingredient names.
_PRODUCTS = _expand(
    {
        "medroxyprogesterone": "1000126",
        "cetirizine": "1014676 1014678",
        "acetaminophen+dextromethorphan+doxylamine": "1043400",
        "acetaminophen+oxycodone": "1049221 1049635",
        "diphenhydramine": "1049630",
        "penicillin g": "105078",
        "methotrexate": "105585",
        "hydrocortisone": "106258",
        "insulin human isophane+regular insulin human": "106892",
        "methylphenidate": "1091392",
        "phenazopyridine": "1094107",
        "donepezil": "1100184 997223",
        "zoledronic acid": "1114085",
        "atropine": "1190795",
        "rocuronium": "1234995",
        "norethindrone+ethinyl estradiol": "1359133",
        "calcium carbonate+cholecalciferol+vitamin k": "1362805",
        "chlorpheniramine": "1363309 477045",
        "levonorgestrel": "1366343 1605257 1856546 807283",
        "etonogestrel+ethinyl estradiol": "1367439",
        "canagliflozin": "1373463",
        "terfenadine": "141918",
        "ethinyl estradiol+norelgestromin": "1534809",
        "donepezil+memantine": "1599803",
        "palbociclib": "1601380",
        "doxycycline": "1650142 1652673",
        "sacubitril+valsartan": "1656354",
        "piperacillin+tazobactam": "1659149",
        "heparin": "1659263",
        "epinephrine": "1660014 1870230",
        "ciprofloxacin": "1665227",
        "furosemide": "1719286 313988",
        "alfentanil": "1723208",
        "remifentanil": "1729584",
        "morphine": "1732136",
        "epirubicin": "1732186",
        "etoposide": "1734340",
        "cyclophosphamide": "1734919",
        "fentanyl": "1735006",
        "oxaliplatin": "1736776",
        "cisplatin": "1736854",
        "ondansetron": "1740467",
        "doxorubicin": "1790099",
        "leucovorin": "1803932",
        "alteplase": "1804799",
        "propofol": "1808217",
        "sufentanil": "1809104",
        "oxycodone": "1860154",
        "docetaxel": "1860480",
        "ribociclib": "1873983",
        "neratinib": "1940648",
        "abemaciclib": "1946840",
        "allopurinol": "197319",
        "amlodipine": "197361 308136",
        "astemizole": "197378",
        "colchicine": "197541",
        "diazepam": "197591 309845",
        "digoxin": "197604",
        "naproxen": "198014 849574",
        "nicotine": "198031",
        "tamoxifen": "198240",
        "ibuprofen": "198405 310965",
        "pancreatin": "198767",
        "carvedilol": "200033",
        "letrozole": "200064",
        "vitamin b12": "2001499",
        "clonazepam": "204892",
        "dornase alfa": "205532",
        "epoetin alfa": "205923",
        "hyaluronidase-oysk+trastuzumab": "2119714",
        "albuterol": "2123111",
        "mestranol+norethynodrel": "235389",
        "cyclosporine": "241834",
        "aspirin": "243670",
        "atorvastatin": "259255",
        "amoxicillin": "308182 308192",
        "carbamazepine": "308971",
        "cefaclor": "309043 309045",
        "cefuroxime": "309097",
        "clopidogrel": "309362",
        "exemestane": "310261",
        "ferrous sulfate": "310325",
        "fluoxetine": "310385",
        "galantamine": "310436",
        "hydrochlorothiazide": "310798",
        "loratadine": "311372 665078",
        "midazolam": "311700",
        "nitrofurantoin": "311989 311995",
        "prednisone": "312615 312617",
        "sertraline": "312938",
        "simvastatin": "312961 314231",
        "sodium chloride": "313002",
        "tacrine": "313185",
        "acetaminophen": "313782 313820",
        "lisinopril": "314076 314077",
        "etonogestrel": "389221",
        "pregabalin": "483438",
        "isoflurane": "542347",
        "amoxicillin+clavulanate": "562251",
        "desflurane": "562366",
        "paclitaxel": "583214",
        "duloxetine": "596926",
        "atomoxetine": "608139",
        "nitroglycerin": "705129",
        "fulvestrant": "727762",
        "drospirenone+ethinyl estradiol": "748856",
        "levonorgestrel+ethinyl estradiol": "748879 749762",
        "norethindrone": "748962 757594 831533",
        "norgestimate+ethinyl estradiol": "749785 751905",
        "norethindrone+mestranol": "749882",
        "leuprolide": "752899",
        "ampicillin": "789980",
        "captopril": "833036",
        "milnacipran": "833135",
        "penicillin v": "834061 834102",
        "amiodarone": "834357",
        "warfarin": "855332",
        "acetaminophen+hydrocodone": "856980 856987 857005",
        "metformin": "860975",
        "meperidine": "861467",
        "insulin lispro": "865098",
        "fluticasone propionate": "895994",
        "fluticasone propionate+salmeterol": "896209",
        "liraglutide": "897122",
        "verapamil": "897718",
        "alendronic acid": "904419",
        "levothyroxine": "966222",
        "estradiol valerate+dienogest": "978950",
        "losartan": "979492",
        "memantine": "996740",
        "fexofenadine": "997488 997501",
    }
)

INGREDIENTS = {code: tuple(name.split("+")) for code, name in _PRODUCTS.items()}

_BRANDS = {
    "estrostep fe": "1359133",
    "nuvaring": "1367439",
    "liletta": "1605257",
    "kyleena": "1856546",
    "verzenio": "1946840",
    "pulmozyme": "205532",
    "yaz": "748856",
    "levora": "748879",
    "camila": "748962",
    "seasonique": "749762",
    "ortho tri-cyclen": "749785",
    "norinyl": "749882",
    "trinessa": "751905",
    "jolivette": "757594",
    "mirena": "807283",
    "errin": "831533",
    "natazia": "978950",
    "glucophage": "860975",
}
# Fallback is bounded to reviewed terms. Never publish a free-text ingredient.
_ALIASES = {name: (name,) for names in INGREDIENTS.values() for name in names}
_ALIASES.update({brand: INGREDIENTS[code] for brand, code in _BRANDS.items()})
_ALIASES.update({"vitamin b 12": ("vitamin b12",), "sitagliptin": ("sitagliptin",)})
_TERM = re.compile(
    r"\b(" + "|".join(re.escape(x) for x in sorted(_ALIASES, key=len, reverse=True)) + r")\b"
)
_STRENGTH = re.compile(
    r"(?<![a-z])(?:mg|unt|mcg|g|meq|ml|units?)\s*/\s*"
    r"(?:(?:[0-9]+(?:\.[0-9]+)?\s*)?ml|hr|day|g|gm|actuat|h|liter|m2)\b"
)
# A product field containing an instruction or a denial cannot establish an
# exposure. Keep identified terms for the affected-question guard.
_AMBIGUOUS = re.compile(
    r"\b(?:no|not|non|never|without|free|or|unknown|avoid|allergic|allergy|"
    r"hold|held|stop|stopped|discontinue[ds]?|contraindicated)\b"
)


def medication(code: str, description: str) -> tuple[tuple[str, ...], str]:
    """Return trusted ingredients plus an audit reason, including conflicts.

    For a conflict, the returned terms identify affected *blocked* queries.
    Unknown codes can use recognized generic ingredients. Reject an unmapped
    component rather than quietly treating the known half as a single drug.
    """
    expected = INGREDIENTS.get(code)
    label = " ".join(description.casefold().split())
    if not label and expected:
        return expected, "code_only"
    names = {name for term in _TERM.findall(label) for name in _ALIASES[term]}
    # Protect strength denominators and fixed package numbers (e.g. 1+50).
    product = re.sub(r"(?<=\d)[+/,](?=\d)", " ", _STRENGTH.sub(" ", label))
    parts = re.split(r"[+/&,;|]|\b(?:and|plus|with)\b", product)
    unresolved = bool(_AMBIGUOUS.search(label)) or any(not _TERM.search(part) for part in parts)
    if expected:
        if set(expected) == names and not unresolved:
            return expected, "reviewed_product"
        return tuple(sorted(set(expected) | names)), "drug_conflict"
    if not names or unresolved:
        return tuple(sorted(names)), "unmapped_drug"
    return tuple(sorted(names)), "generic_fallback"
