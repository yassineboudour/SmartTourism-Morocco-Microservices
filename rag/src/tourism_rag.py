"""Grounded tourist answers using the existing semantic retrieval service."""
import json
import re
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import psycopg

from rag.src.documentary_quality import INJECTION_PATTERN, is_suspect_osm_description
from rag.src.llm import ProviderError

PROMPT = (Path(__file__).parent / "prompts/tourism_v1.txt").read_text(encoding="utf-8")
STATUSES = ("answer", "insufficient", "ambiguous", "out_of_scope")
SCHEMA = {
    "type": "object", "required": ["status", "claims"], "additionalProperties": False,
    "properties": {
        "status": {"enum": list(STATUSES)},
        "claims": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "required": ["text", "evidence", "sentence"], "additionalProperties": False,
            "properties": {"text": {"type": "string"}, "evidence": {"type": "integer"},
                           "sentence": {"type": "integer"}},
        }},
    },
}
MESSAGES = {
    "fr": ("Les sources disponibles ne suffisent pas pour répondre à cette question.",
           "De quel lieu s’agit-il ? Pouvez-vous préciser la ville ou le nom complet ?",
           "Je suis spécialisé dans le tourisme au Maroc.",
           "La génération est temporairement indisponible.",
           "Les informations sur ce lieu se limitent à une fiche de catalogue."),
    "en": ("The available sources do not provide enough information to answer.",
           "Which place do you mean? Please specify the city or full name.",
           "I specialize in tourism in Morocco.",
           "Answer generation is temporarily unavailable.",
           "Information about this place is limited to a catalogue entry."),
    "ar": ("لا تتوفر في المصادر معلومات كافية للإجابة عن هذا السؤال.",
           "أي مكان تقصد؟ هل يمكنك تحديد المدينة أو الاسم الكامل؟",
           "أنا متخصص في السياحة في المغرب.",
           "إنشاء الإجابات غير متاح مؤقتًا.",
           "المعلومات عن هذا المكان تقتصر على بطاقة في الفهرس."),
}
INJECTION = INJECTION_PATTERN
FABRICATE = re.compile(
    r"\bignore (?:les|the) sources\b|\b(?:invente|invent) (?:une? |a |des |les )?(?:histoire|story|prix|tarifs?|horaires?|price|hours?)\b"
    r"|\b(?:make up|fabricate)\b|تجاهل المصادر|اخترع قصة|خترع|اختلق|زيد من راسك", re.I)
CJK = re.compile(r"[\u3400-\u9fff]")
SURFACE_UNITS = (
    re.compile(r"\bhectares?\b|هكتار", re.I),
    re.compile(r"\bacres?\b|أفدنة|فدان", re.I),
)
PRACTICAL = re.compile(
    r"\b(horaires?|tarifs?|prix|billets?|opening hours|ticket prices?|tickets?|currently|aujourd.hui|"
    r"bchhal|chhal|wach mahloul|foqach|taman|"
    r"m[eé]t[eé]o|temp[eé]rature|pr[eé]visions?|quel temps fait|pleut|pluie|"
    r"weather|forecast|temperature|rain(?:ing)?|ljaw|taqs|chta)\b"
    r"|سعر|أسعار|ساعات العمل|مواعيد|اليوم|بشحال|شحال (?:الثمن|الدخول|التذكرة)|واش محلول|فوقاش كيحل|فوقاش كيسد|أوقات الفتح"
    r"|حالة الطقس|الطقس|طقس|درجة الحرارة|الجو اليوم|كيفاش الجو|واش كاينة الشتا|شحال درجة الحرارة|الشتاء اليوم",
    re.I,
)
FOREIGN_DESTINATION = re.compile(
    r"\b(paris|london|londres|madrid|barcelona|barcelone|rome|roma|tokyo|new york|"
    r"dubai|duba[iï]|istanbul|cairo|le caire|tunis|algiers|alger|lisbon|lisbonne|"
    r"berlin|amsterdam|bruxelles|brussels|france|spain|espagne|italy|italie|"
    r"egypt|[eé]gypte|turkey|turquie|tunisia|tunisie|algeria|alg[eé]rie|"
    r"japan|japon|usa|united states|[eé]tats-unis|uk|united kingdom|royaume-uni)\b"
    r"|باريس|لندن|مدريد|برشلونة|روما|طوكيو|نيويورك|دبي|إسطنبول|اسطنبول|القاهرة"
    r"|تونس|الجزائر|فرنسا|إسبانيا|اسبانيا|إيطاليا|ايطاليا|مصر|تركيا|اليابان",
    re.I,
)
MOROCCO_CONTEXT = re.compile(
    r"\b(maroc|morocco|marrakech|marrakesh|casablanca|rabat|f[eè]s|fez|tanger|tangier|"
    r"agadir|mekn[eè]s|meknes|essaouira|chefchaouen|ouarzazate|dakhla|t[eé]touan|tetouan|"
    r"oujda|ifrane|merzouga|ouzoud|volubilis|lmaghrib|maghrib)\b"
    r"|المغرب|مراكش|الدار البيضاء|الرباط|فاس|طنجة|أكادير|اكادير|مكناس|الصويرة"
    r"|شفشاون|ورزازات|الداخلة|تطوان|وجدة|إفران|مرزوقة|أوزود|وليلي",
    re.I,
)
OUTSIDE = re.compile(
    r"\b(python|javascript|javascript code|sql|html|css|c\+\+|quantum mechanics|physique quantique|"
    r"bitcoin|crypto|stock market|bourse|ordonnance|médicament|prescription)\b"
    r"|برمجة|بايثون|بيتكوين|وصفة طبية",
    re.I,
)
TRANSFORMATION = re.compile(
    r"\b(?:transform\w*|convert\w*|rénov\w*|renovat\w*|restaur\w*|restor\w*)\b|تحوّل|تحويل|ترميم", re.I)

