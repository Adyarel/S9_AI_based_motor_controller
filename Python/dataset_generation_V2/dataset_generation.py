# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 30/11/26
# Description : Génération aléatoire ou manuelle de séquences
#               multi-échelons (durée_ms, PWM_%) dans un CSV avec en-tête,
#               dossier et nom configurables (date/heure par défaut)
# ------------------------------------------------------------ #

import csv
import random
from datetime import datetime
from math import log, exp, floor
from pathlib import Path

DOSSIER_DEFAUT = Path(__file__).resolve().parent / "echantillons"


def _generer_nom_defaut():
    """Génère un nom de fichier horodaté par défaut."""
    return datetime.now().strftime("echantillons_%Y%m%d_%H%M%S.csv")


def _preparer_chemin(filename=None, output_dir=None):
    """Résout le dossier de sauvegarde et le nom du fichier CSV."""
    dossier = Path(output_dir) if output_dir else DOSSIER_DEFAUT
    dossier.mkdir(parents=True, exist_ok=True)

    if not filename:
        nom = _generer_nom_defaut()
    else:
        nom = filename if str(filename).lower().endswith(".csv") else f"{filename}.csv"

    return dossier / nom


def _generer_entete(nb_commandes_max):
    """Construit l'en-tête lisible du CSV : nb_commandes,duree1_ms,pwm1_pct,..."""
    colonnes = ["nb_commandes"]
    for i in range(1, nb_commandes_max + 1):
        colonnes.append(f"duree{i}_ms")
        colonnes.append(f"pwm{i}_pct")
    return colonnes


def create_echantillon(
    commande_nb_min=5,
    commande_nb_max=15,
    duree_min_ms=500,
    duree_max_ms=1000,
    pwm_min_pct=0,
    pwm_max_pct=100,
    delta_pwm_max=30,
):
    """Crée une séquence aléatoire d'échelons successifs.
    - duree_min_ms : espacement minimal entre deux changements de consigne (défaut : 500 ms)
    - pwm_min_pct / pwm_max_pct : bornes de la PWM en %
    - delta_pwm_max : saut maximal autorisé à partir du 2e échelon (le 1er est libre sur toute la plage)
    """
    if duree_min_ms <= 0 or duree_max_ms < duree_min_ms:
        raise ValueError("Vérifiez que 0 < duree_min_ms <= duree_max_ms")
    if not (0 <= pwm_min_pct <= pwm_max_pct <= 100):
        raise ValueError("Vérifiez que 0 <= pwm_min_pct <= pwm_max_pct <= 100")

    nb_commandes = random.randint(commande_nb_min, commande_nb_max)
    commandes = []
    pwm_prec = None

    for _ in range(nb_commandes):
        if duree_min_ms == duree_max_ms:
            duree_ms = int(duree_min_ms)
        else:
            duree_ms = floor(
                exp(random.random() * (log(duree_max_ms) - log(duree_min_ms)) + log(duree_min_ms))
            )

        if pwm_prec is None or delta_pwm_max is None:
            borne_inf = pwm_min_pct
            borne_sup = pwm_max_pct
        else:
            borne_inf = max(pwm_min_pct, pwm_prec - delta_pwm_max)
            borne_sup = min(pwm_max_pct, pwm_prec + delta_pwm_max)

        pwm_pct = random.randint(borne_inf, borne_sup)
        pwm_prec = pwm_pct
        commandes.append((duree_ms, pwm_pct))

    return commandes


def save_echantillon(echantillon, chemin_fichier, ajouter_entete=False, nb_colonnes_entete=None):
    """Sauvegarde une séquence à la fin d'un fichier CSV (avec en-tête si demandé)."""
    chemin = Path(chemin_fichier)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    ecrire_entete = ajouter_entete and (not chemin.exists() or chemin.stat().st_size == 0)

    with open(chemin, "a", newline="", encoding="utf-8") as f:
        ecrivain = csv.writer(f)
        if ecrire_entete:
            nb_cols = nb_colonnes_entete if nb_colonnes_entete is not None else len(echantillon)
            ecrivain.writerow(_generer_entete(nb_cols))

        ligne = [len(echantillon)]
        for duree_ms, pwm_pct in echantillon:
            ligne.extend([duree_ms, pwm_pct])
        ecrivain.writerow(ligne)


def generer_dataset_aleatoire(
    nb_echantillons=1,
    commande_nb_min=5,
    commande_nb_max=15,
    duree_min_ms=500,
    duree_max_ms=1000,
    pwm_min_pct=0,
    pwm_max_pct=100,
    delta_pwm_max=30,
    filename=None,
    output_dir=None,
    ecraser=True,
):
    """Génère nb_echantillons séquences aléatoires (1 par défaut) dans output_dir/filename.
    Si filename est None, utilise echantillons_YYYYMMDD_HHMMSS.csv.
    Si output_dir est None, enregistre dans le sous-dossier 'echantillons'."""
    chemin = _preparer_chemin(filename=filename, output_dir=output_dir)

    if ecraser and chemin.exists():
        chemin.unlink()

    sequences = [
        create_echantillon(
            commande_nb_min=commande_nb_min,
            commande_nb_max=commande_nb_max,
            duree_min_ms=duree_min_ms,
            duree_max_ms=duree_max_ms,
            pwm_min_pct=pwm_min_pct,
            pwm_max_pct=pwm_max_pct,
            delta_pwm_max=delta_pwm_max,
        )
        for _ in range(nb_echantillons)
    ]

    max_cmd = max(len(seq) for seq in sequences)
    for idx, seq in enumerate(sequences):
        save_echantillon(
            seq,
            chemin,
            ajouter_entete=(idx == 0),
            nb_colonnes_entete=max_cmd,
        )

    print(f"{nb_echantillons} séquence(s) générée(s) dans : {chemin}")
    return chemin


