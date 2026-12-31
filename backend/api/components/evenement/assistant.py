"""Hybrid AI assistant for the Evenement module (Gemini REST + deterministic fallback)."""
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from datetime import timedelta

from django.db.models import Count, Q
from django.core.cache import cache
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from django.utils import timezone

from api.models import DemandeParticipationEvenement, Evenement

GEMINI_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TIMEOUT = 30
MAX_TOOL_ROUNDS = 10

TOPIC_SYNONYMS = {
    "ecologie": ["ecologie", "environnement", "plage", "nettoyage", "dechet", "plantation", "jardin", "vert"],
    "education": ["education", "ecole", "cartable", "eleve", "livre", "lire", "etude", "enfant"],
    "solidarite": ["solidarite", "aine", "famille", "couverture", "hygiene", "aide", "social", "jeu"],
    "urgence": ["urgence", "inondation", "crise", "secours", "croissant"],
}

ASSISTANT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string", "description": "Réponse concise et utile en français."},
        "event_ids": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Liste des identifiants d'événements réels mentionnés (max 4).",
        },
        "suggestions": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Suggestions suivantes seulement si utiles. Liste vide pour une question directe.",
        },
        "confidence": {
            "type": "number",
            "description": "Confiance de la réponse (0.0 à 1.0). Si < 0.7, dire 'Je ne suis pas sûr'.",
        },
    },
    "required": ["reply", "event_ids", "suggestions", "confidence"],
}

