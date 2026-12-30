"""Coordinate catalogue ranking, exact evidence retrieval and grounded prose."""
from dataclasses import asdict, replace
from math import isfinite
import re
from statistics import median
from time import perf_counter

import psycopg

from ml.src.hybrid_recommender import validate_coordinates
from ml.src.service import RecommendationRequest
from rag.src.tourism_intent import CITIES, analyze
from rag.src.tourism_rag import MESSAGES, PRACTICAL, build_context, normalized

TEXT = {
    "fr": ("Précisez la ville ou fournissez un point de départ et indiquez vos préférences si vous en avez.",
           "Aucun lieu confirmé ne correspond à ces critères.",
           "Catégorie", "Distance à vol d’oiseau depuis la référence", "Extrait dans la langue d’origine", "Source documentaire indisponible."),
    "en": ("Please specify the city or provide a starting point, and share any preferences you have.",
           "No confirmed places match these criteria.",
           "Category", "Straight-line distance from the reference point", "Excerpt in the original language", "Documentary evidence unavailable."),
    "ar": ("يرجى تحديد المدينة أو نقطة الانطلاق وذكر تفضيلاتك إن وجدت.",
           "لا توجد أماكن مؤكدة تطابق هذه المعايير.",
           "الفئة", "المسافة المباشرة من النقطة المرجعية", "مقتطف باللغة الأصلية", "المصدر الوثائقي غير متاح."),
}
CLAIM_START = {
    "fr": r"^(?:ce|cet|cette)\s",
    "en": r"^(?:this|it)\s",
    "ar": r"^(?:هذا|هذه)\s",
}
UNVERIFIABLE_FILTER = re.compile(
    r"\b(?:gratuits?|gratuite?s?|free|wheelchair|fauteuil roulant|ouverts? actuellement|open now)\b"
    r"|مجاني|مجانًا|مفتوح الآن|كرسي متحرك", re.I)


def confirmed_cities(corpus, osm):
    """Join explicit locality fields by catalogue ID and OSM external ID."""
    tags = {row["place_id"]: row for row in osm["places"]}
    confirmations = {}
    for row in corpus["places"]:
        pid = row["place_id"]
        locality = (row.get("description_facts") or {}).get("locality", {})
        values = [(locality.get("value"), locality.get("source"))]
        osm_row = tags.get(pid, {})
        if osm_row.get("external_id") == row["external_id"] and row["external_id"]:
            values.append((osm_row["tags"].get("addr:city"), "OSM:addr:city"))
        candidates = {}
        conflicting = False
        for value, source in values:
            if not value:
                continue
            label = normalized(value)
            latin = normalized(re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ ]", " ", value))
            matches = {city for city, aliases in CITIES.items()
                       if label in aliases or (latin in aliases and re.search(r"[؀-ۿⴰ-⵿]", value))}
            if not matches:
                conflicting = True
            for city in matches:
                candidates.setdefault(city, source)
        if len(candidates) == 1 and not conflicting:
            confirmations[pid] = next(iter(candidates.items()))
    return confirmations


