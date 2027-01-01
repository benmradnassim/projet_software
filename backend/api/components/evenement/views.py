"""API endpoints for Evenement."""
from collections import Counter
from datetime import timedelta

from django.db.models import Count, Prefetch, Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from api.models import DemandeParticipationEvenement, Evenement
from api.permissions import CanManageEvenement
from api.serializers.evenement import EvenementSerializer
from api.components.participation_intelligente.models import EventAttendanceClosure, EventRegistrationClosure


_PARTICIPATION_TYPE_LABELS = {
    "benevole": "Bénévole",
    "don_materiel": "Don matériel",
    "accompagnement": "Accompagnement",
    "autre": "Autre",
}


def _compute_rate(part, total):
    return round((part / total) * 100) if total > 0 else 0


def _format_type_counts(counts_map):
    return [
        {"type": code, "label": _PARTICIPATION_TYPE_LABELS.get(code, str(code).capitalize()), "count": count}
        for code, count in sorted(counts_map.items(), key=lambda item: (-item[1], item[0]))
        if count > 0
    ]


def _build_participant_dashboard(user):
    """Aggregate deterministic event participation metrics for a citizen or organizer."""
    demandes = list(
        DemandeParticipationEvenement.objects.filter(utilisateur=user)
        .select_related("evenement")
    )
    actives = [d for d in demandes if d.statut != DemandeParticipationEvenement.Statut.ANNULEE]
    acceptees = [d for d in actives if d.statut == DemandeParticipationEvenement.Statut.ACCEPTEE]
    en_attente = [d for d in actives if d.statut == DemandeParticipationEvenement.Statut.EN_ATTENTE]
    refusees = [d for d in actives if d.statut == DemandeParticipationEvenement.Statut.REFUSEE]

    a_venir = [
        d for d in acceptees
        if d.evenement.statut not in {Evenement.Statut.TERMINE, Evenement.Statut.ANNULE}
    ]
    termines = [d for d in acceptees if d.evenement.statut == Evenement.Statut.TERMINE]

    now = timezone.now()
    soon_cutoff = now + timedelta(days=7)
    cette_semaine = [
        d for d in a_venir
        if now <= d.evenement.date_evenement <= soon_cutoff
    ]

    decides = len(acceptees) + len(refusees)
    taux_acceptation = _compute_rate(len(acceptees), decides)

    type_counts = Counter(d.type or "benevole" for d in actives)
    par_type = _format_type_counts(type_counts)

    city_counts = Counter(
        (d.evenement.ville or "Non précisée").strip() or "Non précisée"
        for d in actives
    )
    par_ville = [
        {"ville": ville, "count": count}
        for ville, count in city_counts.most_common(6)
    ]

    alertes = []
    if en_attente:
        alertes.append({
            "ton": "wait",
            "message": f"{len(en_attente)} demande(s) en attente de validation par les organisateurs.",
        })
    if a_venir:
        alertes.append({
            "ton": "ok",
            "message": f"{len(a_venir)} événement(s) à venir confirmé(s) avec QR code disponible.",
        })
    if refusees:
        alertes.append({
            "ton": "no",
            "message": f"{len(refusees)} demande(s) refusée(s) sur des événements complets ou clôturés.",
        })
    if not actives:
        alertes.append({
            "ton": "info",
            "message": "Aucune participation active pour le moment. Explorez l'onglet Découvrir.",
        })

    evenements = [
        {
            "id": d.evenement_id,
            "participation_id": d.id,
            "titre": d.evenement.titre,
            "ville": d.evenement.ville,
            "date_evenement": d.evenement.date_evenement,
            "date_demande": d.date_demande,
            "evenement_statut": d.evenement.statut,
            "statut": d.statut,
            "type": d.type or "benevole",
            "type_label": _PARTICIPATION_TYPE_LABELS.get(d.type or "benevole", str(d.type or "benevole").capitalize()),
            "raison": getattr(d, "raison", "") or "",
        }
        for d in sorted(actives, key=lambda x: x.evenement.date_evenement, reverse=True)
    ]

    return {
        "total": len(actives),
        "acceptees": len(acceptees),
        "en_attente": len(en_attente),
        "refusees": len(refusees),
        "a_venir": len(a_venir),
        "cette_semaine": len(cette_semaine),
        "termines": len(termines),
        "taux_acceptation": taux_acceptation,
        "par_type": par_type,
        "par_ville": par_ville,
        "evenements": evenements,
        "alertes": alertes,
    }


