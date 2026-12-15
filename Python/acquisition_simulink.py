# ------------------------------------------------------------ #
# Description : Équivalent Simulink de acquisition_moteur_v3.py
#               Simule les séquences multi-échelons avec
#               perturbations de couple Cr(t) et sauvegarde
#               les CSV complets pour l'apprentissage supervisé.
# ------------------------------------------------------------ #

import csv
import os
import random
import sys
from datetime import datetime
import numpy as np

_RACINE = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)
_CANDIDATS = [
    os.path.join(_RACINE, "Python -- Matalb"),
    os.path.abspath(os.path.join(_RACINE, "..", "Python -- Matalb")),
]
for _dossier in _CANDIDATS:
    if os.path.isdir(_dossier):
        if _dossier not in sys.path:
            sys.path.insert(0, _dossier)
        break

from matlab_bridge import MatlabBridge, SEPARATEUR  # type: ignore

# Constantes d'échantillonnage alignées sur le banc réel (Arduino)
TE = 0.0011985
DECALAGE_VITESSE = 0.00059925
PWM_MAX = 799

EN_TETE = [
    "temps_courant_s", "courant_A", "temps_vitesse_s",
    "vitesse_rad_s", "pwm_valeur", "pwm_pct", "couple_charge_Nm", "date"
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


def generer_profil_perturbation_cr(
    duree_totale_s,
    cr_min_nm=0.0,
    cr_max_nm=0.07,
    duree_palier_min_s=0.4,
    duree_palier_max_s=1.2,
    proba_zero=0.25,
):
    """Génère une séquence aléatoire [(duree_ms, cr_nm), ...] couvrant duree_totale_s."""
    paliers = []
    t_restant = duree_totale_s
    while t_restant > 1e-4:
        d_s = min(t_restant, random.uniform(duree_palier_min_s, duree_palier_max_s))
        if random.random() < proba_zero:
            cr = 0.0
        else:
            cr = round(random.uniform(cr_min_nm, cr_max_nm), 5)
        paliers.append((int(round(d_s * 1000)), cr))
        t_restant -= d_s
    return paliers


def _construire_profil_temporel(sequence):
    """Transforme [(duree_ms, valeur), ...] en escalier strict [temps_s, valeur]."""
    temps = []
    valeurs = []
    t_courant = 0.0
    eps = 1e-6

    for idx, (duree_ms, val) in enumerate(sequence):
        if idx > 0:
            temps.append(t_courant - eps)
            valeurs.append(sequence[idx - 1][1])
        temps.append(t_courant)
        valeurs.append(val)
        t_courant += duree_ms / 1000.0

    temps.append(t_courant + 0.5)
    valeurs.append(sequence[-1][1])
    return np.column_stack((temps, valeurs)), t_courant


def _reconstruire_signal_grille(t_grille, sequence):
    """Reprojette une séquence par paliers [(duree_ms, val), ...] sur t_grille."""
    signal = np.zeros_like(t_grille)
    t_cumul = 0.0
    for duree_ms, val in sequence:
        t_suiv = t_cumul + duree_ms / 1000.0
        masque = (t_grille >= t_cumul) & (t_grille < t_suiv)
        signal[masque] = val
        t_cumul = t_suiv
    signal[t_grille >= t_cumul] = sequence[-1][1]
    return signal


def acquisition_simulink_depuis_csv(
    chemin_echantillons,
    modele="modele_moteur_2",
    duree_max_dataset_s=7.5,
    dossier_brut=None,
    dossier_clean=".",
    session=None,
    avec_perturbation_cr=True,
    cr_min_nm=0.0,
    cr_max_nm=0.07,
    sequences_cr=None,
):
    """
    Simule toutes les séquences d'un CSV multi-échelons avec perturbation Cr(t) optionnelle.
    Sauvegarde également un résumé des perturbations dans dossier_clean/perturbations_cr.csv.
    """
    os.makedirs(dossier_clean, exist_ok=True)
    sequences = _lire_sequences_consignes(chemin_echantillons)
    print(f"[SIMULINK] {len(sequences)} séquence(s) à simuler (Cr perturbé={avec_perturbation_cr})...")

    chemin_log_cr = os.path.join(dossier_clean, "historique_perturbations_cr.csv")
    with open(chemin_log_cr, "w", newline="", encoding="utf-8") as f_log:
        w_log = csv.writer(f_log, delimiter=SEPARATEUR)
        w_log.writerow(["sequence_idx", "fichier_csv", "paliers_cr_ms_Nm"])

        with MatlabBridge(session=session) as m:
            for idx, seq in enumerate(sequences, start=1):
                matrice_pwm, duree_seq = _construire_profil_temporel(seq)
                duree_sim = min(duree_seq, duree_max_dataset_s)

                # Préparation de la perturbation de couple Cr(t)
                if sequences_cr is not None and idx - 1 < len(sequences_cr):
                    seq_cr = sequences_cr[idx - 1]
                elif avec_perturbation_cr:
                    seq_cr = generer_profil_perturbation_cr(
                        duree_totale_s=duree_sim,
                        cr_min_nm=cr_min_nm,
                        cr_max_nm=cr_max_nm,
                    )
                else:
                    seq_cr = [(int(round(duree_sim * 1000)), 0.0)]

                matrice_cr, _ = _construire_profil_temporel(seq_cr)

                # Envoi des deux profils temporels dans le workspace MATLAB
                m.envoyer("consigne_pwm", matrice_pwm)
                m.envoyer("consigne_cr", matrice_cr)
                t_sim, y_sim = m.simuler(modele, duree_sim)

                t_sim = np.asarray(t_sim, dtype=float).ravel()
                y_sim = np.asarray(y_sim, dtype=float)

                # Rééchantillonnage sur la grille exacte du moteur réel
                t_i = np.arange(0.0, duree_sim, TE)
                t_w = t_i + DECALAGE_VITESSE

                courant = np.interp(t_i, t_sim, y_sim[:, 0])
                vitesse = np.interp(t_w, t_sim, y_sim[:, 1])
                pwm_t = _reconstruire_signal_grille(t_i, seq)
                cr_t = _reconstruire_signal_grille(t_i, seq_cr)

                maintenant = datetime.now()
                tag_cr = "perturbCr" if avec_perturbation_cr else "vide"
                nom_csv = (
                    f"clean_csv_moteur_seq{idx:04d}_{len(seq)}echelons_{tag_cr}_"
                    f"{maintenant:%Y%m%d_%H%M%S}.csv"
                )
                chemin_sortie = os.path.join(dossier_clean, nom_csv)
                date_str = maintenant.strftime("%Y-%m-%d %H:%M:%S")

                with open(chemin_sortie, "w", newline="", encoding="utf-8") as f:
                    w = csv.writer(f, delimiter=SEPARATEUR)
                    w.writerow(EN_TETE)
                    for ti_v, i_v, tw_v, w_v, p_v, cr_v in zip(
                        t_i, courant, t_w, vitesse, pwm_t, cr_t
                    ):
                        pwm_int = int(round(p_v * PWM_MAX / 100.0))
                        w.writerow([
                            f"{ti_v:.9f}",
                            f"{i_v:.6f}",
                            f"{tw_v:.9f}",
                            f"{w_v:.4f}",
                            pwm_int,
                            f"{p_v:.2f}",
                            f"{cr_v:.6f}",
                            date_str,
                        ])

                w_log.writerow([idx, nom_csv, str(seq_cr)])
                print(f"  [{idx}/{len(sequences)}] Simulé ({duree_sim:.2f} s) -> {nom_csv}")


def acquisition_simulink_simple(
    pwm_prct,
    duree_s,
    modele="modele_moteur_2",
    dossier_brut=None,
    dossier_clean=".",
    session=None,
    avec_perturbation_cr=False,
    cr_nm=0.0,
):
    """Simule un échelon simple avec couple de charge constant optionnel."""
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8") as tmp:
        tmp.write("nb_commandes,duree1_ms,pwm1_pct\n")
        tmp.write(f"1,{int(round(duree_s * 1000))},{pwm_prct}\n")
        chemin_tmp = tmp.name

    seq_cr = [[(int(round(duree_s * 1000)), cr_nm)]]
    try:
        acquisition_simulink_depuis_csv(
            chemin_echantillons=chemin_tmp,
            modele=modele,
            duree_max_dataset_s=duree_s,
            dossier_brut=dossier_brut,
            dossier_clean=dossier_clean,
            session=session,
            avec_perturbation_cr=avec_perturbation_cr,
            sequences_cr=seq_cr,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)

    fichiers = sorted(f for f in os.listdir(dossier_clean) if f.startswith("clean_csv_") and f.endswith(".csv"))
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
    avec_perturbation_cr=False,
):
    """Simule une campagne d'échelons simples."""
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
            avec_perturbation_cr=avec_perturbation_cr,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)