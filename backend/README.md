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

Pour les dons, `POST /api/dons/` crée un don en attente (champs requis : `campagne`, `montant` strictement positif, `mode_paiement`). `GET /api/dons/` retourne les dons du citoyen connecté, ou pour un organisateur ses dons et ceux reçus sur ses campagnes ; `?perimetre=mes` ou `?perimetre=recus` restreint la liste. Le donateur peut annuler un don en attente avec `POST /api/dons/{id}/annuler/`. L'organisateur de la campagne peut confirmer ou refuser un don en attente avec `POST /api/dons/{id}/verifier/` et le corps `{"statut":"confirme"}` ou `{"statut":"refuse"}`. Une confirmation incrémente le montant collecté de la campagne dans la même transaction. Un don ne peut être ni modifié ni supprimé (`405`).

## Données de démonstration

`python manage.py seed_demo` ajoute des données fictives pour les entités du diagramme. La commande peut être relancée et n'efface aucune donnée existante. Elle crée des comptes citoyens et organisateurs avec le mot de passe initial `MoubedraDemo2026!`, ainsi qu'un compte administrateur (`admin@moubedra.tn`) avec le mot de passe initial `MoubedraAdmin2026!`. Réservés au développement local : change ces mots de passe avant tout déploiement.

## Configuration et récompenses des participations

Copier `.env.example` vers `.env`, puis définir `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` et `FRONTEND_URL` (utilisé pour les liens des e-mails). Le fichier `.env` est lu au démarrage (`python-dotenv`).

E-mails : sans `EMAIL_HOST_USER`, les e-mails (vérification, mot de passe oublié) sont affichés dans le terminal du serveur, ce qui suffit en développement. Pour un vrai envoi avec Gmail, activer la validation en 2 étapes du compte Google, créer un mot de passe d'application sur https://myaccount.google.com/apppasswords, puis renseigner `EMAIL_HOST_USER` (l'adresse Gmail) et `EMAIL_HOST_PASSWORD` (le mot de passe d'application).

Lorsqu'une demande est acceptée, le citoyen reçoit 20 points une seule fois pour cette demande et un e-mail avec les détails et le lien `/espace/participations`. Les badges sont calculés depuis les présences validées par QR : « Bénévole actif » dès une présence et « Ambassadeur solidaire » dès cinq. Les organisateurs peuvent filtrer les demandes par statut et par date de demande.