def _build_organisateur_dashboard(user):
    """Aggregate deterministic event management metrics and alerts for an organizer."""
    events = list(
        Evenement.objects.filter(organisateur=user).annotate(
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
            nb_refusees=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.REFUSEE),
                distinct=True,
            ),
        ).order_by("-nb_acceptees", "date_evenement")
    )

    statut_counts = Counter(e.statut for e in events)
    actifs = [e for e in events if e.statut != Evenement.Statut.ANNULE]
    capacite_totale = sum(e.capacite for e in actifs)
    participants_acceptes = sum(e.nb_acceptees for e in actifs)
    demandes_en_attente = sum(e.nb_attente for e in events)
    demandes_acceptees = sum(e.nb_acceptees for e in events)
    demandes_refusees = sum(e.nb_refusees for e in events)

    type_rows = (
        DemandeParticipationEvenement.objects.filter(evenement__organisateur=user)
        .exclude(statut=DemandeParticipationEvenement.Statut.ANNULEE)
        .values("type")
        .annotate(total=Count("id"))
    )
    type_map = {row["type"] or "benevole": row["total"] for row in type_rows}
    par_type = _format_type_counts(type_map)

    top_evenements = [
        {
            "id": e.id,
            "titre": e.titre,
            "ville": e.ville,
            "statut": e.statut,
            "date_evenement": e.date_evenement,
            "nb_participants": e.nb_acceptees,
            "capacite": e.capacite,
            "taux_remplissage": _compute_rate(e.nb_acceptees, e.capacite),
            "en_attente": e.nb_attente,
        }
        for e in actifs[:6]
    ]

    now = timezone.now()
    soon_cutoff = now + timedelta(days=7)
    presque_complets = [
        e for e in actifs
        if e.statut == Evenement.Statut.PLANIFIE and _compute_rate(e.nb_acceptees, e.capacite) >= 80
    ]
    a_promouvoir = [
        e for e in actifs
        if e.statut == Evenement.Statut.PLANIFIE
        and now <= e.date_evenement <= soon_cutoff
        and _compute_rate(e.nb_acceptees, e.capacite) < 50
    ]

    alertes = []
    if demandes_en_attente > 0:
        alertes.append({
            "ton": "wait",
            "message": f"{demandes_en_attente} demande(s) en attente de votre réponse.",
        })
    if presque_complets:
        alertes.append({
            "ton": "ok",
            "message": f"{len(presque_complets)} événement(s) presque complet(s) (80 % ou plus des places prises).",
        })
    if a_promouvoir:
        alertes.append({
            "ton": "info",
            "message": f"{len(a_promouvoir)} événement(s) dans moins de 7 jours avec encore beaucoup de places libres.",
        })
    if not events:
        alertes.append({
            "ton": "info",
            "message": "Créez votre premier événement pour suivre les inscriptions et les places disponibles.",
        })

    return {
        "total_evenements": len(events),
        "planifies": statut_counts.get(Evenement.Statut.PLANIFIE, 0),
        "complets": statut_counts.get(Evenement.Statut.COMPLET, 0),
        "annules": statut_counts.get(Evenement.Statut.ANNULE, 0),
        "termines": statut_counts.get(Evenement.Statut.TERMINE, 0),
        "evenements_actifs": statut_counts.get(Evenement.Statut.PLANIFIE, 0)
            + statut_counts.get(Evenement.Statut.COMPLET, 0),
        "capacite_totale": capacite_totale,
        "participants_acceptes": participants_acceptes,
        "taux_remplissage": _compute_rate(participants_acceptes, capacite_totale),
        "demandes_en_attente": demandes_en_attente,
        "demandes_acceptees": demandes_acceptees,
        "demandes_refusees": demandes_refusees,
        "taux_acceptation": _compute_rate(demandes_acceptees, demandes_acceptees + demandes_refusees),
        "presque_complets": len(presque_complets),
        "a_promouvoir": len(a_promouvoir),
        "par_type": par_type,
        "top_evenements": top_evenements,
        "alertes": alertes,
    }


