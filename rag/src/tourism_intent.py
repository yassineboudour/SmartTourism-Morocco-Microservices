"""Conservative, deterministic parsing for the demonstration interface."""
import re
import csv
import unicodedata
from pathlib import Path
from dataclasses import dataclass

from rag.src.tourism_rag import OUTSIDE, detect_language, normalized


def _fold(text):
    return normalized("".join(char for char in unicodedata.normalize("NFKD", text)
                              if not unicodedata.combining(char)))

CITIES = {
    "Marrakech": ("marrakech", "marrakesh", "مراكش"),
    "Rabat": ("rabat", "الرباط"),
    "Casablanca": ("casablanca", "الدار البيضاء"),
    "Fès": ("fès", "fes", "fez", "فاس"),
    "Tanger": ("tanger", "tangier", "طنجة"),
    "Agadir": ("agadir", "أكادير", "اكادير"),
    "Meknès": ("meknès", "meknes", "مكناس"),
}

ASSIGNMENTS = Path(__file__).resolve().parents[2] / 'data/processed/morocco_commune_assignments.csv'


def commune_assignments():
    if not ASSIGNMENTS.exists():
        return []
    with ASSIGNMENTS.open(encoding='utf-8', newline='') as file:
        return [row for row in csv.DictReader(file) if row['commune'] not in {'Ceuta', 'Melilla'}]


for row in commune_assignments():
    label = row['commune']
    aliases = tuple(filter(None, (normalized(label), normalized(row['name_ar']))))
    CITIES[label] = tuple(dict.fromkeys((*CITIES.get(label, ()), *aliases)))
_FOLDED_CITIES = [
    (city, tuple(dict.fromkeys(folded for alias in aliases if (folded := _fold(alias)))))
    for city, aliases in CITIES.items()
]
CATEGORIES = (
    (r"monuments?|معالم", ("Monument historique",)),
    (r"(?:lieux|sites) historiques?|historic(?:al)? (?:places?|sites?)|أماكن تاريخية",
     ("Monument historique", "Porte historique", "Château / fortification", "Site archéologique")),
    (r"jardins?|gardens?|حدائق|حديقة|جردة|جردات", ("Jardin",)),
    (r"parcs?|parks?|منتزهات|منتزه", ("Parc",)),
    (r"musées?|museums?|(?:ال)?(?:متاحف|متحف(?:ان|ين)?)", ("Musée",)),
    (r"plages?|beach(?:es)?|شواطئ|شاطئ|بحر|لبحر", ("Plage",)),
    (r"montagnes?|mountains?|جبال|جبل", ("Montagne",)),
)
RECOMMEND = re.compile(
    r"\b(propose\w*|conseill\w*|recommand\w*|recommend\w*|suggest\w*|cherche|visiter|visit|aime|"
    r"bghit nzour|chno nzour|fin nmchi)\b"
    r"|اقترح|أقترح|أوصني|تنصح|أبحث|أزور|زيارة|بغيت نزور|شنو نقدر نزور|فين نمشي|وريني|عطيني|قترح علي",
    re.I,
)
DETAIL = re.compile(r"\bhistoire\b|\bhistory\b|explique|pourquoi|explain|why|تاريخ|لماذا|اشرح|علاش|حكي ليا|عاود ليا", re.I)
COUNT = {"un": 1, "une": 1, "one": 1, "deux": 2, "two": 2, "trois": 3, "three": 3,
         "quatre": 4, "four": 4, "cinq": 5, "five": 5, "six": 6, "sept": 7, "seven": 7,
         "huit": 8, "eight": 8, "neuf": 9, "nine": 9, "dix": 10, "ten": 10,
         "ثلاث": 3, "ثلاثة": 3, "أربع": 4, "أربعة": 4, "خمس": 5, "خمسة": 5}
ARABIC_DUAL = re.compile(r"\b(?:مكان|متحف|حديقت|منتزه|شاطئ|موقع)(?:ين|ان)\b")


@dataclass(frozen=True)
class Intent:
    intent: str
    language: str
    city: str | None
    categories: tuple[str, ...]
    limit: int


def cities_in(text):
    words = f" {_fold(text)} "
    matches = []
    for city, aliases in _FOLDED_CITIES:
        for alias in aliases:
            needle = f" {alias} "
            start = words.find(needle)
            while start != -1:
                matches.append((city, start + 1, start + 1 + len(alias)))
                start = words.find(needle, start + 1)
    return list(dict.fromkeys(city for city, start, end in matches if not any(
        other_start <= start and end <= other_end and (other_start, other_end) != (start, end)
        for _, other_start, other_end in matches)))


def analyze(question, language=None):
    language = language or detect_language(question)
    cities = cities_in(question)
    categories = tuple(dict.fromkeys(category for pattern, labels in CATEGORIES
                                     if re.search(rf"\b(?:{pattern})\b", question, re.I)
                                     for category in labels))
    terms = "|".join(COUNT)
    counted = "|".join(("lieux", "endroits", "places?", "أماكن", *(pattern for pattern, _ in CATEGORIES)))
    numeric = re.search(rf"\b(\d+|{terms})\s+(?=(?:{counted})\b)", question, re.I)
    if numeric:
        value = numeric[1].casefold()
        limit = int(value) if value.isdecimal() and len(value) <= 3 else COUNT.get(value, 11)
    else:
        limit = 2 if ARABIC_DUAL.search(question) else 3
    if OUTSIDE.search(question):
        intent = "out_of_scope"
    elif (not question.strip() or len(cities) > 1 or not 1 <= limit <= 10 or
          re.search(r"\b(sans|except|excluding|avoid)\b|بدون", question, re.I) and RECOMMEND.search(question)):
        intent = "ambiguous"
    elif re.match(r"^\s*(?:أين|اين|فين)\s+(?:يقع|تقع|يوجد|توجد|كاين|كاينة)\s+", question):
        # A category inside an Arabic proper name is not a request for suggestions.
        intent = "documentary"
    elif RECOMMEND.search(question):
        intent = "mixed" if DETAIL.search(question) else "recommendation"
    else:
        intent = "documentary"
    return Intent(intent, language, cities[0] if len(cities) == 1 else None, categories, limit)
