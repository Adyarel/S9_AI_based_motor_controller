import copy
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from config import Config


def _mlp(in_dim: int, hidden: int, out_dim: int, out_act=None) -> nn.Sequential:
    layers = [nn.Linear(in_dim, hidden), nn.ReLU(), nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, out_dim)]
    if out_act:
        layers.append(out_act)
    return nn.Sequential(*layers)


class Actor(nn.Module):
    def __init__(self, cfg: Config):
        super().__init__()
        self.net = _mlp(cfg.state_dim, cfg.hidden_dim, cfg.action_dim, nn.Tanh())

    def forward(self, s: torch.Tensor) -> torch.Tensor:
        return self.net(s)


class TwinCritic(nn.Module):
    def __init__(self, cfg: Config):
        super().__init__()
        in_d = cfg.state_dim + cfg.action_dim
        self.q1 = _mlp(in_d, cfg.hidden_dim, 1)
        self.q2 = _mlp(in_d, cfg.hidden_dim, 1)

    def forward(self, s: torch.Tensor, a: torch.Tensor):
        sa = torch.cat([s, a], dim=-1)
        return self.q1(sa), self.q2(sa)


class ReplayBuffer:
    def __init__(self, state_dim: int, action_dim: int, max_size: int):
        self.max_size, self.ptr, self.size = max_size, 0, 0
        self.s = np.zeros((max_size, state_dim), dtype=np.float32)
        self.a = np.zeros((max_size, action_dim), dtype=np.float32)
        self.r = np.zeros((max_size, 1), dtype=np.float32)
        self.s2 = np.zeros((max_size, state_dim), dtype=np.float32)
        self.d = np.zeros((max_size, 1), dtype=np.float32)

    def add(self, s, a, r, s2, done):
        self.s[self.ptr], self.a[self.ptr], self.r[self.ptr] = s, a, r
        self.s2[self.ptr], self.d[self.ptr] = s2, float(done)
        self.ptr = (self.ptr + 1) % self.max_size
        self.size = min(self.size + 1, self.max_size)

    def sample(self, batch_size: int):
        idx = np.random.randint(0, self.size, size=batch_size)
        return tuple(torch.as_tensor(arr[idx]) for arr in (self.s, self.a, self.r, self.s2, self.d))


class TD3Agent:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.actor = Actor(cfg)
        self.actor_targ = copy.deepcopy(self.actor)
        self.critic = TwinCritic(cfg)
        self.critic_targ = copy.deepcopy(self.critic)
        self.opt_a = torch.optim.Adam(self.actor.parameters(), lr=cfg.lr)
        self.opt_c = torch.optim.Adam(self.critic.parameters(), lr=cfg.lr)
        self.total_it = 0

    @torch.no_grad()
    def select_action(self, state: np.ndarray, noise: float = 0.0) -> np.ndarray:
        a = self.actor(torch.as_tensor(state).unsqueeze(0)).squeeze(0).numpy()
        if noise > 0.0:
            a = a + np.random.normal(0.0, noise, size=a.shape)
        return np.clip(a, -1.0, 1.0).astype(np.float32)

    def train_step(self, buf: ReplayBuffer):
        if buf.size < self.cfg.batch_size:
            return
        self.total_it += 1
        s, a, r, s2, d = buf.sample(self.cfg.batch_size)

        with torch.no_grad():
            noise = (torch.randn_like(a) * self.cfg.policy_noise).clamp(-self.cfg.noise_clip, self.cfg.noise_clip)
            a2 = (self.actor_targ(s2) + noise).clamp(-1.0, 1.0)
            q1_t, q2_t = self.critic_targ(s2, a2)
            y = r + self.cfg.gamma * (1.0 - d) * torch.min(q1_t, q2_t)

        q1, q2 = self.critic(s, a)
        loss_c = F.mse_loss(q1, y) + F.mse_loss(q2, y)
        self.opt_c.zero_grad()
        loss_c.backward()
        self.opt_c.step()

        if self.total_it % self.cfg.policy_delay == 0:
            loss_a = -self.critic.q1(torch.cat([s, self.actor(s)], dim=-1)).mean()
            self.opt_a.zero_grad()
            loss_a.backward()
            self.opt_a.step()

            for net, targ in ((self.actor, self.actor_targ), (self.critic, self.critic_targ)):
                for p, pt in zip(net.parameters(), targ.parameters()):
                    pt.data.mul_(1.0 - self.cfg.polyak).add_(p.data, alpha=self.cfg.polyak)