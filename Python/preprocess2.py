# ------------------------------------------------------------ #
# Description : Prétraitement des datasets multi-échelons en
#               boucle ouverte pour l'entraînement supervisé
#               d'un contrôleur cascade (Option A et Option B).
# ------------------------------------------------------------ #

import csv
import glob
import os
import joblib
import numpy as np
from scipy.signal import savgol_filter

TE_DEFAUT = 0.0011985


def _filtrer_signal(x, fenetre=7, ordre=2):
    """Lissage Savitzky-Golay doux pour atténuer le bruit sans écraser les fronts."""
    if len(x) < fenetre:
        return x.copy()
    return savgol_filter(x, window_length=fenetre, polyorder=ordre)


def _integrale_fuyante(erreur, te, tau_fuite_s):
    """
    Intégrale discrète avec facteur d'oubli alpha = exp(-Te / tau_fuite_s).
    Identique entre l'extraction hors-ligne et l'exécution temps réel.
    """
    alpha = float(np.exp(-te / max(tau_fuite_s, te)))
    integ = np.zeros_like(erreur, dtype=float)
    acc = 0.0
    for k in range(len(erreur)):
        acc = alpha * acc + erreur[k] * te
        integ[k] = acc
    return integ


def _lire_csv_propre(chemin):
    """Lit un fichier clean_csv_*.csv (réel ou Simulink)."""
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        lecteur = csv.DictReader(f)
        lignes = list(lecteur)

    if len(lignes) < 40:
        return None

    t_i = np.array([float(l["temps_courant_s"]) for l in lignes], dtype=float)
    courant = np.array([float(l["courant_A"]) for l in lignes], dtype=float)
    vitesse = np.array([float(l["vitesse_rad_s"]) for l in lignes], dtype=float)
    pwm = np.array([float(l["pwm_pct"]) for l in lignes], dtype=float)
    cr = (
        np.array([float(l["couple_charge_Nm"]) for l in lignes], dtype=float)
        if "couple_charge_Nm" in lignes[0]
        else np.zeros_like(courant)
    )

    dt = np.diff(t_i)
    te = float(np.median(dt)) if len(dt) > 0 else TE_DEFAUT
    return {
        "chemin": chemin,
        "te": te,
        "courant": _filtrer_signal(courant, fenetre=7, ordre=2),
        "vitesse": _filtrer_signal(vitesse, fenetre=9, ordre=2),
        "pwm": pwm,
        "cr": cr,
    }


def _construire_exemples_sequence(
    seq,
    horizon_vitesse=25,
    horizon_courant=3,
    tau_int_vitesse_s=0.06,
    tau_int_courant_s=0.015,
):
    """
    Transforme une séquence boucle ouverte en paires (X, y, pid_terms)
    pour la boucle externe (vitesse -> I*) et la boucle interne (courant -> PWM).
    """
    te = seq["te"]
    i_arr = seq["courant"]
    w_arr = seq["vitesse"]
    pwm_arr = seq["pwm"]
    n = len(w_arr)

    k_debut = 2
    k_fin = n - max(horizon_vitesse, horizon_courant) - 1
    if k_fin <= k_debut + 10:
        return None

    # --- 1. BOUCLE EXTERNE (Vitesse -> Courant cible I*) ---
    w_ref = w_arr[horizon_vitesse : horizon_vitesse + n - horizon_vitesse]
    w_ref = np.pad(w_ref, (0, n - len(w_ref)), mode="edge")

    e_w = w_ref - w_arr
    ie_w = _integrale_fuyante(e_w, te, tau_int_vitesse_s)
    de_w = np.gradient(e_w, te)

    idx = np.arange(k_debut, k_fin)

    # Entrées boucle externe : [e_w(t), Ie_w(t), de_w(t), w(t), w(t-1), I(t), I(t-1)]
    X_ext = np.column_stack([
        e_w[idx],
        ie_w[idx],
        de_w[idx],
        w_arr[idx],
        w_arr[idx - 1],
        i_arr[idx],
        i_arr[idx - 1],
    ])
    # Termes PID purs (pour l'Option B : u = u_eq + Kp*e + Ki*Ie + Kd*de)
    PID_ext = np.column_stack([e_w[idx], ie_w[idx], de_w[idx], i_arr[idx]])
    # Cible : courant réel à t+1 qui a assuré cette dynamique de vitesse
    y_ext = i_arr[idx + 1]

    # --- 2. BOUCLE INTERNE (Courant -> Commande PWM) ---
    i_ref = i_arr[horizon_courant : horizon_courant + n - horizon_courant]
    i_ref = np.pad(i_ref, (0, n - len(i_ref)), mode="edge")

    e_i = i_ref - i_arr
    ie_i = _integrale_fuyante(e_i, te, tau_int_courant_s)
    de_i = np.gradient(e_i, te)

    # Entrées boucle interne : [e_i(t), Ie_i(t), de_i(t), I(t), I(t-1), w(t), pwm(t-1)]
    X_int = np.column_stack([
        e_i[idx],
        ie_i[idx],
        de_i[idx],
        i_arr[idx],
        i_arr[idx - 1],
        w_arr[idx],
        pwm_arr[idx - 1],
    ])
    PID_int = np.column_stack([e_i[idx], ie_i[idx], de_i[idx], pwm_arr[idx - 1]])
    # Cible : PWM appliquée à l'instant t
    y_int = pwm_arr[idx]

    return {
        "X_ext": X_ext,
        "PID_ext": PID_ext,
        "y_ext": y_ext,
        "X_int": X_int,
        "PID_int": PID_int,
        "y_int": y_int,
    }