# ---- Tool definitions for Gemini function calling ----
TOOLS = [
    {
        "type": "function",
        "name": "search_events",
        "description": "Recherche les événements ouverts dans la base de données, avec filtres optionnels par ville, mot-clé, thème, date (weekend, semaine, aujourd'hui, demain) et statut. Retourne une liste d'événements avec leur id, titre, ville, date, places restantes.",
        "parameters": {
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "Ville ou partie de ville à filtrer (ex: Tunis, Sfax, Sousse)."},
                "keyword": {"type": "string", "description": "Mot-clé ou thème à rechercher dans le titre/description (ex: écologie, solidarité, couverture)."},
                "time_window": {
                    "type": "string",
                    "description": "Fenêtre temporelle : 'weekend', 'semaine', 'aujourdhui', 'demain', 'bientot' ou 'tout'.",
                    "enum": ["weekend", "semaine", "aujourdhui", "demain", "bientot", "tout"],
                },
                "only_available": {"type": "boolean", "description": "Si true, seulement les événements avec des places disponibles."},
                "limit": {"type": "integer", "description": "Nombre maximum d'événements à retourner (défaut 5)."},
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "get_user_participations",
        "description": "Récupère les demandes de participation de l'utilisateur connecté, avec leur statut (acceptée, en attente, refusée), l'événement concerné, la date et la ville.",
        "parameters": {
            "type": "object",
            "properties": {
                "status_filter": {
                    "type": "string",
                    "description": "Filtrer par statut : 'acceptee', 'en_attente', 'refusee' ou 'tout'.",
                    "enum": ["acceptee", "en_attente", "refusee", "tout"],
                },
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "get_organizer_events",
        "description": "Récupère les événements créés par l'organisateur connecté, avec le nombre de demandes en attente, les places restantes et les dates.",
        "parameters": {
            "type": "object",
            "properties": {
                "include_stats": {"type": "boolean", "description": "Si true, inclure les statistiques détaillées (taux de remplissage, demandes en attente)."},
            },
            "required": [],
        },
    },
    {
        "type": "function",
        "name": "get_event_details",
        "description": "Récupère les détails complets d'un événement spécifique par son ID : titre, description, date, lieu, ville, capacité, places restantes, organisateur, statut.",
        "parameters": {
            "type": "object",
            "properties": {
                "event_id": {"type": "integer", "description": "L'identifiant de l'événement."},
            },
            "required": ["event_id"],
        },
    },
]


def _normalize(text):
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", plain.lower()).strip()


def _serialize_event_card(event):
    accepted = getattr(event, "nb_acceptees", 0) or 0
    remaining = max(0, (event.capacite or 0) - accepted)
    return {
        "id": event.id,
        "titre": event.titre,
        "ville": event.ville or "",
        "lieu": event.lieu or "",
        "date_evenement": event.date_evenement.isoformat() if event.date_evenement else None,
        "date_fin": event.date_fin.isoformat() if getattr(event, "date_fin", None) else None,
        "statut": event.statut,
        "capacite": event.capacite,
        "nb_participants": accepted,
        "places_restantes": remaining,
        "description": (event.description or "")[:300],
        "organisateur_nom": getattr(event.organisateur, "nom_complet", "") or "",
        "organisateur_email": getattr(event.organisateur, "email", "") or "",
        "campagne": getattr(event.campagne, "titre", "") if getattr(event, "campagne", None) else "",
    }


def _build_context(user):
    """Gather real, role-scoped events and participation context from Django ORM."""
    is_auth = bool(user and getattr(user, "is_authenticated", False))
    role = getattr(user, "role", "visiteur") if is_auth else "visiteur"
    user_city = (getattr(user, "ville", "") or "").strip() if is_auth else ""

    open_qs = (
        Evenement.objects.filter(statut=Evenement.Statut.PLANIFIE, date_evenement__gte=timezone.now())
        .select_related("organisateur")
        .annotate(
            nb_acceptees=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
                distinct=True,
            )
        )
        .order_by("date_evenement")
    )
    if is_auth and role == "organisateur":
        open_qs = open_qs.exclude(organisateur=user)

    open_events = [_serialize_event_card(e) for e in open_qs[:25]]

    my_participations = []
    if is_auth and role in {"citoyen", "organisateur"}:
        parts = (
            DemandeParticipationEvenement.objects.filter(utilisateur=user)
            .exclude(statut=DemandeParticipationEvenement.Statut.ANNULEE)
            .select_related("evenement")
            .order_by("-date_demande")[:20]
        )
        for p in parts:
            my_participations.append({
                "id": p.id,
                "evenement_id": p.evenement_id,
                "titre": p.evenement.titre,
                "ville": p.evenement.ville or "",
                "date_evenement": p.evenement.date_evenement.isoformat() if p.evenement.date_evenement else None,
                "statut": p.statut,
                "type": p.type,
            })

    org_events = []
    if is_auth and role == "organisateur":
        mine = (
            Evenement.objects.filter(organisateur=user)
            .select_related("organisateur")
            .annotate(
                nb_acceptees=Count(
                    "demandes_participation",
                    filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
                    distinct=True,
                ),
                nb_attente=Count(
                    "demandes_participation",
                    filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.EN_ATTENTE),
                    distinct=True,
                ),
            )
            .order_by("date_evenement")[:20]
        )
        for e in mine:
            card = _serialize_event_card(e)
            card["en_attente"] = e.nb_attente or 0
            org_events.append(card)

    accepted_count = sum(1 for p in my_participations if p["statut"] == "acceptee")
    pending_count = sum(1 for p in my_participations if p["statut"] == "en_attente")
    refused_count = sum(1 for p in my_participations if p["statut"] == "refusee")

    def _event_dt(card):
        try:
            return timezone.datetime.fromisoformat(card["date_evenement"]) if card.get("date_evenement") else None
        except (TypeError, ValueError):
            return None

    upcoming = [e for e in open_events if e["places_restantes"] > 0 and _event_dt(e)]
    upcoming.sort(key=lambda e: e["date_evenement"] or "")
    near_city = []
    if user_city:
        city_norm = _normalize(user_city)
        near_city = [e for e in upcoming if city_norm and city_norm in _normalize(e.get("ville", ""))][:3]
    filling_fast = [e for e in upcoming if 0 < e["places_restantes"] <= 5][:3]

    return {
        "role": role,
        "ville_utilisateur": user_city,
        "open_events": open_events,
        "my_participations": my_participations,
        "organizer_events": org_events,
        "summary": {
            "accepted_count": accepted_count,
            "pending_count": pending_count,
            "refused_count": refused_count,
            "next_near_city": near_city[:2],
            "filling_fast": filling_fast,
        },
    }


def _extract_gemini_text(payload):
    if not isinstance(payload, dict):
        return ""
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    outputs = payload.get("outputs")
    if isinstance(outputs, list):
        for item in reversed(outputs):
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                return item["text"]
    steps = payload.get("steps")
    if isinstance(steps, list):
        for step in reversed(steps):
            if not isinstance(step, dict):
                continue
            for part in step.get("outputs") or step.get("content") or []:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    return part["text"]
    return ""


# ---- Tool implementations ----

