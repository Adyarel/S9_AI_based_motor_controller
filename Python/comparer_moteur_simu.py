# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 14/12/26
# Description : Exécute exactement la même séquence (échelon ou
#               multi-échelons) sur le moteur réel (Arduino) et
#               sur Simulink, calcule les écarts (RMSE, MAE) et
#               trace la superposition des courbes.
# ------------------------------------------------------------ #

import csv
import os
import sys
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt

DOSSIER_SCRIPT = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)
if DOSSIER_SCRIPT not in sys.path:
    sys.path.insert(0, DOSSIER_SCRIPT)

from acquisition_moteur_v3 import acquisition_depuis_csv
from acquisition_simulink import acquisition_simulink_depuis_csv
from dataset_generation_V2.dataset_generation import (
    create_echantillon,
    save_echantillon,
)
from matlab_bridge import SEPARATEUR


def _lire_csv_acquisition(chemin_csv):
    """Lit un fichier clean_csv_moteur_... et renvoie un dictionnaire de vecteurs numpy."""
    t_i, courant, t_w, vitesse, pwm_pct = [], [], [], [], []
    with open(chemin_csv, newline="", encoding="utf-8-sig") as f:
        lecteur = csv.DictReader(f, delimiter=SEPARATEUR)
        for ligne in lecteur:
            t_i.append(float(ligne["temps_courant_s"]))
            courant.append(float(ligne["courant_A"]))
            t_w.append(float(ligne["temps_vitesse_s"]))
            vitesse.append(float(ligne["vitesse_rad_s"]))
            pwm_pct.append(float(ligne["pwm_pct"]))

    return {
        "t_i": np.array(t_i),
        "courant": np.array(courant),
        "t_w": np.array(t_w),
        "vitesse": np.array(vitesse),
        "pwm_pct": np.array(pwm_pct),
    }


def _calculer_metriques(y_reel, y_sim):
    """Calcule RMSE, MAE et erreur max entre le signal réel et simulé."""
    erreur = y_reel - y_sim
    rmse = float(np.sqrt(np.mean(erreur ** 2)))
    mae = float(np.mean(np.abs(erreur)))
    err_max = float(np.max(np.abs(erreur)))
    return rmse, mae, err_max


