"""Conversation router delegating planning turns over HTTP to planner-ml-service."""
import re
from typing import Annotated, Any, Literal

import httpx
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from rag.src.tourism_intent import CITIES as INTENT_CITIES, cities_in
from rag.src.tourism_rag import normalized
from shared.config import reject_nul
from shared.http_hardening import DependencyUnavailable

Language = Literal["fr", "en", "ar"]


def _fold_route(value: str) -> str:
    import unicodedata
    folded = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    folded = folded.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return normalized(folded)


def _ordered_cities_in(message: str) -> list[str]:
    """Return cities found in message sorted by first appearance in text."""
    found = cities_in(message)
    if len(found) <= 1:
        return found
    haystack = f" {_fold_route(message)} "
    positioned: list[tuple[int, str]] = []
    for city in found:
        aliases = INTENT_CITIES.get(city, (city,))
        best = len(haystack) + 1
        for alias in aliases:
            needle = f" {_fold_route(alias)} "
            if needle.strip():
                idx = haystack.find(needle)
                if idx != -1 and idx < best:
                    best = idx
        positioned.append((best, city))
    positioned.sort(key=lambda item: item[0])
    return [city for _, city in positioned]


ROUTE_CUE_PATTERN = re.compile(
    r"\b(?:partir|aller|voyager|trajet|route|itin[ée]raire|vers|jusqu['’]?[àa]|depuis|en route|entre|from|to|travel|go|drive|head)\b"
    r"|من|إلى|الى|سفر|رحلة|طريق|مسار",
    re.IGNORECASE,
)

INTERESTS = {
    "Monument historique": ("monument", "historique", "history", "heritage", "تراث", "تاريخ"),
    "Jardin": ("nature", "jardin", "garden", "park", "طبيعة", "حديقة"),
    "Montagne": ("montagne", "mountain", "randonnée", "hiking", "جبل"),
    "Musée": ("musée", "museum", "متحف"),
    "Attraction touristique": ("activité", "activite", "activity", "activities", "نشاط"),
}
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
NUMBER_WORDS = {
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
    "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "واحد": 1, "واحدة": 1, "اثنان": 2, "اثنين": 2, "ثلاثة": 3, "أربعة": 4, "خمسة": 5,
    "ست": 6, "ستة": 6, "سبع": 7, "سبعة": 7, "ثمان": 8, "ثمانية": 8, "تسع": 9, "تسعة": 9,
    "عشر": 10, "عشرة": 10,
}
COUNT_PATTERN = r"(?:\d{1,2}|" + "|".join(NUMBER_WORDS) + r")"

INTENT_PATTERNS = {
    "replace_visit": r"\b(remplace|remplacer|replace|بد[ّ]?ل|استبدل)\b",
    "replan": r"\b(replan|replanifie|refais|أعد.*خط)\b",
    "modify_trip": r"\b(modifie|ajoute|retire|déplace|change|(?<!se\s)passe(?:r)?\s+(?:[àa]|mon|le|ce|notre)|modify|add|remove|غي[ّ]?ر|أضف|احذف)\b",
    "budget": r"\b(budget|co[uû]t|prix|reste|cost|price|ميزانية|تكلفة|ثمن)\b",
    "proximity": r"\b(proche|proximit|distance|near|close|قريب|مسافة)\b",
    "create_trip": r"\b(voyage|séjour|itinéraire|programme|trip|itinerary|travel|رحلة|برنامج|مسار)\b",
}


class ConversationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Annotated[str, Field(min_length=1, max_length=1200), AfterValidator(reject_nul)]
    language: Language | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    draft: dict[str, Any] | None = None
    confirmation: bool = False


class ConversationResponse(BaseModel):
    kind: Literal["rag", "planner"]
    rag: dict[str, Any] | None = None
    planner: dict[str, Any] | None = None
    state: dict[str, Any] = Field(default_factory=dict)


def detect_intent(message: str) -> str:
    value = message.casefold()
    for intent, words in {
        "replace_visit": ("استبدل", "بدّل"),
        "replan": ("أعد التخطيط",),
        "modify_trip": ("غيّر", "أضف", "احذف"),
        "budget": ("ميزانية", "تكلفة", "ثمن"),
        "proximity": ("قريب", "مسافة"),
        "create_trip": ("رحلة", "برنامج", "مسار"),
    }.items():
        if any(word in value for word in words):
            return intent
    for intent, pattern in INTENT_PATTERNS.items():
        if re.search(pattern, value, re.IGNORECASE):
            return intent
    return "clarify"


