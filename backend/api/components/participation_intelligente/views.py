from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from api.components.participation_campagne.models import DemandeParticipationCampagne
from api.components.participation_evenement.models import DemandeParticipationEvenement
from api.components.evenement.models import Evenement
from .attendance_dataset import descriptive_attendance_baseline, extract_attendance_outcomes
from .models import AttendanceDecision, EventAttendanceClosure, EventRegistrationClosure, QRValidationAttempt
from .serializers import AttendanceDecisionSerializer, QRValidationAttemptSerializer
from .services import process_qr_validation


class VerifyParticipationQRView(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def create(self, request):
        status_code, participation, body = process_qr_validation(
            scanner=request.user,
            raw_code=request.data.get("code_qr"),
        )
        if status_code == 200 and participation is not None:
            from api.serializers import DemandeParticipationCampagneSerializer
            from api.serializers.participation_evenement import DemandeParticipationEvenementSerializer

            serializer = DemandeParticipationCampagneSerializer if isinstance(participation, DemandeParticipationCampagne) else DemandeParticipationEvenementSerializer
            body["participation"] = serializer(participation, context={"request": request}).data
            body["message"] = "Présence confirmée."
        return Response(body, status=status_code)


class QRValidationAttemptViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = QRValidationAttemptSerializer
    permission_classes = [permissions.IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if getattr(request.user, "role", None) not in {"organisateur", "admin"} and not request.user.is_staff:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Les statistiques QR sont réservées aux organisateurs et administrateurs.")

    def get_queryset(self):
        user = self.request.user
        qs = QRValidationAttempt.objects.select_related("campagne", "evenement", "scanner")
        if user.is_staff or getattr(user, "role", None) == "admin":
            return qs
        return qs.filter(
            Q(campagne__organisateur=user) | Q(evenement__organisateur=user) | Q(scanner=user)
        ).distinct()

    @action(detail=False, methods=["get"])
    def stats(self, request):
        qs = self.get_queryset()
        return Response({
            "reussies": qs.filter(succeeded=True).count(),
            "echouees": qs.filter(succeeded=False).count(),
            "anomalies": qs.exclude(classification=QRValidationAttempt.Classification.NONE).count(),
            "erreurs_techniques": qs.filter(classification=QRValidationAttempt.Classification.TECHNICAL).count(),
            "comportements_inhabituels": qs.filter(classification=QRValidationAttempt.Classification.UNUSUAL).count(),
        })

    @action(detail=False, methods=["get"])
    def anomalies(self, request):
        page = self.paginate_queryset(self.get_queryset().exclude(classification=QRValidationAttempt.Classification.NONE))
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(self.get_queryset().exclude(classification=QRValidationAttempt.Classification.NONE), many=True).data)


class EventAttendanceViewSet(viewsets.GenericViewSet):
    """Pointage final, décisions d'absence explicites et statistiques d'un événement."""
    queryset = Evenement.objects.all()
    permission_classes = [permissions.IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if getattr(request.user, "role", None) not in {"organisateur", "admin"} and not request.user.is_staff:
            raise PermissionDenied("La gestion du pointage est réservée aux organisateurs et administrateurs.")

    def get_queryset(self):
        user = self.request.user
        qs = Evenement.objects.select_related("campagne", "organisateur")
        if user.is_staff or getattr(user, "role", None) == "admin":
            return qs
        return qs.filter(organisateur=user)

    @action(detail=True, methods=["get", "post"], url_path="cloture-inscriptions")
    def cloture_inscriptions(self, request, pk=None):
        event = self.get_object()
        closure = EventRegistrationClosure.objects.filter(event=event).first()
        if request.method == "GET":
            if closure is None:
                return Response({"inscriptions_cloturees": False})
            return Response({
                "inscriptions_cloturees": True,
                "closed_at": closure.closed_at,
                "accepted_count_at_close": closure.accepted_count_at_close,
                "accepted_real_count_at_close": closure.accepted_real_count_at_close,
                "accepted_demo_count_at_close": closure.accepted_demo_count_at_close,
                "accepted_unknown_count_at_close": closure.accepted_unknown_count_at_close,
                "event_date_at_close": closure.event_date_at_close,
                "capacity_at_close": closure.capacity_at_close,
                "city_at_close": closure.city_at_close,
                "campaign_category_at_close": closure.campaign_category_at_close,
                "has_campaign_at_close": closure.has_campaign_at_close,
            })

        try:
            with transaction.atomic():
                locked_event = Evenement.objects.select_for_update().select_related("campagne").get(pk=event.pk)
                if locked_event.statut == Evenement.Statut.ANNULE:
                    return Response({"detail": "Les inscriptions d'un événement annulé ne peuvent pas être clôturées."}, status=409)
                if locked_event.date_evenement <= timezone.now():
                    return Response({"detail": "Les inscriptions doivent être clôturées avant la date de l'événement."}, status=400)
                if EventRegistrationClosure.objects.filter(event=locked_event).exists():
                    return Response({"detail": "Les inscriptions sont déjà clôturées."}, status=409)

                accepted = DemandeParticipationEvenement.objects.filter(
                    evenement=locked_event, statut=DemandeParticipationEvenement.Statut.ACCEPTEE
                )
                accepted_total = accepted.count()
                real_count = accepted.filter(data_provenance="real").count()
                demo_count = accepted.filter(data_provenance="demo").count()
                unknown_count = accepted.filter(data_provenance="unknown").count()
                closed_at = timezone.now()
                closure = EventRegistrationClosure.objects.create(
                    event=locked_event,
                    closed_at=closed_at,
                    closed_by=request.user,
                    event_date_at_close=locked_event.date_evenement,
                    capacity_at_close=locked_event.capacite,
                    city_at_close=locked_event.ville or "",
                    campaign_category_at_close=locked_event.campagne.categorie if locked_event.campagne_id else "",
                    has_campaign_at_close=locked_event.campagne_id is not None,
                    accepted_count_at_close=accepted_total,
                    accepted_real_count_at_close=real_count,
                    accepted_demo_count_at_close=demo_count,
                    accepted_unknown_count_at_close=unknown_count,
                )
        except IntegrityError:
            return Response({"detail": "Les inscriptions sont déjà clôturées."}, status=409)
        return Response({
            "inscriptions_cloturees": True,
            "closed_at": closure.closed_at,
            "accepted_count_at_close": closure.accepted_count_at_close,
            "accepted_real_count_at_close": closure.accepted_real_count_at_close,
            "accepted_demo_count_at_close": closure.accepted_demo_count_at_close,
            "accepted_unknown_count_at_close": closure.accepted_unknown_count_at_close,
        }, status=200)

    @staticmethod
    def _summary(event):
        accepted = list(
            DemandeParticipationEvenement.objects.filter(
                evenement=event,
                statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
            ).select_related("utilisateur")
        )
        latest = {}
        decisions = AttendanceDecision.objects.filter(
            participation_id__in=[row.pk for row in accepted]
        ).order_by("participation_id", "decided_at", "pk")
        for decision in decisions:
            latest[decision.participation_id] = decision

        rows = []
        present_count = 0
        absent_count = 0
        unknown_count = 0
        for participation in accepted:
            decision = latest.get(participation.pk)
            if participation.date_arrivee is not None:
                outcome = "verified_present"
                present_count += 1
            elif decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED:
                outcome = "explicitly_absent"
                absent_count += 1
            else:
                outcome = "unknown"
                unknown_count += 1
            user = participation.utilisateur
            rows.append({
                "participation_id": participation.pk,
                "participant_name": getattr(user, "nom_complet", "") or f"{user.prenom} {user.last_name}".strip(),
                "outcome": outcome,
                "date_arrivee": participation.date_arrivee,
                "absence_decision_id": decision.pk if decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED else None,
                "absence_confirmed_at": decision.decided_at if decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED else None,
                "absence_confirmed_by": (getattr(decision.decided_by, "nom_complet", "") or decision.decided_by.email) if decision and decision.action == AttendanceDecision.Action.ABSENCE_CONFIRMED else None,
            })
        closure = EventAttendanceClosure.objects.filter(event=event).select_related("closed_by").first()
        decided_count = present_count + absent_count
        rate = round(present_count / decided_count * 100, 1) if decided_count else None
        return {
            "event_id": event.pk,
            "event_date": event.date_evenement,
            "event_status": event.statut,
            "pointage_cloture": closure is not None,
            "cloture_at": closure.closed_at if closure else None,
            "cloture_par": closure.closed_by_id if closure else None,
            "cloture_par_nom": (getattr(closure.closed_by, "nom_complet", "") or closure.closed_by.email) if closure else None,
            "participations_acceptees": len(accepted),
            "presences_verifiees": present_count,
            "absences_confirmees": absent_count,
            "resultats_inconnus": unknown_count,
            "coherent": len(accepted) == present_count + absent_count + unknown_count,
            "taux_presence_resultats_qualifies": rate,
            "denominateur_taux": decided_count,
            "taux_presence_final": round(present_count / len(accepted) * 100, 1) if accepted and unknown_count == 0 else None,
            "participants": rows,
        }

    @action(detail=True, methods=["get"], url_path="pointage")
    def pointage(self, request, pk=None):
        event = self.get_object()
        summary = self._summary(event)
        summary["demo"] = event.data_provenance == "demo"
        summary["synthetic"] = event.data_provenance == "demo"
        return Response(summary)

    @action(detail=True, methods=["post"], url_path="cloturer-pointage")
    def cloturer_pointage(self, request, pk=None):
        event = self.get_object()
        try:
            with transaction.atomic():
                event = Evenement.objects.select_for_update().get(pk=event.pk)
                if event.statut == Evenement.Statut.ANNULE:
                    return Response({"detail": "Le pointage d'un événement annulé ne peut pas être clôturé."}, status=status.HTTP_409_CONFLICT)
                if event.date_evenement > timezone.now():
                    return Response({"detail": "Le pointage ne peut être clôturé qu'après la date de l'événement."}, status=status.HTTP_400_BAD_REQUEST)
                if EventAttendanceClosure.objects.filter(event=event).exists():
                    return Response({"detail": "Le pointage est déjà clôturé."}, status=status.HTTP_409_CONFLICT)
                closure = EventAttendanceClosure.objects.create(
                    event=event,
                    closed_by=request.user,
                    event_date_at_close=event.date_evenement,
                )
        except IntegrityError:
            return Response({"detail": "Le pointage est déjà clôturé."}, status=status.HTTP_409_CONFLICT)
        return Response({"pointage_cloture": True, "cloture_at": closure.closed_at}, status=status.HTTP_200_OK)

    @action(detail=True, methods=["post"], url_path="absences-confirmees")
    def absences_confirmees(self, request, pk=None):
        event = self.get_object()
        ids = request.data.get("participation_ids")
        if not isinstance(ids, list) or not ids or any(isinstance(value, bool) or not str(value).isdigit() for value in ids):
            raise ValidationError({"participation_ids": "Fournissez une liste non vide d'identifiants de participation."})
        ids = [int(value) for value in ids]
        if len(ids) != len(set(ids)):
            raise ValidationError({"participation_ids": "Un identifiant ne peut apparaître qu'une seule fois."})

        with transaction.atomic():
            locked_event = Evenement.objects.select_for_update().get(pk=event.pk)
            if not EventAttendanceClosure.objects.filter(event=locked_event).exists():
                return Response({"detail": "Clôturez d'abord le pointage."}, status=status.HTTP_409_CONFLICT)
            participants = list(
                DemandeParticipationEvenement.objects.select_for_update().filter(
                    evenement=locked_event,
                    statut=DemandeParticipationEvenement.Statut.ACCEPTEE,
                    pk__in=ids,
                )
            )
            if len(participants) != len(ids):
                return Response({"detail": "La sélection contient une participation absente de cet événement ou non acceptée."}, status=status.HTTP_400_BAD_REQUEST)
            if any(row.date_arrivee is not None for row in participants):
                return Response({"detail": "Une présence est déjà vérifiée; elle ne peut pas être confirmée absente."}, status=status.HTTP_409_CONFLICT)

            latest = {}
            for decision in AttendanceDecision.objects.filter(participation_id__in=ids).order_by("participation_id", "decided_at", "pk"):
                latest[decision.participation_id] = decision
            if any(
                latest.get(row.pk) and latest[row.pk].action == AttendanceDecision.Action.ABSENCE_CONFIRMED
                for row in participants
            ):
                return Response({"detail": "Une absence sélectionnée est déjà confirmée."}, status=status.HTTP_409_CONFLICT)
            for row in participants:
                previous = latest.get(row.pk)
                AttendanceDecision.objects.create(
                    participation=row,
                    action=AttendanceDecision.Action.ABSENCE_CONFIRMED,
                    reason=AttendanceDecision.Reason.ORGANIZER_CONFIRMATION,
                    decided_by=request.user,
                    supersedes=previous,
                )
        return Response(self._summary(event), status=status.HTTP_200_OK)


class AttendanceDecisionCorrectionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AttendanceDecision.objects.select_related("participation", "participation__evenement")
    serializer_class = AttendanceDecisionSerializer
    permission_classes = [permissions.IsAuthenticated]

    def check_permissions(self, request):
        super().check_permissions(request)
        if getattr(request.user, "role", None) != "admin" and not request.user.is_staff:
            raise PermissionDenied("Seul un administrateur peut corriger une confirmation d'absence.")

    @action(detail=True, methods=["post"], url_path="corriger-absence")
    def corriger_absence(self, request, pk=None):
        original = self.get_object()
        if original.action != AttendanceDecision.Action.ABSENCE_CONFIRMED:
            return Response({"detail": "Cette décision n'est pas une absence confirmée."}, status=status.HTTP_409_CONFLICT)
        with transaction.atomic():
            participation = DemandeParticipationEvenement.objects.select_for_update().get(pk=original.participation_id)
            latest = AttendanceDecision.objects.filter(participation=participation).order_by("-decided_at", "-pk").first()
            if latest is None or latest.action != AttendanceDecision.Action.ABSENCE_CONFIRMED:
                return Response({"detail": "Cette absence a déjà été corrigée."}, status=status.HTTP_409_CONFLICT)
            correction = AttendanceDecision.objects.create(
                participation=participation,
                action=AttendanceDecision.Action.ABSENCE_REVOKED,
                reason=AttendanceDecision.Reason.ADMINISTRATIVE_CORRECTION,
                decided_by=request.user,
                supersedes=latest,
            )
        return Response({"decision_id": correction.pk, "action": correction.action, "decided_at": correction.decided_at})


class AttendanceDatasetStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if getattr(request.user, "role", None) != "admin" and not request.user.is_staff:
            raise PermissionDenied("L'état global des données de prédiction est réservé aux administrateurs.")
        dataset = extract_attendance_outcomes()
        return Response({
            "summary": dataset["summary"],
            "baseline": descriptive_attendance_baseline(dataset),
            "training_performed": False,
            "model_activated": False,
        })
