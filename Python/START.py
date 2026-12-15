# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 15/12/26
# Description : Point d'entrée principal (échelon simple, dataset
#               classique et campagne multi-échelons auto ou CSV)
#               Supporte le moteur réel (Arduino) et Simulink
#               avec contrôle des perturbations Cr(t), même si
#               l'Arduino n'est pas connecté au démarrage.
# ------------------------------------------------------------ #

import os
import sys
from datetime import datetime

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

from tracer_courbes_v2 import tracer
from preprocess import lancer_pretraitement
from dataset_generation_V2.dataset_generation import generer_dataset_aleatoire

# ------------------------------------------------------------ #
# Import optionnel du pilote MOTEUR RÉEL (Arduino)
# Ne bloque pas le lancement si l'Arduino est débranché.
# ------------------------------------------------------------ #
acquisition = None
acquisition_sequence = None
acquisition_depuis_csv = None
lancer_campagne = None
ARDUINO_DISPONIBLE = False
ERREUR_IMPORT_ARDUINO = None


def _charger_pilote_arduino():
    """Tente de charger (ou recharger) les modules liés à l'Arduino."""
    global acquisition, acquisition_sequence, acquisition_depuis_csv
    global lancer_campagne, ARDUINO_DISPONIBLE, ERREUR_IMPORT_ARDUINO

    if ARDUINO_DISPONIBLE:
        return True

    try:
        from acquisition_moteur_v3 import (
            acquisition as _acq,
            acquisition_sequence as _acq_seq,
            acquisition_depuis_csv as _acq_csv,
        )
        from gen_data_set import lancer_campagne as _campagne

        acquisition = _acq
        acquisition_sequence = _acq_seq
        acquisition_depuis_csv = _acq_csv
        lancer_campagne = _campagne
        ARDUINO_DISPONIBLE = True
        ERREUR_IMPORT_ARDUINO = None
        return True
    except Exception as err:
        ARDUINO_DISPONIBLE = False
        ERREUR_IMPORT_ARDUINO = err
        return False


_charger_pilote_arduino()

# ------------------------------------------------------------ #
# Import optionnel du pont SIMULINK (MATLAB)
# ------------------------------------------------------------ #
try:
    from acquisition_simulink import (
        acquisition_simulink_simple,
        acquisition_simulink_campagne,
        acquisition_simulink_depuis_csv,
    )
    SIMULINK_DISPONIBLE = True
    ERREUR_IMPORT_SIMULINK = None
except Exception as _err:
    SIMULINK_DISPONIBLE = False
    ERREUR_IMPORT_SIMULINK = _err


def _resoudre_mode(simulation):
    """Vérifie la disponibilité matérielle/logicielle du mode demandé."""
    actif = MODE_SIMULATION if simulation is None else bool(simulation)
    if actif:
        if not SIMULINK_DISPONIBLE:
            raise ImportError(
                f"Mode simulation demandé, mais 'acquisition_simulink.py' est indisponible : {ERREUR_IMPORT_SIMULINK}"
            )
    else:
        if not _charger_pilote_arduino():
            raise ConnectionError(
                "Mode moteur réel demandé, mais l'Arduino est inaccessible.\n"
                f"Détail : {ERREUR_IMPORT_ARDUINO}\n"
                "-> Branchez l'Arduino ou passez 'simulation=True'."
            )
    return actif