def parse_mad_number(value: str) -> float:
    spaced = re.sub(r"[\u00a0\u202f]", " ", value.strip())
    forms = (
        (r"\d+", lambda s: s),
        (r"\d+(?:[.,]\d{1,2})", lambda s: s.replace(",", ".")),
        (r"\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?", lambda s: s.replace(" ", "").replace(",", ".")),
        (r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", lambda s: s.replace(".", "").replace(",", ".")),
        (r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?", lambda s: s.replace(",", "")),
    )
    for pattern, normalize in forms:
        if re.fullmatch(pattern, spaced):
            return float(normalize(spaced))
    raise ValueError("Ambiguous MAD amount")


def extract_trip_state(message: str, previous: dict[str, Any]) -> dict[str, Any]:
    state = {
        k: v
        for k, v in previous.items()
        if k in {"origin", "destination", "days", "travelers", "budget", "interests", "pace", "mobility", "prefer_free"}
    }
    folded = message.translate(ARABIC_DIGITS).casefold()
    ordered_cities = _ordered_cities_in(message)
    if len(ordered_cities) == 1:
        state["destination"] = ordered_cities[0]
    elif len(ordered_cities) >= 2:
        state["origin"] = ordered_cities[0]
        state["destination"] = ordered_cities[1]
    grouped_number = r"(?:\d[\d .\u00a0\u202f,]*\d|\d)"
    for key, pattern in {
        "days": rf"\b({COUNT_PATTERN})\s*(?:jours?|days?|أيام|يوم)\b",
        "travelers": rf"\b({COUNT_PATTERN})\s*(?:personnes?|voyageurs?|people|travell?ers?|أشخاص|شخص)\b",
        "budget": rf"\b({grouped_number})\s*(?:dh|mad|dirhams?|درهم|دراهم)\b",
    }.items():
        match = re.search(pattern, folded, re.IGNORECASE)
        if match:
            if key == "budget":
                try:
                    state[key] = parse_mad_number(match.group(1))
                except ValueError:
                    state.pop("budget", None)
            else:
                token = match.group(1)
                state[key] = int(token) if token.isdigit() else NUMBER_WORDS[token]
    raw_interests = state.get("interests")
    existing = [item for item in raw_interests if isinstance(item, str)] if isinstance(raw_interests, list) else []
    if "interests" in state and not isinstance(raw_interests, list):
        state["interests"] = existing
    found = [category for category, words in INTERESTS.items() if any(word in folded for word in words)]
    if found:
        state["interests"] = list(dict.fromkeys([*existing, *found]))
    if any(word in folded for word in ("tranquille", "doux", "slow", "هادئ")):
        state["pace"] = "slow"
    elif any(word in folded for word in ("actif", "intense", "active", "نشيط")):
        state["pace"] = "active"
    if any(word in folded for word in ("fauteuil", "pmr", "mobilité réduite", "mobilite reduite", "wheelchair", "reduced mobility", "إعاقة")):
        state["mobility"] = "reduced_mobility"
    if any(word in folded for word in ("gratuit", "sans frais", "free", "مجاني", "بالمجان")):
        state["prefer_free"] = True
    return state


def looks_like_planning(message: str, state: dict[str, Any], draft: dict[str, Any] | None) -> bool:
    folded = message.translate(ARABIC_DIGITS).casefold()
    ordered_cities = _ordered_cities_in(message)
    intercity_route = len(ordered_cities) >= 2 and bool(ROUTE_CUE_PATTERN.search(message))
    signals = sum(
        bool(re.search(pattern, folded, re.IGNORECASE))
        for pattern in (
            rf"\b{COUNT_PATTERN}\s*(jours?|days?|أيام|يوم)\b",
            r"\b\d[\d .\u00a0\u202f,]*\s*(?:dh|mad|dirhams?|درهم|دراهم)\b",
            r"\b(voyage|séjour|itinéraire|programme|trip|travel|رحلة|برنامج)\b",
        )
    )
    intent = detect_intent(message)
    if (
        intent == "budget"
        and not draft
        and not signals
        and not intercity_route
        and re.search(r"\b(billet|billets|ticket|tickets|entr[ée]e|tarif|admission)\b|تذكرة|دخول", folded, re.IGNORECASE)
    ):
        return False
    continuation = bool(
        state
        and not draft
        and re.search(rf"\b{COUNT_PATTERN}\s*(personnes?|voyageurs?|people|travell?ers?|أشخاص|شخص)\b", folded, re.IGNORECASE)
    )
    return bool(intercity_route or signals >= 2 or continuation or intent in {"create_trip", "modify_trip", "replace_visit", "replan", "budget", "proximity"})


def _build_draft_payload(state: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    required = [key for key in ("destination", "days", "travelers", "budget") if key not in state]
    if "days" in state and (not isinstance(state["days"], int) or isinstance(state["days"], bool) or not 1 <= state["days"] <= 10):
        required.append("days")
    if "travelers" in state and (not isinstance(state["travelers"], int) or isinstance(state["travelers"], bool) or not 1 <= state["travelers"] <= 50):
        required.append("travelers")
    if "budget" in state and (not isinstance(state["budget"], (int, float)) or isinstance(state["budget"], bool) or not 0 < state["budget"] <= 10_000_000):
        required.append("budget")
    required = list(dict.fromkeys(required))
    if required:
        return None, required
    days, travelers = int(state["days"]), int(state["travelers"])
    pace = state.get("pace", "balanced")
    if pace not in {"slow", "balanced", "active"}:
        return None, ["pace"]
    mobility = state.get("mobility", "standard")
    if mobility not in {"standard", "reduced_mobility"}:
        mobility = "standard"
    prefer_free = bool(state.get("prefer_free", False))
    interests = [item for item in state.get("interests", []) if isinstance(item, str)] if isinstance(state.get("interests"), list) else []
    draft_dict: dict[str, Any] = {
        "destination": state["destination"],
        "days": days,
        "travelers": travelers,
        "interests": interests,
        "pace": pace,
        "mobility": mobility,
        "budget": {
            "budget": state["budget"],
            "travelers": travelers,
            "days": days,
            "prefer_free": prefer_free,
            "costs": [
                {"category": cat, "pricing": "unknown"}
                for cat in ("accommodation", "intercity_transport", "local_transport", "food", "activities")
            ],
        },
    }
    if state.get("origin"):
        draft_dict["origin"] = state["origin"]
    return draft_dict, []


class PlannerClient:
    def __init__(self, base_url: str, timeout: float = 10.0, transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.transport = transport

    def converse(self, payload: dict[str, Any], request_id: str = "") -> dict[str, Any]:
        if not self.base_url:
            raise DependencyUnavailable("Planner service URL is not configured")
        headers = {"X-Request-ID": request_id} if request_id else {}
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
                response = client.post(f"{self.base_url}/api/v1/planner/conversation", json=payload, headers=headers)
        except httpx.HTTPError as error:
            raise DependencyUnavailable("Planner service unavailable") from error
        if response.status_code != 200:
            raise DependencyUnavailable("Planner service error")
        return response.json()


def route_planner_http(planner_client: PlannerClient, payload: ConversationInput, request_id: str = "") -> ConversationResponse | None:
    seed = dict(payload.state)
    if payload.draft:
        draft_budget = payload.draft.get("budget") or {}
        seed = {
            "origin": payload.draft.get("origin"),
            "destination": payload.draft.get("destination"),
            "days": payload.draft.get("days"),
            "travelers": payload.draft.get("travelers"),
            "budget": float(draft_budget["budget"]) if "budget" in draft_budget else None,
            "interests": payload.draft.get("interests", []),
            "pace": payload.draft.get("pace", "balanced"),
            "mobility": payload.draft.get("mobility", "standard"),
            "prefer_free": bool(draft_budget.get("prefer_free", False)),
            **seed,
        }
        if seed.get("origin") is None:
            seed.pop("origin", None)
    state = extract_trip_state(payload.message, seed)
    if not looks_like_planning(payload.message, state, payload.draft):
        return None
    draft_payload, missing = _build_draft_payload(state)
    if missing:
        labels = {
            "origin": "la ville de départ",
            "destination": "la destination",
            "days": "la durée",
            "travelers": "le nombre de voyageurs",
            "budget": "le budget en MAD",
            "pace": "le rythme (slow, balanced ou active)",
        }
        prefix = (
            f"Trajet {state['origin']} → {state['destination']} détecté ! Pour générer l'itinéraire complet avec haltes en route, précisez "
            if state.get("origin") and state.get("destination")
            else "Pour créer le voyage, précisez "
        )
        answer = prefix + ", ".join(labels.get(key, key) for key in missing) + "."
        return ConversationResponse(
            kind="planner",
            planner={"intent": "create_trip", "answer": answer, "requires_confirmation": False, "missing_fields": missing, "plan": None, "tools_used": [], "memory": state},
            state=state,
        )
    intent = detect_intent(payload.message)
    if payload.draft and intent == "clarify":
        intent_message = "modifie mon voyage"
    elif intent in {"clarify", "budget"} and not payload.draft:
        intent_message = "organise un voyage"
    else:
        intent_message = payload.message
    planner_answer = planner_client.converse(
        {
            "message": intent_message,
            "language": payload.language or "fr",
            "draft": draft_payload,
            "confirmation": payload.confirmation,
        },
        request_id=request_id,
    )
    return ConversationResponse(kind="planner", planner=planner_answer, state=state)
