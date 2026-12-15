"""Mémoire d'expériences : TD3 apprend sur des transitions (s, a, r, s') tirées au hasard dans le passé."""
import numpy as np
import torch

import config as cfg


class ReplayBuffer:
    def __init__(self, n_obs, n_act, size=cfg.BUFFER):
        self.data = [np.zeros((size, k), np.float32) for k in (n_obs, n_act, 1, n_obs)]  # s, a, r, s'
        self.size, self.i, self.n = size, 0, 0

    def add(self, *transition):
        for table, x in zip(self.data, transition):
            table[self.i] = x
        self.i, self.n = (self.i + 1) % self.size, min(self.n + 1, self.size)   # tampon circulaire

    def sample(self, batch):
        idx = np.random.randint(0, self.n, batch)
        return [torch.as_tensor(table[idx]) for table in self.data]