def _tool_search_events(user, args):
    """Search events with filters. Returns list of event cards."""
    city = (args.get("city") or "").strip()
    keyword = (args.get("keyword") or "").strip()
    time_window = args.get("time_window", "tout")
    only_available = args.get("only_available", False)
    limit = min(args.get("limit", 5), 10)

    qs = Evenement.objects.filter(statut=Evenement.Statut.PLANIFIE).select_related("organisateur")
    qs = qs.annotate(
        nb_acceptees=Count(
            "demandes_participation",
            filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
            distinct=True,
        )
    )

    if city:
        qs = qs.filter(ville__icontains=city)

    if keyword:
        qs = qs.filter(
            Q(titre__icontains=keyword) |
            Q(description__icontains=keyword) |
            Q(lieu__icontains=keyword) |
            Q(ville__icontains=keyword)
        )

    now = timezone.now()
    today = now.date()

    if time_window == "weekend":
        days_ahead = (5 - today.weekday()) % 7
        if days_ahead == 0 and now.time().hour > 23:
            days_ahead = 7
        sat = today + timedelta(days=days_ahead)
        sun = sat + timedelta(days=1)
        qs = qs.filter(date_evenement__date__gte=sat, date_evenement__date__lte=sun)
    elif time_window == "semaine":
        qs = qs.filter(date_evenement__gte=now, date_evenement__lte=now + timedelta(days=7))
    elif time_window == "aujourdhui":
        qs = qs.filter(date_evenement__date=today)
    elif time_window == "demain":
        qs = qs.filter(date_evenement__date=today + timedelta(days=1))
    elif time_window == "bientot":
        qs = qs.filter(date_evenement__gte=now, date_evenement__lte=now + timedelta(days=7))
    else:
        qs = qs.filter(date_evenement__gte=now)

    qs = qs.order_by("date_evenement")

    if only_available:
        results = []
        for e in qs[:limit * 2]:
            card = _serialize_event_card(e)
            if card["places_restantes"] > 0:
                results.append(card)
            if len(results) >= limit:
                break
        return {"events": results, "total_found": len(results), "query_city": city, "query_keyword": keyword, "query_time_window": time_window}
    cards = [_serialize_event_card(e) for e in qs[:limit]]
    return {"events": cards, "total_found": len(cards), "query_city": city, "query_keyword": keyword, "query_time_window": time_window}


def _tool_get_user_participations(user, args):
    """Get user's participations."""
    status_filter = args.get("status_filter", "tout")
    is_auth = bool(user and getattr(user, "is_authenticated", False))
    if not is_auth:
        return {"error": "Utilisateur non authentifié."}

    parts = DemandeParticipationEvenement.objects.filter(utilisateur=user).exclude(
        statut=DemandeParticipationEvenement.Statut.ANNULEE
    ).select_related("evenement").order_by("-date_demande")[:20]

    result = []
    for p in parts:
        if status_filter != "tout" and p.statut != status_filter:
            continue
        result.append({
            "id": p.id,
            "evenement_id": p.evenement_id,
            "titre": p.evenement.titre,
            "ville": p.evenement.ville or "",
            "lieu": p.evenement.lieu or "",
            "date_evenement": p.evenement.date_evenement.isoformat() if p.evenement.date_evenement else None,
            "statut": p.statut,
            "type": p.type,
            "code_qr": str(p.code_qr) if p.code_qr else "",
            "date_demande": p.date_demande.isoformat() if p.date_demande else None,
            "capacite": p.evenement.capacite,
            "places_restantes": max(0, (p.evenement.capacite or 0) - (p.evenement.nb_acceptees if hasattr(p.evenement, "nb_acceptees") else 0)),
        })
    return {"participations": result, "total": len(result), "filter": status_filter}


def _tool_get_organizer_events(user, args):
    """Get organizer's events with stats."""
    is_auth = bool(user and getattr(user, "is_authenticated", False))
    role = getattr(user, "role", "visiteur") if is_auth else "visiteur"
    if not is_auth or role != "organisateur":
        return {"error": "Réservé aux organisateurs."}

    include_stats = args.get("include_stats", True)
    mine = (
        Evenement.objects.filter(organisateur=user)
        .select_related("organisateur")
        .annotate(
            nb_acceptees=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
                distinct=True,
            ),
            nb_attente=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.EN_ATTENTE),
                distinct=True,
            ),
        )
        .order_by("date_evenement")[:20]
    )

    result = []
    for e in mine:
        card = _serialize_event_card(e)
        card["en_attente"] = e.nb_attente or 0
        if include_stats:
            card["taux_remplissage"] = round((e.nb_acceptees or 0) / max(e.capacite or 1, 1) * 100, 1)
            card["demandes_total"] = (e.nb_attente or 0) + (e.nb_acceptees or 0)
        result.append(card)
    return {"events": result, "total": len(result), "organisateur": getattr(user, "nom_complet", "") or ""}


