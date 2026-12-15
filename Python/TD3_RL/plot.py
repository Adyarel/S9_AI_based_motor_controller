"""Courbes de résultats. Usage :
    python plot.py apprentissage   courbe d'apprentissage (entrainement.csv, écrit par train.py)
    python plot.py simulation      réponse simulée de l'acteur (bruit et perturbations selon config.py)
    python plot.py essai           essai réel (mesure.csv, écrit par deploy.py)
Chaque figure est aussi enregistrée en PNG."""
import sys

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import matplotlib.pyplot as plt
import numpy as np
import torch


import config as cfg
from motor_env import MotorEnv, N_OBS
from networks import Actor


def simuler(seed=1):
    """Un épisode simulé avec l'acteur appris : renvoie t, consigne, vitesse réelle, commande."""
    actor = Actor(N_OBS, 1)
    actor.load_state_dict(torch.load("actor.pt"))
    env = MotorEnv()
    s, _ = env.reset(seed=seed)
    log = []
    for k in range(cfg.EP_STEPS):
        with torch.no_grad():
            s, *_ = env.step(actor(torch.as_tensor(s)).numpy())
        log.append((k * cfg.TS, env.ref, env.v, env.u))
    return np.array(log).T


def reponse(t, ref, v, u, titre):
    """Vitesse vs consigne, commande, erreur — l'axe du haut donne le numéro d'itération."""
    fig, ax = plt.subplots(3, 1, sharex=True, figsize=(10, 8))
    ax[0].plot(t, ref, "--", label="consigne")
    ax[0].plot(t, v, label="vitesse")
    ax[0].set(ylabel="vitesse (normalisée)", title=f"{titre} — erreur absolue moyenne : {np.mean(np.abs(ref - v)):.3f}")
    ax[1].plot(t, u, color="tab:green")
    ax[1].set(ylabel="commande PWM (0 à 1)")
    ax[2].plot(t, ref - v, color="tab:red")
    ax[2].axhline(0, color="k", lw=0.5)
    ax[2].set(ylabel="erreur (consigne − vitesse)", xlabel="temps [s]")
    ax[0].legend()
    ax[0].secondary_xaxis("top", functions=(lambda x: x / cfg.TS, lambda k: k * cfg.TS)).set_xlabel("itération")
    for a in ax:
        a.grid(alpha=0.3)
    fig.tight_layout()


def apprentissage():
    pas, retour, meilleur = np.loadtxt("entrainement.csv", delimiter=",", skiprows=1, unpack=True)
    plt.figure(figsize=(9, 4))
    plt.plot(pas, retour, "o-", label="retour d'évaluation")
    plt.plot(pas, meilleur, label="meilleur retour")
    plt.xlabel("pas d'entraînement")
    plt.ylabel("retour par épisode (0 = parfait)")
    plt.title("Courbe d'apprentissage")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "simulation"
    if mode == "apprentissage":
        apprentissage()
    elif mode == "essai":
        reponse(*np.loadtxt("mesure.csv", delimiter=",", skiprows=1, unpack=True), "Essai réel")
    else:
        reponse(*simuler(), "Simulation")
    plt.savefig(f"{mode}.png", dpi=150)
    plt.show()