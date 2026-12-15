"""Entraînement : interaction avec l'environnement -> mémoire -> mises à jour TD3.
Usage : python train.py [nombre_de_pas]"""
import sys

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import numpy as np
import torch

import config as cfg
from motor_env import MotorEnv, N_OBS
from replay_buffer import ReplayBuffer
from td3_agent import TD3


def evaluate(agent, episodes=5):
    """Retour moyen par épisode sans bruit d'exploration, sans bruit de mesure, sans perturbation."""
    env, total = MotorEnv(noise=False, perturb=False), 0.0
    for ep in range(episodes):
        s, _ = env.reset(seed=1000 + ep)
        done = False
        while not done:
            s, r, _, done, _ = env.step(agent.act(s))
            total += r
    return total / episodes


def main(steps):
    torch.set_num_threads(1)                    # réseaux minuscules : un seul thread est plus rapide
    np.random.seed(0)
    torch.manual_seed(0)                        # résultats reproductibles d'un lancement à l'autre
    env, agent, buf = MotorEnv(), TD3(N_OBS, 1), ReplayBuffer(N_OBS, 1)
    s, _ = env.reset(seed=0)
    best, hist = -np.inf, []
    for t in range(1, steps + 1):
        a = env.action_space.sample() if t <= cfg.WARMUP else agent.act(s, cfg.EXPLO_NOISE)
        s2, r, _, truncated, _ = env.step(a)
        buf.add(s, a, r, s2)
        s = env.reset()[0] if truncated else s2
        if t > cfg.WARMUP:
            agent.update(buf.sample(cfg.BATCH))
        if t % cfg.EVAL_EVERY == 0:
            score = evaluate(agent)
            if score > best:                    # l'évaluation fluctue : on garde le MEILLEUR acteur, pas le dernier
                best = score
                torch.save(agent.actor.state_dict(), "actor.pt")
            hist.append((t, score, best))
            print(f"pas {t:>7} | retour d'évaluation : {score:8.2f}  (0 = suivi parfait) | meilleur : {best:8.2f}", flush=True)
    np.savetxt("entrainement.csv", hist, delimiter=",", header="pas,retour,meilleur", comments="")   # pour plot.py


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else cfg.STEPS)