def start_1(
    pwm_prct,
    duree_s,
    nom_du_test,
    repos_s=0,
    simulation=None,
    modele_simulink=MODELE_SIMULINK,
    mode_cr="aucune",
    cr_constante_nm=0.04,
    t_debut_cr_s=1.0,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
):
    utiliser_sim = _resoudre_mode(simulation)
    repertoire_base = os.path.join(DOSSIER_SCRIPT, nom_du_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

    if utiliser_sim:
        print(f"[SIMULINK] Mesure simple : PWM={pwm_prct}%, durée={duree_s}s, mode_cr='{mode_cr}'...")
        chemin_brut, chemin_clean = acquisition_simulink_simple(
            pwm_prct=pwm_prct,
            duree_s=duree_s,
            modele=modele_simulink,
            dossier_brut=BRUT_DIR,
            dossier_clean=CLEAN_DIR,
            mode_cr=mode_cr,
            cr_constante_nm=cr_constante_nm,
            t_debut_cr_s=t_debut_cr_s,
            t_fin_cr_s=t_fin_cr_s,
            cr_min_nm=cr_min_nm,
            cr_max_nm=cr_max_nm,
            marge_garde_s=marge_garde_s,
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
    mode_cr="aucune",
    cr_constante_nm=0.04,
    t_debut_cr_s=0.75,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
):
    utiliser_sim = _resoudre_mode(simulation)
    if nom_du_test is None:
        prefixe = "sim_dataset" if utiliser_sim else "dataset"
        nom_du_test = datetime.now().strftime(f"{prefixe}_%Y%m%d_%H%M%S")

    repertoire_base = os.path.join(DOSSIER_SCRIPT, nom_du_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

    cible = f"SIMULINK ({modele_simulink}, mode_cr='{mode_cr}')" if utiliser_sim else "MOTEUR RÉEL"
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
                mode_cr=mode_cr,
                cr_constante_nm=cr_constante_nm,
                t_debut_cr_s=t_debut_cr_s,
                t_fin_cr_s=t_fin_cr_s,
                cr_min_nm=cr_min_nm,
                cr_max_nm=cr_max_nm,
                marge_garde_s=marge_garde_s,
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
        fichiers_csv = sorted(
            f for f in os.listdir(CLEAN_DIR)
            if f.startswith("clean_csv_") and f.endswith(".csv")
        )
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
    mode_cr="aleatoire",
    cr_constante_nm=0.04,
    t_debut_cr_s=1.0,
    t_fin_cr_s=None,
    cr_min_nm=0.01,
    cr_max_nm=0.07,
    marge_garde_s=0.20,
):
    utiliser_sim = _resoudre_mode(simulation)
    if nom_du_test is None:
        prefixe = "sim_multi_echelons" if utiliser_sim else "multi_echelons"
        nom_du_test = datetime.now().strftime(f"{prefixe}_%Y%m%d_%H%M%S")

    dossier_test = os.path.join(DOSSIER_SCRIPT, nom_du_test)
    repertoire_base = os.path.join(dossier_test, "csv")
    BRUT_DIR = os.path.join(repertoire_base, "brut")
    CLEAN_DIR = os.path.join(repertoire_base, "clean")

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

    cible = f"SIMULINK ({modele_simulink}, mode_cr='{mode_cr}')" if utiliser_sim else "MOTEUR RÉEL"
    print(f"Lancement de la campagne multi-échelons '{nom_du_test}' sur [{cible}] (Ctrl+C pour arrêter)...")

    try:
        if utiliser_sim:
            acquisition_simulink_depuis_csv(
                chemin_echantillons=csv_echantillon,
                modele=modele_simulink,
                duree_max_dataset_s=duree_max_dataset_s,
                dossier_brut=BRUT_DIR,
                dossier_clean=CLEAN_DIR,
                mode_cr=mode_cr,
                cr_constante_nm=cr_constante_nm,
                t_debut_cr_s=t_debut_cr_s,
                t_fin_cr_s=t_fin_cr_s,
                cr_min_nm=cr_min_nm,
                cr_max_nm=cr_max_nm,
                marge_garde_s=marge_garde_s,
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
    etat_arduino = "Connecté" if ARDUINO_DISPONIBLE else "Non détecté (simulation uniquement)"
    etat_simu = "Prêt" if SIMULINK_DISPONIBLE else "Indisponible"
    print(f"""
========================================================================
                GUIDE D'UTILISATION - ACQUISITION MOTEUR
                Mode actuel par défaut : {mode_txt}
                État matériel          : Arduino = {etat_arduino} | Simulink = {etat_simu}
========================================================================
""")


def aide1():
    print("""
1) LANCER UNE SEULE MESURE (avec tracé automatique) :
    start_1(pwm_prct, duree_s, nom_du_test, repos_s=0, simulation=None,
            mode_cr="aucune", cr_constante_nm=0.04, t_debut_cr_s=1.0, t_fin_cr_s=None)

    Modes de perturbation Cr (en simulation) :
    - mode_cr="aucune"    : essai à vide (Cr = 0 N.m)
    - mode_cr="constante" : échelon Cr fixe à t_debut_cr_s (jusqu'à t_fin_cr_s ou la fin)
    - mode_cr="aleatoire" : paliers Cr aléatoires désynchronisés des fronts PWM

    Exemples :
    >>> start_1(60, 3.0, "sim_vide", simulation=True, mode_cr="aucune")
    >>> start_1(60, 3.0, "sim_charge", simulation=True, mode_cr="constante", cr_constante_nm=0.05, t_debut_cr_s=1.2)

------------------------------------------------------------------------
""")


def aide2():
    print("""
2) LANCER UNE CAMPAGNE ÉCHELONS SIMPLES (DATASET CLASSIQUE) :
    start_1_data_set(pwm_prct_debut=20, pwm_prct_fin=100, pas_pwm_info=10,
                    duree_de_1_mesure_s=1.5, nom_du_test=None, repos_s=0,
                    afficher_courbes=False, lancer_model=False, simulation=None,
                    mode_cr="aucune", ...)

------------------------------------------------------------------------
""")


def aide3():
    print("""
3) LANCER UNE CAMPAGNE MULTI-ÉCHELONS (GÉNÉRATION AUTO OU DEPUIS CSV) :
    start_multi_echelon(nb_echantillons=10, nom_du_test=None,
                        simulation=None, mode_cr="aleatoire",
                        cr_constante_nm=0.04, t_debut_cr_s=1.0, t_fin_cr_s=None, ...)

    Exemples :
    >>> start_multi_echelon(20, "sim_sans_cr", simulation=True, mode_cr="aucune")
    >>> start_multi_echelon(20, "sim_cr_fixe", simulation=True, mode_cr="constante", cr_constante_nm=0.04, t_debut_cr_s=1.5)
    >>> start_multi_echelon(50, "sim_cr_alea", simulation=True, mode_cr="aleatoire")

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