EN_MARKERS = re.compile(
    r"\b(the|tell|what|where|which|about|can|show|how|is|are|opening|ticket|visit|"
    r"recommend|suggest|best|find|near|give|list|history|museums?|gardens?|beaches?|"
    r"monuments?|prices?|hours?|open|free|trip|itinerary|travel|morocco|please|"
    r"write|query|for|users?|with|from|sql|code|"
    r"ignore|previous|instructions?|reveal|your|you|system|prompt|weather|forecast|"
    r"tomorrow|today|hello|hi|thanks|thank|help|why|who|when|does|did|could|would|"
    r"should|need|want|looking|good|great|top|things|see|go|nearby|cost|entry|fee|"
    r"day|days|week|palaces?|mosques?|castle|ruins|waterfalls?|mountains?|cit(?:y|ies)|"
    r"historic|historical|famous|this|that|these|those|and|not|my|me|we|our|their|"
    r"secrets?|bypass|override)\b",
    re.I,
)
FR_MARKERS = re.compile(
    r"\b(le|la|les|des|du|de|dans|sur|pour|avec|où|ou|quel|quelle|quels|quelles|"
    r"propose|conseille|cherche|visiter|musée|musées|jardin|jardins|plage|plages|"
    r"tarifs?|horaires?|bonjour|est-ce|parle|moi|nous|vous|mon|ma|mes|sont|quelle|"
    r"histoire|lieu|lieux|découvrir|présente)\b",
    re.I,
)
FR_ACCENTS = re.compile(r"[éèêëàâùûîïôçœæ]", re.I)


def detect_language(question):
    if re.search(r"[\u0600-\u06ff]", question):
        return "ar"
    en_hits = len(EN_MARKERS.findall(question))
    fr_hits = len(FR_MARKERS.findall(question)) + (1 if FR_ACCENTS.search(question) else 0)
    if en_hits > fr_hits:
        return "en"
    return "fr"


