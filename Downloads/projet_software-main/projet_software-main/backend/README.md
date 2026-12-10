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

- `POST /api/auth/inscription/` : inscription (e-mail, mot de passe, nom, prénom, téléphone, ville).
- `POST /api/auth/connexion/` : connexion JWT avec `email` et `password`.
- `POST /api/auth/renouveler/` : renouvellement du jeton avec `refresh`.
- Envoyer le jeton d'accès dans `Authorization: Bearer <access>`.
- `GET/PATCH /api/utilisateurs/moi/` : consulter ou modifier le profil courant (rôle, statut et date d'inscription non modifiables).
- `POST /api/utilisateurs/moi/mot-de-passe/` : `ancien_mot_de_passe`, `nouveau_mot_de_passe`, `confirmation`.

## Gestion des utilisateurs (administrateurs)

- `GET /api/utilisateurs/?role=&statut=` : liste des comptes, filtrable par rôle et statut.
- `GET /api/utilisateurs/{id}/` : fiche d'un compte (« Compte introuvable » si l'id n'existe pas).
- `POST /api/utilisateurs/{id}/statut/` : `statut` (`actif`, `suspendu`, `desactive`) ; une suspension exige `"confirmation": true`. Un admin ne peut pas modifier son propre statut.

Aucun compte n'est supprimé physiquement : la suppression est logique via le statut `desactive`. Un compte `suspendu` ou `desactive` ne peut plus se connecter et ses jetons existants sont refusés. Aucune réponse ne contient le mot de passe ni son hash.

Tests : `python manage.py test api`.

## Ressources

Les routes CRUD sont disponibles sous `/api/` : `campagnes`, `evenements`, `publications`, `commentaires`, `likes`, `dons`, `participations/campagnes`, `participations/evenements`, `demandes-organisateur`, `signalements`, `utilisateurs`. Les listes utilisent une pagination de 20 éléments et prennent en charge la recherche, le filtrage et le tri selon la ressource.

Les rôles et permissions sont vérifiés côté API : seuls les organisateurs gèrent leurs campagnes et événements, les citoyens ne voient que leurs dons et participations, et le traitement des signalements ou demandes d'organisateur est réservé aux administrateurs. Le navigateur ne doit jamais décider seul de ces permissions. Les participations en attente sont modifiables; une participation annulée peut être soumise à nouveau. Les actions dédiées sont `POST /api/participations/campagnes/{id}/traiter/`, `POST /api/participations/evenements/{id}/traiter/`, `POST /api/participations/campagnes/{id}/annuler/`, `POST /api/participations/evenements/{id}/annuler/`, `POST /api/demandes-organisateur/{id}/traiter/`, `POST /api/signalements/{id}/traiter/` et `POST /api/dons/{id}/verifier/`. Le traitement de don met à jour le montant collecté de la campagne une seule fois par confirmation.

### Recherche et vérification des dons

`GET /api/dons/` accepte les filtres `statut`, `mode_paiement`, `campagne`, `date_debut`, `date_fin`, `montant_min`, `montant_max` et `search`. La recherche porte sur la référence du paiement, le nom ou l'adresse du donateur, le titre de la campagne et sa catégorie. Les dons matériels utilisent `/api/dons-materiels/` avec les filtres `statut`, `campagne`, `date_debut`, `date_fin`, `quantite_min`, `quantite_max` et `search`. Les organisateurs ne voient que les dons liés à leurs campagnes.

Avant de confirmer un don en attente, l'organisateur examine les informations affichées et appelle `POST /api/dons/{id}/verifier/` ou `POST /api/dons-materiels/{id}/verifier/` avec `{"conforme": true, "commentaire": "Informations contrôlées."}`. Une vérification non conforme est refusée; la date, l'organisateur et la note de vérification sont conservés. Une confirmation répétée répond `409 Conflict` et n'ajoute pas une deuxième fois le montant à la campagne.

Les nouveaux formulaires proposent « Don libre — affectation automatique » sans remplacer la campagne choisie explicitement. Les dons automatiques sont affectés aux campagnes en cours, non expirées, dont l'objectif financier ou les besoins matériels ont assez de capacité restante, par échéance la plus proche. Les dons qui ne correspondent à aucune campagne restent en attente; leur affectation est réessayée à l'arrivée d'un autre don ou à la publication d'une campagne.

### Pointage QR et historique des présences

Une participation acceptée dispose d'un QR personnel récupérable uniquement par son participant :

- `GET /api/participations/campagnes/{id}/qr_code/`
- `GET /api/participations/evenements/{id}/qr_code/`

L'organisateur propriétaire scanne le code avec `POST /api/participations/campagnes/verify-qr/` ou `POST /api/participations/evenements/verify-qr/`, avec le JSON `{"code_qr": "<uuid>"}`. Le premier scan valide la présence et enregistre `date_arrivee`; un nouveau scan répond `409 Conflict` et ne modifie pas l'heure initiale. Les réponses de participation incluent `presence_validee` et `date_arrivee`.

L'historique est disponible pour les participations visibles par l'utilisateur connecté :

- `GET /api/participations/campagnes/presences/?campagne={id}`
- `GET /api/participations/evenements/presences/?evenement={id}`

Les listes sont paginées; les organisateurs ne voient que leurs campagnes/événements et les citoyens uniquement leurs propres présences.

## Données de démonstration

`python manage.py seed_demo` ajoute des données fictives pour les entités du diagramme. La commande peut être relancée et n'efface aucune donnée existante. Elle crée des comptes citoyens et organisateurs avec le mot de passe initial `MoubedraDemo2026!`, ainsi qu'un compte administrateur (`admin@moubedra.tn`) avec le mot de passe initial `MoubedraAdmin2026!`. Réservés au développement local : change ces mots de passe avant tout déploiement.

## Configuration et récompenses des participations

Copier `.env.example` vers `.env`, puis définir `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` et `FRONTEND_URL`. Le fichier `.env` est chargé automatiquement par Django. En développement, le backend email console est activé par défaut : il affiche le message de confirmation dans le terminal où `runserver` est lancé, sans SMTP et sans envoi externe. Pour un vrai envoi en production, définissez `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` et renseignez les paramètres SMTP dans les variables secrètes du déploiement.

Lorsqu'une demande est acceptée, le citoyen reçoit 20 points une seule fois pour cette demande et un e-mail avec les détails et le lien `/espace/participations`. Les badges sont calculés depuis les présences validées par QR : « Bénévole actif » dès une présence et « Ambassadeur solidaire » dès cinq. Les organisateurs peuvent filtrer les demandes par statut et par date de demande.
