"""Paramètres uniques du projet : charge automatiquement motor_params.json s'il existe."""
import json
from pathlib import Path
import numpy as np

# --- Moteur (écrasé automatiquement par calibrate.py si motor_params.json existe) ---
K, TAU, U0 = 1.0, 0.053, 0.0
V_MAX = 590
TS = 0.010
DU_MAX = 0.05

_pfile = Path("motor_params.json")
if _pfile.exists():
    _p = json.loads(_pfile.read_text(encoding="utf-8"))
    K, TAU, U0, V_MAX = _p["K"], _p["TAU"], _p.get("U0", 0.0), _p["V_MAX"]

# --- Bruit et perturbations ---
NOISE, PERTURB = True, True
SIGMA = 0.004
D_MAX, P_PERTURB = 0.15, 1 / 250

# --- Tâche & Prétraitement ---
EP_STEPS = 500
REF_HOLD = 150
W_DU = 0.03
IE_MAX = 1.5
ALPHA_V = 0.65
KI_OBS = 1.0

# --- Grandeurs dérivées ---
A = np.exp(-TS / TAU)
B = K * (1 - A)
DN = TS / TAU

# --- TD3 ---
HIDDEN_ACTOR, HIDDEN_CRITIC = 32, 64
GAMMA = 0.99
LR = 1e-4
POLYAK = 0.005
POLICY_NOISE, NOISE_CLIP = 0.15, 0.3
POLICY_DELAY = 2
EXPLO_NOISE = 0.12
BATCH, BUFFER = 128, 100_000
STEPS, WARMUP, EVAL_EVERY = 60_000, 2_000, 5_000