def _tool_get_event_details(user, args):
    """Get full details of a specific event."""
    event_id = args.get("event_id")
    if not event_id:
        return {"error": "event_id requis."}
    try:
        e = Evenement.objects.select_related("organisateur").annotate(
            nb_acceptees=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
                distinct=True,
            )
        ).get(pk=event_id)
    except Evenement.DoesNotExist:
        return {"error": f"Événement {event_id} introuvable."}
    card = _serialize_event_card(e)
    card["description_complete"] = e.description or ""
    card["organisateur_nom"] = getattr(e.organisateur, "nom_complet", "") or ""
    card["organisateur_email"] = getattr(e.organisateur, "email", "") or ""
    card["date_fin"] = e.date_fin.isoformat() if getattr(e, "date_fin", None) else None
    card["nb_demandes_en_attente"] = DemandeParticipationEvenement.objects.filter(
        evenement=e, statut=DemandeParticipationEvenement.Statut.EN_ATTENTE
    ).count()
    card["nb_demandes_acceptees"] = DemandeParticipationEvenement.objects.filter(
        evenement=e, statut=DemandeParticipationEvenement.Statut.ACCEPTEE
    ).count()
    card["nb_demandes_refusees"] = DemandeParticipationEvenement.objects.filter(
        evenement=e, statut=DemandeParticipationEvenement.Statut.REFUSEE
    ).count()
    return card


TOOL_IMPLEMENTATIONS = {
    "search_events": _tool_search_events,
    "get_user_participations": _tool_get_user_participations,
    "get_organizer_events": _tool_get_organizer_events,
    "get_event_details": _tool_get_event_details,
}