def comparer_sequence(
    sequence=None,
    csv_consigne=None,
    nom_comparaison=None,
    duree_max_s=7.5,
    repos_s=2.0,
    modele_simulink="modele_moteur_2",
    lancer_reel=True,
    lancer_simu=True,
    csv_reel_existant=None,
    csv_simu_existant=None,
    afficher_graphe=True,
):
    """
    Exécute et compare une même séquence sur le moteur réel et sur Simulink.

    Paramètres :
    - sequence          : liste [(duree_ms, pwm_pct), ...] (ex: [(1500, 50)]).
                          Si None et csv_consigne=None, génère une séquence aléatoire.
    - csv_consigne      : chemin vers un fichier CSV de consignes (la 1ère ligne est utilisée).
    - nom_comparaison   : nom du dossier de sauvegarde (défaut : horodatage).
    - duree_max_s       : durée max d'acquisition en secondes (défaut : 7.5).
    - repos_s           : temps de repos avant démarrage sur le moteur réel (défaut : 2.0).
    - modele_simulink   : nom du modèle Simulink (défaut : "modele_moteur_2").
    - lancer_reel       : False si vous voulez réutiliser csv_reel_existant.
    - lancer_simu       : False si vous voulez réutiliser csv_simu_existant.
    - csv_reel_existant : chemin vers un CSV clean réel déjà mesuré (optionnel).
    - csv_simu_existant : chemin vers un CSV clean Simulink déjà simulé (optionnel).
    - afficher_graphe   : True pour afficher la fenêtre matplotlib à la fin.
    """
    if nom_comparaison is None:
        nom_comparaison = datetime.now().strftime("comp_reel_simu_%Y%m%d_%H%M%S")

    dossier_comp = os.path.join(DOSSIER_SCRIPT, nom_comparaison)
    dossier_reel_brut = os.path.join(dossier_comp, "reel", "csv", "brut")
    dossier_reel_clean = os.path.join(dossier_comp, "reel", "csv", "clean")
    dossier_simu_brut = os.path.join(dossier_comp, "simu", "csv", "brut")
    dossier_simu_clean = os.path.join(dossier_comp, "simu", "csv", "clean")
    os.makedirs(dossier_comp, exist_ok=True)

    # 1. Préparation du fichier de consigne unique
    if csv_consigne is None:
        if sequence is None:
            sequence = create_echantillon(
                commande_nb_min=5,
                commande_nb_max=8,
                duree_min_ms=600,
                duree_max_ms=1000,
                pwm_min_pct=15,
                pwm_max_pct=85,
                delta_pwm_max=30,
            )
            print(f"Séquence aléatoire générée : {sequence}")
        csv_consigne = os.path.join(dossier_comp, "consigne_commune.csv")
        save_echantillon(
            sequence,
            csv_consigne,
            ajouter_entete=True,
            nb_colonnes_entete=len(sequence),
        )
    else:
        print(f"Utilisation de la consigne : {csv_consigne}")

    # 2. Acquisition sur le MOTEUR RÉEL
    if lancer_reel:
        print("\n--- [1/2] Acquisition sur le MOTEUR RÉEL ---")
        acquisition_depuis_csv(
            chemin_echantillons=csv_consigne,
            duree_max_dataset_s=duree_max_s,
            repos_s=repos_s,
            dossier_brut=dossier_reel_brut,
            dossier_clean=dossier_reel_clean,
        )
        fichiers_reel = sorted(f for f in os.listdir(dossier_reel_clean) if f.endswith(".csv"))
        if not fichiers_reel:
            raise FileNotFoundError("Aucun CSV généré par l'acquisition moteur réel.")
        chemin_csv_reel = os.path.join(dossier_reel_clean, fichiers_reel[-1])
    else:
        chemin_csv_reel = csv_reel_existant

    # 3. Simulation sur SIMULINK
    if lancer_simu:
        print("\n--- [2/2] Simulation sur SIMULINK ---")
        acquisition_simulink_depuis_csv(
            chemin_echantillons=csv_consigne,
            modele=modele_simulink,
            duree_max_dataset_s=duree_max_s,
            dossier_brut=dossier_simu_brut,
            dossier_clean=dossier_simu_clean,
        )
        fichiers_simu = sorted(f for f in os.listdir(dossier_simu_clean) if f.endswith(".csv"))
        if not fichiers_simu:
            raise FileNotFoundError("Aucun CSV généré par la simulation Simulink.")
        chemin_csv_simu = os.path.join(dossier_simu_clean, fichiers_simu[-1])
    else:
        chemin_csv_simu = csv_simu_existant

    # 4. Chargement et alignement temporel des deux essais
    data_reel = _lire_csv_acquisition(chemin_csv_reel)
    data_simu = _lire_csv_acquisition(chemin_csv_simu)

    # Interpolation du signal simulé aux instants exacts mesurés sur le moteur réel
    i_sim_interp = np.interp(data_reel["t_i"], data_simu["t_i"], data_simu["courant"])
    w_sim_interp = np.interp(data_reel["t_w"], data_simu["t_w"], data_simu["vitesse"])

    rmse_i, mae_i, max_i = _calculer_metriques(data_reel["courant"], i_sim_interp)
    rmse_w, mae_w, max_w = _calculer_metriques(data_reel["vitesse"], w_sim_interp)

    print("\n============================================================")
    print(f" RÉSULTATS DE COMPARAISON : {nom_comparaison}")
    print("============================================================")
    print(f" Vitesse (rad/s) -> RMSE : {rmse_w:.3f} | MAE : {mae_w:.3f} | Max : {max_w:.3f}")
    print(f" Courant (A)     -> RMSE : {rmse_i:.4f} | MAE : {mae_i:.4f} | Max : {max_i:.4f}")
    print("============================================================\n")

    # 5. Tracé superposé et sauvegarde PNG
    fig, axes = plt.subplots(3, 1, figsize=(11, 8.5), sharex=True)
    fig.suptitle(f"Comparaison Moteur Réel vs Simulink ({nom_comparaison})", fontsize=13, fontweight="bold")

    # Sous-graphe 1 : Vitesse
    axes[0].plot(data_reel["t_w"], data_reel["vitesse"], label="Moteur réel (Arduino)", color="#1f6feb", linewidth=1.3)
    axes[0].plot(data_simu["t_w"], data_simu["vitesse"], label="Modèle Simulink", color="#e5534b", linestyle="--", linewidth=1.6)
    axes[0].set_ylabel("Vitesse (rad/s)")
    axes[0].set_title(f"Vitesse angulaire — RMSE = {rmse_w:.2f} rad/s | MAE = {mae_w:.2f} rad/s", fontsize=10)
    axes[0].grid(True, alpha=0.3)
    axes[0].legend(loc="best")

    # Sous-graphe 2 : Courant
    axes[1].plot(data_reel["t_i"], data_reel["courant"], label="Courant réel (A)", color="#1f6feb", alpha=0.85, linewidth=1.1)
    axes[1].plot(data_simu["t_i"], data_simu["courant"], label="Courant Simulink (A)", color="#e5534b", linestyle="--", linewidth=1.6)
    axes[1].set_ylabel("Courant (A)")
    axes[1].set_title(f"Courant d'induit — RMSE = {rmse_i:.4f} A | MAE = {mae_i:.4f} A", fontsize=10)
    axes[1].grid(True, alpha=0.3)
    axes[1].legend(loc="best")

    # Sous-graphe 3 : Consigne PWM
    axes[2].step(data_reel["t_i"], data_reel["pwm_pct"], where="post", label="Consigne PWM (%)", color="#2da44e", linewidth=1.6)
    axes[2].set_ylabel("PWM (%)")
    axes[2].set_xlabel("Temps (s)")
    axes[2].set_ylim(-5, 105)
    axes[2].grid(True, alpha=0.3)
    axes[2].legend(loc="best")

    plt.tight_layout()
    chemin_png = os.path.join(dossier_comp, f"comparaison_{nom_comparaison}.png")
    plt.savefig(chemin_png, dpi=150)
    print(f"Graphique sauvegardé dans : {chemin_png}")

    if afficher_graphe:
        plt.show()
    else:
        plt.close(fig)

    return {
        "dossier": dossier_comp,
        "csv_reel": chemin_csv_reel,
        "csv_simu": chemin_csv_simu,
        "png": chemin_png,
        "rmse_vitesse": rmse_w,
        "rmse_courant": rmse_i,
    }


if __name__ == "__main__":
    # Exemple 1 : Échelon simple de 50 % pendant 2 secondes
    # comparer_sequence(sequence=[(2000, 50)], nom_comparaison="echelon_50pct")

    # Exemple 2 : Multi-échelons imposé (montée, palier, descente)
    seq_test = [
        (800, 30),
        (800, 60),
        (800, 90),
        (800, 50),
        (800, 20),
    ]
    comparer_sequence(sequence=seq_test, nom_comparaison="validation_multi_echelons")