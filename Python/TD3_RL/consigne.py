"""Générateur de profils de consigne (multi-échelons aléatoires ou manuels).
Écrête automatiquement toute valeur dépassant LIMITES au lieu de bloquer l'exécution.
"""
import numpy as np

# ==============================================================================
# 1. LIMITES MAXIMALES À NE PAS DÉPASSER (Sécurité moteur & matériel)
# ==============================================================================
LIMITES = {
    "DUREE_MAX": 20.0,         # [s]   Durée max d'un essai continu
    "NB_ECHELONS_MAX": 30,     # [-]   Nombre max d'échelons par essai
    "PALIER_MIN": 0.25,        # [s]   Durée min d'un palier (~5 constantes de temps τ)
    "REF_MIN": 0.05,           # [-]   Consigne min (>= zone morte frottement sec)
    "REF_MAX": 0.95,           # [-]   Consigne max (marge avant saturation PWM = 1.0)
}

# ==============================================================================
# 2. CONFIGURATION UTILISATEUR (Modifiable librement)
# ==============================================================================
MODE = "aleatoire"             # "aleatoire" ou "manuel"

# --- Réglages si MODE == "aleatoire" ---
NB_ECHELONS = 10
DUREE_PALIER_MIN = 1.0         # [s]
DUREE_PALIER_MAX = 2.5         # [s]
NIVEAU_MIN = 0.15              # [-]
NIVEAU_MAX = 0.90              # [-]

# --- Réglages si MODE == "manuel" : liste de (duree_en_secondes, consigne_0_a_1) ---
SEQUENCE_MANUELLE = [
    (2.0, 0.20),
    (2.0, 0.50),
    (2.0, 0.85),
    (1.5, 0.40),
    (2.5, 0.90),
    (1.5, 0.30),
    (2.0, 0.65),
    (2.0, 0.80),
    (2.0, 0.25),
    (2.5, 0.55),
]


# ==============================================================================
# 3. ÉCRÊTAGE AUTOMATIQUE & CONSTRUCTION DU PROFIL (Ne pas modifier)
# ==============================================================================
def _appliquer_limites(paliers: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not paliers:
        paliers = [(LIMITES["PALIER_MIN"], LIMITES["REF_MIN"])]

    paliers_bornes = []
    duree_cumulee = 0.0

    for d, ref in paliers[: int(LIMITES["NB_ECHELONS_MAX"])]:
        d_ok = max(float(d), LIMITES["PALIER_MIN"])
        ref_ok = float(np.clip(ref, LIMITES["REF_MIN"], LIMITES["REF_MAX"]))

        reste = LIMITES["DUREE_MAX"] - duree_cumulee
        if reste < LIMITES["PALIER_MIN"]:
            break
        if d_ok > reste:
            d_ok = reste

        paliers_bornes.append((d_ok, ref_ok))
        duree_cumulee += d_ok

    return paliers_bornes


def generer_consigne(ts: float, seed=None) -> np.ndarray:
    """Construit le tableau des consignes échantillonnées à la période ts."""
    if MODE == "aleatoire":
        rng = np.random.default_rng(seed)
        nb = int(np.clip(NB_ECHELONS, 1, LIMITES["NB_ECHELONS_MAX"]))
        d_min = max(float(DUREE_PALIER_MIN), LIMITES["PALIER_MIN"])
        d_max = max(float(DUREE_PALIER_MAX), d_min)
        n_min = float(np.clip(NIVEAU_MIN, LIMITES["REF_MIN"], LIMITES["REF_MAX"]))
        n_max = float(np.clip(NIVEAU_MAX, n_min, LIMITES["REF_MAX"]))
        paliers = [(float(rng.uniform(d_min, d_max)), float(rng.uniform(n_min, n_max))) for _ in range(nb)]
    elif MODE == "manuel":
        paliers = SEQUENCE_MANUELLE
    else:
        raise ValueError(f"MODE inconnu : '{MODE}'. Choisir 'aleatoire' ou 'manuel'.")

    paliers = _appliquer_limites(paliers)
    blocs = [np.full(int(round(d / ts)), ref, dtype=np.float32) for d, ref in paliers]
    refs = np.concatenate(blocs)
    print(f"Profil '{MODE}' prêt : {len(paliers)} échelons | durée totale = {len(refs) * ts:.2f} s")
    return refs