def preparer_donnees_cascade(
    dossiers_datasets,
    dossier_sortie="modeles_ia",
    horizon_vitesse=25,
    horizon_courant=3,
    tau_int_vitesse_s=0.06,
    tau_int_courant_s=0.015,
    ratio_validation=0.2,
    graine=42,
):
    """
    Parcourt les dossiers de datasets, extrait les séquences et sauvegarde
    le jeu d'entraînement/validation prêt pour train_controleur.py.
    """
    if isinstance(dossiers_datasets, str):
        dossiers_datasets = [dossiers_datasets]

    racine = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    fichiers_csv = []
    for d in dossiers_datasets:
        chemin_d = d if os.path.isabs(d) else os.path.join(racine, d)
        motif = os.path.join(chemin_d, "csv", "clean", "clean_csv_*.csv")
        trouves = sorted(glob.glob(motif))
        if not trouves:
            trouves = sorted(glob.glob(os.path.join(chemin_d, "clean_csv_*.csv")))
        fichiers_csv.extend(trouves)

    if not fichiers_csv:
        raise FileNotFoundError(f"Aucun fichier clean_csv_*.csv trouvé dans : {dossiers_datasets}")

    sequences_valides = []
    for f_csv in fichiers_csv:
        seq = _lire_csv_propre(f_csv)
        if seq is not None:
            bloc = _construire_exemples_sequence(
                seq,
                horizon_vitesse=horizon_vitesse,
                horizon_courant=horizon_courant,
                tau_int_vitesse_s=tau_int_vitesse_s,
                tau_int_courant_s=tau_int_courant_s,
            )
            if bloc is not None:
                sequences_valides.append(bloc)

    if len(sequences_valides) < 2:
        raise ValueError("Il faut au moins 2 séquences valides pour séparer train et validation.")

    # Découpage par séquence entière (aucune fuite temporelle)
    rng = np.random.default_rng(graine)
    indices_seq = rng.permutation(len(sequences_valides))
    n_val = max(1, int(round(len(sequences_valides) * ratio_validation)))
    idx_val = indices_seq[:n_val]
    idx_train = indices_seq[n_val:]

    def _concatener(indices):
        cles = ("X_ext", "PID_ext", "y_ext", "X_int", "PID_int", "y_int")
        return {c: np.concatenate([sequences_valides[i][c] for i in indices], axis=0) for c in cles}

    dataset = {
        "train": _concatener(idx_train),
        "val": _concatener(idx_val),
        "meta": {
            "nb_sequences_total": len(sequences_valides),
            "nb_sequences_train": len(idx_train),
            "nb_sequences_val": len(idx_val),
            "horizon_vitesse": horizon_vitesse,
            "horizon_courant": horizon_courant,
            "tau_int_vitesse_s": tau_int_vitesse_s,
            "tau_int_courant_s": tau_int_courant_s,
            "te": TE_DEFAUT,
            "features_ext": ["e_w", "Ie_w", "de_w", "w_t", "w_t1", "I_t", "I_t1"],
            "features_int": ["e_i", "Ie_i", "de_i", "I_t", "I_t1", "w_t", "pwm_t1"],
        },
    }

    dossier_out = dossier_sortie if os.path.isabs(dossier_sortie) else os.path.join(racine, dossier_sortie)
    os.makedirs(dossier_out, exist_ok=True)
    chemin_pkl = os.path.join(dossier_out, "dataset_cascade.joblib")
    joblib.dump(dataset, chemin_pkl)

    print(
        f"[PREPROCESS] {len(sequences_valides)} séquences traitées "
        f"({len(dataset['train']['y_ext'])} pts train, {len(dataset['val']['y_ext'])} pts val)."
    )
    print(f"[PREPROCESS] Sauvegardé dans : {chemin_pkl}")
    return chemin_pkl


def lancer_pretraitement(nom_du_test):
    """Point d'entrée compatible avec START.py (lancer_model=True)."""
    chemin_pkl = preparer_donnees_cascade([nom_du_test])
    from train_controleur import entrainer_controleur_cascade
    entrainer_controleur_cascade(chemin_pkl)