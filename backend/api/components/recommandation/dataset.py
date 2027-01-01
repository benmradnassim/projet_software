"""Génération locale de données fictives pour tester le recommandeur."""

import random
from datetime import date, datetime, time, timedelta, timezone
from typing import Any


THEMES = (
    "education",
    "alimentation",
    "environnement",
    "urgence",
    "solidarite",
    "sante",
)

# Ces noms sont des codes fictifs et ne viennent pas de profils réels.
VILLES = ("ville_01", "ville_02", "ville_03", "ville_04", "ville_05")
PERIODES = ("hiver", "printemps", "ete", "automne")
TYPES_OBJETS = ("campagne", "evenement")

STATUTS_CAMPAGNE = ("en_cours", "brouillon", "cloturee", "annulee")
STATUTS_EVENEMENT = ("planifie", "complet", "annule", "termine")

TEXTES_PAR_THEME = {
    "education": (
        ("Ateliers d'apprentissage", "Un projet fictif de soutien aux ressources educatives."),
        ("Des outils pour apprendre", "Une initiative fictive pour faciliter les activites scolaires."),
        ("Decouverte et partage des savoirs", "Un programme fictif autour de l'apprentissage."),
    ),
    "alimentation": (
        ("Preparation de repas partages", "Une action fictive autour de l'alimentation et du partage."),
        ("Cuisine et entraide locale", "Un projet fictif pour organiser des repas solidaires."),
        ("Paniers et ateliers culinaires", "Une initiative fictive de soutien alimentaire."),
    ),
    "environnement": (
        ("Nettoyage des espaces naturels", "Un projet fictif pour prendre soin de la nature."),
        ("Jardinage et biodiversite", "Une action fictive en faveur des espaces verts."),
        ("Ateliers de protection du littoral", "Une initiative fictive pour preserver l'environnement."),
    ),
    "urgence": (
        ("Collecte de materiel prioritaire", "Une action fictive de soutien apres une situation urgente."),
        ("Preparation de kits de premiere necessite", "Un projet fictif d'aide rapide et locale."),
        ("Organisation d'un point de soutien", "Une initiative fictive pour repondre a un besoin urgent."),
    ),
    "solidarite": (
        ("Rencontres d'entraide de proximite", "Un projet fictif pour encourager le lien social."),
        ("Activites de partage entre voisins", "Une action fictive de solidarite locale."),
        ("Un espace pour s'entraider", "Une initiative fictive autour de l'engagement collectif."),
    ),
    "sante": (
        ("Information et prevention", "Une action fictive consacree a la prevention et au bien-etre."),
        ("Ateliers autour du bien-etre", "Un projet fictif pour partager des informations de sante."),
        ("Rencontres de sensibilisation", "Une initiative fictive de prevention communautaire."),
    ),
}

DATE_DE_REFERENCE = date(2027, 1, 1)
SOURCE_SYNTHETIQUE = "synthetic"
DATE_DEBUT_SYNTHETIQUE_UTC = datetime.combine(
    DATE_DE_REFERENCE,
    time.min,
    tzinfo=timezone.utc,
)
DATE_FIN_SYNTHETIQUE_UTC = DATE_DEBUT_SYNTHETIQUE_UTC + timedelta(
    days=331,
)
NOMBRE_PERIODES_SYNTHETIQUES = 4


def _date_publication(rng: random.Random, date_limite: datetime) -> str:
    """Tire une publication UTC dans la période, avant la fin de validité."""
    limite = min(
        date_limite.astimezone(timezone.utc),
        DATE_FIN_SYNTHETIQUE_UTC - timedelta(seconds=1),
    )
    if limite < DATE_DEBUT_SYNTHETIQUE_UTC:
        raise ValueError(
            "La période de l'objet ne permet pas une publication synthétique."
        )

    secondes_disponibles = int(
        (limite - DATE_DEBUT_SYNTHETIQUE_UTC).total_seconds()
    )
    publication = DATE_DEBUT_SYNTHETIQUE_UTC + timedelta(
        seconds=rng.randint(0, secondes_disponibles)
    )
    return publication.isoformat()


