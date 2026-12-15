import math
import numpy as np
import gymnasium as gym
from gymnasium import spaces
from config import Config


class ControllerState:
    """Calcule le vecteur d'état (7D) et applique le bridage PWM (partagé Simu/Réel)."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.v_prev = 0.0
        self.e_prev = 0.0
        self.e_int = 0.0
        self.u_prev = 0.0

    def build_obs(self, v: float, ref: float) -> np.ndarray:
        err = ref - v
        self.e_int = np.clip(self.e_int + err * self.cfg.ts, -self.cfg.vmes_max, self.cfg.vmes_max)
        obs = np.array([
            v / self.cfg.vmes_max,
            (v - self.v_prev) / self.cfg.vmes_max,
            ref / self.cfg.vmes_max,
            err / self.cfg.vmes_max,
            self.e_int / self.cfg.vmes_max,
            (err - self.e_prev) / self.cfg.vmes_max,
            self.u_prev / self.cfg.pwm_top,
        ], dtype=np.float32)
        self.v_prev, self.e_prev = v, err
        return obs

    def action_to_pwm(self, action: float) -> float:
        u_target = 0.5 * (float(np.clip(action, -1.0, 1.0)) + 1.0) * self.cfg.pwm_top
        u = np.clip(u_target, self.u_prev - self.cfg.delta_pwm_max, self.u_prev + self.cfg.delta_pwm_max)
        self.u_prev = float(np.clip(u, 0.0, self.cfg.pwm_top))
        return self.u_prev


class DCMotorEnv(gym.Env):
    """Modèle discret exact du 1er ordre : v[k+1] = a*v[k] + b*(u[k] - d[k])."""

    def __init__(self, cfg: Config = Config(), max_steps: int = 400):
        super().__init__()
        self.cfg = cfg
        self.max_steps = max_steps
        self.ctrl = ControllerState(cfg)
        self.action_space = spaces.Box(-1.0, 1.0, shape=(1,), dtype=np.float32)
        self.observation_space = spaces.Box(-np.inf, np.inf, shape=(cfg.state_dim,), dtype=np.float32)
        self._update_discrete_model()

    def _update_discrete_model(self):
        self.a = math.exp(-self.cfg.ts / self.cfg.tau)
        self.b = self.cfg.K * (1.0 - self.a)

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        self._update_discrete_model()
        self.ctrl.reset()
        self.step_count = 0
        self.v_true = 0.0
        self.ref = float(self.np_random.uniform(0.15, 0.85) * self.cfg.vmes_max)
        self.disturbance = 0.0
        return self.ctrl.build_obs(0.0, self.ref), {}

    def step(self, action):
        self.step_count += 1
        if self.step_count % 100 == 0:
            self.ref = float(self.np_random.uniform(0.1, 0.9) * self.cfg.vmes_max)
        if self.cfg.use_disturbance and self.step_count == 200:
            self.disturbance = float(self.np_random.uniform(-1.0, 1.0) * self.cfg.disturbance_max)

        u_prev = self.ctrl.u_prev
        u = self.ctrl.action_to_pwm(action[0])

        self.v_true = max(0.0, self.a * self.v_true + self.b * max(0.0, u - self.disturbance))
        noise = self.np_random.normal(0.0, self.cfg.noise_std) if self.cfg.use_noise else 0.0
        v_mes = float(np.clip(self.v_true + noise, 0.0, self.cfg.vmes_max))

        obs = self.ctrl.build_obs(v_mes, self.ref)
        err_norm = abs(self.ref - self.v_true) / self.cfg.vmes_max
        du_norm = abs(u - u_prev) / self.cfg.pwm_top
        reward = -(err_norm + 0.2 * (err_norm ** 2) + 0.05 * du_norm)

        return obs, float(reward), False, self.step_count >= self.max_steps, {}