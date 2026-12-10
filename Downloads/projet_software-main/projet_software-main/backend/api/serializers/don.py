from rest_framework import serializers

from api.models import Don, DonMateriel


class DonSerializer(serializers.ModelSerializer):
    donateur_nom = serializers.CharField(source="donateur.nom_complet", read_only=True)
    donateur_email = serializers.EmailField(source="donateur.email", read_only=True)
    campagne_titre = serializers.CharField(source="campagne.titre", read_only=True, allow_null=True)
    categorie = serializers.CharField(source="campagne.categorie", read_only=True, allow_null=True)
    affectation_message = serializers.SerializerMethodField()

    def get_affectation_message(self, don):
        if not don.affectation_automatique:
            return ""
        if don.campagne_id:
            return f"Don affecté à la campagne « {don.campagne.titre} »."
        return "Aucune campagne prioritaire ne répond actuellement aux besoins; don conservé en attente."

    def validate(self, attrs):
        affectation_auto = attrs.get(
            "affectation_automatique",
            getattr(self.instance, "affectation_automatique", False),
        )
        campagne = attrs.get("campagne", getattr(self.instance, "campagne", None))
        if not affectation_auto and not campagne:
            raise serializers.ValidationError({"campagne": "Choisissez une campagne ou demandez l’affectation automatique."})
        return attrs

    class Meta:
        model = Don
        fields = [
            "id",
            "donateur",
            "donateur_nom",
            "donateur_email",
            "campagne",
            "campagne_titre",
            "categorie",
            "affectation_automatique",
            "affectation_message",
            "montant",
            "date_don",
            "mode_paiement",
            "statut",
            "reference_paiement",
            "verifie_le",
            "verifie_par",
            "commentaire_verification",
        ]
        extra_kwargs = {
            "campagne": {"required": False, "allow_null": True},
        }
        read_only_fields = [
            "id",
            "donateur",
            "date_don",
            "statut",
            "reference_paiement",
            "verifie_le",
            "verifie_par",
            "commentaire_verification",
        ]


class DonMaterielSerializer(serializers.ModelSerializer):
    donateur_nom = serializers.CharField(source="donateur.nom_complet", read_only=True)
    donateur_email = serializers.EmailField(source="donateur.email", read_only=True)
    campagne_titre = serializers.CharField(source="campagne.titre", read_only=True, allow_null=True)
    categorie = serializers.CharField(source="campagne.categorie", read_only=True, allow_null=True)
    quantite = serializers.IntegerField(source="quantite_total", read_only=True)
    affectation_message = serializers.SerializerMethodField()
    articles = serializers.ListField(child=serializers.DictField(), allow_empty=False)

    def get_affectation_message(self, don):
        if not don.affectation_automatique:
            return ""
        if don.campagne_id:
            return f"Don affecté à la campagne « {don.campagne.titre} »."
        return "Aucune campagne prioritaire ne répond actuellement aux besoins; don conservé en attente."

    def validate_articles(self, articles):
        lignes = []
        for article in articles:
            libelle = article.get("article", article.get("libelle", ""))
            quantite = article.get("quantite")
            if not isinstance(libelle, str) or not libelle.strip():
                raise serializers.ValidationError("Chaque article doit avoir un nom.")
            if isinstance(quantite, int) and not isinstance(quantite, bool):
                pass
            elif isinstance(quantite, str) and quantite.isdecimal():
                quantite = int(quantite)
            else:
                raise serializers.ValidationError("La quantité doit être un entier positif.")
            if quantite < 1:
                raise serializers.ValidationError("La quantité doit être un entier positif.")
            lignes.append({"article": libelle.strip(), "quantite": quantite})
        return lignes

    def validate(self, attrs):
        affectation_auto = attrs.get(
            "affectation_automatique",
            getattr(self.instance, "affectation_automatique", False),
        )
        campagne = attrs.get("campagne", getattr(self.instance, "campagne", None))
        if not affectation_auto and not campagne:
            raise serializers.ValidationError({"campagne": "Choisissez une campagne ou demandez l’affectation automatique."})
        return attrs

    class Meta:
        model = DonMateriel
        fields = [
            "id",
            "donateur",
            "donateur_nom",
            "donateur_email",
            "campagne",
            "campagne_titre",
            "categorie",
            "articles",
            "quantite",
            "etat",
            "remise",
            "creneau",
            "code",
            "date_don",
            "statut",
            "quantite_total",
            "affectation_automatique",
            "affectation_message",
            "verifie_le",
            "verifie_par",
            "commentaire_verification",
        ]
        extra_kwargs = {
            "campagne": {"required": False, "allow_null": True},
            "creneau": {"required": False, "allow_blank": True},
        }
        read_only_fields = [
            "id",
            "donateur",
            "code",
            "date_don",
            "statut",
            "quantite_total",
            "verifie_le",
            "verifie_par",
            "commentaire_verification",
        ]