class EvenementViewSet(viewsets.ModelViewSet):
    queryset = Evenement.objects.all()
    serializer_class = EvenementSerializer
    permission_classes = [CanManageEvenement]
    filterset_fields = ["statut", "ville", "campagne"]
    search_fields = ["titre", "description", "lieu", "ville"]
    ordering_fields = ["date_evenement", "titre", "capacite"]
    ordering = ["date_evenement"]

    def get_queryset(self):
        user = self.request.user
        qs = Evenement.objects.select_related("organisateur", "campagne").annotate(
            nb_participants_ann=Count(
                "demandes_participation",
                filter=Q(demandes_participation__statut=DemandeParticipationEvenement.Statut.ACCEPTEE),
                distinct=True,
            )
        )
        if user.is_authenticated:
            qs = qs.prefetch_related(
                Prefetch(
                    "demandes_participation",
                    queryset=DemandeParticipationEvenement.objects.filter(utilisateur=user),
                    to_attr="ma_participation_ann",
                )
            )
        if not user.is_authenticated or getattr(user, "role", None) == "citoyen":
            return qs.filter(statut=Evenement.Statut.PLANIFIE)
        if getattr(user, "role", None) == "admin" or user.is_staff:
            return qs
        if getattr(user, "role", None) == "organisateur":
            return qs.filter(Q(statut=Evenement.Statut.PLANIFIE) | Q(organisateur=user))
        return qs.filter(statut=Evenement.Statut.PLANIFIE)

    def perform_create(self, serializer):
        if getattr(self.request.user, "role", None) != "organisateur":
            raise PermissionDenied("Le rôle organisateur est requis pour créer cette ressource.")
        evenement = serializer.save(organisateur=self.request.user)
        if evenement.statut == Evenement.Statut.PLANIFIE:
            evenement.date_publication = timezone.now()
            evenement.save(update_fields=["date_publication", "modifie_le"])

    def perform_update(self, serializer):
        if EventAttendanceClosure.objects.filter(event=serializer.instance).exists():
            raise ValidationError({"detail": "Les informations d'un événement ne peuvent plus être modifiées après clôture du pointage."})
        statut_precedent = serializer.instance.statut
        evenement = serializer.save()
        if (
            evenement.statut == Evenement.Statut.PLANIFIE
            and evenement.date_publication is None
            and statut_precedent != Evenement.Statut.PLANIFIE
        ):
            evenement.date_publication = timezone.now()
            evenement.save(update_fields=["date_publication", "modifie_le"])

    def destroy(self, request, *args, **kwargs):
        event = self.get_object()
        if (
            EventAttendanceClosure.objects.filter(event=event).exists()
            or EventRegistrationClosure.objects.filter(event=event).exists()
        ):
            return Response({"detail": "Un événement avec un pointage ou des inscriptions clôturés ne peut pas être supprimé."}, status=409)
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=["get"], url_path="dashboard-participant", permission_classes=[IsAuthenticated])
    def dashboard_participant(self, request):
        if getattr(request.user, "role", None) not in {"citoyen", "organisateur"}:
            raise PermissionDenied("Ce tableau de bord est réservé aux citoyens et organisateurs.")
        return Response(_build_participant_dashboard(request.user))

    @action(detail=False, methods=["get"], url_path="dashboard-organisateur", permission_classes=[IsAuthenticated])
    def dashboard_organisateur(self, request):
        if getattr(request.user, "role", None) != "organisateur":
            raise PermissionDenied("Le rôle organisateur est requis pour accéder à ce tableau de bord.")
        return Response(_build_organisateur_dashboard(request.user))
