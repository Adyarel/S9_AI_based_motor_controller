# ------------------------------------------------------------ #
# Description : Prétraitement des CSV (réels + Simulink) pour
#               l'entraînement du contrôleur supervisé en cascade.
# ------------------------------------------------------------ #

import glob
import os
import numpy as np
import pandas as pd
from scipy.signal import savgol_filter

DOSSIER_SCRIPT = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)


def _detecter_separateur(chemin_csv):
    with open(chemin_csv, "r", encoding="utf-8-sig") as f:
        premiere_ligne = f.readline()
    return ";" if ";" in premiere_ligne else ","


def preparer_donnees_cascade(
    dossiers_datasets,
    fichier_sortie="dataset_cascade_pret.npz",
    filtrer_bruit=True,
    exiger_couple_connu=False,
):
    """
    Charge tous les fichiers 'clean_csv_moteur_*.csv' des dossiers indiqués,
    construit les fenêtres temporelles (t, t-1, t-2) et sauvegarde les matrices
    d'entraînement pour la boucle de vitesse et la boucle de courant.
    """
    if isinstance(dossiers_datasets, str):
        dossiers_datasets = [dossiers_datasets]

    fichiers_csv = []
    for d in dossiers_datasets:
        chemin_abs = d if os.path.isabs(d) else os.path.join(DOSSIER_SCRIPT, d)
        # Cherche dans dossier/csv/clean ou directement dans dossier
        motif1 = os.path.join(chemin_abs, "csv", "clean", "clean_csv_moteur_*.csv")
        motif2 = os.path.join(chemin_abs, "clean_csv_moteur_*.csv")
        trouves = sorted(glob.glob(motif1)) or sorted(glob.glob(motif2))
        fichiers_csv.extend(trouves)

    if not fichiers_csv:
        raise FileNotFoundError(f"Aucun fichier 'clean_csv_moteur_*.csv' trouvé dans : {dossiers_datasets}")

    X_vitesse_list, y_vitesse_list, grp_vitesse_list = [], [], []
    X_courant_list, y_courant_list, grp_courant_list = [], [], []

    for group_id, chemin in enumerate(fichiers_csv):
        sep = _detecter_separateur(chemin)
        df = pd.read_csv(chemin, sep=sep)

        if "couple_charge_Nm" not in df.columns:
            if exiger_couple_connu:
                continue
            df["couple_charge_Nm"] = 0.0

        w = df["vitesse_rad_s"].to_numpy(dtype=float)
        i = df["courant_A"].to_numpy(dtype=float)
        pwm = df["pwm_pct"].to_numpy(dtype=float)

        if len(w) < 10:
            continue

        # Lissage léger Savitzky-Golay pour supprimer le bruit de quantification Arduino
        # sans déphaser les fronts d'échelons (window=7, poly=2)
        if filtrer_bruit and len(w) >= 9:
            w_lisse = savgol_filter(w, window_length=7, polyorder=2)
            i_lisse = savgol_filter(i, window_length=7, polyorder=2)
        else:
            w_lisse, i_lisse = w, i

        # Construction des échantillonsNARX : t va de 2 à N-2 (pour avoir t-2, t-1, t et t+1)
        idx = np.arange(2, len(w) - 1)

        # Masque d'exclusion des phases de roue libre (PWM > 5% mais courant nul sur Arduino)
        valide = ~((pwm[idx] > 5.0) & (i[idx] <= 1e-4) & (w[idx] > 0.2))
        idx = idx[valide]

        if len(idx) == 0:
            continue

        # --- BOUCLE EXTERNE (Vitesse -> Consigne de courant I(t+1)) ---
        # Entrées : [omega_cible(t+1), omega(t), omega(t-1), omega(t-2), I(t), I(t-1)]
        X_vit = np.column_stack([
            w_lisse[idx + 1],   # à l'entraînement : vitesse atteinte = consigne cible
            w_lisse[idx],
            w_lisse[idx - 1],
            w_lisse[idx - 2],
            i_lisse[idx],
            i_lisse[idx - 1],
        ])
        y_vit = i_lisse[idx + 1]

        # --- BOUCLE INTERNE (Courant -> Commande PWM(t)) ---
        # Entrées : [I_cible(t+1), I(t), I(t-1), omega(t), omega(t-1)]
        X_cur = np.column_stack([
            i_lisse[idx + 1],   # à l'entraînement : courant atteint = consigne I_ref
            i_lisse[idx],
            i_lisse[idx - 1],
            w_lisse[idx],
            w_lisse[idx - 1],
        ])
        y_cur = pwm[idx]

        X_vitesse_list.append(X_vit)
        y_vitesse_list.append(y_vit)
        grp_vitesse_list.append(np.full(len(idx), group_id, dtype=int))

        X_courant_list.append(X_cur)
        y_courant_list.append(y_cur)
        grp_courant_list.append(np.full(len(idx), group_id, dtype=int))

    X_vitesse = np.vstack(X_vitesse_list)
    y_vitesse = np.concatenate(y_vitesse_list)
    grp_vitesse = np.concatenate(grp_vitesse_list)

    X_courant = np.vstack(X_courant_list)
    y_courant = np.concatenate(y_courant_list)
    grp_courant = np.concatenate(grp_courant_list)

    chemin_out = os.path.join(DOSSIER_SCRIPT, fichier_sortie)
    np.savez_compressed(
        chemin_out,
        X_vitesse=X_vitesse,
        y_vitesse=y_vitesse,
        grp_vitesse=grp_vitesse,
        X_courant=X_courant,
        y_courant=y_courant,
        grp_courant=grp_courant,
    )
    print(f"[PREPROCESS] {len(fichiers_csv)} fichier(s) traités -> {len(y_vitesse)} échantillons.")
    print(f"[PREPROCESS] Dataset sauvegardé dans : {chemin_out}")
    return chemin_out


def lancer_pretraitement(nom_du_test):
    """Point d'entrée compatible avec START.py (lancer_model=True)."""
    return preparer_donnees_cascade([nom_du_test])