def _statuts_repartis(
    rng: random.Random,
    statuts: tuple[str, ...],
    nombre_objets: int,
) -> list[str]:
    """Répartit équitablement les statuts sans les lier aux premiers objets."""
    decalage = rng.randrange(len(statuts))
    resultat = [
        statuts[(index + decalage) % len(statuts)]
        for index in range(nombre_objets)
    ]
    rng.shuffle(resultat)
    return resultat


def _periodes_synthetiques() -> list[tuple[datetime, datetime]]:
    """Découpe la période de génération en quatre fenêtres contiguës."""
    duree = DATE_FIN_SYNTHETIQUE_UTC - DATE_DEBUT_SYNTHETIQUE_UTC
    periodes = []
    for index in range(NOMBRE_PERIODES_SYNTHETIQUES):
        debut = DATE_DEBUT_SYNTHETIQUE_UTC + duree * (
            index / NOMBRE_PERIODES_SYNTHETIQUES
        )
        fin_exclusive = DATE_DEBUT_SYNTHETIQUE_UTC + duree * (
            (index + 1) / NOMBRE_PERIODES_SYNTHETIQUES
        )
        periodes.append((debut, fin_exclusive - timedelta(microseconds=1)))
    return periodes


def _choisir_fenetre_paire(
    candidats_par_periode: list[
        list[
            tuple[
                str,
                dict[str, Any],
                list[tuple[str, datetime, datetime]],
            ]
        ]
    ],
    couverture: list[int],
    rng: random.Random,
) -> tuple[str, dict[str, Any], str, datetime, datetime, int] | None:
    """Choisit parmi les paires faisables, en priorisant les fenêtres rares."""
    periodes_disponibles = [
        index
        for index, candidats in enumerate(candidats_par_periode)
        if candidats
    ]
    if not periodes_disponibles:
        return None

    meilleure_priorite = min(
        (couverture[index], len(candidats_par_periode[index]))
        for index in periodes_disponibles
    )
    periodes_prioritaires = [
        index
        for index in periodes_disponibles
        if (
            couverture[index],
            len(candidats_par_periode[index]),
        )
        == meilleure_priorite
    ]
    index_periode = rng.choice(periodes_prioritaires)
    utilisateur_id, candidat, fenetres = rng.choice(
        candidats_par_periode[index_periode]
    )
    force_signal, debut, fin = rng.choice(fenetres)
    return utilisateur_id, candidat, force_signal, debut, fin, index_periode


def _options_par_periode(
    fenetres_possibles: list[tuple[str, datetime, datetime]],
    periodes: list[tuple[datetime, datetime]],
) -> list[list[tuple[str, datetime, datetime]]]:
    """Découpe les disponibilités réelles d'une paire par fenêtre temporelle."""
    options = [[] for _ in periodes]
    for force_signal, debut, fin in fenetres_possibles:
        for index, (debut_periode, fin_periode) in enumerate(periodes):
            debut_commun = max(debut, debut_periode)
            fin_commun = min(fin, fin_periode)
            if debut_commun <= fin_commun:
                options[index].append((force_signal, debut_commun, fin_commun))
    return options


def _datetime_utc(value: str) -> datetime:
    """Lit une date ISO et garantit un datetime UTC."""
    texte_date = value.strip()
    if texte_date.endswith("Z"):
        texte_date = texte_date[:-1] + "+00:00"
    resultat = datetime.fromisoformat(texte_date)
    if resultat.tzinfo is None:
        resultat = resultat.replace(tzinfo=timezone.utc)
    return resultat.astimezone(timezone.utc)


def _date_fin_admissibilite(objet: dict[str, Any]) -> datetime:
    """Retourne la fin de la période où l'objet peut encore être candidat."""
    if objet["type_objet"] == "evenement":
        return _datetime_utc(objet["date_evenement"])
    jour_fin = date.fromisoformat(objet["date_fin"])
    return datetime.combine(jour_fin, time.max, tzinfo=timezone.utc)


