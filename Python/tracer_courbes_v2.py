# ------------------------------------------------------------ #
# Date : 30/11/26
# Description : trace le courant, la vitesse (et la PWM si variable)
#               à partir d'un CSV converti (clean_csv_...)
# ------------------------------------------------------------ #

import csv
import os

import matplotlib.pyplot as plt

SEPARATEUR = ","


def lire_csv(chemin):
    """Retourne (t_courant, courant, t_vitesse, vitesse, pwm_pct, infos, est_multi_echelon)."""
    with open(chemin, newline="", encoding="utf-8") as f:
        lecteur = csv.DictReader(f, delimiter=SEPARATEUR)
        colonnes = lecteur.fieldnames or []
        if "courant_brut" in colonnes:
            raise ValueError("ce fichier contient des valeurs brutes : "
                             "convertis-le d'abord avec convertir_csv_v3.py")
        for colonne in ("temps_courant_s", "courant_A", "temps_vitesse_s", "vitesse_rad_s"):
            if colonne not in colonnes:
                raise ValueError(f"colonne '{colonne}' absente (colonnes trouvées : {colonnes})")
        lignes = list(lecteur)

    t_courant = [float(l["temps_courant_s"]) for l in lignes]
    courant = [float(l["courant_A"]) for l in lignes]
    t_vitesse = [float(l["temps_vitesse_s"]) for l in lignes]
    vitesse = [float(l["vitesse_rad_s"]) for l in lignes]
    pwm_pct = [float(l["pwm_pct"]) for l in lignes] if "pwm_pct" in colonnes else []

    valeurs_pwm_uniques = set(pwm_pct)
    est_multi_echelon = len(valeurs_pwm_uniques) > 1

    infos = []
    if pwm_pct:
        if est_multi_echelon:
            infos.append(f"Séquence multi-échelons ({min(pwm_pct):g}% à {max(pwm_pct):g}%)")
        else:
            infos.append(f"PWM {lignes[0]['pwm_pct']} %")
    if "date" in colonnes:
        infos.append(lignes[0]["date"])

    return t_courant, courant, t_vitesse, vitesse, pwm_pct, " - ".join(infos), est_multi_echelon


def tracer(chemin, afficher=True):
    """Trace courant et vitesse (et consigne PWM si variable), enregistre un PNG et l'affiche."""
    t_courant, courant, t_vitesse, vitesse, pwm_pct, infos, est_multi_echelon = lire_csv(chemin)

    if est_multi_echelon:
        fig, (ax_i, ax_w, ax_pwm) = plt.subplots(
            3, 1, sharex=True, figsize=(10, 8.5), gridspec_kw={"height_ratios": [2, 2, 1]}
        )
        fig.suptitle(f"Réponse moteur - {infos}" if infos else "Réponse moteur")
    else:
        fig, (ax_i, ax_w) = plt.subplots(2, 1, sharex=True, figsize=(10, 7))
        fig.suptitle(f"Échelon de tension - {infos}" if infos else "Échelon de tension")

    ax_i.plot(t_courant, courant, color="tab:red")
    ax_i.set_ylabel("Courant (A)")
    ax_i.grid(True)

    ax_w.plot(t_vitesse, vitesse, color="tab:blue")
    ax_w.set_ylabel("Vitesse (rad/s)")
    ax_w.grid(True)

    if est_multi_echelon:
        ax_pwm.step(t_courant, pwm_pct, where="post", color="tab:green")
        ax_pwm.set_ylabel("PWM (%)")
        ax_pwm.set_ylim(-5, 105)
        ax_pwm.set_xlabel("Temps (s)")
        ax_pwm.grid(True)
    else:
        ax_w.set_xlabel("Temps (s)")

    fig.tight_layout()

    dossier, nom = os.path.split(chemin)
    sortie = os.path.join(dossier, "courbes_" + os.path.splitext(nom)[0] + ".png")
    fig.savefig(sortie, dpi=150)
    print(f"{len(t_courant)} points par grandeur tracés, image enregistrée : {sortie}")

    if afficher:
        plt.show()
    else:
        plt.close(fig)


if __name__ == "__main__":
    print("Tracé du courant et de la vitesse en fonction du temps")
    while True:
        saisie = input("\nNom du fichier clean_csv_... (Entrée pour quitter) : ").strip().strip('"').strip("'")
        if not saisie:
            break
        if not os.path.isfile(saisie):
            print(f"Fichier introuvable : {saisie}")
            continue
        if os.path.basename(saisie).startswith("clean_csv_"):
            try:
                tracer(saisie)
            except Exception as erreur:
                print(f"Erreur : {erreur}")
        else:
            try:
                tracer(saisie)
            except Exception as erreur:
                print(f"Erreur : {erreur}")