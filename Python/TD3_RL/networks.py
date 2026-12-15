"""Réseaux de neurones : un acteur (la politique) et deux critiques (les « jumeaux » de TD3)."""
import torch
import torch.nn as nn

import config as cfg


def mlp(n_in, n_out, hidden, out=nn.Identity()):
    return nn.Sequential(nn.Linear(n_in, hidden), nn.ReLU(), nn.Linear(hidden, hidden), nn.ReLU(),
                         nn.Linear(hidden, n_out), out)


def Actor(n_obs, n_act):
    """Observation -> action dans [-1, 1] (tanh). C'est le seul réseau utilisé au déploiement."""
    return mlp(n_obs, n_act, cfg.HIDDEN_ACTOR, nn.Tanh())


class Critic(nn.Module):
    """Deux estimateurs indépendants Q1(s,a) et Q2(s,a) de la valeur d'une action."""

    def __init__(self, n_obs, n_act):
        super().__init__()
        self.q1 = mlp(n_obs + n_act, 1, cfg.HIDDEN_CRITIC)
        self.q2 = mlp(n_obs + n_act, 1, cfg.HIDDEN_CRITIC)

    def forward(self, s, a):
        x = torch.cat([s, a], dim=1)
        return self.q1(x), self.q2(x)
