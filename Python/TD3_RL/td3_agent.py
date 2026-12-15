"""TD3 — Twin Delayed Deep Deterministic Policy Gradient, expliqué pas à pas.

Idée générale : l'acteur π(s) propose une action ; les critiques Q(s,a) estiment le cumul de récompenses futures
qu'on obtiendra en jouant a dans s puis en suivant π. On apprend Q par régression, puis on améliore π pour
qu'elle choisisse les actions que Q juge les meilleures. TD3 ajoute trois astuces contre la surestimation de Q."""
from copy import deepcopy

import numpy as np
import torch
import torch.nn.functional as F

import config as cfg
from networks import Actor, Critic


class TD3:
    def __init__(self, n_obs, n_act):
        self.actor, self.critic = Actor(n_obs, n_act), Critic(n_obs, n_act)
        self.actor_t, self.critic_t = deepcopy(self.actor), deepcopy(self.critic)   # réseaux cibles (copies lentes)
        self.opt_a = torch.optim.Adam(self.actor.parameters(), lr=cfg.LR)
        self.opt_c = torch.optim.Adam(self.critic.parameters(), lr=cfg.LR)
        self.it = 0

    def act(self, s, noise=0.0):
        """Action de la politique + bruit gaussien d'exploration (noise=0 pour déployer)."""
        with torch.no_grad():
            a = self.actor(torch.as_tensor(s)).numpy()
        return np.clip(a + noise * np.random.randn(*a.shape), -1, 1)

    def update(self, batch):
        s, a, r, s2 = batch
        self.it += 1

        # Étape 1 — Cible de Bellman : y = r + γ · Q(s', π(s'))
        # Astuce n°1, « target policy smoothing » : on bruite l'action cible, ce qui lisse Q
        # et empêche l'acteur d'exploiter un pic isolé et irréaliste de Q.
        with torch.no_grad():
            eps = (torch.randn_like(a) * cfg.POLICY_NOISE).clamp(-cfg.NOISE_CLIP, cfg.NOISE_CLIP)
            a2 = (self.actor_t(s2) + eps).clamp(-1, 1)
            q1_t, q2_t = self.critic_t(s2, a2)
            # Astuce n°2, « Twin » : on garde le MINIMUM des deux critiques (contre la surestimation).
            # Pas de masque « fin d'épisode » : nos épisodes ne se terminent que par limite de durée.
            y = r + cfg.GAMMA * torch.min(q1_t, q2_t)

        # Étape 2 — Les deux critiques apprennent à prédire y (régression par moindres carrés).
        q1, q2 = self.critic(s, a)
        loss_c = F.mse_loss(q1, y) + F.mse_loss(q2, y)
        self.opt_c.zero_grad()
        loss_c.backward()
        self.opt_c.step()

        # Astuce n°3, « Delayed » : l'acteur et les cibles ne bougent qu'une fois sur POLICY_DELAY,
        # pour laisser les critiques se stabiliser avant de s'y fier.
        if self.it % cfg.POLICY_DELAY == 0:
            # Étape 3 — Acteur : on monte le gradient de Q1 par rapport à l'action (Q1 seul suffit).
            loss_a = -self.critic(s, self.actor(s))[0].mean()
            self.opt_a.zero_grad()
            loss_a.backward()
            self.opt_a.step()

            # Étape 4 — Réseaux cibles : moyenne glissante lente (τ = POLYAK) des réseaux en cours d'apprentissage.
            for net, target in ((self.actor, self.actor_t), (self.critic, self.critic_t)):
                for p, p_t in zip(net.parameters(), target.parameters()):
                    p_t.data.mul_(1 - cfg.POLYAK).add_(cfg.POLYAK * p.data)
