# ------------------------------------------------------------ #
# Description : Équivalent Simulink de acquisition_moteur_v3.py
#               Supporte 3 modes de perturbation Cr(t) :
#               - "aucune"    : Cr = 0 N.m
#               - "constante" : échelon Cr fixe à partir de t_debut_cr
#                               (jusqu'à t_fin_cr ou la fin)
#               - "aleatoire" : paliers aléatoires garantis sans
#                               coïncidence avec les fronts PWM
# ------------------------------------------------------------ #

import csv
import os
import random
import sys
import tempfile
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


def _extraire_fronts_pwm_s(sequence_pwm):
    """Retourne la liste des instants (en s) où la consigne PWM change."""
    fronts = [0.0]
    t_cumul = 0.0
    for idx, (duree_ms, pwm_pct) in enumerate(sequence_pwm):
        if idx > 0 and pwm_pct != sequence_pwm[idx - 1][1]:
            fronts.append(t_cumul)
        t_cumul += duree_ms / 1000.0
    return fronts


def _est_trop_proche_front_pwm(t_s, fronts_pwm_s, marge_garde_s):
    """Vérifie si t_s est dans la zone d'exclusion [t_front - marge, t_front + marge]."""
    return any(abs(t_s - tf) < marge_garde_s for tf in fronts_pwm_s)


def _decaler_hors_front_pwm(t_s, fronts_pwm_s, marge_garde_s, duree_max_s, nom_param="t_cr"):
    """Décale t_s juste après la zone d'exclusion PWM si une coïncidence est détectée."""
    t_ajuste = float(t_s)
    for tf in sorted(fronts_pwm_s):
        if abs(t_ajuste - tf) < marge_garde_s:
            t_nouveau = min(duree_max_s - 0.05, tf + marge_garde_s)
            print(
                f"  [INFO Cr] {nom_param}={t_ajuste:.3f}s trop proche d'un front PWM "
                f"({tf:.3f}s) -> décalé automatiquement à {t_nouveau:.3f}s."
            )
            t_ajuste = t_nouveau
    return t_ajuste


