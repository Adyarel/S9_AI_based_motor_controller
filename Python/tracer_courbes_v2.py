# ------------------------------------------------------------ #
# Date : 14/12/26
# Description : Trace le courant, la vitesse, la PWM (si variable)
#               et le couple de perturbation Cr (si présent et non nul)
#               à partir d'un CSV converti (clean_csv_...)
# ------------------------------------------------------------ #

import csv
import os

import matplotlib.pyplot as plt

SEPARATEUR = ","


def lire_csv(chemin):
    """
    Retourne (t_courant, courant, t_vitesse, vitesse, pwm_pct,
              couple_cr, infos, est_multi_echelon, a_perturbation).
    """
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        lecteur = csv.DictReader(f, delimiter=SEPARATEUR)
        colonnes = lecteur.fieldnames or []
        if "courant_brut" in colonnes:
            raise ValueError(
                "ce fichier contient des valeurs brutes : "
                "convertis-le d'abord avec convertir_csv_v3.py"
            )
        for colonne in ("temps_courant_s", "courant_A", "temps_vitesse_s", "vitesse_rad_s"):
            if colonne not in colonnes:
                raise ValueError(f"colonne '{colonne}' absente (colonnes trouvées : {colonnes})")
        lignes = list(lecteur)

    t_courant = [float(l["temps_courant_s"]) for l in lignes]
    courant = [float(l["courant_A"]) for l in lignes]
    t_vitesse = [float(l["temps_vitesse_s"]) for l in lignes]
    vitesse = [float(l["vitesse_rad_s"]) for l in lignes]
    pwm_pct = [float(l["pwm_pct"]) for l in lignes] if "pwm_pct" in colonnes else []
    couple_cr = (
        [float(l["couple_charge_Nm"]) for l in lignes]
        if "couple_charge_Nm" in colonnes
        else []
    )

    est_multi_echelon = len(set(pwm_pct)) > 1
    a_perturbation = any(abs(c) > 1e-9 for c in couple_cr)

    infos = []
    if pwm_pct:
        if est_multi_echelon:
            infos.append(f"Séquence multi-échelons ({min(pwm_pct):g}% à {max(pwm_pct):g}%)")
        else:
            infos.append(f"PWM {lignes[0]['pwm_pct']} %")
    if a_perturbation:
        infos.append(f"Cr max {max(couple_cr):.3f} N.m")
    if "date" in colonnes:
        infos.append(lignes[0]["date"])

    return (
        t_courant,
        courant,
        t_vitesse,
        vitesse,
        pwm_pct,
        couple_cr,
        " - ".join(infos),
        est_multi_echelon,
        a_perturbation,
    )


def tracer(chemin, afficher=True):
    """Trace courant, vitesse, PWM (si variable) et perturbation Cr (si présente)."""
    (
        t_courant,
        courant,
        t_vitesse,
        vitesse,
        pwm_pct,
        couple_cr,
        infos,
        est_multi_echelon,
        a_perturbation,
    ) = lire_csv(chemin)

    # Construction dynamique du nombre de sous-graphes (2, 3 ou 4)
    ratios = [2, 2]
    if est_multi_echelon:
        ratios.append(1)
    if a_perturbation:
        ratios.append(1)

    hauteur_fig = 5.0 + 1.75 * len(ratios)
    fig, axes = plt.subplots(
        len(ratios),
        1,
        sharex=True,
        figsize=(10, hauteur_fig),
        gridspec_kw={"height_ratios": ratios},
    )

    titre_base = "Réponse moteur" if (est_multi_echelon or a_perturbation) else "Échelon de tension"
    fig.suptitle(f"{titre_base} - {infos}" if infos else titre_base)

    idx_ax = 0
    ax_i = axes[idx_ax]
    ax_i.plot(t_courant, courant, color="tab:red")
    ax_i.set_ylabel("Courant (A)")
    ax_i.grid(True)

    idx_ax += 1
    ax_w = axes[idx_ax]
    ax_w.plot(t_vitesse, vitesse, color="tab:blue")
    ax_w.set_ylabel("Vitesse (rad/s)")
    ax_w.grid(True)

    if est_multi_echelon:
        idx_ax += 1
        ax_pwm = axes[idx_ax]
        ax_pwm.step(t_courant, pwm_pct, where="post", color="tab:green")
        ax_pwm.set_ylabel("PWM (%)")
        ax_pwm.set_ylim(-5, 105)
        ax_pwm.grid(True)

    if a_perturbation:
        idx_ax += 1
        ax_cr = axes[idx_ax]
        ax_cr.step(t_courant, couple_cr, where="post", color="tab:orange")
        ax_cr.set_ylabel("Couple Cr (N.m)")
        cr_max = max(couple_cr)
        cr_min = min(0.0, min(couple_cr))
        marge = max(0.005, 0.15 * (cr_max - cr_min))
        ax_cr.set_ylim(cr_min - marge, cr_max + marge)
        ax_cr.grid(True)

    axes[-1].set_xlabel("Temps (s)")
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
        try:
            tracer(saisie)
        except Exception as erreur:
            print(f"Erreur : {erreur}")