def _statut_admissible(objet: dict[str, Any]) -> bool:
    """Applique les statuts actifs déjà retenus pour chaque type d'objet."""
    return (
        objet["type_objet"] == "campagne"
        and objet["statut"] == "en_cours"
    ) or (
        objet["type_objet"] == "evenement"
        and objet["statut"] == "planifie"
    )


def _objet_admissible_a_date(
    objet: dict[str, Any],
    date_cible: datetime,
) -> bool:
    """Vérifie le statut, la publication et la période de validité du candidat."""
    publication = _datetime_utc(objet["date_publication"])
    return (
        _statut_admissible(objet)
        and publication <= date_cible
        and date_cible <= _date_fin_admissibilite(objet)
    )


def _fenetre_interaction(
    objet: dict[str, Any],
    force_signal: str,
) -> tuple[datetime, datetime]:
    """Détermine l'intervalle valide d'une interaction pour l'objet."""
    publication = _datetime_utc(objet["date_publication"])
    debut_reference = datetime.combine(
        DATE_DE_REFERENCE,
        time.min,
        tzinfo=timezone.utc,
    )

    if objet["type_objet"] == "evenement":
        date_evenement = _datetime_utc(objet["date_evenement"])
        if force_signal == "presence_verifiee":
            debut = date_evenement
            fin = date_evenement
        else:
            debut = max(debut_reference, publication)
            fin = date_evenement
    else:
        date_fin = date.fromisoformat(objet["date_fin"])
        debut = max(debut_reference, publication)
        if force_signal == "presence_verifiee":
            date_debut = datetime.combine(
                date.fromisoformat(objet["date_debut"]),
                time.min,
                tzinfo=timezone.utc,
            )
            debut = max(debut, date_debut)
        fin = datetime.combine(date_fin, time.max, tzinfo=timezone.utc)

    debut = max(debut, publication)
    if debut > fin:
        raise ValueError("La période de l'objet ne permet pas de dater l'interaction.")
    return debut, fin


def _periode_pour_date(jour: date) -> str:
    """Convertit un mois en saison pour comparer campagnes et événements."""
    if jour.month in (12, 1, 2):
        return "hiver"
    if jour.month in (3, 4, 5):
        return "printemps"
    if jour.month in (6, 7, 8):
        return "ete"
    return "automne"


def _creer_preferences_variees(
    rng: random.Random,
    valeurs: tuple[str, ...],
) -> dict[str, float]:
    """Donne plusieurs préférences d'intensités différentes."""
    nombre_favoris = rng.randint(2, min(3, len(valeurs)))
    favoris = set(rng.sample(valeurs, nombre_favoris))
    intensites_favorites = sorted(
        (rng.uniform(0.65, 0.95) for _ in favoris),
        reverse=True,
    )
    index_favori = 0
    preferences = {}

    for valeur in valeurs:
        if valeur in favoris:
            preferences[valeur] = intensites_favorites[index_favori]
            index_favori += 1
        else:
            preferences[valeur] = rng.uniform(0.05, 0.35)

    return preferences


def _preferences_latentes(rng: random.Random) -> dict[str, dict[str, float]]:
    """Crée une vérité terrain cachée réservée à la génération des labels."""
    return {
        "themes": _creer_preferences_variees(rng, THEMES),
        "villes": _creer_preferences_variees(rng, VILLES),
        "periodes": _creer_preferences_variees(rng, PERIODES),
        "types_objets": _creer_preferences_variees(rng, TYPES_OBJETS),
    }


def _choisir_formulation(
    theme: str,
    utilisations_par_theme: dict[str, int],
) -> tuple[str, str]:
    """Fait tourner plusieurs textes fictifs pour un même thème."""
    formulations = TEXTES_PAR_THEME[theme]
    index = utilisations_par_theme.get(theme, 0)
    utilisations_par_theme[theme] = index + 1
    return formulations[index % len(formulations)]