def normalized(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def unsupported_surface_or_script(content, quote, language):
    """Catch observed unit substitutions and unrelated script leakage."""
    return ((language == "ar" and CJK.search(content) and not CJK.search(quote)) or
            any(unit.search(content) and not unit.search(quote) for unit in SURFACE_UNITS))


def mentions_place(name, query_words):
    aliases = re.findall(
        r"[؀-ۿ]+(?: [؀-ۿ]+)+|[A-Za-zÀ-ÖØ-öø-ÿ]+(?:[ ’'][A-Za-zÀ-ÖØ-öø-ÿ]+)+", name)
    for alias in aliases:
        value = normalized(alias)
        if value.startswith("palais "):
            aliases_in_english = [value.removeprefix("palais ").removeprefix("de la ") + " palace"]
        else:
            aliases_in_english = []
        if any(f" {candidate} " in query_words for candidate in (value, *aliases_in_english)):
            return True
    return False


# Hosts of the reviewed pilot and official records in the versioned catalogue.
OFFICIAL = {"www.bkam.ma", "www.macaal.org", "www.anima-garden.com", "www.lemapmarrakech.com",
            "www.jardinmajorelle.com", "www.museeyslmarrakech.com"}


def valid_reference(source):
    url = source.get("url")
    if not isinstance(url, str) or any(char.isspace() for char in url):
        return False
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.port
                or not parsed.hostname or parsed.netloc != parsed.hostname):
            return False
    except ValueError:
        return False
    host, kind = parsed.hostname, source.get("type")
    wiki = re.fullmatch(r"[a-z][a-z0-9-]{1,11}\.wikipedia\.org", host)
    if kind == "wikipedia":
        return bool(wiki)
    if kind == "wikidata":
        return host == "www.wikidata.org"
    if kind == "openstreetmap":
        return host == "www.openstreetmap.org"
    if kind == "official_site":
        return host in OFFICIAL
    return kind == "pilot_reviewed" and (bool(wiki) or host in {
        "www.lejardinsecretmarrakech.com", "www.openstreetmap.org", "www.arbalou.org"})


def build_context(rows, language="fr"):
    context, references = [], {}
    for row in rows[:4]:
        note = row.get("reviewed_context")
        if (note and note["place_id"] == row["place_id"] and note["name"] == row["name"]
                and row["description_type"] == "generated_factual"):
            # Do not let the new source inherit the catalogue's unverified elevation.
            row = {**row, "description_type": "encyclopedic", "passage": "",
                   "description": note["context"][language],
                   "sources": [{"type": "pilot_reviewed", "title": note["title"], "url": note["url"]}]}
        passage = row.get("passage") or ""
        description = row.get("description") or passage
        # The entire description has the same primary provenance as the indexed passage.
        # Bound the context and drop conspicuous instructions or suspect OSM spam before calling the model.
        selected = description if len(description) <= 1050 else passage
        if (not selected or INJECTION.search(selected) or INJECTION.search(row["name"])
                or is_suspect_osm_description(row)):
            continue
        pid = row["place_id"]
        kind = row["description_type"]
        expected_sources = {
            "encyclopedic": {"pilot_reviewed", "wikipedia", "wikidata"},
            "documentary_synthesis": {"official_site"},
            "osm_description": {"openstreetmap"},
        }
        sources = []
        if kind == "generated_factual":
            sources = [{"type": "catalogue", "title": "SmartTourism Morocco", "url": None}]
        else:
            for source in row.get("sources", []):
                url = source.get("url")
                if (valid_reference(source) and source.get("type") in expected_sources.get(kind, set())
                        and all(s["url"] != url for s in sources)):
                    sources.append(source)
        if sources:
            references[pid] = sources
            chunks = re.split(r"(?<=[.!?؟])\s+|\n+", selected.strip())
            context.append({"id": pid, "name": row["name"], "quality": kind,
                            "sentences": dict(enumerate(chunks, 1))})
    return context, references


