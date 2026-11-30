# ------------------------------------------------------------ #
# Auteur : LOUINEAU Ronan - GE5
# Date : 30/11/26
# Description : acquisition courant / vitesse d'un moteur CC
#   - Mode 1 : échelon unique (commande 'A' sur CMD_data.ino v1.5)
#   - Mode 2 : séquence multi-échelons sans coupure (commande 'S')
# ------------------------------------------------------------ #

import argparse
import atexit
import csv
import math
import os
import time
from datetime import datetime

import serial

from convertir_csv_v3 import convertir, DOSSIER_CLEAN

# ---------------------------Paramètres--------------------------- #
PORT = "COM4"
BAUD = 115200
SEPARATEUR = ","

F_CLK = 16_000_000      # horloge de l'ATmega2560 (Hz)
TOP = 799               # OCR1A côté Arduino (TN_h)
NB_MAX = 1400           # taille du tampon côté Arduino (NB_MAX)

DOSSIER_BRUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "csv", "brut")
T_PWM = 2 * TOP / F_CLK # période MLI = 99,875 µs

# ------------------------Connexion Arduino----------------------- #
arduino = serial.Serial(PORT, BAUD, timeout=1)
print("Connexion établie avec Arduino")
time.sleep(2)


# ------------------------Briques de base------------------------- #
def _lire_ligne():
    return arduino.readline().decode(errors="replace").strip()


def _couper_moteur():
    arduino.write(b"0\n")
    string = _lire_ligne()
    if string != "Nouveau OCR1B = 0":
        raise RuntimeError(f"Réponse inattendue de l'Arduino : {string!r}")


def modifier_PWM(pourcentage):
    """Consigne PWM directe, sans acquisition."""
    if not 0 <= pourcentage <= 100:
        print("Erreur : pourcentage hors limites")
        return
    valeur = round(TOP * pourcentage / 100)
    arduino.write(f"{valeur}\n".encode())
    print(_lire_ligne())


def calculer_echantillonnage(duree_s, n_dec_fixe=None):
    """Calcule (n_dec, nb) pour couvrir duree_s dans la limite de NB_MAX points.
    Si n_dec_fixe est fourni, impose ce facteur de décimation (utile pour garder
    un Te identique sur tout un dataset multi-échelons)."""
    if duree_s <= 0:
        raise ValueError("duree_s doit être positif")

    if n_dec_fixe is None:
        n_dec = max(1, math.ceil(duree_s / (NB_MAX * 2 * T_PWM)))
    else:
        if n_dec_fixe < 1:
            raise ValueError("n_dec_fixe doit être >= 1")
        n_dec = int(n_dec_fixe)

    nb = max(1, min(NB_MAX, round(duree_s / (2 * n_dec * T_PWM))))
    if duree_s > NB_MAX * 2 * n_dec * T_PWM:
        print(
            f"ATTENTION : durée ({duree_s:.3f} s) supérieure à la capacité du tampon "
            f"avec n_dec={n_dec} (max {NB_MAX * 2 * n_dec * T_PWM:.3f} s). "
            f"L'enregistrement sera tronqué à {NB_MAX} points."
        )
    return n_dec, nb


def preparer_moteur(repos_s):
    """Coupe le moteur et observe le temps de repos avant départ."""
    _couper_moteur()
    if repos_s > 0:
        time.sleep(repos_s)


def lancer_acquisition_simple(pwm_pct, duree_s):
    """Envoie la commande 'A' (un seul échelon) à l'Arduino.
    Retourne (date_lancement, duree_estimee_s, profil_periodes)."""
    if not 0 <= pwm_pct <= 100:
        raise ValueError("pwm_pct doit être compris entre 0 et 100")

    pwm_val = round(TOP * pwm_pct / 100)
    n_dec, nb = calculer_echantillonnage(duree_s)

    arduino.reset_input_buffer()
    arduino.write(f"A,{pwm_val},{n_dec},{nb}\n".encode())
    date = datetime.now()

    te = 2 * n_dec * T_PWM
    print(
        f"Acquisition simple en cours : PWM {pwm_pct:g} % (OCR1B = {pwm_val}), "
        f"{nb} points par grandeur, Te = {te * 1e6:.3f} µs"
    )
    # Profil : [(periode_fin_cumulative, ocr_val)]
    profil_periodes = [(nb * 2 * n_dec + 1000, pwm_val)]
    return date, nb * te, profil_periodes


