# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 14/12/26
# Description : Point d'entrée principal (échelon simple, dataset
#               classique et campagne multi-échelons auto ou CSV)
#               Supporte le moteur réel (Arduino) et Simulink
# ------------------------------------------------------------ #

import os
import sys
from datetime import datetime

# Compatible exécution classique (__file__) ET interpréteur interactif (Shift+Entrée)
DOSSIER_SCRIPT = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)
if DOSSIER_SCRIPT not in sys.path:
    sys.path.insert(0, DOSSIER_SCRIPT)

# ============================================================ #
# CONFIGURATION PAR DÉFAUT (False = Moteur réel | True = MATLAB)
# ============================================================ #
MODE_SIMULATION = False
MODELE_SIMULINK = "modele_moteur_2"

# Import des fonctions d'acquisition, tracé, génération et traitement
from acquisition_moteur_v3 import (
    acquisition,
    acquisition_sequence,
    acquisition_depuis_csv,
)
from tracer_courbes_v2 import tracer
from gen_data_set import lancer_campagne
from preprocess import lancer_pretraitement
from dataset_generation_V2.dataset_generation import generer_dataset_aleatoire

# Import optionnel du pont Simulink
try:
    from acquisition_simulink import (
        acquisition_simulink_simple,
        acquisition_simulink_campagne,
        acquisition_simulink_depuis_csv,
    )
    SIMULINK_DISPONIBLE = True
    ERREUR_IMPORT_SIMULINK = None
except ImportError as _err:
    SIMULINK_DISPONIBLE = False
    ERREUR_IMPORT_SIMULINK = _err


def _resoudre_mode(simulation):
    """Détermine si l'on utilise Simulink (True) ou le moteur réel (False)."""
    actif = MODE_SIMULATION if simulation is None else bool(simulation)
    if actif and not SIMULINK_DISPONIBLE:
        raise ImportError(
            f"Impossible de charger 'acquisition_simulink.py' : {ERREUR_IMPORT_SIMULINK}"
        )
    return actif