def creer_sequence_manuelle(
    duree_min_ms=500,
    pwm_min_pct=0,
    pwm_max_pct=100,
    delta_pwm_max=30,
    filename=None,
    output_dir=None,
    ecraser=True,
):
    """Mode interactif permettant de construire une ou plusieurs séquences à la main."""
    chemin = _preparer_chemin(filename=filename, output_dir=output_dir)

    if ecraser and chemin.exists():
        chemin.unlink()

    print("\n=== CRÉATION MANUELLE DE SÉQUENCE MULTI-ÉCHELONS ===")
    print(f"Fichier cible : {chemin}")
    print(
        f"Contraintes : durée >= {duree_min_ms} ms | PWM dans [{pwm_min_pct}%, {pwm_max_pct}%] "
        f"| saut max = ±{delta_pwm_max}% (hors 1er échelon)"
    )

    sequences_saisies = []
    num_seq = 1

    while True:
        print(f"\n--- Configuration de la séquence n°{num_seq} ---")
        while True:
            try:
                nb_echelons = int(input("Nombre d'échelons dans cette séquence : ").strip())
                if 1 <= nb_echelons <= 32:
                    break
                print("Erreur : entrez un entier entre 1 et 32.")
            except ValueError:
                print("Erreur : veuillez entrer un nombre entier.")

        commandes = []
        pwm_prec = None

        for i in range(1, nb_echelons + 1):
            print(f"  [Échelon {i}/{nb_echelons}]")
            while True:
                try:
                    duree_ms = int(input(f"    Durée en ms (min {duree_min_ms} ms) : ").strip())
                    if duree_ms >= duree_min_ms:
                        break
                    print(f"    Erreur : la durée doit être >= {duree_min_ms} ms.")
                except ValueError:
                    print("    Erreur : entrez un entier en millisecondes.")

            if pwm_prec is None or delta_pwm_max is None:
                b_inf, b_sup = pwm_min_pct, pwm_max_pct
            else:
                b_inf = max(pwm_min_pct, pwm_prec - delta_pwm_max)
                b_sup = min(pwm_max_pct, pwm_prec + delta_pwm_max)

            while True:
                try:
                    pwm_pct = int(input(f"    Consigne PWM en % (autorisé : {b_inf} à {b_sup} %) : ").strip())
                    if b_inf <= pwm_pct <= b_sup:
                        break
                    print(f"    Erreur : la PWM doit être comprise entre {b_inf} et {b_sup} %.")
                except ValueError:
                    print("    Erreur : entrez un entier en %.")

            pwm_prec = pwm_pct
            commandes.append((duree_ms, pwm_pct))

        sequences_saisies.append(commandes)
        rep = input("\nAjouter une autre séquence au fichier ? (o/n) : ").strip().lower()
        if rep != "o":
            break
        num_seq += 1

    max_cmd = max(len(seq) for seq in sequences_saisies)
    for idx, seq in enumerate(sequences_saisies):
        save_echantillon(
            seq,
            chemin,
            ajouter_entete=(idx == 0),
            nb_colonnes_entete=max_cmd,
        )

    print(f"\n{len(sequences_saisies)} séquence(s) manuelle(s) enregistrée(s) dans : {chemin}")
    return chemin


if __name__ == "__main__":
    print("=== GÉNÉRATION DE SÉQUENCES MULTI-ÉCHELONS ===")
    dossier_saisi = input(f"Dossier de sauvegarde (Entrée = '{DOSSIER_DEFAUT}') : ").strip().strip('"').strip("'")
    nom_saisi = input("Nom du fichier CSV (Entrée = horodatage automatique) : ").strip().strip('"').strip("'")

    output_dir = dossier_saisi if dossier_saisi else None
    filename = nom_saisi if nom_saisi else None

    print("\nMode de génération :")
    print("  1 - Mode aléatoire")
    print("  2 - Mode manuel interactif")
    choix = input("Votre choix (1 ou 2, défaut = 1) : ").strip()

    if choix == "2":
        creer_sequence_manuelle(
            duree_min_ms=500,
            pwm_min_pct=0,
            pwm_max_pct=100,
            delta_pwm_max=30,
            filename=filename,
            output_dir=output_dir,
        )
    else:
        nb_seq_str = input("Nombre de séquences à générer (défaut = 1) : ").strip()
        nb_seq = int(nb_seq_str) if nb_seq_str else 1

        generer_dataset_aleatoire(
            nb_echantillons=nb_seq,
            commande_nb_min=5,
            commande_nb_max=10,
            duree_min_ms=500,
            duree_max_ms=1000,
            pwm_min_pct=10,
            pwm_max_pct=90,
            delta_pwm_max=30,
            filename=filename,
            output_dir=output_dir,
        )