def lancer_acquisition_sequence(sequence, n_dec_fixe):
    """Envoie la commande 'S' (séquence multi-échelons sans arrêt) à l'Arduino.
    sequence : liste de tuples [(duree_ms, pwm_pct), ...].
    n_dec_fixe : facteur de décimation fixe imposé pour tout le dataset.
    Retourne (date_lancement, duree_estimee_s, profil_periodes)."""
    if not sequence:
        raise ValueError("La séquence d'échelons est vide")

    etapes_arduino = []
    periodes_cumul = 0

    for idx_etape, (duree_ms, pwm_pct) in enumerate(sequence):
        if duree_ms <= 0:
            raise ValueError(f"Étape {idx_etape + 1} : durée invalide ({duree_ms} ms)")
        if not 0 <= pwm_pct <= 100:
            raise ValueError(f"Étape {idx_etape + 1} : PWM hors limites ({pwm_pct} %)")

        nb_periodes_etape = max(1, round((duree_ms / 1000.0) / T_PWM))
        periodes_cumul += nb_periodes_etape
        ocr_val = round(TOP * pwm_pct / 100)
        etapes_arduino.append((periodes_cumul, ocr_val))

    duree_totale_s = periodes_cumul * T_PWM
    n_dec, nb = calculer_echantillonnage(duree_totale_s, n_dec_fixe=n_dec_fixe)

    # Construction de la trame : S,<n_dec>,<nb>,<nb_etapes>,<P1>,<OCR1>,<P2>,<OCR2>,...
    parties = ["S", str(n_dec), str(nb), str(len(etapes_arduino))]
    for p_fin, ocr_val in etapes_arduino:
        parties.append(str(p_fin))
        parties.append(str(ocr_val))
    trame = ",".join(parties) + "\n"

    arduino.reset_input_buffer()
    arduino.write(trame.encode())
    date = datetime.now()

    te = 2 * n_dec * T_PWM
    print(
        f"Acquisition séquence en cours ({len(sequence)} échelons, {duree_totale_s:.3f} s) : "
        f"{nb} points par grandeur, Te = {te * 1e6:.3f} µs (n_dec = {n_dec})"
    )
    return date, nb * te, etapes_arduino


def recevoir_donnees(duree_estimee_s):
    """Attend DEBUT, lit les nb couples (courant, vitesse) et vérifie FIN.
    Retourne (donnees, n_dec, nb, top, perdus, duree_us, periodes)."""
    echeance = time.time() + duree_estimee_s + 5.0
    entete = ""
    while time.time() < echeance and not entete.startswith(("DEBUT", "ERR")):
        entete = _lire_ligne()
    if not entete.startswith("DEBUT"):
        raise RuntimeError(f"Réponse inattendue de l'Arduino : {entete!r}")

    _, _, n_dec, nb, top = entete.split(",")
    n_dec, nb, top = int(n_dec), int(nb), int(top)

    donnees = []
    for k in range(nb):
        ligne = _lire_ligne()
        champs = ligne.split(",")
        if len(champs) != 2:
            raise RuntimeError(f"Ligne {k + 1}/{nb} invalide : {ligne!r}")
        donnees.append((int(champs[0]), int(champs[1])))

    fin = _lire_ligne().split(",")
    if fin[0] != "FIN" or len(fin) != 4:
        raise RuntimeError(f"Fin de transmission invalide : {fin!r}")
    perdus, duree_us, periodes = int(fin[1]), int(fin[2]), int(fin[3])

    return donnees, n_dec, nb, top, perdus, duree_us, periodes


def controler(perdus, duree_us, periodes, top):
    """Vérifie l'absence de pertes ISR et la cohérence de la base de temps."""
    if perdus:
        print(
            f"ATTENTION : {perdus} déclenchement(s) arrivé(s) pendant le traitement, "
            f"mesures suspectes."
        )
    ecart_us = duree_us - (periodes - 1) * 2 * top / F_CLK * 1e6
    if not 0 <= ecart_us <= 300:
        print(
            f"ATTENTION : base de temps incohérente (écart de {ecart_us:.0f} µs entre "
            f"micros() et le nombre de périodes MLI)."
        )