def _call_gemini(message, history, context, user):
    """Answer an event-related question using Gemini API with function calling, multi-step reasoning, and conversation memory."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    safe_history = [
        {"role": "user" if h.get("role") == "user" else "assistant", "text": str(h.get("text", ""))[:350]}
        for h in (history or [])[-6:]
        if isinstance(h, dict) and h.get("text")
    ]

    system_instruction = (
        "Tu es l'Assistant Moubedra Événements. Réponds en français, factuel, sans flatterie. "
        "Utilise UNIQUEMENT les données JSON retournées par les outils. N'invente JAMAIS un événement/chiffre/date/lieu. "
        "Question simple → 1 phrase avec le chiffre exact. Ajoute 1 détail concret (ville, date, places) si utile. "
        "event_ids = événements pertinents (vide si chiffre suffit). suggestions = [] pour question directe. "
        "confidence = 0.0-1.0. Si < 0.7, dis 'Je ne suis pas sûr'. "
        "RÈGLE CRITIQUE: Toujours appeler search_events pour les questions sur les événements. "
        "Utilise les résultats des outils pour composer ta réponse. Ne réponds JAMAIS sans données. "
        "Étapes: 1) extraire intention (ville/date/type/action). 2) appeler les outils. 3) analyser les résultats. 4) composer la réponse factuelle. 5) si aucune donnée, le dire franchement. "
        "Exemples: "
        "Q: 'Combien ai-je acceptés ?' → R: 'Vous avez été accepté à 2 événements.' confidence=1.0 suggestions=[] "
        "Q: 'Événement à Tunis ce week-end ?' → R: 'Oui, Cuisine solidaire le 26 déc à Bab El Khadra (24 places).' confidence=1.0 suggestions=[] "
        "Q: 'Quels événements ce week-end ?' → R: 'Aucun événement ouvert prévu cette période.' confidence=1.0 suggestions=[] "
        "Q: 'Comment voir les événements ?' → R: 'Onglet Découvrir pour parcourir, cliquer pour détails, Participer pour s'inscrire. Mes événements pour suivre vos demandes et QR codes.' confidence=1.0 suggestions=[] Q: 'Comment voir le dashboard ?' → R: 'Onglet Organisateur, icône tableau de bord à côté de vos événements pour les stats (taux remplissage, demandes en attente, événements actifs).' confidence=1.0 suggestions=[] "
    )
    # Initial message with context summary (lightweight RAG seed)
    context_summary = {
        "utilisateur": {"role": context["role"], "ville": context["ville_utilisateur"]},
        "resume": context["summary"],
        "historique": safe_history,
        "message": message,
        "nb_evenements_ouverts": len(context["open_events"]),
        "nb_mes_participations": len(context["my_participations"]),
    }

    interaction_id = None
    tool_round = 0

    while tool_round < MAX_TOOL_ROUNDS:
        # Build request
        if interaction_id is None:
            body = {
                "model": model,
                "system_instruction": system_instruction,
                "input": json.dumps(context_summary, ensure_ascii=False),
                "tools": TOOLS,
                "response_format": {
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": ASSISTANT_RESPONSE_SCHEMA,
                },
            }
        else:
            # This shouldn't happen in the loop since we handle function calls below
            break

        req = urllib.request.Request(
            GEMINI_INTERACTIONS_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=GEMINI_TIMEOUT) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, KeyError):
            return None

        interaction_id = raw.get("id")
        status = raw.get("status", "")

        # Extract function calls from steps
        function_calls = []
        for step in raw.get("steps", []):
            if isinstance(step, dict) and step.get("type") == "function_call":
                function_calls.append(step)

        # If no function calls, extract text response
        if not function_calls:
            text = _extract_gemini_text(raw)
            if not text:
                return None
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return None
            if not isinstance(parsed, dict) or not parsed.get("reply"):
                return None
            return parsed

        # Execute function calls and send results back
        function_results = []
        for fc in function_calls:
            func_name = fc.get("name")
            func_args = fc.get("arguments", {})
            call_id = fc.get("id")
            impl = TOOL_IMPLEMENTATIONS.get(func_name)
            if impl:
                if func_name in ("get_user_participations", "get_organizer_events", "get_event_details"):
                    result = impl(user, func_args)
                else:
                    result = impl(user, func_args)
            else:
                result = {"error": f"Outil inconnu: {func_name}"}
            function_results.append({
                "type": "function_result",
                "name": func_name,
                "call_id": call_id,
                "result": json.dumps(result, ensure_ascii=False),
            })

        # Send function results back
        body2 = {
            "model": model,
            "previous_interaction_id": interaction_id,
            "input": function_results,
            "tools": TOOLS,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": ASSISTANT_RESPONSE_SCHEMA,
            },
        }
        req2 = urllib.request.Request(
            GEMINI_INTERACTIONS_URL,
            data=json.dumps(body2).encode("utf-8"),
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req2, timeout=GEMINI_TIMEOUT) as resp:
                raw2 = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, KeyError):
            return None

        interaction_id = raw2.get("id", interaction_id)

        # Check for more function calls
        more_calls = []
        for step in raw2.get("steps", []):
            if isinstance(step, dict) and step.get("type") == "function_call":
                more_calls.append(step)

        if not more_calls:
            text = _extract_gemini_text(raw2)
            if not text:
                return None
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                return None
            if not isinstance(parsed, dict) or not parsed.get("reply"):
                return None
            return parsed

        # Execute more function calls
        function_results = []
        for fc in more_calls:
            func_name = fc.get("name")
            func_args = fc.get("arguments", {})
            call_id = fc.get("id")
            impl = TOOL_IMPLEMENTATIONS.get(func_name)
            if impl:
                result = impl(user, func_args)
            else:
                result = {"error": f"Outil inconnu: {func_name}"}
            function_results.append({
                "type": "function_result",
                "name": func_name,
                "call_id": call_id,
                "result": json.dumps(result, ensure_ascii=False),
            })

        body3 = {
            "model": model,
            "previous_interaction_id": interaction_id,
            "input": function_results,
            "tools": TOOLS,
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": ASSISTANT_RESPONSE_SCHEMA,
            },
        }
        req3 = urllib.request.Request(
            GEMINI_INTERACTIONS_URL,
            data=json.dumps(body3).encode("utf-8"),
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req3, timeout=GEMINI_TIMEOUT) as resp:
                raw3 = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError, KeyError):
            return None

        text = _extract_gemini_text(raw3)
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict) or not parsed.get("reply"):
            return None
        return parsed

    return None


def _date_window(q):
    """Map loose natural-language time phrases to a (start, end) window."""
    from datetime import time as dtime

    now = timezone.now()
    today = now.date()

    weekend_any = ["weekend", "week-end", "week end", "fin de semaine", "ce week"]
    if any(k in q for k in weekend_any):
        days_ahead = (5 - today.weekday()) % 7
        if days_ahead == 0 and now.time() > dtime(23, 0):
            days_ahead = 7
        sat = today + timedelta(days=days_ahead)
        sun = sat + timedelta(days=1)
        return (sat, sun)

    day_aliases = {
        "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4,
        "samedi": 5, "dimanche": 6,
    }
    weekday = next((d for name, d in day_aliases.items() if name in q), None)
    if weekday is not None:
        delta = (weekday - today.weekday()) % 7
        if delta == 0:
            if now.time() <= dtime(12, 0):
                return (today, today)
            delta = 7
        day = today + timedelta(days=delta)
        return (day, day)

    if any(k in q for k in ["ce soir", "soir"]) or "soir" in q:
        end = now.replace(hour=23, minute=59, second=0, microsecond=0)
        if end <= now:
            end = (now + timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
        return (now.date(), end.date() if end.date() == now.date() else end.date())

    if any(k in q for k in ["aujourdhui", "aujourd'hui", "today", "maintenant"]):
        return (today, today)

    if any(k in q for k in ["la semaine", "7 jours", "sept jours", "cette semaine", "prochain", "bientot", "bientôt", "semaine"]):
        return (now.date(), (now + timedelta(days=7)).date())

    return None


def _within_window(event, window):
    if not window or not event.get("date_evenement"):
        return False
    try:
        dt = timezone.datetime.fromisoformat(event["date_evenement"])
    except (TypeError, ValueError):
        return False
    start, end = window
    return start <= dt.date() <= end


def _default_suggestions(role):
    if role == "organisateur":
        return [
            "Quels événements ont besoin de bénévoles ?",
            "Rédige un post pour promouvoir un événement",
            "Événements des autres organisateurs",
        ]
    if role == "citoyen":
        return [
            "Événements près de ma ville",
            "Où aider cette semaine ?",
            "Où en sont mes demandes ?",
        ]
    return [
        "Quels événements sont ouverts ?",
        "Événements écologie ou solidarité",
        "Événements avec places libres",
    ]


def _score_event(event, query_norm, tokens, user_city_norm):
    haystack = _normalize(f"{event['titre']} {event['description']} {event['lieu']} {event['ville']}")
    score = 0
    for tok in tokens:
        if len(tok) >= 3 and tok in haystack:
            score += 3
    for synonyms in TOPIC_SYNONYMS.values():
        if any(s in query_norm for s in synonyms) and any(s in haystack for s in synonyms):
            score += 4
    if user_city_norm and ("ma ville" in query_norm or "pres de" in query_norm or "proche" in query_norm):
        if user_city_norm in _normalize(event["ville"]):
            score += 6
    if event["places_restantes"] > 0:
        score += 1
    return score


def _tfidf_rank_events(query, events):
    """Rank events by TF-IDF cosine similarity to the query (semantic search, no external API)."""
    if not events:
        return []
    corpus = [f"{e.get('titre','')} {e.get('description','')} {e.get('lieu','')} {e.get('ville','')}" for e in events]
    try:
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4))
        tfidf = vectorizer.fit_transform(corpus + [query])
        scores = cosine_similarity(tfidf[-1], tfidf[:-1]).flatten()
        ranked = sorted(zip(scores, events), key=lambda x: x[0], reverse=True)
        return [e for sc, e in ranked if sc > 0.05]
    except Exception:
        return []


def _local_assistant_reply(message, context):
    """Local fallback with reasoning chain: parse intent → try to answer from data → TF-IDF fallback."""
    q = _normalize(message)
    role = context["role"]
    user_city = context["ville_utilisateur"]
    user_city_norm = _normalize(user_city)
    open_events = context["open_events"]
    my_parts = context["my_participations"]
    org_events = context["organizer_events"]
    summary = context.get("summary", {})
    available = [e for e in open_events if e["places_restantes"] > 0] or open_events

    # ---- Reasoning chain step 1: Parse intent ----
    wants_count = any(k in q for k in ["combien", "nombre", "total", "count"])
    wants_city = any(k in q for k in ["ville", "pres de", "proche", "a "])
    wants_weekend = any(k in q for k in ["weekend", "week-end", "week end", "fin de semaine"])
    wants_week = any(k in q for k in ["semaine", "7 jours", "cette semaine", "prochain", "bientot", "bientôt"])
    wants_today = any(k in q for k in ["aujourd'hui", "aujourdhui", "today", "maintenant", "ce soir"])
    wants_status = any(k in q for k in ["statut", "demande", "accepte", "refuse", "attente", "mes participation", "mes evenement"])
    wants_organizer = any(k in q for k in ["organis", "mes evenement", "gerer", "gérer", "tableau", "dashboard"])
    wants_help = any(k in q for k in ["comment", "aide", "guide", "expliquer", "comment faire", "comment voir", "comment participer", "comment s'inscrire"])

    # ---- Reasoning chain step 2: Try to answer from data ----
    # Count questions
    if wants_count and not wants_city and not wants_weekend and not wants_week:
        if wants_status or "participation" in q or "demande" in q:
            acc = summary.get("accepted_count", 0)
            pend = summary.get("pending_count", 0)
            ref = summary.get("refused_count", 0)
            total = acc + pend + ref
            if total > 0:
                return {"reply": f"Vous avez {total} demande(s) active(s) : {acc} acceptée(s), {pend} en attente et {ref} refusée(s).", "events": [e for e in open_events if e["id"] in {p["evenement_id"] for p in my_parts}][:3], "suggestions": []}
            else:
                return {"reply": "Vous n'avez aucune demande active pour le moment.", "events": [e for e in open_events if e["places_restantes"] > 0][:3], "suggestions": []}
        # Total events count
        if "total" in q or "combien" in q:
            total_open = len(open_events)
            available = len([e for e in open_events if e["places_restantes"] > 0])
            return {"reply": f"Il y a {total_open} événement(s) ouvert(s) au total, dont {available} avec des places disponibles.", "events": open_events[:3], "suggestions": []}

    # City-specific count
    if wants_count and wants_city:
        cities = { _normalize(e["ville"]) for e in open_events if e.get("ville") }
        asked_city = next((c for c in cities if c and c in q), None)
        if not asked_city:
            for t in [t for t in q.split() if len(t) >= 3]:
                hit = next((c for c in cities if c and (t in c or c in t)), None)
                if hit:
                    asked_city = hit
                    break
        if asked_city:
            city_events = [e for e in open_events if asked_city in _normalize(e.get("ville", ""))]
            city_available = [e for e in city_events if e["places_restantes"] > 0]
            city_label = city_events[0]["ville"] if city_events else asked_city.title()
            return {"reply": f"Il y a {len(city_events)} événement(s) à {city_label}, dont {len(city_available)} avec des places disponibles.", "events": city_events[:3], "suggestions": []}

    # How-to questions
    if wants_help:
        if role == "organisateur":
            return {
                "reply": "Dans l'onglet « Organisateur » vous pouvez créer des événements, voir vos demandes reçues, accepter/refuser des participants et consulter le tableau de bord. Dans « Découvrir » vous voyez les événements des autres organisateurs. Cliquez sur un événement pour voir ses détails et gérer les participations.",
                "events": org_events[:3],
                "suggestions": [],
            }
        if role == "citoyen":
            return {
                "reply": "Dans l'onglet « Découvrir » vous pouvez parcourir tous les événements ouverts, filtrer par ville ou thème, et cliquer sur un événement pour vous inscrire. Dans « Mes événements » vous suivez vos demandes (acceptée, en attente, refusée) et récupérez vos QR codes. Utilisez la barre de recherche pour trouver un événement précis.",
                "events": [],
                "suggestions": [],
            }
        return {
            "reply": "Sur la page Événements, l'onglet « Découvrir » liste tous les événements ouverts. Cliquez sur un événement pour voir ses détails et vous inscrire. Connectez-vous pour accéder à « Mes événements » et suivre vos participations.",
            "events": [],
            "suggestions": [],
        }

    # Dashboard questions
    if wants_organizer and any(k in q for k in ["dashboard", "tableau", "voir mes", "statistique"]):
        if role == "organisateur":
            return {
                "reply": "Le tableau de bord organisateur est accessible depuis l'onglet « Organisateur » de la page Événements. Cliquez sur l'icône tableau de bord à côté de vos événements pour voir les statistiques : taux de remplissage, demandes en attente, événements actifs et événements à promouvoir.",
                "events": [],
                "suggestions": [],
            }
        return {
            "reply": "Le tableau de bord est réservé aux organisateurs. En tant que citoyen, vous pouvez consulter vos participations dans l'onglet « Mes événements » et parcourir les événements dans « Découvrir ».",
            "events": [],
            "suggestions": [],
        }

    # Organizer insights
    if role == "organisateur" and wants_organizer:
        if not org_events:
            return {
                "reply": "Vous n'avez pas encore créé d'événement. Cliquez sur « Créer un événement » dans l'onglet Organisateur pour commencer.",
                "events": [],
                "suggestions": [],
            }
        pending = sum(e.get("en_attente", 0) for e in org_events)
        open_low = [e for e in org_events if e["statut"] == "planifie" and e["places_restantes"] > 0]
        open_low.sort(key=lambda e: e["places_restantes"], reverse=True)
        lines = [f"Vous gérez {len(org_events)} événement(s) avec {pending} demande(s) en attente de réponse."]
        if open_low:
            top = open_low[0]
            lines.append(f"« {top['titre']} » a encore {top['places_restantes']} place(s) libre(s).")
        return {"reply": " ".join(lines), "events": (open_low or org_events)[:3], "suggestions": []}

    # Participant status
    if wants_status:
        if not my_parts:
            return {
                "reply": "Vous n'avez aucune demande active pour le moment. Voici quelques événements ouverts à découvrir :",
                "events": [e for e in open_events if e["places_restantes"] > 0][:3],
                "suggestions": [],
            }
        acc = [p for p in my_parts if p["statut"] == "acceptee"]
        wait = [p for p in my_parts if p["statut"] == "en_attente"]
        ref = [p for p in my_parts if p["statut"] == "refusee"]
        reply = (
            f"Vous avez {len(my_parts)} demande(s) active(s) : "
            f"{len(acc)} acceptée(s), {len(wait)} en attente et {len(ref)} refusée(s). "
            "Retrouvez vos QR codes et détails dans l'onglet « Mes événements »."
        )
        matched_ids = {p["evenement_id"] for p in my_parts[:3]}
        cards = [e for e in open_events if e["id"] in matched_ids][:3]
        return {"reply": reply, "events": cards, "suggestions": []}

    # Time filter
    window = _date_window(q)
    if window is not None:
        soon = [e for e in open_events if e["places_restantes"] > 0 and _within_window(e, window)]
        soon.sort(key=lambda e: e["date_evenement"] or "")
        chosen = soon[:3]
        if not chosen:
            return {"reply": "Aucun événement ouvert n'est prévu pour cette période.", "events": [], "suggestions": []}
        label = "événement(s) ouvert(s) dans cette période"
        reply = f"Voici {len(chosen)} {label} avec des places disponibles :"
        return {"reply": reply, "events": chosen, "suggestions": []}

    # City filter
    cities = { _normalize(e["ville"]) for e in open_events if e.get("ville") }
    asked_city = next((c for c in cities if c and c in q), None)
    if not asked_city:
        for t in [t for t in q.split() if len(t) >= 3]:
            hit = next((c for c in cities if c and (t in c or c in t)), None)
            if hit:
                asked_city = hit
                break
    if asked_city:
        city_hits = [e for e in available if asked_city in _normalize(e.get("ville", ""))]
        city_label = (city_hits[0]["ville"] if city_hits else next((e["ville"] for e in open_events if asked_city in _normalize(e.get("ville",""))), asked_city.title()))
        if city_hits:
            return {"reply": f"Oui. {len(city_hits)} événement(s) ouvert(s) à {city_label} avec des places disponibles.", "events": city_hits[:3], "suggestions": []}
        any_city = [e for e in open_events if asked_city in _normalize(e.get("ville", ""))]
        if any_city:
            return {"reply": f"Il y a {len(any_city)} événement(s) à {city_label}, mais aucun n'a de places disponibles pour le moment.", "events": any_city[:3], "suggestions": []}
        return {"reply": f"Aucun événement ouvert prévu à {city_label} pour le moment.", "events": [], "suggestions": []}

    # Organizer promo draft
    if role == "organisateur" and any(k in q for k in ["redige", "post", "annonce", "publier", "promouvoir", "message"]):
        target = next((e for e in org_events if e["statut"] == "planifie"), org_events[0] if org_events else None)
        if target:
            date_str = target["date_evenement"][:10] if target["date_evenement"] else "bientôt"
            reply = (
                f"Voici une proposition de message pour « {target['titre']} » :\n"
                f"Rejoignez-nous le {date_str} à {target['lieu'] or target['ville']} ! "
                f"Il reste {target['places_restantes']} place(s) sur {target['capacite']} pour agir ensemble. Inscrivez-vous sur moubedra !"
            )
            return {"reply": reply, "events": [target], "suggestions": []}

    # ---- Reasoning chain step 3: TF-IDF semantic fallback for anything else ----
    tfidf_matched = _tfidf_rank_events(message, available)
    if tfidf_matched:
        matched = tfidf_matched[:3]
        reply = f"Voici {len(matched)} événement(s) qui correspondent le mieux à votre demande :"
    else:
        matched = available[:3]
        if matched:
            reply = f"Je n'ai pas trouvé d'événement précis pour votre question, mais voici {len(matched)} événement(s) ouvert(s) :"
        else:
            reply = "Aucun événement ouvert n'est disponible pour le moment."

    if user_city and ("ma ville" in q or "pres de" in q or "proche" in q):
        city_hits = [e for e in available if user_city_norm in _normalize(e["ville"])][:3]
        if city_hits:
            matched = city_hits
            reply = f"Voici {len(matched)} événement(s) ouvert(s) près de {user_city} :"

    return {"reply": reply, "events": matched, "suggestions": []}


def answer_event_question(user, message, history=None):
    """Answer an event-related question using Gemini API with function calling, multi-step reasoning, and conversation memory."""
    user_id = getattr(user, "id", "anon")
    cache_key = f"event_assistant:{user_id}:{hash(message.strip().lower())}"
    cached = cache.get(cache_key)
    if cached is not None:
        cached["source"] = cached.get("source", "gemini") + "_cached"
        return cached

    context = _build_context(user)
    by_id = {e["id"]: e for e in [*context["open_events"], *context["organizer_events"]]}

    gemini_result = _call_gemini(message, history, context, user)
    if gemini_result:
        raw_ids = gemini_result.get("event_ids") or []
        events = []
        for eid in raw_ids:
            try:
                card = by_id.get(int(eid))
            except (TypeError, ValueError):
                card = None
            if card and card not in events:
                events.append(card)
        suggestions = [str(s) for s in (gemini_result.get("suggestions") or []) if str(s).strip()][:3]
        confidence = gemini_result.get("confidence", 1.0)
        reply = str(gemini_result["reply"]).strip()
        if isinstance(confidence, (int, float)) and confidence < 0.7:
            reply = f"Je ne suis pas sûr, mais voici ce que j'ai trouvé : {reply}"
        result = {
            "reply": reply,
            "events": events[:4],
            "suggestions": suggestions,
            "source": "gemini",
            "confidence": confidence,
        }
        cache.set(cache_key, result, 300)  # 5 min cache
        return result

    local = _local_assistant_reply(message, context)
    local["source"] = "local"
    local["confidence"] = 0.85
    cache.set(cache_key, local, 300)  # 5 min cache
    return local