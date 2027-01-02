"""Create a reusable set of fictional Moubedra data for local testing."""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from api.models import (
    Campagne,
    Commentaire,
    DemandeOrganisateur,
    DemandeParticipationCampagne,
    DemandeParticipationEvenement,
    Don,
    Evenement,
    Like,
    Publication,
    Signalement,
)

User = get_user_model()


class Command(BaseCommand):
    help = "Ajoute des utilisateurs et des données de démonstration sans supprimer les données existantes."

    def handle(self, *args, **options):
        today = timezone.localdate()
        counts = {}

        users_data = [
            ("nour.saada@example.tn", "Nour", "Saada", "citoyen", "Tunis"),
            ("marwa.ltifi@example.tn", "Marwa", "Ltifi", "organisateur", "Sfax"),
            ("yasmine.ayari@example.tn", "Yasmine", "Ayari", "citoyen", "Tunis"),
            ("mehdi.bs@example.tn", "Mehdi", "Ben Salem", "citoyen", "Nabeul"),
            ("contact@maindanslamain.tn", "Association", "Main dans la Main", "organisateur", "Sfax"),
            ("bonjour@vertmahdia.tn", "Collectif Vert", "Mahdia", "organisateur", "Mahdia"),
            ("sana.k@example.tn", "Sana", "Khemiri", "citoyen", "Tunis"),
            ("amine.by@example.tn", "Amine", "Ben Youssef", "citoyen", "Jendouba"),
            ("contact@bat.tn", "Banque Alimentaire", "Tunisienne", "organisateur", "Tunis"),
            ("hello@liregrandir.tn", "Lire", "et Grandir", "organisateur", "Kairouan"),
            ("jardins@example.tn", "Jardins", "de quartier", "organisateur", "La Marsa"),
            ("hatem.jaziri@example.tn", "Hatem", "Jaziri", "organisateur", "Jendouba"),
            ("rania.mabrouk@example.tn", "Rania", "Mabrouk", "organisateur", "Sousse"),
            ("sami.chaabane@example.tn", "Sami", "Chaabane", "organisateur", "Siliana"),
            ("ines.gharbi@example.tn", "Ines", "Gharbi", "organisateur", "Ariana"),
        ]
        people = {}
        created_users = 0
        for email, first, last, role, city in users_data:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={
                    "first_name": first,
                    "last_name": last,
                    "prenom": first,
                    "role": role,
                    "ville": city,
                    "statut": User.Statut.ACTIF,
                    "is_demo": True,
                },
            )
            if not user.is_demo:
                user.is_demo = True
                user.save(update_fields=["is_demo"])
            if created:
                user.set_password("MoubedraDemo2026!")
                user.save(update_fields=["password"])
                created_users += 1
            people[email] = user

        admin, created = User.objects.get_or_create(
            email="admin@moubedra.tn",
            defaults={
                "first_name": "Admin",
                "last_name": "moubedra",
                "prenom": "Admin",
                "role": User.Role.ADMIN,
                "statut": User.Statut.ACTIF,
                "is_staff": True,
                "is_superuser": True,
                "is_demo": True,
            },
        )
        if created:
            admin.set_password("MoubedraAdmin2026!")
            admin.save(update_fields=["password"])
            created_users += 1
        people["admin@moubedra.tn"] = admin
        counts["utilisateurs"] = created_users

        campaigns_data = [
            ("Un cartable pour chaque rêve", "Éducation", "Sfax", "marwa.ltifi@example.tn", 12000, 8450, 16, "Offrons aux enfants les fournitures et les cartables nécessaires pour commencer l'année avec confiance.", "https://images.unsplash.com/photo-1509062522246-3755977927d7?auto=format&fit=crop&w=1000&q=85"),
            ("Des repas chauds, des cœurs légers", "Solidarité alimentaire", "Tunis", "contact@bat.tn", 8000, 5200, 13, "Un repas partagé est parfois le premier pas vers un quotidien plus serein.", "https://images.unsplash.com/photo-1593113598332-cd288d649433?auto=format&fit=crop&w=1000&q=85"),
            ("Nos plages, notre héritage", "Environnement", "Mahdia", "bonjour@vertmahdia.tn", 6000, 3680, 21, "Des bénévoles se réunissent pour nettoyer, sensibiliser et protéger le littoral.", "https://images.unsplash.com/photo-1484291470158-b8f8d608850d?auto=format&fit=crop&w=1000&q=85"),
            ("Un jardin partagé pour tous", "Environnement", "La Marsa", "ines.gharbi@example.tn", 4000, 2150, 28, "Créons un lieu de rencontre où petits et grands cultivent ensemble.", "https://images.unsplash.com/photo-1542601906990-b4d3fb778b09?auto=format&fit=crop&w=1000&q=85"),
            ("Une bibliothèque au cœur du village", "Éducation", "Kairouan", "hello@liregrandir.tn", 9500, 7100, 12, "Aménageons un espace de lecture ouvert aux enfants et aux familles.", "https://images.unsplash.com/photo-1507842217343-583bb7270b66?auto=format&fit=crop&w=1000&q=85"),
            ("Des visites qui réchauffent", "Solidarité", "Nabeul", "contact@maindanslamain.tn", 3200, 1100, 32, "Des visites régulières et des moments partagés pour rompre l'isolement.", "https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=1000&q=85"),
            ("Un toit sûr après les pluies", "Urgence", "Jendouba", "hatem.jaziri@example.tn", 18000, 13700, 14, "Les dons financent les réparations urgentes pour des familles.", "https://images.unsplash.com/photo-1531206715517-5c0ba140b2b8?auto=format&fit=crop&w=1000&q=85"),
            ("Un vélo pour aller à l’école", "Éducation", "Gafsa", "hello@liregrandir.tn", 7500, 2600, 24, "Facilitons les trajets scolaires des jeunes des zones éloignées.", "https://images.unsplash.com/photo-1509062522246-3755977927d7?auto=format&fit=crop&w=1000&q=85"),
            ("Thé et compagnie pour nos aînés", "Solidarité", "Sousse", "rania.mabrouk@example.tn", 4000, 2100, 20, "Des visites régulières, des jeux et des moments partagés pour rompre l’isolement des aînés.", "https://images.unsplash.com/photo-1544005313-94ddf0286df2?auto=format&fit=crop&w=1000&q=85"),
            ("Caravane de dépistage gratuit", "Santé", "Siliana", "sami.chaabane@example.tn", 7000, 1200, 25, "Une caravane médicale parcourt les villages pour dépister gratuitement le diabète et l’hypertension.", "https://images.unsplash.com/photo-1576091160399-112ba8d25d1d?auto=format&fit=crop&w=1000&q=85"),
        ]
        # Besoins matériels et point de collecte : utilisés par la fiche
        # campagne et par la suggestion d'articles.
        campaign_needs = {
            "Un cartable pour chaque rêve": ([["Cartables", "40"], ["Cahiers", "200"], ["Stylos", "300"]], "Maison des jeunes, Sfax"),
            "Des repas chauds, des cœurs légers": ([["Couscous", "50 kg"], ["Huile", "30 L"], ["Conserves", "100"]], "Local du Croissant-Rouge, Tunis"),
            "Nos plages, notre héritage": ([["Sacs poubelle", "200"], ["Gants", "100"], ["Bouteilles d'eau", "150"]], "Corniche de Mahdia"),
            "Un jardin partagé pour tous": ([["Graines", "50 sachets"], ["Arrosoirs", "10"], ["Gants", "30"]], "Parc municipal, La Marsa"),
            "Une bibliothèque au cœur du village": ([["Livres", "500"], ["Étagères", "12"], ["Cahiers", "100"]], "École primaire, Kairouan"),
            "Des visites qui réchauffent": ([["Couvertures", "40"], ["Jeux de société", "15"]], "Centre social, Nabeul"),
            "Un toit sûr après les pluies": ([["Tôles", "60"], ["Couvertures", "80"], ["Bâches", "40"]], "Délégation de Jendouba"),
            "Un vélo pour aller à l’école": ([["Vélos", "30"], ["Casques", "30"], ["Cartables", "30"]], "Lycée de Gafsa"),
            "Thé et compagnie pour nos aînés": ([["Couvertures", "30"], ["Jeux de société", "10"], ["Thé", "10 kg"]], "Maison de retraite, Sousse"),
            "Caravane de dépistage gratuit": ([["Bandelettes de glycémie", "1000"], ["Tensiomètres", "10"], ["Bouteilles d'eau", "200"]], "Dispensaire de Siliana"),
        }
        campaigns = []
        created_campaigns = 0
        for title, category, city, organizer_email, goal, raised, days, description, image in campaigns_data:
            campaign, created = Campagne.objects.get_or_create(
                titre=title,
                defaults={
                    "organisateur": people[organizer_email],
                    "description": description,
                    "categorie": category,
                    "date_debut": today - timedelta(days=days),
                    "date_fin": today + timedelta(days=30 + days),
                    "objectif_montant": Decimal(goal),
                    "montant_collecte": Decimal(raised),
                    "statut": Campagne.Statut.EN_COURS,
                    "image": image,
                    "ville": city,
                    "besoins": campaign_needs.get(title, ([], ""))[0],
                    "point_collecte": campaign_needs.get(title, ([], ""))[1],
                },
            )
            fields_to_update = []
            # Rattrapage des campagnes créées par un ancien seed (ville vide :
            # elles n'apparaissaient pas sur la carte). Seuls les champs vides
            # sont complétés : une modification faite à la main est conservée.
            needs, collection_point = campaign_needs.get(title, ([], ""))
            for field, value in (("ville", city), ("besoins", needs), ("point_collecte", collection_point)):
                if value and not getattr(campaign, field):
                    setattr(campaign, field, value)
                    fields_to_update.append(field)
            if campaign.organisateur_id != people[organizer_email].id:
                campaign.organisateur = people[organizer_email]
                fields_to_update.append("organisateur")
            if fields_to_update:
                campaign.save(update_fields=fields_to_update)
            campaigns.append(campaign)
            created_campaigns += int(created)
        counts["campagnes"] = created_campaigns

        events_data = [
            ("Cuisine solidaire : on met la main à la pâte", "Tunis", "Maison de quartier, Bab El Khadra", 1, 25, 18, 3),
            ("Un cartable, mille sourires", "Sfax", "École primaire El Habib", 0, 60, 42, 10),
            ("Nettoyons la plage de Mahdia", "Mahdia", "Plage de la Corniche", 2, 50, 31, 17),
            ("Plantation au jardin de quartier", "La Marsa", "Jardin partagé, Bhar Lazreg", 3, 35, 14, 23),
            ("Heure du conte en famille", "Kairouan", "Maison des jeunes", 4, 40, 26, 29),
            ("Un après-midi de jeux et de partage", "Nabeul", "Centre de quartier", 5, 30, 12, 34),
            ("Nettoyons la plage de la Corniche", "Mahdia", "Plage de la Corniche", 2, 40, 21, 17),
            ("Distribution de couvertures", "Jendouba", "École Ibn Khaldoun", 6, 15, 9, 1),
            ("Après-midi jeux avec les aînés", "Sousse", "Maison des aînés", 8, 12, 8, 19),
        ]
        event_organizer_overrides = {
            "Un cartable, mille sourires": "contact@maindanslamain.tn",
        }
        events = []
        created_events = 0
        for title, city, venue, campaign_index, capacity, attendees, days in events_data:
            campaign = campaigns[campaign_index]
            organizer = people.get(event_organizer_overrides.get(title), campaign.organisateur)
            event, created = Evenement.objects.get_or_create(
                titre=title,
                defaults={
                    "organisateur": organizer,
                    "campagne": campaign,
                    "description": f"Retrouvons-nous pour soutenir la campagne « {campaign.titre} ».",
                    "date_evenement": timezone.now() + timedelta(days=days),
                    "lieu": venue,
                    "ville": city,
                    "capacite": capacity,
                    "statut": Evenement.Statut.PLANIFIE,
                },
            )
            if event.organisateur_id != organizer.id:
                event.organisateur = organizer
                event.save(update_fields=["organisateur"])
            events.append(event)
            created_events += int(created)
        counts["evenements"] = created_events

        posts_data = [
            ("marwa.ltifi@example.tn", 0, "Aujourd’hui, des cartables ont trouvé leur chemin vers les élèves. Merci à toute la communauté !"),
            ("yasmine.ayari@example.tn", 1, "Première matinée comme bénévole à la cuisine solidaire : une équipe formidable et beaucoup de sourires."),
            ("bonjour@vertmahdia.tn", 2, "Notre prochain rendez-vous plage est ouvert à toutes et à tous. Gants et bonne humeur fournis !"),
            ("jardins@example.tn", 3, "Le jardin partagé commence à prendre forme. Les enfants ont choisi les premières graines."),
            ("hello@liregrandir.tn", 4, "Un grand merci aux lectrices et lecteurs qui ont apporté des livres pour la bibliothèque."),
            ("nour.saada@example.tn", 0, "Un petit geste peut ouvrir une grande porte. Heureuse d’avoir contribué à la campagne des cartables."),
            ("contact@maindanslamain.tn", 5, "Cette semaine, nous avons partagé un goûter et beaucoup d’histoires avec les voisins."),
            ("amine.by@example.tn", 6, "Bravo aux équipes de Jendouba pour leur mobilisation après les pluies."),
            ("hello@liregrandir.tn", 7, "Chaque vélo remis apporte un peu plus d’autonomie aux jeunes. Le projet avance bien !"),
            ("sana.k@example.tn", 2, "Merci de nous aider à trouver des actions solidaires près de chez nous."),
        ]
        posts = []
        created_posts = 0
        for email, campaign_index, content in posts_data:
            post, created = Publication.objects.get_or_create(
                auteur=people[email], contenu=content,
                defaults={"campagne": campaigns[campaign_index], "statut": Publication.Statut.PUBLIEE},
            )
            posts.append(post)
            created_posts += int(created)
        counts["publications"] = created_posts

        comments_data = [
            (0, "sana.k@example.tn", "Un bel exemple de solidarité, bravo à toute l’équipe !"),
            (1, "nour.saada@example.tn", "Merci pour cette belle initiative."),
            (2, "mehdi.bs@example.tn", "Je serai là avec deux amis."),
            (3, "yasmine.ayari@example.tn", "Hâte de voir le jardin grandir !"),
            (4, "nour.saada@example.tn", "Les enfants vont adorer ce nouvel espace."),
        ]
        counts["commentaires"] = sum(
            Commentaire.objects.get_or_create(
                publication=posts[post_index], auteur=people[email], contenu=content,
            )[1]
            for post_index, email, content in comments_data
        )
        counts["likes"] = sum(
            Like.objects.get_or_create(publication=posts[i], utilisateur=people[email])[1]
            for i, email in [(0, "nour.saada@example.tn"), (0, "yasmine.ayari@example.tn"), (1, "marwa.ltifi@example.tn"), (2, "nour.saada@example.tn"), (4, "sana.k@example.tn")]
        )

        donations_data = [
            ("nour.saada@example.tn", 0, 50, Don.ModePaiement.CARTE, Don.Statut.CONFIRME),
            ("yasmine.ayari@example.tn", 1, 30, Don.ModePaiement.D17, Don.Statut.EN_ATTENTE),
            ("mehdi.bs@example.tn", 2, 25, Don.ModePaiement.CARTE, Don.Statut.CONFIRME),
            ("sana.k@example.tn", 0, 100, Don.ModePaiement.VIREMENT, Don.Statut.CONFIRME),
            ("nour.saada@example.tn", 3, 20, Don.ModePaiement.D17, Don.Statut.EN_ATTENTE),
            ("amine.by@example.tn", 6, 75, Don.ModePaiement.CARTE, Don.Statut.REFUSE),
            ("marwa.ltifi@example.tn", 4, 40, Don.ModePaiement.CARTE, Don.Statut.CONFIRME),
            ("sana.k@example.tn", 1, 60, Don.ModePaiement.D17, Don.Statut.CONFIRME),
        ]
        counts["dons"] = sum(
            Don.objects.get_or_create(
                donateur=people[email], campagne=campaigns[campaign_index], montant=Decimal(amount),
                defaults={"mode_paiement": method, "statut": donation_status},
            )[1]
            for email, campaign_index, amount, method, donation_status in donations_data
        )

        campaign_participations = [
            ("nour.saada@example.tn", 1, DemandeParticipationCampagne.Statut.ACCEPTEE),
            ("nour.saada@example.tn", 0, DemandeParticipationCampagne.Statut.EN_ATTENTE),
            ("yasmine.ayari@example.tn", 1, DemandeParticipationCampagne.Statut.EN_ATTENTE),
            ("mehdi.bs@example.tn", 1, DemandeParticipationCampagne.Statut.ACCEPTEE),
            ("sana.k@example.tn", 2, DemandeParticipationCampagne.Statut.REFUSEE),
            ("amine.by@example.tn", 3, DemandeParticipationCampagne.Statut.EN_ATTENTE),
            ("yasmine.ayari@example.tn", 0, DemandeParticipationCampagne.Statut.ACCEPTEE),
            ("sana.k@example.tn", 4, DemandeParticipationCampagne.Statut.EN_ATTENTE),
        ]
        counts["participations_campagnes"] = sum(
            DemandeParticipationCampagne.objects.get_or_create(
                utilisateur=people[email], campagne=campaigns[campaign_index],
                defaults={"statut": participation_status, "motif": "Je souhaite aider cette initiative."},
            )[1]
            for email, campaign_index, participation_status in campaign_participations
        )
        counts["participations_evenements"] = sum(
            DemandeParticipationEvenement.objects.get_or_create(
                utilisateur=people[email], evenement=events[event_index],
                defaults={"statut": DemandeParticipationEvenement.Statut.ACCEPTEE if i % 2 == 0 else DemandeParticipationEvenement.Statut.EN_ATTENTE,
                          # le QR code n'existe que pour une participation acceptée
                          "code_qr": uuid.uuid4() if i % 2 == 0 else None,
                          "motif": "Je souhaite participer à cet événement."},
            )[1]
            for i, (email, event_index) in enumerate([
                ("nour.saada@example.tn", 0), ("yasmine.ayari@example.tn", 0),
                ("mehdi.bs@example.tn", 1), ("sana.k@example.tn", 2),
                ("amine.by@example.tn", 3), ("nour.saada@example.tn", 4),
            ])
        )

        organizer_requests = [
            ("nour.saada@example.tn", "Je souhaite lancer des collectes et du soutien scolaire dans mon quartier."),
            ("yasmine.ayari@example.tn", "Nous voulons fédérer les initiatives écologiques locales."),
            ("mehdi.bs@example.tn", "Notre collectif accompagne les familles et les jeunes de la région."),
        ]
        counts["demandes_organisateur"] = sum(
            DemandeOrganisateur.objects.get_or_create(utilisateur=people[email], motif=reason)[1]
            for email, reason in organizer_requests
        )

        reports_data = [
            ("nour.saada@example.tn", "Commentaire sur la campagne des repas", "commentaire", Signalement.Statut.EN_ATTENTE),
            ("yasmine.ayari@example.tn", "Publication contenant une information à vérifier", "publication", Signalement.Statut.EN_COURS),
            ("sana.k@example.tn", "Campagne non vérifiée", "campagne", Signalement.Statut.RESOLU),
            ("mehdi.bs@example.tn", "Commentaire sur le fil communautaire", "commentaire", Signalement.Statut.REJETE),
            ("nour.saada@example.tn", "Publication de la communauté", "publication", Signalement.Statut.EN_ATTENTE),
        ]
        counts["signalements"] = sum(
            Signalement.objects.get_or_create(
                declarant=people[email], description=description,
                defaults={"type": report_type, "statut": report_status},
            )[1]
            for email, description, report_type, report_status in reports_data
        )

        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes (aucune donnée existante supprimée)."))
        for label, count in counts.items():
            self.stdout.write(f"  {label}: {count} créé(s)")
        self.stdout.write("Comptes de démo : nour.saada@example.tn / marwa.ltifi@example.tn / admin@moubedra.tn")
        self.stdout.write("Mot de passe initial des nouveaux comptes citoyens/organisateurs : MoubedraDemo2026!")
        self.stdout.write("Mot de passe initial du nouveau compte administrateur : MoubedraAdmin2026!")