def _ocr_a_l_instant(periode_k, profil_periodes):
    """Retourne la valeur OCR1B active à l'indice de période MLI periode_k."""
    for p_fin, ocr_val in profil_periodes:
        if periode_k < p_fin:
            return ocr_val
    return profil_periodes[-1][1]


def sauvegarder_brut(donnees, profil_periodes, n_dec, top, date, nom_fichier, dossier_brut, duree_us):
    """Enregistre le CSV brut avec la valeur de PWM réelle à chaque instant d'échantillonnage."""
    t_conv = n_dec * 2 * top / F_CLK
    te = 2 * t_conv
    nb = len(donnees)

    os.makedirs(dossier_brut, exist_ok=True)
    chemin = os.path.join(dossier_brut, nom_fichier)

    with open(chemin, "w", newline="", encoding="utf-8") as f:
        ecrivain = csv.writer(f, delimiter=SEPARATEUR)
        ecrivain.writerow([
            "temps_courant_s", "courant_brut",
            "temps_vitesse_s", "vitesse_brut",
            "pwm_valeur", "pwm_pct", "date"
        ])
        for k, (i_brut, w_brut) in enumerate(donnees):
            # À l'instant k, le nombre de périodes MLI écoulées depuis le départ vaut k * 2 * n_dec
            periode_courante = k * 2 * n_dec
            pwm_val = _ocr_a_l_instant(periode_courante, profil_periodes)
            pwm_pct_reel = 100.0 * pwm_val / top

            ecrivain.writerow([
                f"{k * te:.9f}", i_brut,
                f"{k * te + t_conv:.9f}", w_brut,
                pwm_val, f"{pwm_pct_reel:.2f}", f"{date:%Y-%m-%d %H:%M:%S}"
            ])

    print(
        f"{nb} points enregistrés dans {chemin} "
        f"(Te = {te * 1e6:.3f} µs par grandeur, durée = {(nb - 1) * te + t_conv:.3f} s, "
        f"durée mesurée par l'Arduino = {duree_us / 1e6:.3f} s)"
    )
    return chemin


def convertir_securise(chemin_brut, dossier_clean):
    """Convertit le CSV brut vers dossier_clean sans interrompre en cas d'erreur."""
    try:
        chemin_clean, _ = convertir(chemin_brut, dossier_clean)
        print(f"CSV converti : {chemin_clean}")
        return chemin_clean
    except Exception as erreur:
        print(
            f"ATTENTION : conversion impossible ({erreur}). "
            f"Le CSV brut est conservé : {chemin_brut}"
        )
        return None


# ------------------Fonctions principales------------------------- #
def acquisition(pwm_pct, duree_s, repos_s=2.0, dossier_brut=DOSSIER_BRUT, dossier_clean=DOSSIER_CLEAN):
    """Mode 1 : applique un échelon unique de PWM et enregistre courant et vitesse.
    Interface 100 % rétrocompatible avec START.py."""
    preparer_moteur(repos_s)
    date, duree_estimee_s, profil_periodes = lancer_acquisition_simple(pwm_pct, duree_s)
    donnees, n_dec, nb, top, perdus, duree_us, periodes = recevoir_donnees(duree_estimee_s)
    controler(perdus, duree_us, periodes, top)

    nom = f"moteur_PWM{pwm_pct:g}pct_{date:%Y%m%d_%H%M%S}.csv"
    chemin_brut = sauvegarder_brut(
        donnees, profil_periodes, n_dec, top, date, nom, dossier_brut, duree_us
    )
    chemin_clean = convertir_securise(chemin_brut, dossier_clean)
    return chemin_brut, chemin_clean


