# ------------------------------------------------------------ #
# Description : Équivalent Simulink de acquisition_moteur_v3.py
#               Simule les séquences multi-échelons d'un CSV et
#               génère les fichiers clean_csv_... pour l'IA.
# ------------------------------------------------------------ #

import csv
import os
from datetime import datetime
import numpy as np

import os
import sys

from matlab_bridge import MatlabBridge, SEPARATEUR

# Mêmes constantes d'échantillonnage que le moteur réel (Arduino)
TE = 0.0011985
DECALAGE_VITESSE = 0.00059925
PWM_MAX = 799

EN_TETE = [
    "temps_courant_s", "courant_A", "temps_vitesse_s",
    "vitesse_rad_s", "pwm_valeur", "pwm_pct", "date"
]


def _lire_sequences_consignes(chemin_csv):
    """Lit un CSV généré par dataset_generation.py : nb_commandes,duree1_ms,pwm1_pct,..."""
    sequences = []
    with open(chemin_csv, newline="", encoding="utf-8-sig") as f:
        lecteur = csv.reader(f, delimiter=SEPARATEUR)
        for ligne in lecteur:
            if not ligne or not ligne[0].strip() or ligne[0].strip() == "nb_commandes":
                continue
            nb = int(ligne[0])
            seq = [(int(ligne[1 + 2 * i]), float(ligne[2 + 2 * i])) for i in range(nb)]
            sequences.append(seq)
    return sequences


def _construire_profil_temporel(sequence):
    """Transforme [(duree_ms, pwm_pct), ...] en escalier strict [temps_s, pwm_pct]."""
    temps = []
    valeurs = []
    t_courant = 0.0
    eps = 1e-6

    for idx, (duree_ms, pwm_pct) in enumerate(sequence):
        if idx > 0:
            temps.append(t_courant - eps)
            valeurs.append(sequence[idx - 1][1])
        temps.append(t_courant)
        valeurs.append(pwm_pct)
        t_courant += duree_ms / 1000.0

    # Maintien du dernier palier jusqu'à la fin + marge
    temps.append(t_courant + 0.5)
    valeurs.append(sequence[-1][1])

    return np.column_stack((temps, valeurs)), t_courant


def acquisition_simulink_depuis_csv(
    chemin_echantillons,
    modele="modele_moteur_2",
    duree_max_dataset_s=7.5,
    dossier_brut=None,
    dossier_clean=".",
    session=None,
):
    """Simule toutes les séquences d'un CSV multi-échelons et génère les CSV clean."""
    os.makedirs(dossier_clean, exist_ok=True)
    sequences = _lire_sequences_consignes(chemin_echantillons)
    print(f"[SIMULINK] {len(sequences)} séquence(s) à simuler avec '{modele}'...")

    # Une seule session MATLAB ouverte pour toute la campagne (gain de temps majeur)
    with MatlabBridge(session=session) as m:
        for idx, seq in enumerate(sequences, start=1):
            matrice_pwm, duree_seq = _construire_profil_temporel(seq)
            duree_sim = min(duree_seq, duree_max_dataset_s)

            # Envoi de la matrice [t, pwm_pct] dans le workspace MATLAB
            m.envoyer("consigne_pwm", matrice_pwm)
            t_sim, y_sim = m.simuler(modele, duree_sim)

            t_sim = np.asarray(t_sim, dtype=float).ravel()
            y_sim = np.asarray(y_sim, dtype=float)

            # Rééchantillonnage exact sur la grille temporelle du moteur réel
            t_i = np.arange(0.0, duree_sim, TE)
            t_w = t_i + DECALAGE_VITESSE

            courant = np.interp(t_i, t_sim, y_sim[:, 0])
            vitesse = np.interp(t_w, t_sim, y_sim[:, 1])

            # Reconstruction de la consigne PWM à chaque instant t_i
            pwm_t = np.zeros_like(t_i)
            t_cumul = 0.0
            for duree_ms, pwm_pct in seq:
                t_suiv = t_cumul + duree_ms / 1000.0
                masque = (t_i >= t_cumul) & (t_i < t_suiv)
                pwm_t[masque] = pwm_pct
                t_cumul = t_suiv
            pwm_t[t_i >= t_cumul] = seq[-1][1]

            # Écriture du fichier clean_csv_... identique au moteur réel
            maintenant = datetime.now()
            nom_csv = (
                f"clean_csv_moteur_seq{idx:04d}_{len(seq)}echelons_"
                f"{maintenant:%Y%m%d_%H%M%S}.csv"
            )
            chemin_sortie = os.path.join(dossier_clean, nom_csv)
            date_str = maintenant.strftime("%Y-%m-%d %H:%M:%S")

            with open(chemin_sortie, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, delimiter=SEPARATEUR)
                w.writerow(EN_TETE)
                for ti_val, i_val, tw_val, w_val, p_val in zip(t_i, courant, t_w, vitesse, pwm_t):
                    pwm_int = int(round(p_val * PWM_MAX / 100.0))
                    w.writerow([
                        f"{ti_val:.9f}",
                        f"{i_val:.6f}",
                        f"{tw_val:.9f}",
                        f"{w_val:.4f}",
                        pwm_int,
                        f"{p_val:.2f}",
                        date_str,
                    ])

            print(f"  [{idx}/{len(sequences)}] Séquence simulée ({duree_sim:.2f} s) -> {nom_csv}")
            

def acquisition_simulink_simple(
    pwm_prct,
    duree_s,
    modele="modele_moteur_2",
    dossier_brut=None,
    dossier_clean=".",
    session=None,
):
    """Simule un échelon simple unique (équivalent de acquisition() dans acquisition_moteur_v3)."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8") as tmp:
        tmp.write("nb_commandes,duree1_ms,pwm1_pct\n")
        tmp.write(f"1,{int(round(duree_s * 1000))},{pwm_prct}\n")
        chemin_tmp = tmp.name

    try:
        acquisition_simulink_depuis_csv(
            chemin_echantillons=chemin_tmp,
            modele=modele,
            duree_max_dataset_s=duree_s,
            dossier_brut=dossier_brut,
            dossier_clean=dossier_clean,
            session=session,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)

    fichiers = sorted(f for f in os.listdir(dossier_clean) if f.endswith(".csv"))
    chemin_clean = os.path.join(dossier_clean, fichiers[-1]) if fichiers else None
    return None, chemin_clean


def acquisition_simulink_campagne(
    pwm_debut=20,
    pwm_fin=100,
    pas_pwm=10,
    duree_mesure_s=1.5,
    modele="modele_moteur_2",
    dossier_brut=None,
    dossier_clean=".",
    session=None,
):
    """Simule une campagne d'échelons simples (équivalent de lancer_campagne())."""
    import tempfile
    pwms = list(range(int(pwm_debut), int(pwm_fin) + 1, int(pas_pwm)))
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8") as tmp:
        tmp.write("nb_commandes,duree1_ms,pwm1_pct\n")
        for p in pwms:
            tmp.write(f"1,{int(round(duree_mesure_s * 1000))},{p}\n")
        chemin_tmp = tmp.name

    try:
        acquisition_simulink_depuis_csv(
            chemin_echantillons=chemin_tmp,
            modele=modele,
            duree_max_dataset_s=duree_mesure_s,
            dossier_brut=dossier_brut,
            dossier_clean=dossier_clean,
            session=session,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)