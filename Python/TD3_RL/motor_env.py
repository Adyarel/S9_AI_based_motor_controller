"""Environnement Gymnasium : moteur CC du 1er ordre en temps discret."""
import gymnasium as gym
import numpy as np
from gymnasium import spaces

import config as cfg

N_OBS = 7


class Features:
    """Vecteur d'observation [vf, dvf, ref, e, ∫e, de, u] partagé Simu / Réel."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.prev, self.vf, self.ie = None, 0.0, 0.0

    def __call__(self, v, ref, u):
        self.vf = v if self.prev is None else cfg.ALPHA_V * v + (1.0 - cfg.ALPHA_V) * self.vf
        e = ref - self.vf
        v0, e0 = self.prev or (self.vf, e)
        self.prev = (self.vf, e)
        if not ((u >= 0.99 and e > 0) or (u <= 0.01 and e < 0)):
            self.ie = float(np.clip(self.ie + cfg.KI_OBS * e * cfg.DN, -cfg.IE_MAX, cfg.IE_MAX))
        return np.array(
            [self.vf, (self.vf - v0) / cfg.DN, ref, e, self.ie, (e - e0) / cfg.DN, u],
            dtype=np.float32,
        )


class MotorEnv(gym.Env):
    def __init__(self, noise=cfg.NOISE, perturb=cfg.PERTURB, domain_rand=cfg.DOMAIN_RAND):
        self.noise, self.perturb, self.domain_rand = noise, perturb, domain_rand
        self.feat = Features()
        self.observation_space = spaces.Box(-np.inf, np.inf, (N_OBS,), np.float32)
        self.action_space = spaces.Box(-1.0, 1.0, (1,), np.float32)

    def _obs(self):
        v_mes = self.v + (self.np_random.normal(0, cfg.SIGMA) if self.noise else 0.0)
        return self.feat(v_mes, self.ref, self.u)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        if self.domain_rand:
            k_ep = cfg.K * self.np_random.uniform(0.8, 1.2)
            tau_ep = cfg.TAU * self.np_random.uniform(0.8, 1.2)
            self.u0 = float(np.clip(cfg.U0 + self.np_random.uniform(-0.04, 0.04), 0.0, 0.25))
            self.a = float(np.exp(-cfg.TS / tau_ep))
            self.b = float(k_ep * (1.0 - self.a))
        else:
            self.a, self.b, self.u0 = cfg.A, cfg.B, cfg.U0

        self.v = float(self.np_random.uniform(0, 0.8))
        self.u = float(np.clip(self.v / max(self.b / (1.0 - self.a), 0.2) + self.u0, 0.0, 1.0))
        self.d, self.t = 0.0, 0
        self.ref = float(self.np_random.uniform(0.1, 0.9))
        self.feat.reset()
        return self._obs(), {}

    def step(self, action):
        a = float(np.clip(action[0], -1, 1))
        if self.perturb and self.np_random.random() < cfg.P_PERTURB:
            self.d = float(self.np_random.uniform(0, cfg.D_MAX))
        u_eff = max(0.0, self.u - self.u0 - self.d)
        self.v = float(np.clip(self.a * self.v + self.b * u_eff, 0, 1))
        self.u = float(np.clip(self.u + a * cfg.DU_MAX, 0, 1))
        if self.np_random.random() < 1 / cfg.REF_HOLD:
            self.ref = float(self.np_random.uniform(0.1, 0.9))
        self.t += 1
        reward = -abs(self.ref - self.v) - cfg.W_DU * a**2
        return self._obs(), reward, False, self.t >= cfg.EP_STEPS, {}