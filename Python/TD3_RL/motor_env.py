"""Environnement Gymnasium : moteur CC du 1er ordre en temps discret."""
import gymnasium as gym
import numpy as np
from gymnasium import spaces

import config as cfg

N_OBS = 7


class Features:
    """Vecteur d'observation [v, dv, ref, e, ∫e, de, u].

    Partagé par la simulation ET le déploiement : l'agent voit exactement les mêmes entrées dans les deux cas."""

    def reset(self):
        self.prev, self.ie = None, 0.0

    def __call__(self, v, ref, u):
        e = ref - v
        v0, e0 = self.prev or (v, e)                      # premier appel : dérivées nulles
        self.prev = (v, e)
        self.ie = float(np.clip(self.ie + e * cfg.DN, -cfg.IE_MAX, cfg.IE_MAX))
        return np.array([v, (v - v0) / cfg.DN, ref, e, self.ie, (e - e0) / cfg.DN, u], dtype=np.float32)


class MotorEnv(gym.Env):
    """Action a ∈ [-1, 1] = variation de la commande : u(k+1) = clip(u(k) + a·DU_MAX, 0, 1).
    La limitation de variation du PWM est donc intégrée à l'environnement.
    La commande calculée à l'instant k n'agit qu'à la période suivante (retard d'un échantillon, comme sur l'Arduino)."""

    def __init__(self, noise=cfg.NOISE, perturb=cfg.PERTURB):
        self.noise, self.perturb, self.feat = noise, perturb, Features()
        self.observation_space = spaces.Box(-np.inf, np.inf, (N_OBS,), np.float32)
        self.action_space = spaces.Box(-1.0, 1.0, (1,), np.float32)

    def _obs(self):
        v_mes = self.v + (self.np_random.normal(0, cfg.SIGMA) if self.noise else 0.0)
        return self.feat(v_mes, self.ref, self.u)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self.v = self.np_random.uniform(0, 0.8)           # vitesse initiale aléatoire, en régime établi
        self.u, self.d, self.t = self.v / cfg.K, 0.0, 0
        self.ref = self.np_random.uniform(0.1, 0.9)
        self.feat.reset()
        return self._obs(), {}

    def step(self, action):
        a = float(np.clip(action[0], -1, 1))
        if self.perturb and self.np_random.random() < cfg.P_PERTURB:
            self.d = self.np_random.uniform(0, cfg.D_MAX)  # nouveau couple résistant
        self.v = float(np.clip(cfg.A * self.v + cfg.B * (self.u - self.d), 0, 1))  # dynamique avec la commande déjà appliquée
        self.u = float(np.clip(self.u + a * cfg.DU_MAX, 0, 1))                     # nouvelle commande, appliquée à la période suivante
        if self.np_random.random() < 1 / cfg.REF_HOLD:
            self.ref = self.np_random.uniform(0.1, 0.9)
        self.t += 1
        reward = -abs(self.ref - self.v) - cfg.W_DU * a**2  # suivre la consigne, sans à-coups
        return self._obs(), reward, False, self.t >= cfg.EP_STEPS, {}
