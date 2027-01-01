# Backend Moubedra (Django)

API Django REST Framework correspondant au diagramme global des classes. Chaque entité possède maintenant un module dédié dans `api/components/<composant>/` avec `models.py`, `views.py`, `serializers.py` et `admin.py`. Le projet utilise SQLite par défaut pour le développement et JWT pour l'authentification de l'API. Les paiements, la génération d'images de QR code et la modération automatisée restent à connecter à des services réels.

## Démarrage sous Windows

```powershell
cd backend
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py makemigrations api
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo
python manage.py runserver
```

API locale : `http://127.0.0.1:8000/api/`. Administration : `http://127.0.0.1:8000/admin/`.

## Authentification

- `POST /api/auth/inscription/` : inscription (e-mail, mot de passe, nom, prénom, téléphone, ville). Le compte est créé au statut `en_attente` et un lien de vérification est envoyé par e-mail.
- `POST /api/auth/verifier-email/` : `jeton` reçu par e-mail (valable 24 h) ; passe le compte à `actif`.
- `POST /api/auth/renvoyer-verification/` : `email` ; renvoie le lien si le compte est encore en attente.
- `POST /api/auth/connexion/` : connexion JWT avec `email` et `password`. Si la 2FA est activée, renvoie `{"2fa_requise": true, "jeton_2fa": ...}` au lieu des jetons.
- `POST /api/auth/connexion/2fa/` : `jeton_2fa` (valable 5 min) et `code` à 6 chiffres de l'application d'authentification ; renvoie `access` et `refresh`.
- `POST /api/auth/mot-de-passe-oublie/` : `email` ; envoie un lien de réinitialisation (même réponse que le compte existe ou non).
- `POST /api/auth/reinitialiser-mot-de-passe/` : `uid`, `jeton`, `nouveau_mot_de_passe`, `confirmation`. Le lien est à usage unique et expire après 30 min.
- `POST /api/auth/renouveler/` : renouvellement du jeton avec `refresh`.
- Envoyer le jeton d'accès dans `Authorization: Bearer <access>`.
- `GET/PATCH /api/utilisateurs/moi/` : consulter ou modifier le profil courant (rôle, statut et date d'inscription non modifiables).
- `POST /api/utilisateurs/moi/mot-de-passe/` : `ancien_mot_de_passe`, `nouveau_mot_de_passe`, `confirmation`.
- `POST /api/utilisateurs/moi/2fa/configurer/` : génère un secret TOTP, renvoie `secret` et `otpauth_uri` (à afficher en QR code).
- `POST /api/utilisateurs/moi/2fa/activer/` : `code` ; active la 2FA si le code est valide.
- `POST /api/utilisateurs/moi/2fa/desactiver/` : `mot_de_passe` et `code`.

Sécurité de la connexion : après 5 échecs consécutifs (mot de passe ou code 2FA), le compte est verrouillé 15 minutes (réponse `429`, `code` = `compte_verrouille`). Les erreurs de connexion renvoient un `code` (`identifiants_incorrects`, `email_non_verifie`, `compte_inactif`, `compte_verrouille`, `code_2fa_incorrect`, `jeton_2fa_invalide`). Les demandes qui envoient un e-mail sont limitées à 10 par heure et par adresse IP. Un code TOTP déjà utilisé est refusé.

## Gestion des utilisateurs (administrateurs)

- `GET /api/utilisateurs/?role=&statut=` : liste des comptes, filtrable par rôle et statut.
- `GET /api/utilisateurs/{id}/` : fiche d'un compte (« Compte introuvable » si l'id n'existe pas).
- `POST /api/utilisateurs/{id}/statut/` : `statut` (`actif`, `suspendu`, `desactive`) ; une suspension exige `"confirmation": true`. Un admin ne peut pas modifier son propre statut.

Aucun compte n'est supprimé physiquement : la suppression est logique via le statut `desactive`. Un compte `suspendu` ou `desactive` ne peut plus se connecter et ses jetons existants sont refusés. Aucune réponse ne contient le mot de passe ni son hash.

Tests : `python manage.py test api`.

## Ressources

Les routes CRUD sont disponibles sous `/api/` : `campagnes`, `evenements`, `publications`, `commentaires`, `likes`, `dons`, `participations/campagnes`, `participations/evenements`, `demandes-organisateur`, `signalements`, `utilisateurs`. Les listes utilisent une pagination de 20 éléments et prennent en charge la recherche, le filtrage et le tri selon la ressource.

Les rôles et permissions sont vérifiés côté API : seuls les organisateurs gèrent leurs campagnes et événements, les citoyens ne voient que leurs dons et participations, et le traitement des signalements ou demandes d'organisateur est réservé aux administrateurs. Le navigateur ne doit jamais décider seul de ces permissions. Les participations en attente sont modifiables; une participation annulée peut être soumise à nouveau. Les actions dédiées sont `POST /api/participations/campagnes/{id}/traiter/`, `POST /api/participations/evenements/{id}/traiter/`, `POST /api/participations/campagnes/{id}/annuler/`, `POST /api/participations/evenements/{id}/annuler/`, `POST /api/demandes-organisateur/{id}/traiter/`, `POST /api/signalements/{id}/traiter/` et `POST /api/dons/{id}/verifier/`. Le traitement de don met à jour le montant collecté de la campagne une seule fois par confirmation.

### Pointage QR et historique des présences

Une participation acceptée dispose d'un QR personnel récupérable uniquement par son participant :

- `GET /api/participations/campagnes/{id}/qr_code/`
- `GET /api/participations/evenements/{id}/qr_code/`

L'organisateur propriétaire scanne le code avec `POST /api/participations/campagnes/verify-qr/` ou `POST /api/participations/evenements/verify-qr/`, avec le JSON `{"code_qr": "<uuid>"}`. Le premier scan valide la présence et enregistre `date_arrivee`; un nouveau scan répond `409 Conflict` et ne modifie pas l'heure initiale. Les réponses de participation incluent `presence_validee` et `date_arrivee`.

L'historique est disponible pour les participations visibles par l'utilisateur connecté :

- `GET /api/participations/campagnes/presences/?campagne={id}`
- `GET /api/participations/evenements/presences/?evenement={id}`

Les listes sont paginées; les organisateurs ne voient que leurs campagnes/événements et les citoyens uniquement leurs propres présences.

### Recommandations (Sprint 3)

- `GET /api/recommandations/?limit=8` est réservé aux citoyens authentifiés. Le serveur déduit l'utilisateur du jeton et ne prend aucun identifiant utilisateur dans la requête.
- La réponse indique `mode` (`general` ou `personalized`), `personalized`, un message explicatif et une liste `results`. Le classement général est uniquement fondé sur les dates et ne renvoie aucun score de personnalisation.
- Un modèle n'est utilisé que si l'artefact signé a une provenance Django validée. Les artefacts synthétiques/expérimentaux ne servent jamais à personnaliser les résultats. Tant qu'aucun artefact réel validé n'existe, le endpoint sert un classement général honnêtement signalé comme tel. Un artefact illisible ou invalide renvoie `503`.
- Les campagnes reçoivent `date_publication` à leur publication. Les événements la reçoivent lorsqu'ils deviennent planifiés. Ces dates sont non modifiables par l'API; les anciennes lignes restent nulles et ne sont pas rétroactivement datées. Les objets sans preuve temporelle suffisante sont exclus des catalogues historiques.
- Les interactions positives peuvent provenir des demandes explicites et des présences vérifiées. Un refus, une annulation ou une absence d'interaction n'est pas transformé en préférence négative. Il n'y a actuellement pas assez d'historique exploitable pour entraîner ou valider un modèle Django réel.

Après mise à jour, appliquer la migration avec `python manage.py migrate`.

Les impressions du panneau Découvrir sont enregistrées uniquement après visibilité d'au moins 50 % d'une ligne dans le navigateur. `POST /api/recommandations/impressions/` accepte un lot associé à la session serveur renvoyée par `GET /api/recommandations/`; le serveur détermine lui-même la provenance. Une même impression utilisateur/objet est dédupliquée pendant 30 minutes, en plus de l'unicité par session. Le endpoint est réservé aux citoyens authentifiés et limité à 120 requêtes par heure. Une impression sans interaction reste une exposition, jamais un signal négatif. Les impressions sont reliées aux interactions positives existantes par l'utilisateur et l'objet; les demandes, acceptations et présences vérifiées restent la source de vérité des signaux positifs. Les utilisateurs créés par `seed_demo` sont marqués `is_demo=True` et exclus de `DjangoRecommendationAdapter().load_positive_interactions()`. Pour consulter les compteurs locaux : `RecommendationImpression.objects.count()` et `len(DjangoRecommendationAdapter().load_positive_interactions())` dans `python manage.py shell`.

Les demandes en attente produisent le signal `demande_positive`; les acceptations produisent un signal distinct daté par `date_traitement`; les présences ne sont positives qu'après validation QR (`date_arrivee`) sur une demande acceptée. Les refus et annulations sont exclus. `date_traitement` est nullable pour préserver les anciennes lignes sans inventer leur date d'acceptation. Une interaction peut référencer les impressions du même citoyen et du même objet datant des 30 jours précédents; cette association chronologique n'affirme pas à elle seule une causalité.

Pour les dons, `POST /api/dons/` crée un don en attente (champs requis : `campagne`, `montant` strictement positif, `mode_paiement`). `GET /api/dons/` retourne les dons du citoyen connecté, ou pour un organisateur ses dons et ceux reçus sur ses campagnes ; `?perimetre=mes` ou `?perimetre=recus` restreint la liste. Le donateur peut annuler un don en attente avec `POST /api/dons/{id}/annuler/`. L'organisateur de la campagne peut confirmer ou refuser un don en attente avec `POST /api/dons/{id}/verifier/` et le corps `{"statut":"confirme"}` ou `{"statut":"refuse"}`. Une confirmation incrémente le montant collecté de la campagne dans la même transaction. Un don ne peut être ni modifié ni supprimé (`405`).

## Données de démonstration

`python manage.py seed_demo` ajoute des données fictives pour les entités du diagramme. La commande peut être relancée et n'efface aucune donnée existante. Elle crée des comptes citoyens et organisateurs avec le mot de passe initial `MoubedraDemo2026!`, ainsi qu'un compte administrateur (`admin@moubedra.tn`) avec le mot de passe initial `MoubedraAdmin2026!`. Réservés au développement local : change ces mots de passe avant tout déploiement.

## Configuration et récompenses des participations

Copier `.env.example` vers `.env`, puis définir `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` et `FRONTEND_URL` (utilisé pour les liens des e-mails). Le fichier `.env` est lu au démarrage (`python-dotenv`).

E-mails : sans `EMAIL_HOST_USER`, les e-mails (vérification, mot de passe oublié) sont affichés dans le terminal du serveur, ce qui suffit en développement. Pour un vrai envoi avec Gmail, activer la validation en 2 étapes du compte Google, créer un mot de passe d'application sur https://myaccount.google.com/apppasswords, puis renseigner `EMAIL_HOST_USER` (l'adresse Gmail) et `EMAIL_HOST_PASSWORD` (le mot de passe d'application).

Lorsqu'une demande est acceptée, le citoyen reçoit 20 points une seule fois pour cette demande et un e-mail avec les détails et le lien `/espace/participations`. Les badges sont calculés depuis les présences validées par QR : « Bénévole actif » dès une présence et « Ambassadeur solidaire » dès cinq. Les organisateurs peuvent filtrer les demandes par statut et par date de demande.

## Sécurité des validations QR

Les validations QR restent réalisées par les routes existantes `/api/participations/campagnes/verify-qr/` et `/api/participations/evenements/verify-qr/`. Le scanner React utilise la route unifiée `/api/participation-intelligente/verify-qr/` afin qu'un scan ne soit pas journalisé une fois par type d'objet lors d'un repli.

Chaque appel authentifié est inscrit dans `QRValidationAttempt`. Le champ `qr_fingerprint` est un HMAC calculé avec la clé Django; le QR brut, l'adresse IP, l'appareil et les coordonnées personnelles ne sont pas conservés. Les erreurs techniques (format invalide, code inconnu) sont distinguées des comportements inhabituels (mauvais organisateur, participation non acceptée, QR déjà utilisé ou répétitions). Ces règles ne produisent aucun score de fraude et ne bloquent aucun citoyen.

Les organisateurs consultent leurs tentatives via `/api/participation-intelligente/qr-attempts/`, les anomalies via `/api/participation-intelligente/qr-attempts/anomalies/` et les totaux via `/api/participation-intelligente/qr-attempts/stats/`. L'écran est disponible sur `/organisateur/securite-qr`. La conservation est configurable par `QR_ATTEMPT_RETENTION_DAYS` (90 jours par défaut); planifier `python manage.py purge_qr_attempts` pour supprimer les entrées expirées. Aucun modèle ML n'est entraîné pour cette fonctionnalité.

Les scans d'événement sont acceptés à partir de `Evenement.date_evenement`; `QR_CHECKIN_EARLY_MINUTES` permet d'ouvrir avant le début (0 par défaut). Aucun champ de fin d'événement n'existe, donc aucune heure de fin n'est inventée : la clôture explicite reste la limite après le début. Chaque tentative liée à une participation mémorise `scanner_is_demo` et `participant_is_demo` au moment du scan, sans stocker le QR brut. Les anciennes tentatives gardent ces valeurs à `NULL` et ne sont pas reconstituées par supposition.

## Gestion des présences et préparation prédictive

L'organisateur propriétaire peut ouvrir `/organisateur/evenements/<id>/pointage` pour consulter les participations acceptées, les présences vérifiées, les absences confirmées et les résultats inconnus. Après la date de l'événement, il peut clore le pointage une seule fois. Une clôture n'est pas déduite du statut `termine` et bloque toutes les routes de validation QR pour cet événement. Elle est horodatée et attribuée à son auteur.

Après clôture, l'organisateur peut confirmer explicitement les absences sélectionnées. Un scan manquant reste inconnu tant que cette décision n'est pas enregistrée. Les décisions sont append-only; un administrateur peut révoquer une confirmation erronée au moyen d'une entrée de correction auditée. Les participations refusées, annulées ou en attente ne sont pas éligibles à cette action.

`GET /api/participation-intelligente/attendance-dataset-status/` (administrateur) expose les résultats connus et une baseline descriptive. La préparation ne contient pas d'identifiant, de nom, de contact ni de motif personnel. Elle exclut les comptes `is_demo=True`, les résultats inconnus et les lignes historiques sans snapshot pré-résultat. Les snapshots sont pris au moment de l'acceptation à partir du calendrier et du contexte public de l'événement. La séparation temporelle conserve chaque événement dans une seule partition. Les seuils initiaux sont 100 labels, au moins 20 observations de chaque classe et 10 événements; les atteindre ne suffirait pas à valider un modèle. Aucun entraînement ni activation de prédiction de présence n'est effectué dans cette étape.

Les présences du dataset exigent désormais une tentative QR réussie reliée à la participation, avec provenance connue, scanner et participant non démo, et horodatage dans la fenêtre de pointage. Les scans non fiables ne retirent pas `date_arrivee` du pointage métier; ils sont seulement exclus du dataset et comptés par motif.

Appliquer les migrations additives avec `python manage.py migrate` avant d'utiliser ces routes.
## AI Smart Participation — modules ML

### Jeux synthétiques isolés (phase 1)

La commande `python manage.py generate_smart_participation_synthetic` fabrique quatre fichiers JSONL autonomes sous `var/smart_participation/synthetic/run-<UTC>-seed-<graine>/`, accompagnés de `manifest.json` (origine, version, graine, paramètres, volumes, tailles et SHA-256). Exemple : `python manage.py generate_smart_participation_synthetic --seed 77 --events 100 --participants-per-event 20 --qr-groups 600`. `--output` est accepté uniquement comme dossier `run-*` directement sous le répertoire synthétique prévu, et un dossier existant est refusé. Cette commande n'importe pas les modèles Django métier, n'écrit aucune ligne SQLite et ne lance aucun entraînement.

Les quatre générateurs retournent aussi leurs objets Python pour tests reproductibles. Les labels de présence sont explicitement `verified_present`, `explicitly_absent` ou `unknown`; `unknown` a un label nul. Les données QR n'ont aucun label fraude; les catégories de scénario décrivent uniquement la simulation. Tous les enregistrements portent `synthetic: true`; aucun nom, courriel, téléphone, CIN ni adresse réelle n'est généré.

Les quatre pipelines sont isolés dans `api/components/participation_intelligente/ml/` et ne sont jamais lancés depuis une requête HTTP. La commande explicite `python manage.py train_smart_participation` reconstruit les jeux à partir des lignes Django réelles, exclut les provenances démo/inconnues et imprime l'évaluation. Elle ne persiste un artefact que si les seuils et l'évaluation du module passent. Ne lancez pas cette commande pendant que les seuils sont insuffisants.

| Module | Candidat | Données/cible | Critère de préparation et d'évaluation |
| --- | --- | --- | --- |
| Attendance Prediction | `LogisticRegression` | Snapshots pré-événement; présence QR fiable ou absence explicitement confirmée après clôture; inconnus exclus | ≥100 labels, ≥20 par classe, ≥10 événements; split temporel par événement; Brier inférieur au taux d'entraînement et rappel ≥0,40; log-loss, précision, rappel et calibration rapportés |
| Capacity Forecast | `PoissonRegressor` | Un événement clôturé; cible = nombre de présences QR réelles et attribuables, jamais les acceptations | ≥30 événements, au moins 6 test temporels; MAE inférieur à la baseline moyenne; RMSE rapportée |
| QR Security | `IsolationForest` | Agrégats par scanner/objet/jour avec provenance réelle connue, sans identifiants persistés dans le dataset | ≥500 tentatives et ≥50 groupes pour un candidat exploratoire. Pas d'activation sans labels de revue humaine et suivi des faux positifs; aucune alerte n'est une preuve de fraude |
| Organizer Insights | `KMeans` exploratoire + descriptifs | Contexte d'événement et compte d'acceptations réelles; statistiques descriptives séparées des prédictions | ≥20 événements, silhouette ≥0,30 et stabilité ARI ≥0,80; les résultats restent des groupes exploratoires |

Les artefacts futurs sont stockés sous `var/smart_participation/`, sérialisés localement et protégés par HMAC de leur contenu et de leur manifeste avec `SECRET_KEY`. L'API ne charge qu'un artefact présent, signé et marqué validé. Aucun artefact n'est fourni ou activé par défaut. Endpoints: `GET /api/participation-intelligente/ml/`, `/ml/qr-alerts/`, et les routes événement `.../attendance-prediction/` et `.../capacity-forecast/`. Les deux routes de prédiction renvoient HTTP 503 tant qu'un artefact validé n'est pas disponible.

La page organisateur `/organisateur/participation-intelligente` affiche des métriques propres à ses événements et l'état des modules. Elle n'affiche pas de prédictions fictives. Les statistiques descriptives ne sont jamais présentées comme une sortie ML. L'entraînement reste désactivé pour la base locale courante, dont les données réelles ne franchissent pas les seuils documentés.