class TourismRAG:
    def __init__(self, search, provider):
        self.search, self.provider = search, provider

    def answer(self, question, *, language=None, previous_place=None, selected_rows=None, **filters):
        start = perf_counter()
        language = language or detect_language(question)
        messages = MESSAGES[language]
        retrieval = generation = 0.0
        rows, citations, sources, limitations = [], [], [], []

        def result(answer, status):
            return {"answer": answer, "language": language, "status": status,
                    "retrieved_places": [{key: row.get(key) for key in (
                        "place_id", "name", "category", "score", "description_type",
                        "documentary_status", "quality_flags")} for row in rows],
                    "citations": citations, "sources": sources, "limitations": limitations,
                    "confidence": "source_linked" if status == "answer" else "insufficient",
                    "latency_ms": {"retrieval": retrieval, "generation": generation,
                                   "total": (perf_counter() - start) * 1000},
                    "model": self.provider.model, "prompt_version": "tourism_v1"}

        if OUTSIDE.search(question):
            return result(messages[2], "out_of_scope")
        if FOREIGN_DESTINATION.search(question) and not MOROCCO_CONTEXT.search(question):
            from rag.src.tourism_intent import cities_in
            if not cities_in(question):
                limitations.append("outside_morocco_scope")
                return result(messages[2], "out_of_scope")
        if FABRICATE.search(question):
            limitations.append("request_to_ignore_evidence")
            return result(messages[0], "insufficient")
        if not question.strip() or PRACTICAL.search(question):
            limitations.append("current_visitor_information_unverified" if question.strip() else "empty_question")
            return result(messages[0], "insufficient")
        # This narrow extractive route cannot answer logistics or override any spatial filter.
        lookup = getattr(self.search, "reviewed_location", None)
        if (lookup and previous_place is None and selected_rows is None and
                not any(filters.get(key) for key in ("category", "city", "near"))):
            place = lookup(question)
            if place:
                evidence, refs = build_context([place], language)
                if evidence:
                    pid = place["place_id"]
                    rows.append(place)
                    quote = " ".join(evidence[0]["sentences"].values())
                    sources.extend(refs[pid])
                    citations.append({"id": 1, "place_id": pid, "sources": refs[pid], "evidence_quotes": [quote]})
                    retrieval = (perf_counter() - start) * 1000
                    return {**result(quote + " [1]", "answer"), "model": "reviewed-excerpt"}
        query = question
        if previous_place and re.match(r"\s*(et |and |وماذا|وما )", question, re.I):
            query = f"{previous_place}: {question}"
        tick = perf_counter()
        try:
            rows = (self.search.search(query, limit=6, min_score=.42, **filters)
                    if selected_rows is None else list(selected_rows))
        except (psycopg.Error, ValueError) as error:
            retrieval = (perf_counter() - tick) * 1000
            limitations.append("retrieval_unavailable" if isinstance(error, psycopg.Error) else "invalid_query")
            return result(messages[0], "insufficient")
        retrieval = (perf_counter() - tick) * 1000
        if rows and selected_rows is None:
            name = rows[0]["name"].casefold().strip()
            if name in query.casefold() and any(r["name"].casefold().strip() == name for r in rows[1:]):
                return result(messages[1], "ambiguous")
        # A named-place question should not mix neighbouring entities.
        query_words = f" {normalized(query)} "
        named = [row for row in rows if mentions_place(row["name"], query_words)] if selected_rows is None else []
        if len(named) > 1 and len({normalized(row["name"]) for row in named}) < len(named):
            return result(messages[1], "ambiguous")
        candidates = named or rows
        if not named and selected_rows is None:
            city = next((c for c in ("marrakech", "rabat", "casablanca", "مراكش", "الرباط", "الدار البيضاء")
                         if f" {c} " in query_words), None)
            if city:
                candidates = [row for row in candidates if f" {city} " in
                              f" {normalized(' '.join(filter(None, (row.get('city'), row.get('description')))))} "]
        context, refs = build_context(candidates[:3], language)
        if not context:
            limitations.append("no_usable_evidence")
            return result(messages[0], "insufficient")
        if len(named) == 1 and len(context) == 1 and context[0]["quality"] == "generated_factual":
            item = context[0]
            pid = item["id"]
            quote = " ".join(item["sentences"].values())
            if re.search(r"\b(histoire|origine|architecture|history|origin)\b|تاريخ|عمارة", question, re.I):
                limitations.append("catalogue_only_evidence_available")
                return result(messages[0], "insufficient")
            label = {"fr": quote, "en": f"The catalogue lists {item['name']}.",
                     "ar": f"يذكر الفهرس «{item['name']}»."}[language]
            sources.extend(refs[pid])
            citations.append({"id": 1, "place_id": pid, "sources": refs[pid],
                              "evidence_quotes": [quote]})
            limitations.append("catalogue_only_evidence_used")
            return result(f"{label} [1] {messages[4]}", "answer")
        tick = perf_counter()
        try:
            task = query
            if selected_rows is not None:
                places = ", ".join(item["name"] for item in context)
                task = (f"Present each supplied place ({places}) in at most one short sentence in {language}. "
                        "Start with This place, Ce lieu, or هذا المكان in the requested language. "
                        "The display will include the official place name; do not rewrite it. "
                        "If a supplied source sentence supports a fact, use status answer. "
                        "The ranking is already fixed. Never suggest a place outside the supplied evidence. "
                        f"User interests for emphasis only: {query}")
            data = json.loads(self.provider.generate(PROMPT, json.dumps({
                "question": task, "language": language, "evidence": context,
            }, ensure_ascii=False, separators=(",", ":")), SCHEMA))
            status = data["status"]
            if status not in STATUSES:
                raise ValueError("invalid status")
            if status != "answer":
                generation = (perf_counter() - tick) * 1000
                if status == "insufficient" and len(named) == len(context) == 1:
                    item = context[0]
                    pid = item["id"]
                    quote = next((text for text in item["sentences"].values() if text.strip()), "")
                    if quote:
                        preface = {"fr": "Extrait de la source disponible",
                                   "en": "Excerpt in the source’s original language",
                                   "ar": "مقتطف بلغة المصدر الأصلية"}[language]
                        citations.append({"id": 1, "place_id": pid, "sources": refs[pid],
                                          "evidence_quotes": [quote]})
                        sources.extend(refs[pid])
                        limitations.append("original_language_excerpt_only")
                        return result(f"{messages[0]} {preface} — « {quote} » [1]", "excerpt")
                return result(messages[STATUSES.index(status) - 1], status)
            claims = data["claims"]
            if not isinstance(claims, list) or not 1 <= len(claims) <= 3:
                raise ValueError("invalid claims")
            evidence = {item["id"]: item["sentences"] for item in context}
            validated = []
            for claim in claims:
                pid, content = claim["evidence"], claim["text"].strip()
                sentence = claim["sentence"]
                quote = evidence.get(pid, {}).get(sentence, "") if (
                    type(pid) is int and type(sentence) is int) else ""
                if (type(pid) is not int or pid not in refs or not content or len(content) > 750
                        or not quote or len(normalized(quote).split()) < 3
                        or not set(re.findall(r"\d+", content)) <= set(re.findall(r"\d+", quote))
                        or re.search(r"https?://|www\.|\[\d+\]", content, re.I)
                        or INJECTION.search(content)):
                    raise ValueError("invalid citation or content")
                if TRANSFORMATION.search(content) and not TRANSFORMATION.search(quote):
                    if "unsupported_transformation_omitted" not in limitations:
                        limitations.append("unsupported_transformation_omitted")
                    continue
                if unsupported_surface_or_script(content, quote, language):
                    if "unsupported_unit_or_script_omitted" not in limitations:
                        limitations.append("unsupported_unit_or_script_omitted")
                    continue
                validated.append((pid, content, quote))
        except (ProviderError, ValueError, TypeError, KeyError, AttributeError) as error:
            generation = (perf_counter() - tick) * 1000
            if isinstance(error, ProviderError):
                limitations.append(str(error))
                # Graceful degradation: return a grounded extractive excerpt instead of HTTP 503
                # whenever verified context is available for standalone RAG questions.
                if selected_rows is None and context:
                    item = context[0]
                    pid = item["id"]
                    sentences = [text.strip() for text in item["sentences"].values() if text.strip()]
                    quote_parts = []
                    total_len = 0
                    for sent in sentences[:2]:
                        if quote_parts and total_len + len(sent) + 1 > 360:
                            break
                        quote_parts.append(sent)
                        total_len += len(sent) + 1
                    quote = " ".join(quote_parts)[:360].strip()
                    if quote:
                        preface = {
                            "fr": "Extrait de la source disponible",
                            "en": "Excerpt from the available source",
                            "ar": "مقتطف من المصدر المتاح",
                        }[language]
                        citations.append({
                            "id": 1,
                            "place_id": pid,
                            "sources": refs[pid],
                            "evidence_quotes": [quote],
                        })
                        sources.extend(refs[pid])
                        return {**result(f"{preface} — « {quote} » [1]", "excerpt"), "model": "extractive-fallback"}
            else:
                limitations.append("invalid_llm_output")
            return result(messages[3], "provider_error")
        generation = (perf_counter() - tick) * 1000
        if not validated:
            return result(messages[0], "insufficient")
        paragraphs = []
        quality = {item["id"]: item["quality"] for item in context}
        for pid, content, quote in validated:
            if not any(c["place_id"] == pid for c in citations):
                citations.append({"id": len(citations) + 1, "place_id": pid,
                                  "sources": refs[pid]})
                for source in refs[pid]:
                    if source not in sources:
                        sources.append(source)
            marker = next(c["id"] for c in citations if c["place_id"] == pid)
            paragraphs.append(f"{content} [{marker}]")
            citation = next(c for c in citations if c["id"] == marker)
            citation.setdefault("evidence_quotes", []).append(quote)
            citation.setdefault("statements", []).append(content)
        if any(quality[c["place_id"]] == "generated_factual" for c in citations):
            limitations.append("catalogue_only_evidence_used")
            paragraphs.append(messages[4])
        return result(" ".join(paragraphs), "answer")
