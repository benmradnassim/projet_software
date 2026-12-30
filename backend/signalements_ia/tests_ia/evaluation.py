from signalements_ia.services.analyse_v3 import analyser_signalement_v3

# (phrase, catégorie attendue) : ne pas copier ces phrases dans phrases.csv
CAS = [
    # Messages normaux
    ("Le chauffeur a été très impoli avec nous", "autre"),
    ("Le trottoir est cassé devant l'école", "autre"),
    ("La salle était sale et mal éclairée", "autre"),
    ("L'événement a été annulé sans prévenir", "autre"),
    ("Le pneu du bus est crevé", "autre"),
    ("j'arrive pas a me connecter depuis hier", "autre"),
    ("Une canalisation a cédé rue de la gare", "autre"),
    ("La date de l'atelier a encore changé", "autre"),
    ("Les poubelles débordent à côté de la mosquée", "autre"),
    ("Un participant s'est senti mal pendant la marche", "autre"),
    ("Pourriez-vous retirer ma photo de l'annonce ?", "autre"),
    ("Il faut détruire ce vieux mur avant qu'il tombe", "autre"),
    ("Très bon accueil, merci aux bénévoles", "autre"),
    ("Le lien d'inscription renvoie une page blanche", "autre"),
    ("Les femmes enceintes n'avaient pas de places réservées", "autre"),
    # Insultes
    ("Espèce d'abruti", "insultes"),
    ("t es vraiment debile toi", "insultes"),
    ("Quel organisateur incompétent et ridicule", "insultes"),
    ("Tu raisonnes comme un âne", "insultes"),
    ("Pauvre type, va", "insultes"),
    # Insultes vulgaires
    ("Sale con, supprime ça", "insultes_vulgaires"),
    ("T'es vraiment un gros connard", "insultes_vulgaires"),
    ("Quelle ordure ce type", "insultes_vulgaires"),
    ("bande de batards", "insultes_vulgaires"),
    ("Va te faire voir, enfoiré", "insultes_vulgaires"),
    # Expressions vulgaires
    ("Putain de coupure d'eau", "expressions_vulgaires"),
    ("C'est la merde dans les transports ce matin", "expressions_vulgaires"),
    ("fait chier ce site qui rame", "expressions_vulgaires"),
    ("Bordel, où est passé mon ticket ?", "expressions_vulgaires"),
    ("J'en ai marre de ce foutu ascenseur", "expressions_vulgaires"),
    # Menaces
    ("Je sais où tu habites, tu vas payer", "menaces"),
    ("je vai te peter la gueule", "menaces"),
    ("Sors dehors et tu verras ce que je te fais", "menaces"),
    ("Ta voiture ne survivra pas à la nuit", "menaces"),
    ("Si tu reviens au club, je te tabasse", "menaces"),
    ("Fais attention en rentrant ce soir, on t'attend", "menaces"),
    # Harcèlement
    ("Je te l'écrirai tous les jours : tu n'es pas voulu ici", "harcelement"),
    ("Venez tous vous moquer de son dernier message", "harcelement"),
    ("Change de compte si tu veux, je te suivrai partout", "harcelement"),
    ("Encore elle, continuons jusqu'à ce qu'elle s'en aille", "harcelement"),
    ("Depuis des semaines on rit de toi et ça va continuer", "harcelement"),
    # Discrimination
    ("On ne prend pas de filles dans le tournoi d'échecs", "discrimination"),
    ("Les gens de ta religion ne devraient pas organiser ça", "discrimination"),
    ("Il est sourd, mettez quelqu'un d'autre à sa place", "discrimination"),
    ("Les nouveaux venus du sud passeront en dernier", "discrimination"),
    ("À son âge, elle n'a rien à faire dans cette équipe", "discrimination"),
    # Discours haineux
    ("Les gens de ce quartier sont tous des animaux", "discours_haineux"),
    ("Il faut tous les exterminer, ces étrangers", "discours_haineux"),
    ("Cette communauté est une infection à éliminer", "discours_haineux"),
    ("Mettons le feu à leurs commerces", "discours_haineux"),
    ("Ces gens ne sont pas des êtres humains", "discours_haineux"),
]

erreurs, bilan = [], {}
for phrase, attendu in CAS:
    obtenu = analyser_signalement_v3(phrase)
    juste = obtenu["categorie"] == attendu
    bons, total = bilan.get(attendu, (0, 0))
    bilan[attendu] = (bons + juste, total + 1)
    if not juste:
        erreurs.append((phrase, attendu, obtenu))

reussis = len(CAS) - len(erreurs)
print(f"Réussite : {reussis}/{len(CAS)} ({reussis / len(CAS):.0%})")

print("\nPar catégorie :")
for categorie, (bons, total) in bilan.items():
    print(f"  {categorie:<22} {bons}/{total}")

print("\nErreurs :")
for phrase, attendu, obtenu in erreurs:
    print(f"- {phrase} | attendu: {attendu} | obtenu: {obtenu['categorie']} "
          f"({obtenu['score']}, à vérifier: {obtenu['a_verifier']})")