def _creer_campagne(
    rng: random.Random,
    index: int,
    utilisations_par_theme: dict[str, int],
    statut: str,
) -> dict[str, Any]:
    theme = rng.choice(THEMES)
    titre, description = _choisir_formulation(theme, utilisations_par_theme)
    debut = DATE_DE_REFERENCE + timedelta(days=rng.randint(0, 330))
    fin = debut + timedelta(days=rng.randint(7, 45))

    date_fin = datetime.combine(fin, time.max, tzinfo=timezone.utc)

    return {
        "id": f"syn_campagne_{index + 1:04d}",
        "type_objet": "campagne",
        "titre": titre,
        "description": description,
        "theme": theme,
        "ville": rng.choice(VILLES),
        "date_debut": debut.isoformat(),
        "date_fin": fin.isoformat(),
        "date_publication": _date_publication(rng, date_fin),
        "periode": _periode_pour_date(debut),
        "statut": statut,
    }


def _creer_evenement(
    rng: random.Random,
    index: int,
    campagnes: list[dict[str, Any]],
    utilisations_par_theme: dict[str, int],
    statut: str,
) -> dict[str, Any]:
    campagne_liee = rng.choice(campagnes) if campagnes and rng.random() < 0.5 else None
    theme = campagne_liee["theme"] if campagne_liee else rng.choice(THEMES)
    titre, description = _choisir_formulation(theme, utilisations_par_theme)
    jour = DATE_DE_REFERENCE + timedelta(days=rng.randint(0, 330))
    heure_evenement = time(
        hour=rng.randint(9, 17),
        minute=rng.choice((0, 15, 30, 45)),
    )
    date_evenement = datetime.combine(
        jour,
        heure_evenement,
        tzinfo=timezone.utc,
    )

    return {
        "id": f"syn_evenement_{index + 1:04d}",
        "type_objet": "evenement",
        "titre": f"Rencontre : {titre}",
        "description": description,
        "theme": theme,
        "ville": campagne_liee["ville"] if campagne_liee else rng.choice(VILLES),
        "date_evenement": date_evenement.isoformat(),
        "date_publication": _date_publication(rng, date_evenement),
        "periode": _periode_pour_date(jour),
        "capacite": rng.randint(10, 120),
        "statut": statut,
        "campagne_id": campagne_liee["id"] if campagne_liee else None,
    }


def _caracteristiques_objet(objet: dict[str, Any]) -> dict[str, Any]:
    """Ne conserve que les champs publics utiles, jamais les préférences cachées."""
    champs_communs = (
        "id",
        "type_objet",
        "titre",
        "description",
        "theme",
        "ville",
        "periode",
        "date_publication",
    )
    caracteristiques = {champ: objet[champ] for champ in champs_communs}

    if objet["type_objet"] == "campagne":
        caracteristiques["date_debut"] = objet["date_debut"]
        caracteristiques["date_fin"] = objet["date_fin"]
    else:
        caracteristiques["date_evenement"] = objet["date_evenement"]
        caracteristiques["campagne_id"] = objet["campagne_id"]
        # La capacité brute reste une métadonnée de l'événement. Elle devra
        # être normalisée avant d'être ajoutée aux caractéristiques du modèle.

    return caracteristiques


def _date_interaction(
    rng: random.Random,
    objet: dict[str, Any],
    force_signal: str,
    pas_avant: datetime | None = None,
    pas_apres: datetime | None = None,
) -> str:
    """Crée une date d'action postérieure à la publication de l'objet."""
    debut, fin = _fenetre_interaction(objet, force_signal)

    if pas_avant is not None:
        debut = max(debut, pas_avant.astimezone(timezone.utc))
    if pas_apres is not None:
        fin = min(fin, pas_apres.astimezone(timezone.utc))
    if debut > fin:
        raise ValueError("La période de l'objet ne permet pas de dater l'interaction.")

    secondes_disponibles = int((fin - debut).total_seconds())
    date_action = debut + timedelta(
        seconds=rng.randint(0, secondes_disponibles)
    )
    return date_action.isoformat()


