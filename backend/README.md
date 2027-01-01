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
- `POST /api/auth/connexion/` : connexion JWT avec `email` et `password`. Si un code est demandé, renvoie `{"2fa_requise": true, "jeton_2fa": ..., "methode": "totp" | "email"}` au lieu des jetons : `totp` si la 2FA est activée, `email` si la connexion est jugée suspecte (code à 6 chiffres envoyé par e-mail).
- `POST /api/auth/connexion/2fa/` : `jeton_2fa` (valable 5 min, 10 min pour un code e-mail, usage unique) et `code` à 6 chiffres ; renvoie `access` et `refresh`.
- `POST /api/auth/mot-de-passe-oublie/` : `email` ; envoie un lien de réinitialisation (même réponse que le compte existe ou non).
- `POST /api/auth/reinitialiser-mot-de-passe/` : `uid`, `jeton`, `nouveau_mot_de_passe`, `confirmation`. Le lien est à usage unique et expire après 30 min.
- `POST /api/auth/renouveler/` : renouvellement du jeton avec `refresh`.
- Envoyer le jeton d'accès dans `Authorization: Bearer <access>`.
- `GET/PATCH /api/utilisateurs/moi/` : consulter ou modifier le profil courant (rôle, statut et date d'inscription non modifiables).
- `POST /api/utilisateurs/moi/mot-de-passe/` : `ancien_mot_de_passe`, `nouveau_mot_de_passe`, `confirmation`.
- `POST /api/utilisateurs/moi/2fa/configurer/` : génère un secret TOTP, renvoie `secret` et `otpauth_uri` (à afficher en QR code).
- `POST /api/utilisateurs/moi/2fa/activer/` : `code` ; active la 2FA si le code est valide.
- `POST /api/utilisateurs/moi/2fa/desactiver/` : `mot_de_passe` et `code`.
- `GET /api/utilisateurs/moi/connexions/` : 20 dernières tentatives de connexion du compte (date, IP, appareil, résultat, `score_risque`, `suspecte`, `motifs`).
- `GET /api/utilisateurs/connexions-suspectes/` (admin) : connexions jugées suspectes, tous comptes ; filtre `?utilisateur=<id>`.

Sécurité de la connexion : après 5 échecs consécutifs (mot de passe ou code 2FA), le compte est verrouillé 15 minutes (réponse `429`, `code` = `compte_verrouille`). Les erreurs de connexion renvoient un `code` (`identifiants_incorrects`, `email_non_verifie`, `compte_inactif`, `compte_verrouille`, `code_2fa_incorrect`, `jeton_2fa_invalide`). Les demandes qui envoient un e-mail sont limitées à 10 par heure et par adresse IP. Un code TOTP déjà utilisé est refusé.

Détection des connexions suspectes (IA, `api/components/utilisateur/detection.py`) : chaque connexion reçoit un score de risque de 0 à 1. Il combine des règles explicables (nouveau réseau, nouvel appareil, échecs récents, heure inhabituelle) et un modèle IsolationForest (scikit-learn), entraîné en local sur les connexions réussies du compte dès qu'il en compte 8. À partir de `CONNEXION_SEUIL_RISQUE` (0,5 par défaut), un compte sans 2FA doit saisir un code reçu par e-mail ; avec la 2FA, le code de l'application est demandé comme d'habitude et une alerte est envoyée par e-mail. Le journal des connexions (adresses IP comprises) est conservé `CONNEXION_JOURNAL_JOURS` jours (90 par défaut).

Connexion par le visage (facultative, sans mot de passe, `api/components/utilisateur/visage.py`) :

- `GET/POST/DELETE /api/utilisateurs/moi/visage/` : état, activation (`mot_de_passe`, `consentement: true`, `images` : 3 images de face en base64) ou suppression de l'empreinte.
- `POST /api/utilisateurs/visage/defi/` : `email` ; renvoie `jeton` et `direction` (`gauche` ou `droite`), même réponse que l'adresse ait un compte ou non.
- `POST /api/utilisateurs/visage/connexion/` : `jeton` et `images` (de face, puis tête tournée du côté demandé) ; renvoie les jetons JWT, ou `2fa_requise` si la 2FA est active.

Le visage est analysé en local avec OpenCV : YuNet trouve le visage, SFace calcule une empreinte de 128 nombres. Seule l'empreinte est conservée, chiffrée (Fernet, clé `VISAGE_CLE` ou dérivée de `SECRET_KEY`), jamais la photo. Les deux modèles (≈ 38 Mo) sont téléchargés au premier usage dans `backend/modeles/visage/` (empreinte SHA-256 vérifiée). Garde-fous : défi de rotation de la tête, valable une fois pendant 2 minutes (contre les photos) ; un visage différent compte comme un mauvais mot de passe (verrouillage après 5 échecs) ; connexion acceptée seulement sur un appareil déjà utilisé avec le mot de passe et jamais si elle paraît suspecte ; un même visage ne peut servir qu'à un compte ; 20 tentatives par heure et par adresse IP. Seuil de ressemblance : `VISAGE_SEUIL` (0,45 par défaut). Codes d'erreur : `visage_non_reconnu`, `defi_non_releve`, `defi_expire`, `visage_appareil_inconnu`, `aucun_visage`, `plusieurs_visages`, `visage_trop_petit`, `image_floue`.

## Gestion des utilisateurs (administrateurs)

- `GET /api/utilisateurs/?role=&statut=` : liste des comptes, filtrable par rôle et statut.
- `GET /api/utilisateurs/{id}/` : fiche d'un compte (« Compte introuvable » si l'id n'existe pas).
- `POST /api/utilisateurs/{id}/statut/` : `statut` (`actif`, `suspendu`, `desactive`) ; une suspension exige `"confirmation": true`. Un admin ne peut pas modifier son propre statut.

Aucun compte n'est supprimé physiquement : la suppression est logique via le statut `desactive`. Un compte `suspendu` ou `desactive` ne peut plus se connecter et ses jetons existants sont refusés. Aucune réponse ne contient le mot de passe ni son hash.

Tests : `python manage.py test api`.

## Ressources

Les routes CRUD sont disponibles sous `/api/` : `campagnes`, `evenements`, `publications`, `commentaires`, `likes`, `dons`, `participations/campagnes`, `participations/evenements`, `demandes-organisateur`, `signalements`, `utilisateurs`. Les listes utilisent une pagination de 20 éléments et prennent en charge la recherche, le filtrage et le tri selon la ressource.

Les rôles et permissions sont vérifiés côté API : seuls les organisateurs gèrent leurs campagnes et événements, les citoyens ne voient que leurs dons et participations, et le traitement des signalements ou demandes d'organisateur est réservé aux administrateurs. Le navigateur ne doit jamais décider seul de ces permissions. Les participations en attente sont modifiables; une participation annulée peut être soumise à nouveau. Les actions dédiées sont `POST /api/participations/campagnes/{id}/traiter/`, `POST /api/participations/evenements/{id}/traiter/`, `POST /api/participations/campagnes/{id}/annuler/`, `POST /api/participations/evenements/{id}/annuler/`, `POST /api/demandes-organisateur/{id}/traiter/`, `POST /api/signalements/{id}/traiter/` et `POST /api/dons/{id}/verifier/`. Le traitement de don met à jour le montant collecté de la campagne une seule fois par confirmation.

Demandes organisateur (`api/components/demande_organisateur`) :

- `POST /api/demandes-organisateur/` (citoyen, multipart) : `nom_structure`, `motif` (40 caractères min.), `justificatif` facultatif (PDF, PNG, JPG ou WEBP, 5 Mo max). Une seule demande active par compte. À l'inscription, un compte « Association » peut envoyer `nom_structure` et `motif_organisateur` : la demande est créée en même temps.
- `PATCH` / `DELETE /api/demandes-organisateur/{id}/` : le demandeur complète ou annule sa demande tant qu'elle est « en attente » ou « infos demandées » (elle repasse alors « en attente »).
- `POST /api/demandes-organisateur/{id}/traiter/` (admin) : `decision` = `acceptee` | `refusee` | `infos` et `message` (obligatoire sauf pour accepter). Acceptée : le compte devient organisateur. Le demandeur reçoit un e-mail.
- `GET /api/demandes-organisateur/{id}/justificatif/` : le document, pour le demandeur et les admins. Les justificatifs sont rangés dans `STOCKAGE_PRIVE_ROOT` (`backend/prive/`), jamais sous `/media/`.
- `POST /api/demandes-organisateur/{id}/analyser/` (admin) relance l'analyse IA ; `GET /api/demandes-organisateur/compteur/` (admin) donne `{ "en_attente": n }`.

Analyse IA (`analyse.py`, en local, dans un fil séparé) : lecture du justificatif (texte du PDF avec pypdf, sinon OCR EasyOCR français/anglais puis arabe), recherche du type de document, du nom de la structure et des dates ; qualité de la présentation ; nom qui imite une organisation validée ou une autre demande (orthographe + sens avec le modèle Hugging Face `paraphrase-multilingual-MiniLM-L12-v2`) ; ancienneté du compte et connexions suspectes. Résultat : `score_ia` (0-100), `recommandation` (`valider`, `infos`, `prudence`) et les vérifications expliquées, visibles des admins seulement. Au premier lancement, EasyOCR télécharge ses modèles (environ 100 Mo).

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