def start_1(pwm_prct, duree_s, nom_du_test, repos_s=0, simulation=None, modele_simulink=MODELE_SIMULINK):
    utiliser_sim = _resoudre_mode(simulation)
    repertoire_base = os.path.join(DOSSIER_SCRIPT, nom_du_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

    if utiliser_sim:
        print(f"[SIMULINK] Mesure simple : PWM={pwm_prct}%, durée={duree_s}s...")
        chemin_brut, chemin_clean = acquisition_simulink_simple(
            pwm_prct=pwm_prct,
            duree_s=duree_s,
            modele=modele_simulink,
            dossier_brut=BRUT_DIR,
            dossier_clean=CLEAN_DIR,
        )
    else:
        chemin_brut, chemin_clean = acquisition(
            pwm_prct, duree_s, repos_s,
            dossier_brut=BRUT_DIR,
            dossier_clean=CLEAN_DIR
        )

    if chemin_clean is not None:
        tracer(chemin_clean)

    return chemin_brut, chemin_clean


def start_1_data_set(
    pwm_prct_debut=20,
    pwm_prct_fin=100,
    pas_pwm_info=10,
    duree_de_1_mesure_s=1.5,
    nom_du_test=None,
    repos_s=0,
    afficher_courbes=False,
    lancer_model=False,
    simulation=None,
    modele_simulink=MODELE_SIMULINK,
):
    utiliser_sim = _resoudre_mode(simulation)
    if nom_du_test is None:
        prefixe = "sim_dataset" if utiliser_sim else "dataset"
        nom_du_test = datetime.now().strftime(f"{prefixe}_%Y%m%d_%H%M%S")

    repertoire_base = os.path.join(DOSSIER_SCRIPT, nom_du_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

    cible = f"SIMULINK ({modele_simulink})" if utiliser_sim else "MOTEUR RÉEL"
    print(f"Lancement du dataset '{nom_du_test}' sur [{cible}] (Ctrl+C pour arrêter)...")

    try:
        if utiliser_sim:
            acquisition_simulink_campagne(
                pwm_debut=pwm_prct_debut,
                pwm_fin=pwm_prct_fin,
                pas_pwm=pas_pwm_info,
                duree_mesure_s=duree_de_1_mesure_s,
                modele=modele_simulink,
                dossier_brut=BRUT_DIR,
                dossier_clean=CLEAN_DIR,
            )
        else:
            lancer_campagne(
                pwm_debut=pwm_prct_debut,
                pwm_fin=pwm_prct_fin,
                pas_pwm=pas_pwm_info,
                duree_mesure_s=duree_de_1_mesure_s,
                repos_entre_essai_s=repos_s,
                dossier_brut=BRUT_DIR,
                dossier_clean=CLEAN_DIR
            )
    except KeyboardInterrupt:
        print("\n[ARRET] Campagne interrompue par l'utilisateur.")
        print(f"Les mesures déjà terminées sont conservées dans : {repertoire_base}")
        return

    if os.path.isdir(CLEAN_DIR):
        fichiers_csv = sorted(f for f in os.listdir(CLEAN_DIR) if f.endswith(".csv"))
        print(f"Génération de {len(fichiers_csv)} graphique(s)...")
        for fichier in fichiers_csv:
            tracer(os.path.join(CLEAN_DIR, fichier), afficher=afficher_courbes)

    if lancer_model is True:
        entrainement_model(nom_du_test)


def start_multi_echelon(
    nb_echantillons=10,
    nom_du_test=None,
    duree_max_dataset_s=7.5,
    repos_s=2.0,
    afficher_courbes=False,
    lancer_model=False,
    csv_echantillon=None,
    commande_nb_min=5,
    commande_nb_max=10,
    duree_min_ms=500,
    duree_max_ms=1000,
    pwm_min_pct=10,
    pwm_max_pct=90,
    delta_pwm_max=30,
    simulation=None,
    modele_simulink=MODELE_SIMULINK,
):
    utiliser_sim = _resoudre_mode(simulation)
    if nom_du_test is None:
        prefixe = "sim_multi_echelons" if utiliser_sim else "multi_echelons"
        nom_du_test = datetime.now().strftime(f"{prefixe}_%Y%m%d_%H%M%S")

    dossier_test = os.path.join(DOSSIER_SCRIPT, nom_du_test)
    repertoire_base = os.path.join(dossier_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

    # Génération automatique du CSV si aucun fichier existant n'est fourni
    if csv_echantillon is None:
        print(f"Génération automatique de {nb_echantillons} séquence(s) aléatoire(s)...")
        csv_echantillon = str(
            generer_dataset_aleatoire(
                nb_echantillons=nb_echantillons,
                commande_nb_min=commande_nb_min,
                commande_nb_max=commande_nb_max,
                duree_min_ms=duree_min_ms,
                duree_max_ms=duree_max_ms,
                pwm_min_pct=pwm_min_pct,
                pwm_max_pct=pwm_max_pct,
                delta_pwm_max=delta_pwm_max,
                filename=f"consignes_{nom_du_test}.csv",
                output_dir=dossier_test,
            )
        )
    else:
        print(f"Utilisation du fichier CSV fourni : {csv_echantillon}")

    cible = f"SIMULINK ({modele_simulink})" if utiliser_sim else "MOTEUR RÉEL"
    print(f"Lancement de la campagne multi-échelons '{nom_du_test}' sur [{cible}] (Ctrl+C pour arrêter)...")

    try:
        if utiliser_sim:
            acquisition_simulink_depuis_csv(
                chemin_echantillons=csv_echantillon,
                modele=modele_simulink,
                duree_max_dataset_s=duree_max_dataset_s,
                dossier_brut=BRUT_DIR,
                dossier_clean=CLEAN_DIR,
            )
        else:
            acquisition_depuis_csv(
                chemin_echantillons=csv_echantillon,
                duree_max_dataset_s=duree_max_dataset_s,
                repos_s=repos_s,
                dossier_brut=BRUT_DIR,
                dossier_clean=CLEAN_DIR,
            )
    except KeyboardInterrupt:
        print("\n[ARRET] Campagne multi-échelons interrompue par l'utilisateur.")
        print(f"Les mesures déjà terminées sont conservées dans : {repertoire_base}")
        return

    # Génération automatique des graphiques pour tous les CSV propres
    if os.path.isdir(CLEAN_DIR):
        fichiers_csv = sorted(
    f for f in os.listdir(CLEAN_DIR)
    if f.startswith("clean_csv_") and f.endswith(".csv")
)
        print(f"Génération de {len(fichiers_csv)} graphique(s)...")
        for fichier in fichiers_csv:
            tracer(os.path.join(CLEAN_DIR, fichier), afficher=afficher_courbes)

    if lancer_model is True:
        entrainement_model(nom_du_test)


def entrainement_model(nom):
    lancer_pretraitement(nom)


# ------------------------- Documentation / Aide ------------------------- #
def aide_debut():
    mode_txt = "SIMULATION MATLAB" if MODE_SIMULATION else "MOTEUR RÉEL (Arduino)"
    print(f"""
========================================================================
                GUIDE D'UTILISATION - ACQUISITION MOTEUR
                Mode actuel par défaut : {mode_txt}
========================================================================
""")


def aide1():
    print("""
1) LANCER UNE SEULE MESURE (avec tracé automatique) :
    start_1(pwm_prct, duree_s, nom_du_test, repos_s=0, simulation=None)

    Paramètres :
    - pwm_prct    : consigne PWM en % (0 à 100)
    - duree_s     : durée de la mesure en secondes (ex: 2.0)
    - nom_du_test : nom du dossier de sauvegarde (ex: "moteur_3")
    - repos_s     : temps d'arrêt avant l'échelon en s (défaut : 0)
    - simulation  : None (suit MODE_SIMULATION), False (moteur), True (Simulink)

    Exemples :
    >>> start_1(50, 2, "moteur_3")
    >>> start_1(50, 2, "test_sim", simulation=True)

------------------------------------------------------------------------
""")


def aide2():
    print("""
2) LANCER UNE CAMPAGNE ÉCHELONS SIMPLES (DATASET CLASSIQUE) :
    start_1_data_set(pwm_prct_debut=20, pwm_prct_fin=100, pas_pwm_info=10,
                    duree_de_1_mesure_s=1.5, nom_du_test=None, repos_s=0,
                    afficher_courbes=False, lancer_model=False, simulation=None)

    Exemples :
    >>> start_1_data_set(30, 90, 10, 1.5, "moteur_3_pas10")
    >>> start_1_data_set(30, 90, 10, 1.5, "sim_pas10", simulation=True)

------------------------------------------------------------------------
""")


def aide3():
    print("""
3) LANCER UNE CAMPAGNE MULTI-ÉCHELONS (GÉNÉRATION AUTO OU DEPUIS CSV) :
    start_multi_echelon(nb_echantillons=10, nom_du_test=None,
                        duree_max_dataset_s=7.5, repos_s=2.0,
                        afficher_courbes=False, lancer_model=False,
                        csv_echantillon=None, simulation=None, ...)

    Exemples :
    >>> start_multi_echelon(15, "dataset_rl_v1")                  # Moteur réel
    >>> start_multi_echelon(50, "dataset_sim_v1", simulation=True) # Simulink

------------------------------------------------------------------------
""")


def aide_fin():
    print("""
Astuce : tapez aide() pour réafficher ce menu,
        aide_start_1(), aide_start_data_set() ou aide_start_multi_echelon()
        pour l'aide ciblée, ou exit() pour quitter.
========================================================================
""")


def aide():
    aide_debut()
    aide1()
    aide2()
    aide3()
    aide_fin()


def aide_start_1():
    aide_debut()
    aide1()
    aide_fin()


def aide_start_data_set():
    aide_debut()
    aide2()
    aide_fin()


def aide_start_multi_echelon():
    aide_debut()
    aide3()
    aide_fin()


if __name__ == "__main__":
    aide()