# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 30/11/26
# Description : Affichage de la MLI d'un échantillon enregistré
#               dans un fichier CSV (avec ou sans en-tête)
# ------------------------------------------------------------ #

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt

DOSSIER_SCRIPT = Path(__file__).resolve().parent
DOSSIER_ECHANTILLONS = DOSSIER_SCRIPT / "echantillons"


def _lire_sequences_valides(filename):
    """Lit les séquences du CSV en ignorant la ligne d'en-tête éventuelle."""
    sequences = []
    with open(filename, newline="", encoding="utf-8") as fichier:
        for num_ligne_brut, ligne in enumerate(csv.reader(fichier), start=1):
            if not ligne or all(not c.strip() for c in ligne):
                continue
            # Ignore la ligne d'en-tête si présente
            if num_ligne_brut == 1 and ligne[0].strip() == "nb_commandes":
                continue
            sequences.append((num_ligne_brut, ligne))
    return sequences


def plot_echantillon(numero_echantillon=1, filename=None, afficher=True):
    """Trace les paliers de MLI (%) en fonction du temps (ms).

    numero_echantillon : numéro de séquence (1 = première séquence de données, hors en-tête).
    filename : chemin du fichier CSV à afficher.
    """
    if filename is None:
        raise ValueError("Vous devez préciser un chemin de fichier CSV.")
    chemin = Path(filename)
    if not chemin.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {chemin}")

    if not isinstance(numero_echantillon, int) or numero_echantillon < 1:
        raise ValueError("Le numéro d'échantillon doit être un entier supérieur ou égal à 1.")

    sequences = _lire_sequences_valides(chemin)
    if numero_echantillon > len(sequences):
        raise ValueError(
            f"L'échantillon {numero_echantillon} n'existe pas dans {chemin.name} "
            f"({len(sequences)} séquence(s) disponible(s))."
        )

    _, ligne = sequences[numero_echantillon - 1]

    try:
        nb_cmd = int(ligne[0])
        # On ne lit que les 1 + 2 * nb_cmd premiers champs (utile si d'autres lignes sont plus longues)
        champs_utiles = ligne[: 1 + 2 * nb_cmd]
        if nb_cmd < 1 or len(champs_utiles) != 1 + 2 * nb_cmd:
            raise ValueError("Nombre de commandes incohérent.")
        durees_ms = [int(v) for v in champs_utiles[1::2]]
        mli_pct = [float(v) for v in champs_utiles[2::2]]
    except ValueError as erreur:
        raise ValueError(f"Format invalide pour l'échantillon {numero_echantillon} : {erreur}") from erreur

    if any(duree <= 0 for duree in durees_ms):
        raise ValueError("Les durées des commandes doivent être strictement positives.")
    if any(mli < 0 or mli > 100 for mli in mli_pct):
        raise ValueError("La MLI doit être comprise entre 0 et 100 %.")

    temps_ms = [0]
    for duree in durees_ms:
        temps_ms.append(temps_ms[-1] + duree)

    figure, axes = plt.subplots(figsize=(9, 4.5))
    axes.step(temps_ms, mli_pct + [mli_pct[-1]], where="post", color="tab:green", linewidth=2)
    axes.set_title(f"Consigne MLI - {chemin.name} (échantillon {numero_echantillon}/{len(sequences)})")
    axes.set_xlabel("Temps (ms)")
    axes.set_ylabel("MLI (%)")
    axes.set_xlim(0, temps_ms[-1])
    axes.set_ylim(-5, 105)
    axes.grid(True, alpha=0.3)
    figure.tight_layout()

    if afficher:
        plt.show()
    return figure, axes


def _selectionner_fichier_interactif():
    """Liste les CSV disponibles ou demande le chemin du fichier à l'utilisateur."""
    fichiers_dispos = []
    for dossier in (DOSSIER_ECHANTILLONS, DOSSIER_SCRIPT):
        if dossier.is_dir():
            for f in sorted(dossier.glob("*.csv")):
                if f not in fichiers_dispos:
                    fichiers_dispos.append(f)

    if fichiers_dispos:
        print("\nFichiers CSV détectés :")
        for idx, f in enumerate(fichiers_dispos, start=1):
            print(f"  {idx} - {f.name} ({f.parent})")

    saisie = input(
        "\nEntrez le numéro du fichier ci-dessus ou collez le chemin complet du CSV (Entrée pour quitter) : "
    ).strip().strip('"').strip("'")

    if not saisie:
        return None

    if saisie.isdigit() and fichiers_dispos:
        choix = int(saisie)
        if 1 <= choix <= len(fichiers_dispos):
            return fichiers_dispos[choix - 1]

    return Path(saisie)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("numero", type=int, nargs="?", default=None,
                        help="Numéro de l'échantillon à afficher (à partir de 1).")
    parser.add_argument("--fichier", type=Path, default=None,
                        help="Chemin du fichier CSV d'échantillons.")
    args = parser.parse_args()

    # Mode ligne de commande direct si --fichier est fourni
    if args.fichier is not None:
        num = args.numero if args.numero is not None else 1
        plot_echantillon(num, filename=args.fichier)
    else:
        # Mode interactif : demande quel fichier afficher
        print("=== VISUALISATION D'UN FICHIER D'ÉCHANTILLONS ===")
        while True:
            fichier_choisi = _selectionner_fichier_interactif()
            if fichier_choisi is None:
                break
            if not fichier_choisi.is_file():
                print(f"Fichier introuvable : {fichier_choisi}")
                continue

            try:
                nb_seqs = len(_lire_sequences_valides(fichier_choisi))
                if nb_seqs == 0:
                    print("Ce fichier ne contient aucune séquence valide.")
                    continue

                if args.numero is not None:
                    num_ech = args.numero
                elif nb_seqs == 1:
                    num_ech = 1
                else:
                    rep_num = input(f"Numéro de l'échantillon à afficher (1 à {nb_seqs}, défaut = 1) : ").strip()
                    num_ech = int(rep_num) if rep_num else 1

                plot_echantillon(num_ech, filename=fichier_choisi)
            except Exception as erreur:
                print(f"Erreur : {erreur}")