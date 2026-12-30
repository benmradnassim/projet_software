from pathlib import Path

import joblib
import pandas as pd
from sentence_transformers import SentenceTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict

DATA = Path(__file__).resolve().parents[1] / "data"

df = pd.read_csv(DATA / "phrases.csv")
encodeur = SentenceTransformer(
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
)
X = encodeur.encode(df["texte"].tolist(), normalize_embeddings=True)
y = df["categorie"]

clf = LogisticRegression(max_iter=2000, class_weight="balanced", C=10)

# Chaque phrase est évaluée par un modèle qui ne l'a pas vue
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
print(classification_report(y, cross_val_predict(clf, X, y, cv=cv)))

joblib.dump(clf.fit(X, y), DATA / "classifieur.joblib")