def generer_profil_perturbation_cr(
    sequence_pwm,
    duree_totale_s,
    mode_cr="aleatoire",
    cr_constante_nm=0.04,
    t_debut_cr_s=1.0,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    duree_palier_min_s=0.5,
    duree_palier_max_s=1.3,
    proba_zero=0.25,
    marge_garde_s=0.20,
):
    """
    Construit une séquence [(duree_ms, cr_nm), ...] selon le mode choisi,
    en garantissant qu'aucun front de Cr ne tombe à moins de marge_garde_s
    d'un front de PWM.
    """
    mode = mode_cr.lower().strip()
    if mode not in ("aucune", "constante", "aleatoire"):
        raise ValueError("mode_cr doit être 'aucune', 'constante' ou 'aleatoire'.")

    duree_totale_ms = int(round(duree_totale_s * 1000))
    if mode == "aucune" or duree_totale_ms <= 0:
        return [(duree_totale_ms, 0.0)]

    fronts_pwm = _extraire_fronts_pwm_s(sequence_pwm)

    # --- MODE 2 : PERTURBATION CONSTANTE À UN INSTANT DONNÉ ---
    if mode == "constante":
        t_deb = max(0.0, float(t_debut_cr_s))
        t_deb = _decaler_hors_front_pwm(t_deb, fronts_pwm, marge_garde_s, duree_totale_s, "t_debut_cr_s")

        if t_deb >= duree_totale_s - 0.02:
            print("  [AVERTISSEMENT Cr] t_debut_cr_s dépasse la durée de l'essai -> Cr reste à 0.")
            return [(duree_totale_ms, 0.0)]

        paliers = []
        if t_deb > 0.0:
            paliers.append((int(round(t_deb * 1000)), 0.0))

        if t_fin_cr_s is not None and t_fin_cr_s < duree_totale_s - 0.02:
            t_fin = max(t_deb + 0.05, float(t_fin_cr_s))
            t_fin = _decaler_hors_front_pwm(t_fin, fronts_pwm, marge_garde_s, duree_totale_s, "t_fin_cr_s")
            if t_fin < duree_totale_s - 0.02:
                paliers.append((int(round((t_fin - t_deb) * 1000)), float(cr_constante_nm)))
                paliers.append((int(round((duree_totale_s - t_fin) * 1000)), 0.0))
                return paliers

        paliers.append((int(round((duree_totale_s - t_deb) * 1000)), float(cr_constante_nm)))
        return paliers

    # --- MODE 3 : PERTURBATION ALÉATOIRE DÉSYNCHRONISÉE DES FRONTS PWM ---
    # On choisit des instants de commutation candidats hors des zones d'exclusion PWM
    instants_commutation = [0.0]
    t_courant = 0.0
    while t_courant < duree_totale_s - duree_palier_min_s:
        t_candidat = t_courant + random.uniform(duree_palier_min_s, duree_palier_max_s)
        if t_candidat >= duree_totale_s - 0.15:
            break

        # Si le candidat tombe dans une zone interdite autour d'un front PWM, on le pousse après
        for tf in sorted(fronts_pwm):
            if abs(t_candidat - tf) < marge_garde_s:
                t_candidat = tf + marge_garde_s + random.uniform(0.01, 0.08)

        if t_candidat < duree_totale_s - 0.15 and not _est_trop_proche_front_pwm(
            t_candidat, fronts_pwm, marge_garde_s * 0.95
        ):
            instants_commutation.append(t_candidat)
            t_courant = t_candidat
        else:
            t_courant += 0.15

    instants_commutation.append(duree_totale_s)

    paliers = []
    cr_precedent = None
    for idx in range(len(instants_commutation) - 1):
        duree_ms = int(round((instants_commutation[idx + 1] - instants_commutation[idx]) * 1000))
        if duree_ms <= 0:
            continue

        # Au démarrage (t=0), on laisse souvent Cr=0 pour observer la montée à vide
        if idx == 0 or random.random() < proba_zero:
            cr = 0.0
        else:
            cr = round(random.uniform(cr_min_nm, cr_max_nm), 5)
            # Évite deux paliers consécutifs identiques
            if cr_precedent is not None and abs(cr - cr_precedent) < 0.005:
                cr = round(min(cr_max_nm, cr + 0.015), 5)

        paliers.append((duree_ms, cr))
        cr_precedent = cr

    return paliers if paliers else [(duree_totale_ms, 0.0)]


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
    mode_cr="aleatoire",
    cr_constante_nm=0.04,
    t_debut_cr_s=1.0,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
    sequences_cr=None,
):
    """
    Simule toutes les séquences d'un CSV multi-échelons avec gestion paramétrable de Cr(t).
    Enregistre le journal des perturbations hors de dossier_clean (dans le dossier parent).
    """
    os.makedirs(dossier_clean, exist_ok=True)
    sequences = _lire_sequences_consignes(chemin_echantillons)
    print(f"[SIMULINK] {len(sequences)} séquence(s) à simuler (mode_cr='{mode_cr}')...")

    dossier_parent = os.path.dirname(os.path.abspath(dossier_clean))
    chemin_log_cr = os.path.join(dossier_parent, "historique_perturbations_cr.csv")

    with open(chemin_log_cr, "w", newline="", encoding="utf-8") as f_log:
        w_log = csv.writer(f_log, delimiter=SEPARATEUR)
        w_log.writerow(["sequence_idx", "fichier_csv", "mode_cr", "paliers_cr_ms_Nm"])

        with MatlabBridge(session=session) as m:
            for idx, seq in enumerate(sequences, start=1):
                matrice_pwm, duree_seq = _construire_profil_temporel(seq)
                duree_sim = min(duree_seq, duree_max_dataset_s)

                if sequences_cr is not None and idx - 1 < len(sequences_cr):
                    seq_cr = sequences_cr[idx - 1]
                else:
                    seq_cr = generer_profil_perturbation_cr(
                        sequence_pwm=seq,
                        duree_totale_s=duree_sim,
                        mode_cr=mode_cr,
                        cr_constante_nm=cr_constante_nm,
                        t_debut_cr_s=t_debut_cr_s,
                        t_fin_cr_s=t_fin_cr_s,
                        cr_min_nm=cr_min_nm,
                        cr_max_nm=cr_max_nm,
                        marge_garde_s=marge_garde_s,
                    )

                matrice_cr, _ = _construire_profil_temporel(seq_cr)

                m.envoyer("consigne_pwm", matrice_pwm)
                m.envoyer("consigne_cr", matrice_cr)
                t_sim, y_sim = m.simuler(modele, duree_sim)

                t_sim = np.asarray(t_sim, dtype=float).ravel()
                y_sim = np.asarray(y_sim, dtype=float)

                t_i = np.arange(0.0, duree_sim, TE)
                t_w = t_i + DECALAGE_VITESSE

                courant = np.interp(t_i, t_sim, y_sim[:, 0])
                vitesse = np.interp(t_w, t_sim, y_sim[:, 1])
                pwm_t = _reconstruire_signal_grille(t_i, seq)
                cr_t = _reconstruire_signal_grille(t_i, seq_cr)

                maintenant = datetime.now()
                tag_cr = {
                    "aucune": "sansCr",
                    "constante": f"CrConst{cr_constante_nm:g}",
                    "aleatoire": "CrAlea",
                }.get(mode_cr.lower(), "Cr")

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

                w_log.writerow([idx, nom_csv, mode_cr, str(seq_cr)])
                print(f"  [{idx}/{len(sequences)}] Simulé ({duree_sim:.2f} s) -> {nom_csv}")


def acquisition_simulink_simple(
    pwm_prct,
    duree_s,
    modele="modele_moteur_2",
    dossier_brut=None,
    dossier_clean=".",
    session=None,
    mode_cr="aucune",
    cr_constante_nm=0.04,
    t_debut_cr_s=1.0,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
):
    """Simule un échelon de PWM avec perturbation Cr paramétrable."""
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
            mode_cr=mode_cr,
            cr_constante_nm=cr_constante_nm,
            t_debut_cr_s=t_debut_cr_s,
            t_fin_cr_s=t_fin_cr_s,
            cr_min_nm=cr_min_nm,
            cr_max_nm=cr_max_nm,
            marge_garde_s=marge_garde_s,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)

    fichiers = sorted(
        f for f in os.listdir(dossier_clean)
        if f.startswith("clean_csv_") and f.endswith(".csv")
    )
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
    mode_cr="aucune",
    cr_constante_nm=0.04,
    t_debut_cr_s=0.75,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
):
    """Simule une campagne d'échelons simples avec perturbation Cr paramétrable."""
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
            mode_cr=mode_cr,
            cr_constante_nm=cr_constante_nm,
            t_debut_cr_s=t_debut_cr_s,
            t_fin_cr_s=t_fin_cr_s,
            cr_min_nm=cr_min_nm,
            cr_max_nm=cr_max_nm,
            marge_garde_s=marge_garde_s,
        )
    finally:
        if os.path.exists(chemin_tmp):
            os.remove(chemin_tmp)