def acquisition_sequence(
    sequence,
    n_dec_fixe=27,
    repos_s=2.0,
    index_seq=None,
    dossier_brut=DOSSIER_BRUT,
    dossier_clean=DOSSIER_CLEAN,
):
    """Mode 2 : joue une séquence [(duree_ms, pwm_pct), ...] sans arrêt du moteur.
    Par défaut, n_dec_fixe = 27 couvre 7,5 s (25 échelons x 300 ms) sur 1400 points (Te = 5,393 ms)."""
    preparer_moteur(repos_s)
    date, duree_estimee_s, profil_periodes = lancer_acquisition_sequence(sequence, n_dec_fixe)
    donnees, n_dec, nb, top, perdus, duree_us, periodes = recevoir_donnees(duree_estimee_s)
    controler(perdus, duree_us, periodes, top)

    prefixe = f"seq{index_seq:04d}_" if index_seq is not None else "seq_"
    nom = f"moteur_{prefixe}{len(sequence)}echelons_{date:%Y%m%d_%H%M%S}.csv"
    chemin_brut = sauvegarder_brut(
        donnees, profil_periodes, n_dec, top, date, nom, dossier_brut, duree_us
    )
    chemin_clean = convertir_securise(chemin_brut, dossier_clean)
    return chemin_brut, chemin_clean


def lire_echantillons_csv(chemin_echantillons):
    """Lit un fichier echantillons.csv généré par dataset_generation.py.
    Retourne une liste de séquences : [[(duree_ms, pwm_pct), ...], ...]."""
    sequences = []
    with open(chemin_echantillons, newline="", encoding="utf-8") as f:
        lecteur = csv.reader(f)
        for num_ligne, ligne in enumerate(lecteur, start=1):
            
            if num_ligne == 1 and ligne and ligne[0].strip() == "nb_commandes":
                continue
            
            if not ligne:
                continue
            nb_cmd = int(ligne[0])
            attendus = 1 + 2 * nb_cmd
            if len(ligne) != attendus:
                raise ValueError(
                    f"Ligne {num_ligne} de {chemin_echantillons} invalide : "
                    f"{nb_cmd} commandes annoncées ({attendus} champs), {len(ligne)} trouvés."
                )
            seq = []
            for i in range(nb_cmd):
                duree_ms = int(ligne[1 + 2 * i])
                pwm_pct = float(ligne[2 + 2 * i])
                seq.append((duree_ms, pwm_pct))
            sequences.append(seq)
    return sequences


def acquisition_depuis_csv(
    chemin_echantillons,
    duree_max_dataset_s=7.5,
    repos_s=2.0,
    dossier_brut=DOSSIER_BRUT,
    dossier_clean=DOSSIER_CLEAN,
):
    """Exécute toutes les séquences de chemin_echantillons avec un n_dec fixe
    calculé à partir de duree_max_dataset_s."""
    sequences = lire_echantillons_csv(chemin_echantillons)
    n_dec_fixe, _ = calculer_echantillonnage(duree_max_dataset_s)
    te_ms = 2 * n_dec_fixe * T_PWM * 1e3

    print(
        f"Campagne multi-échelons : {len(sequences)} séquences chargées "
        f"(n_dec fixe = {n_dec_fixe}, Te = {te_ms:.3f} ms)."
    )

    resultats = []
    for idx, seq in enumerate(sequences, start=1):
        print(f"\n--- Séquence {idx}/{len(sequences)} ---")
        res = acquisition_sequence(
            seq,
            n_dec_fixe=n_dec_fixe,
            repos_s=repos_s,
            index_seq=idx,
            dossier_brut=dossier_brut,
            dossier_clean=dossier_clean,
        )
        resultats.append(res)

    return resultats


def fermer_connexion():
    if arduino.is_open:
        arduino.write(b"0\n")
        arduino.close()
        print("Port série fermé proprement et libéré pour l'IDE.")


atexit.register(fermer_connexion)


# ----------------------------Lancement--------------------------- #
if __name__ == "__main__":
    parseur = argparse.ArgumentParser(description="Acquisition courant / vitesse moteur CC")
    parseur.add_argument("pwm", type=float, nargs="?", help="consigne PWM en %% (0 à 100)")
    parseur.add_argument("duree", type=float, nargs="?", default=1.0, help="durée en s (défaut : 1.0)")
    parseur.add_argument("--repos", type=float, default=2.0, help="repos avant essai en s (défaut : 2.0)")
    args = parseur.parse_args()

    if args.pwm is None:
        print("Mode interactif : acquisition(pwm_pct, duree_s) ou acquisition_depuis_csv('echantillons.csv')")
    else:
        acquisition(args.pwm, args.duree, args.repos)