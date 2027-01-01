from dataclasses import dataclass

from .models import QRValidationAttempt


@dataclass(frozen=True)
class QRRuleResult:
    classification: str
    category: str
    severity: str
    explanation: str


_RULES = {
    QRValidationAttempt.Reason.SUCCESS: QRRuleResult("none", "", "info", "Présence validée."),
    QRValidationAttempt.Reason.MALFORMED: QRRuleResult("technical", "invalid_format", "low", "Le contenu scanné ne correspond pas au format d’un QR de participation."),
    QRValidationAttempt.Reason.UNKNOWN: QRRuleResult("technical", "unknown_code", "low", "Aucune participation ne correspond à ce code."),
    QRValidationAttempt.Reason.WRONG_ORGANIZER: QRRuleResult("unusual", "unauthorized_organizer", "high", "Le code correspond à une participation gérée par un autre organisateur."),
    QRValidationAttempt.Reason.NOT_ACCEPTED: QRRuleResult("unusual", "status_incoherence", "medium", "La participation associée n’est pas acceptée."),
    QRValidationAttempt.Reason.ALREADY_USED: QRRuleResult("unusual", "qr_already_used", "medium", "La présence de cette participation avait déjà été enregistrée."),
    QRValidationAttempt.Reason.UNAUTHORIZED_ROLE: QRRuleResult("unusual", "unauthorized_role", "medium", "Le rôle du compte ne permet pas de valider des QR de présence."),
    QRValidationAttempt.Reason.EVENT_CLOSED: QRRuleResult("unusual", "attendance_closed", "medium", "Le pointage de cet événement est clôturé."),
    QRValidationAttempt.Reason.TOO_EARLY: QRRuleResult("none", "", "info", "Le scan a été refusé car la fenêtre de pointage n'est pas encore ouverte."),
}


def classify_qr_attempt(reason: str, repeated: bool = False) -> QRRuleResult:
    """Classe une tentative avec des règles lisibles, sans score de fraude."""
    base = _RULES[reason]
    if repeated and base.classification == "none":
        return QRRuleResult("unusual", "repeated_attempt", "medium", "Plusieurs tentatives concernant ce même QR ont été observées récemment.")
    if repeated and base.classification == "technical":
        return QRRuleResult("technical", f"{base.category}_repeated", "medium", f"{base.explanation} Plusieurs tentatives concernant ce même QR ont été observées récemment.")
    if repeated and reason == QRValidationAttempt.Reason.ALREADY_USED:
        return QRRuleResult("unusual", "qr_already_used_repeated", "high", f"{base.explanation} Plusieurs tentatives concernant ce même QR ont été observées récemment.")
    if repeated and base.classification == "unusual" and reason != QRValidationAttempt.Reason.ALREADY_USED:
        return QRRuleResult("unusual", f"{base.category}_repeated", "high", f"{base.explanation} Plusieurs tentatives concernant ce même QR ont été observées récemment.")
    return base
