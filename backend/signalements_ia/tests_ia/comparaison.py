from pathlib import Path

import pandas as pd
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from signalements_ia.services.analyse_v2 import PRIORITE, analyser_signalement_v2
from signalements_ia.services.dictionnaire_service import detecter_mots_cles

DATA = Path(__file__).resolve().parents[1] / "data"
df = pd.read_csv(DATA / "phrases.csv")
textes, y = df["texte"].tolist(), df["categorie"]

encodeur = SentenceTransformer(
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
X = encodeur.encode(textes, normalize_embeddings=True)
clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=10)
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
pred_clf = cross_val_predict(clf, X, y, cv=cv)


def hybride(texte, prediction):
    trouvees = detecter_mots_cles(texte)["categories"]
    return min(trouvees, key=PRIORITE.index) if trouvees else prediction


resultats = {
    "ACTUEL (v2)": [analyser_signalement_v2(t)["categorie"] for t in textes],
    "CLASSIFIEUR": pred_clf,
    "DICTIONNAIRE + CLASSIFIEUR": [hybride(t, p) for t, p in zip(textes, pred_clf)],
}

for nom, pred in resultats.items():
    print(f"\n===== {nom} =====")
    print(classification_report(y, pred, zero_division=0))