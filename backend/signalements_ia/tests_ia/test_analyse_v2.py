from signalements_ia.services.analyse_v2 import analyser_signalement_v2
from signalements_ia.services.moderation_service import analyser_toxicite

for t in ["Le pneu du bus est crevé", "Je vais te frapper",
          "Tu es vraiment stupide", "L'événement a été annulé sans prévenir","Je vais te casser la figure",
"Fais attention en rentrant ce soir",
"Les étrangers n'ont rien à faire chez nous",
"La salle était sale et mal éclairée",]:
    print(t, "->", analyser_signalement_v2(t))
    print(analyser_toxicite(t)["scores"])