def _utilite_latente(
    preferences: dict[str, dict[str, float]],
    objet: dict[str, Any],
) -> float:
    """Calcule un score déterministe à partir des préférences latentes."""
    return (
        0.45 * preferences["themes"][objet["theme"]]
        + 0.25 * preferences["villes"][objet["ville"]]
        + 0.15 * preferences["periodes"][objet["periode"]]
        + 0.15 * preferences["types_objets"][objet["type_objet"]]
    )


def generate_synthetic_dataset(
    seed: int = 42,
    num_users: int = 12,
    num_campaigns: int = 18,
    num_events: int = 18,
    positives_per_user: int = 3,
) -> dict[str, Any]:
    """Génère un jeu fictif sans écrire dans Django ou dans la base de données.

    Les préférences latentes sont rangées dans ``verite_terrain`` et réservées
    à la génération des labels. Le futur modèle ne doit pas recevoir cette section.
    ``positives_per_user`` est un maximum de paires par utilisateur, pas un
    nombre garanti lorsque les objets ou leurs périodes ne sont pas compatibles.
    """
    if num_users < 1:
        raise ValueError("num_users doit être supérieur ou égal à 1.")
    if num_campaigns < 1:
        raise ValueError("num_campaigns doit être supérieur ou égal à 1.")
    if num_events < 1:
        raise ValueError("num_events doit être supérieur ou égal à 1.")
    if positives_per_user < 1:
        raise ValueError("positives_per_user doit être supérieur ou égal à 1.")

    rng = random.Random(seed)

    utilisateurs = [
        {"id": f"syn_utilisateur_{index + 1:04d}"}
        for index in range(num_users)
    ]
    verite_terrain = {
        "preferences_latentes": {
            utilisateur["id"]: _preferences_latentes(rng)
            for utilisateur in utilisateurs
        },
    }

    utilisations_campagnes: dict[str, int] = {}
    statuts_campagnes = _statuts_repartis(
        rng,
        STATUTS_CAMPAGNE,
        num_campaigns,
    )
    campagnes = [
        _creer_campagne(
            rng,
            index,
            utilisations_campagnes,
            statuts_campagnes[index],
        )
        for index in range(num_campaigns)
    ]
    utilisations_evenements: dict[str, int] = {}
    statuts_evenements = _statuts_repartis(
        rng,
        STATUTS_EVENEMENT,
        num_events,
    )
    evenements = [
        _creer_evenement(
            rng,
            index,
            campagnes,
            utilisations_evenements,
            statuts_evenements[index],
        )
        for index in range(num_events)
    ]
    objets = campagnes + evenements
    verite_terrain["utilites_latentes"] = {
        utilisateur["id"]: {
            objet["id"]: _utilite_latente(
                verite_terrain["preferences_latentes"][utilisateur["id"]],
                objet,
            )
            for objet in objets
        }
        for utilisateur in utilisateurs
    }

    # Cette liste constitue l'entrée descriptive du futur modèle.
    # Elle est construite par liste blanche et ne contient aucun profil latent.
    caracteristiques_objets = [
        _caracteristiques_objet(objet)
        for objet in objets
    ]

    # Les candidats publics suivent les statuts réellement acceptés par l'API.
    objets_admissibles = []
    for objet in objets:
        if (
            objet["type_objet"] == "campagne"
            and objet["statut"] == "en_cours"
        ) or (
            objet["type_objet"] == "evenement"
            and objet["statut"] == "planifie"
        ):
            objets_admissibles.append(objet)

    interactions_positives = []
    exemples_negatifs = []
    paires_apprentissage = []
    periodes = _periodes_synthetiques()
    couverture_temporelle = [0] * len(periodes)
    paires_faisables_par_periode: list[set[tuple[str, str, str]]] = [
        set() for _ in periodes
    ]
    candidats_par_utilisateur: dict[str, list[dict[str, Any]]] = {}
    maxima_par_utilisateur: dict[str, int] = {}
    paires_par_utilisateur: dict[str, list[dict[str, Any]]] = {
        utilisateur["id"]: [] for utilisateur in utilisateurs
    }
    positifs_utilises_par_utilisateur: dict[str, set[str]] = {
        utilisateur["id"]: set() for utilisateur in utilisateurs
    }

    for utilisateur in utilisateurs:
        utilisateur_id = utilisateur["id"]
        utilites = verite_terrain["utilites_latentes"][utilisateur_id]
        objets_classes = sorted(
            (
                (utilites[objet["id"]], objet)
                for objet in objets_admissibles
            ),
            key=lambda resultat: (resultat[0], resultat[1]["id"]),
        )

        maxima_par_utilisateur[utilisateur_id] = min(
            positives_per_user,
            len(objets_classes) // 2,
        )
        candidats_paires = []
        forces_signaux = (
            "demande_positive",
            "participation_acceptee",
            "presence_verifiee",
        )
        for utilite_positive, objet_positif in objets_classes:
            for utilite_negative, objet_negatif in objets_classes:
                if (
                    objet_positif["id"] == objet_negatif["id"]
                    or utilite_positive <= utilite_negative
                ):
                    continue

                publication_negative = _datetime_utc(
                    objet_negatif["date_publication"]
                )
                fin_negative = _date_fin_admissibilite(objet_negatif)
                fenetres_possibles = []
                for force_signal in forces_signaux:
                    try:
                        debut_positif, fin_positif = _fenetre_interaction(
                            objet_positif,
                            force_signal,
                        )
                    except ValueError:
                        continue

                    debut_possible = max(debut_positif, publication_negative)
                    fin_possible = min(fin_positif, fin_negative)
                    if debut_possible <= fin_possible:
                        fenetres_possibles.append(
                            (force_signal, debut_possible, fin_possible)
                        )

                if fenetres_possibles:
                    options_par_periode = _options_par_periode(
                        fenetres_possibles,
                        periodes,
                    )
                    if not any(options_par_periode):
                        continue
                    candidat = {
                        "objet_positif": objet_positif,
                        "objet_negatif": objet_negatif,
                        "options_par_periode": options_par_periode,
                    }
                    candidats_paires.append(
                        candidat
                    )
                    for index, options in enumerate(options_par_periode):
                        if options:
                            paires_faisables_par_periode[index].add(
                                (
                                    utilisateur_id,
                                    objet_positif["id"],
                                    objet_negatif["id"],
                                )
                            )

        candidats_par_utilisateur[utilisateur_id] = candidats_paires

    while True:
        candidats_par_periode = [[] for _ in periodes]
        for utilisateur_id, candidats in candidats_par_utilisateur.items():
            if (
                len(paires_par_utilisateur[utilisateur_id])
                >= maxima_par_utilisateur[utilisateur_id]
            ):
                continue

            positifs_utilises = positifs_utilises_par_utilisateur[utilisateur_id]
            for candidat in candidats:
                objet_positif = candidat["objet_positif"]
                if objet_positif["id"] in positifs_utilises:
                    continue
                for index, options in enumerate(
                    candidat["options_par_periode"]
                ):
                    if options:
                        candidats_par_periode[index].append(
                            (utilisateur_id, candidat, options)
                        )

        choix = _choisir_fenetre_paire(
            candidats_par_periode,
            couverture_temporelle,
            rng,
        )
        if choix is None:
            break

        (
            utilisateur_id,
            candidat,
            force_signal,
            debut_possible,
            fin_possible,
            index_periode,
        ) = choix
        objet = candidat["objet_positif"]
        objet_negatif = candidat["objet_negatif"]
        date_interaction = _date_interaction(
            rng,
            objet,
            force_signal,
            pas_avant=debut_possible,
            pas_apres=fin_possible,
        )
        date_cible = _datetime_utc(date_interaction)
        if not (
            _objet_admissible_a_date(objet, date_cible)
            and _objet_admissible_a_date(objet_negatif, date_cible)
        ):
            raise ValueError(
                "Une paire contient un objet indisponible à sa date cible."
            )

        utilites = verite_terrain["utilites_latentes"][utilisateur_id]
        if not utilites[objet["id"]] > utilites[objet_negatif["id"]]:
            raise ValueError(
                "Le positif doit avoir une utilité latente strictement supérieure."
            )

        paires_par_utilisateur[utilisateur_id].append(
            {
                "objet": objet,
                "objet_negatif": objet_negatif,
                "force_signal": force_signal,
                "date_interaction": date_interaction,
            }
        )
        positifs_utilises_par_utilisateur[utilisateur_id].add(objet["id"])
        couverture_temporelle[index_periode] += 1

    for utilisateur_id, paires_utilisateur in paires_par_utilisateur.items():
        for paire in paires_utilisateur:
            objet = paire["objet"]
            objet_negatif = paire["objet_negatif"]
            force_signal = paire["force_signal"]
            date_interaction = paire["date_interaction"]
            interaction = {
                "id": f"syn_interaction_{len(interactions_positives) + 1:05d}",
                "source": SOURCE_SYNTHETIQUE,
                "utilisateur_id": utilisateur_id,
                "objet_id": objet["id"],
                "type_objet": objet["type_objet"],
                "date_interaction": date_interaction,
                "label": 1,
                "force_signal": force_signal,
            }
            interactions_positives.append(interaction)

            exemples_negatifs.append(
                {
                    "id": f"syn_negatif_{len(exemples_negatifs) + 1:05d}",
                    "source": SOURCE_SYNTHETIQUE,
                    "utilisateur_id": utilisateur_id,
                    "objet_id": objet_negatif["id"],
                    "type_objet": objet_negatif["type_objet"],
                    "date_cible": date_interaction,
                    "label": 0,
                }
            )

            # Le négatif vient des préférences latentes, jamais d'un refus
            # ou d'une absence d'interaction.
            paires_apprentissage.append(
                {
                    "utilisateur_id": utilisateur_id,
                    "objet_positif_id": objet["id"],
                    "objet_negatif_id": objet_negatif["id"],
                    "date_cible": date_interaction,
                    "source": SOURCE_SYNTHETIQUE,
                }
            )

    if not paires_apprentissage:
        fenetres_sans_paires = [
            f"fenêtre {index + 1}: {len(paires_faisables_par_periode[index])} "
            "paires faisables"
            for index in range(len(periodes))
        ]
        raise ValueError(
            "Aucune paire valide n'a pu être générée. "
            + "; ".join(fenetres_sans_paires)
        )

    couverture_detaillee = []
    for index, (debut, fin) in enumerate(periodes):
        nombre_faisable = len(paires_faisables_par_periode[index])
        nombre_genere = couverture_temporelle[index]
        if nombre_faisable == 0:
            raison = (
                "Aucun positif et négatif admissibles ne partagent "
                "d'intervalle de dates dans cette fenêtre."
            )
        elif nombre_genere == 0:
            raison = (
                "Des paires étaient faisables, mais les maxima par utilisateur "
                "ou l'unicité des positifs ont limité leur sélection."
            )
        else:
            raison = None
        couverture_detaillee.append(
            {
                "numero": index + 1,
                "date_debut": debut.isoformat(),
                "date_fin": fin.isoformat(),
                "paires_faisables": nombre_faisable,
                "paires_generees": nombre_genere,
                "raison_sans_paire": raison,
            }
        )

    return {
        "metadata": {
            "source": SOURCE_SYNTHETIQUE,
            "seed": seed,
            "date_de_reference": DATE_DE_REFERENCE.isoformat(),
            "positives_per_user_max": positives_per_user,
            "quantites_generees": {
                "interactions_positives": len(interactions_positives),
                "exemples_negatifs": len(exemples_negatifs),
                "paires_apprentissage": len(paires_apprentissage),
                "paires_par_utilisateur": {
                    utilisateur_id: len(paires)
                    for utilisateur_id, paires in paires_par_utilisateur.items()
                },
            },
            "couverture_temporelle": couverture_detaillee,
        },
        "utilisateurs": utilisateurs,
        "campagnes": campagnes,
        "evenements": evenements,
        "caracteristiques_objets": caracteristiques_objets,
        "interactions_positives": interactions_positives,
        "exemples_negatifs": exemples_negatifs,
        "paires_apprentissage": paires_apprentissage,
        "verite_terrain": verite_terrain,
    }