class TourismAssistant:
    def __init__(self, recommender, rag, targeted, city_evidence):
        self.recommender, self.rag, self.targeted = recommender, rag, targeted
        self.city_evidence = city_evidence

    def answer(self, question, *, language=None, latitude=None, longitude=None, radius_km=50,
               preferences=(), limit=None):
        started = perf_counter()
        parsed = analyze(question, language)
        if parsed.intent in {"recommendation", "mixed"} and (preferences or limit is not None):
            parsed = replace(parsed, categories=parsed.categories or tuple(dict.fromkeys(preferences)),
                             limit=parsed.limit if limit is None else limit)
        lang = parsed.language
        clarify, empty, category_label, distance_label, excerpt_label, unavailable = TEXT[lang]
        result = {"intent": parsed.intent, "language": lang, "constraints": asdict(parsed),
                  "recommended_places": [], "citations": [], "sources": [], "limitations": [],
                  "model": self.rag.provider.model, "generation_mode": "none",
                  "latency_ms": {"ml": 0.0, "retrieval": 0.0, "generation": 0.0}}

        def finish(answer, status):
            return {**result, "answer": answer, "status": status,
                    "latency_ms": {**result["latency_ms"], "total": (perf_counter() - started) * 1000}}

        if parsed.intent == "out_of_scope":
            return finish(MESSAGES[lang][2], "out_of_scope")
        if parsed.intent == "ambiguous":
            return finish(clarify, "ambiguous")
        if parsed.intent == "documentary":
            reply = self.rag.answer(question, language=lang)
            mode = "llm" if reply["status"] == "answer" and reply["latency_ms"]["generation"] > 0 else (
                "extractive" if reply["status"] in {"excerpt", "answer"} else "none")
            return {**result, **reply, "generation_mode": mode}
        if UNVERIFIABLE_FILTER.search(question):
            result["limitations"].append("requested_eligibility_filter_unverified")
            return finish(MESSAGES[lang][0], "insufficient")

        supplied = latitude is not None and longitude is not None
        if ((latitude is None) != (longitude is None) or
                (not parsed.city and (not supplied or re.search(r"\b(?:in|à|au)\s+\w|في\s+\w", question, re.I)))):
            result["limitations"].append("explicit_location_required")
            return finish(clarify, "ambiguous")
        frame = self.recommender.recommender.places
        allowed = {pid for pid, (city, _) in self.city_evidence.items() if city == parsed.city}
        if parsed.city and not allowed:
            result["limitations"].append("city_membership_unverified")
            return finish(empty, "no_results")
        if parsed.city:
            result["limitations"].append("city_limited_to_confirmed_catalogue_records")
        if not supplied:
            city_rows = frame[frame["id"].isin(allowed)]
            if city_rows.empty:
                return finish(empty, "no_results")
            latitude, longitude = median(city_rows["latitude"]), median(city_rows["longitude"])
        try:
            latitude, longitude = validate_coordinates(latitude, longitude)
            radius_km = float(radius_km)
            if not isfinite(radius_km) or radius_km <= 0:
                raise ValueError("Invalid radius")
        except (ValueError, TypeError):
            result["limitations"].append("invalid_location_or_radius")
            return finish(clarify, "ambiguous")
        result["constraints"].update(latitude=latitude, longitude=longitude, radius_km=radius_km,
                                     reference="user_coordinates" if supplied else "median_of_confirmed_city_records")
        tick = perf_counter()
        try:
            ranked = self.recommender.recommend(RecommendationRequest(
                latitude, longitude, parsed.categories, radius_km=radius_km, top_n=len(frame)
            ))["recommendations"]
        except ValueError:
            result["limitations"].append("invalid_location_or_radius")
            return finish(clarify, "ambiguous")
        result["latency_ms"]["ml"] = (perf_counter() - tick) * 1000
        selected = {}
        for row in ranked:
            pid = row["id"]
            if ((parsed.city and pid not in allowed) or
                    (parsed.categories and row["category"] not in parsed.categories)):
                continue
            selected.setdefault(pid, row)
            if len(selected) == parsed.limit:
                break
        if not selected:
            return finish(empty, "no_results")
        if len(selected) < parsed.limit:
            result["limitations"].append("fewer_confirmed_matches_than_requested")
        tick = perf_counter()
        try:
            hits = self.targeted.fetch(tuple(selected))
        except psycopg.Error:
            hits = []
            result["limitations"].append("postgresql_sources_unavailable")
        result["latency_ms"]["retrieval"] = (perf_counter() - tick) * 1000
        indexed = {}
        for hit in hits:
            pid = hit["place_id"]
            if pid in selected:
                indexed.setdefault(pid, hit)
        documents = [indexed[pid] for pid in selected if pid in indexed and
                     indexed[pid]["description_type"] != "generated_factual"]
        generated = {}
        if documents and not PRACTICAL.search(question):
            reply = self.rag.answer(question, language=lang, selected_rows=documents)
            result["latency_ms"]["generation"] = reply["latency_ms"]["generation"]
            if reply["status"] == "answer":
                # The ranking presentation uses at most one claim per place.
                for citation in reply["citations"]:
                    if not citation.get("statements"):
                        continue
                    for claim, quote in zip(citation["statements"], citation["evidence_quotes"], strict=True):
                        if re.match(CLAIM_START[lang], claim, re.I):
                            generated[citation["place_id"]] = {
                                **citation, "statements": [claim], "evidence_quotes": [quote]}
                            break
                    else:
                        result["limitations"].append("llm_place_name_or_form_rejected")
            else:
                result["limitations"].extend(reply["limitations"] or ["llm_abstained"])
        if PRACTICAL.search(question):
            result["limitations"].append("current_visitor_information_unverified")

        lines = []
        for rank, (pid, row) in enumerate(selected.items(), 1):
            hit = indexed.get(pid)
            score = row["ranking_score"]
            explanation = f"{category_label} · {row['category']}. {distance_label} · {row['distance_km']:.2f} km."
            citation = generated.get(pid)
            mode = "ranking_only"
            if citation:
                explanation += " " + " ".join(citation["statements"])
                mode = "llm"
            elif hit and not PRACTICAL.search(question):
                context, refs = build_context([hit])
                if context:
                    quote = next(iter(context[0]["sentences"].values()))
                    citation = {"place_id": pid, "sources": refs[pid], "evidence_quotes": [quote]}
                    explanation += f" {excerpt_label} · « {quote} »"
                    mode = "extractive"
            kind = hit and hit["description_type"]
            if kind == "generated_factual":
                explanation += " " + MESSAGES[lang][4]
            if not citation:
                explanation += " " + unavailable
            if citation:
                citation = {**citation, "id": len(result["citations"]) + 1}
                result["citations"].append(citation)
                for source in citation["sources"]:
                    if source not in result["sources"]:
                        result["sources"].append(source)
                explanation += f" [{citation['id']}]"
            city, city_source = self.city_evidence.get(pid, (None, None))
            place = {**row, "place_id": pid, "rank": rank, "score": score, "city": city,
                     "city_source": city_source, "explanation": explanation, "explanation_mode": mode,
                     "documentary_status": hit["documentary_status"] if hit else "unverified",
                     "description_type": kind, "quality_flags": hit.get("quality_flags", []) if hit else [],
                     "citations": [citation] if citation else [], "sources": citation["sources"] if citation else []}
            result["recommended_places"].append(place)
            lines.append(f"{rank}. {row['name']} — {explanation}")
        modes = {p["explanation_mode"] for p in result["recommended_places"]}
        result["generation_mode"] = next(iter(modes)) if len(modes) == 1 else "mixed"
        if not generated:
            result["limitations"].append("recommendations_presented_without_llm")
        return finish("\n".join(lines), "answer")
