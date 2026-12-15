"""Paramètres uniques du projet : tout se règle ici.
(Le sketch Arduino a ses propres constantes TN_H et TS_US, voir motor_control.ino.)"""
import numpy as np

# --- Moteur : G(s) = K / (1 + TAU·s), grandeurs normalisées (vitesse et commande dans [0, 1]) ---
K, TAU = 1.14, 0.053        # gain statique (sans unité) et constante de temps [s]
TS = 0.010                  # période d'échantillonnage [s]  -> doit être égale à TS_US du sketch
V_MAX = 799                 # mesure Arduino correspondant à une vitesse normalisée de 1.0
DU_MAX = 0.05               # variation max de la commande par période (5 % du PWM)

# --- Bruit et perturbations (désactivables : MotorEnv(noise=False, perturb=False)) ---
NOISE, PERTURB = True, True
SIGMA = 0.005               # écart-type du bruit de mesure (normalisé)
D_MAX, P_PERTURB = 0.2, 1 / 200   # couple résistant max (en équivalent commande), proba de changement par pas

# --- Tâche ---
EP_STEPS = 500              # durée d'un épisode : 500 pas = 5 s
REF_HOLD = 150              # durée moyenne d'une consigne [pas]
W_DU = 0.01                 # pénalité sur les variations de commande (évite les oscillations)
IE_MAX = 2.0                # saturation de l'erreur intégrale (anti-windup)

# --- Grandeurs dérivées (ne pas modifier) ---
A = np.exp(-TS / TAU)       # discrétisation exacte du 1er ordre (bloqueur d'ordre 0)
B = K * (1 - A)
DN = TS / TAU               # pas exprimé en constantes de temps : met dérivées et intégrale à l'échelle ~1

# --- TD3 ---
HIDDEN_ACTOR, HIDDEN_CRITIC = 16, 64   # acteur petit (il sera embarquable), critiques plus gros
GAMMA = 0.99                # facteur d'actualisation
LR = 3e-4                   # pas d'apprentissage (Adam) : plus petit = apprentissage plus stable
POLYAK = 0.005              # vitesse de recopie vers les réseaux cibles
POLICY_NOISE, NOISE_CLIP = 0.2, 0.5   # lissage de la cible (« target policy smoothing »)
POLICY_DELAY = 2            # l'acteur est mis à jour 1 fois sur 2 (« Delayed »)
EXPLO_NOISE = 0.2           # bruit d'exploration ajouté à l'action pendant l'entraînement
BATCH, BUFFER = 128, 100_000
STEPS, WARMUP, EVAL_EVERY = 50_000, 2_000, 5_000