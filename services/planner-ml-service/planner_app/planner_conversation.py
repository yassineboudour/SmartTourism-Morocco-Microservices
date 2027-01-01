"""Constrained multilingual intent layer orchestrating typed planner tools."""
import re
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from shared.config import reject_nul

from .budget import calculate
from .trip_planner import TripPlan, TripRequest, generate

Intent = Literal["create_trip", "modify_trip", "budget", "proximity", "replace_visit", "replan", "clarify"]


class PlannerMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Annotated[str, Field(min_length=1, max_length=1200), AfterValidator(reject_nul)]
    language: Literal["fr", "en", "ar"] = "fr"
    draft: TripRequest | None = None
    confirmation: bool = False


class PlannerAnswer(BaseModel):
    intent: Intent
    answer: str
    requires_confirmation: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    plan: TripPlan | None = None
    tools_used: list[str] = Field(default_factory=list)
    memory: dict = Field(default_factory=dict)


PATTERNS = {
    "replace_visit": r"\b(remplace|remplacer|replace|بد[ّ]?ل|استبدل)\b",
    "replan": r"\b(replan|replanifie|refais|أعد.*خط)\b",
    "modify_trip": r"\b(modifie|ajoute|retire|déplace|change|(?<!se\s)passe(?:r)?\s+(?:[àa]|mon|le|ce|notre)|modify|add|remove|غي[ّ]?ر|أضف|احذف)\b",
    "budget": r"\b(budget|co[uû]t|prix|reste|cost|price|ميزانية|تكلفة|ثمن)\b",
    "proximity": r"\b(proche|proximit|distance|near|close|قريب|مسافة)\b",
    "create_trip": r"\b(voyage|séjour|itinéraire|programme|trip|itinerary|travel|رحلة|برنامج|مسار)\b",
}


def detect_intent(message: str) -> Intent:
    value = message.casefold()
    arabic = {
        "replace_visit": ("استبدل", "بدّل"),
        "replan": ("أعد التخطيط",),
        "modify_trip": ("غيّر", "أضف", "احذف"),
        "budget": ("ميزانية", "تكلفة", "ثمن"),
        "proximity": ("قريب", "مسافة"),
        "create_trip": ("رحلة", "برنامج", "مسار"),
    }
    for intent, words in arabic.items():
        if any(word in value for word in words):
            return intent  # type: ignore[return-value]
    for intent, pattern in PATTERNS.items():
        if re.search(pattern, value, re.IGNORECASE):
            return intent  # type: ignore[return-value]
    return "clarify"


def converse(engine, payload: PlannerMessage) -> PlannerAnswer:
    intent = detect_intent(payload.message)
    memory = {"language": payload.language}
    if payload.draft:
        memory.update(
            {
                "destination": payload.draft.destination,
                "days": payload.draft.days,
                "travelers": payload.draft.travelers,
                "pace": payload.draft.pace,
            }
        )
        if payload.draft.origin:
            memory["origin"] = payload.draft.origin
    if intent == "create_trip":
        if not payload.draft:
            return PlannerAnswer(
                intent=intent,
                answer="Précisez la destination, la durée, les voyageurs et le budget.",
                missing_fields=["destination", "days", "travelers", "budget"],
                memory=memory,
            )
        plan = generate(engine, payload.draft)
        if plan.route_summary:
            stops = plan.route_summary.get("en_route_stops", 0)
            msg = (
                f"Voici votre trajet {plan.route_summary['origin']} → {plan.route_summary['destination']} "
                f"avec {stops} halte{'s' if stops > 1 else ''} en route et les visites à destination."
            )
        else:
            msg = "Voici une proposition calculée et optimisée à partir de vos critères."
        return PlannerAnswer(
            intent=intent,
            answer=msg,
            plan=plan,
            tools_used=["recommendation_engine", "itinerary_builder", "budget_engine"],
            memory=memory,
        )
    if intent in {"modify_trip", "replace_visit", "replan"}:
        if not payload.draft:
            return PlannerAnswer(
                intent=intent,
                answer="Aucun voyage actif à modifier.",
                missing_fields=["active_trip"],
                memory=memory,
            )
        if not payload.confirmation:
            return PlannerAnswer(
                intent=intent,
                answer="Cette action modifiera le voyage. Confirmez après avoir vérifié les critères structurés.",
                requires_confirmation=True,
                memory=memory,
            )
        plan = generate(engine, payload.draft)
        suffix = (
            f" ({plan.route_summary['origin']} → {plan.route_summary['destination']})"
            if plan.route_summary
            else ""
        )
        return PlannerAnswer(
            intent=intent,
            answer=f"Voyage recalculé après confirmation{suffix}.",
            plan=plan,
            tools_used=["itinerary_builder", "budget_engine"],
            memory=memory,
        )
    if intent == "budget":
        if not payload.draft:
            return PlannerAnswer(
                intent=intent,
                answer="Indiquez un budget et les coûts connus.",
                missing_fields=["budget"],
                memory=memory,
            )
        result = calculate(payload.draft.budget)
        return PlannerAnswer(
            intent=intent,
            answer=(
                f"Coûts payables connus : {result.payable_total} MAD; solde connu : {result.remaining_known} MAD. "
                + ("Des coûts restent inconnus." if result.unknown_categories else "Tous les coûts déclarés sont chiffrés.")
            ),
            tools_used=["budget_engine"],
            memory=memory,
        )
    if intent == "proximity":
        return PlannerAnswer(
            intent=intent,
            answer="Les proximités du plan utilisent la distance à vol d’oiseau; aucun temps routier exact n’est affirmé.",
            tools_used=["haversine_distance"],
            memory=memory,
        )
    return PlannerAnswer(
        intent="clarify",
        answer="Souhaitez-vous créer, modifier ou chiffrer un voyage ?",
        memory=memory,
    )
