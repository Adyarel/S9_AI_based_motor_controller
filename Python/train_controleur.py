# ------------------------------------------------------------ #
# Description : Entraînement et validation des deux modèles
#               supervisés en cascade (Boucle Vitesse et Boucle
#               Courant) avec Scikit-Learn et Joblib.
# ------------------------------------------------------------ #

import os
import time
import joblib
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler

DOSSIER_SCRIPT = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)


def _candidats_modeles():
    """Retourne les pipelines candidats adaptés au temps réel (Te ~ 1.2 ms)."""
    return {
        "Ridge_Lineaire": make_pipeline(
            StandardScaler(),
            Ridge(alpha=1.0),
        ),
        "Poly2_Ridge": make_pipeline(
            StandardScaler(),
            PolynomialFeatures(degree=2, include_bias=False),
            Ridge(alpha=1.0),
        ),
        "MLP_Leger_32x32": make_pipeline(
            StandardScaler(),
            MLPRegressor(
                hidden_layer_sizes=(32, 32),
                activation="relu",
                max_iter=200,
                early_stopping=True,
                random_state=42,
            ),
        ),
    }


def _selectionner_meilleur_modele(X, y, groupes, nom_boucle):
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_idx, test_idx = next(gss.split(X, y, groupes))
    X_train, y_train = X[train_idx], y[train_idx]
    X_test, y_test = X[test_idx], y[test_idx]

    print(f"\n=== Entraînement : {nom_boucle} ({len(y_train)} train / {len(y_test)} test) ===")
    meilleur_nom = None
    meilleur_pipe = None
    meilleur_r2 = -np.inf

    for nom, pipe in _candidats_modeles().items():
        t0 = time.perf_counter()
        pipe.fit(X_train, y_train)
        duree_fit = time.perf_counter() - t0

        y_pred = pipe.predict(X_test)
        r2 = r2_score(y_test, y_pred)
        mae = mean_absolute_error(y_test, y_pred)

        # Mesure du temps d'inférence pour 1 pas de calcul temps réel
        échantillon_1 = X_test[:1]
        t_inf0 = time.perf_counter()
        for _ in range(500):
            pipe.predict(échantillon_1)
        temps_pas_us = ((time.perf_counter() - t_inf0) / 500.0) * 1e6

        print(
            f"  - {nom:<18} | R² = {r2:.4f} | MAE = {mae:.4f} | "
            f"Fit = {duree_fit:.2f}s | Inférence = {temps_pas_us:.1f} µs/pas"
        )

        if r2 > meilleur_r2:
            meilleur_r2 = r2
            meilleur_nom = nom
            meilleur_pipe = pipe

    print(f"  -> Modèle retenu pour {nom_boucle} : {meilleur_nom} (R² = {meilleur_r2:.4f})")
    return meilleur_pipe, meilleur_nom, meilleur_r2


def entrainer_controleur_cascade(
    fichier_npz="dataset_cascade_pret.npz",
    fichier_modele="modele_cascade_moteur.joblib",
):
    chemin_npz = os.path.join(DOSSIER_SCRIPT, fichier_npz)
    data = np.load(chemin_npz)

    modele_vit, nom_vit, r2_vit = _selectionner_meilleur_modele(
        data["X_vitesse"], data["y_vitesse"], data["grp_vitesse"],
        nom_boucle="BOUCLE EXTERNE (Vitesse -> I_ref)",
    )
    modele_cur, nom_cur, r2_cur = _selectionner_meilleur_modele(
        data["X_courant"], data["y_courant"], data["grp_courant"],
        nom_boucle="BOUCLE INTERNE (Courant -> PWM)",
    )

    bundle = {
        "modele_vitesse": modele_vit,
        "modele_courant": modele_cur,
        "nom_vitesse": nom_vit,
        "nom_courant": nom_cur,
        "r2_vitesse": r2_vit,
        "r2_courant": r2_cur,
        "i_max_securite": float(np.percentile(data["y_vitesse"], 99.5) * 1.25),
    }

    chemin_modele = os.path.join(DOSSIER_SCRIPT, fichier_modele)
    joblib.dump(bundle, chemin_modele)
    print(f"\n[TRAIN] Contrôleur cascade sauvegardé dans : {chemin_modele}")
    return chemin_modele