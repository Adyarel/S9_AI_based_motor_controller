"""Identification automatique de V_MAX, K, TAU et U0 sur échelons en boucle ouverte.
Usage :
    python calibrate.py COM3          # calibre et écrit motor_params.json + calibration.png
    python calibrate.py COM3 --auto   # calibre, entraîne (train.py) puis déploie (deploy.py)
"""
import json
import struct
import subprocess
import sys
import time

import matplotlib.pyplot as plt
import numpy as np
import serial

import config as cfg

PORT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "COM4"
AUTO_CHAIN = "--auto" in sys.argv

# Séquence d'échelons PWM (durée_s, commande_u) : finit à 1.0 pour mesurer la pleine échelle V_MAX
STEPS_SEQ = [(0.4, 0.0), (1.2, 0.40), (1.2, 0.70), (1.2, 1.00), (1.2, 0.50)]


def acquerir_echelons(port: str):
    u_cmd, raw_mes = [], []
    with serial.Serial(port, 115200, timeout=1) as ser:
        time.sleep(2.5)
        ser.reset_input_buffer()
        ser.write(b"G")
        try:
            for duree, u in STEPS_SEQ:
                for _ in range(int(round(duree / cfg.TS))):
                    buf = ser.read(2)
                    if len(buf) < 2:
                        raise TimeoutError("Perte de communication série avec l'Arduino.")
                    (raw,) = struct.unpack("<H", buf)
                    ser.write(struct.pack("<H", round(u * 65535)))
                    u_cmd.append(u)
                    raw_mes.append(raw)
        finally:
            ser.write(struct.pack("<H", 0))
    return np.arange(len(u_cmd)) * cfg.TS, np.array(u_cmd), np.array(raw_mes, dtype=float)


def simuler_1er_ordre(u: np.ndarray, k_gain: float, tau: float, u0: float) -> np.ndarray:
    a = np.exp(-cfg.TS / tau)
    b = k_gain * (1.0 - a)
    v = np.zeros_like(u)
    for k in range(len(u) - 1):
        v[k + 1] = np.clip(a * v[k] + b * max(0.0, u[k] - u0), 0.0, 1.2)
    return v


def identifier(u: np.ndarray, raw: np.ndarray):
    # 1) Pleine échelle V_MAX : moyenne des 40 derniers échantillons du palier u = 1.0
    idx_max = np.where(u >= 0.99)[0]
    v_max = int(round(np.mean(raw[idx_max[-40:]])))
    v = raw / v_max

    # 2) Recherche par grille sur (tau, u0) + moindres carrés analytiques exacts pour K
    best = (np.inf, 1.0, 0.05, 0.0)
    for tau in np.geomspace(0.008, 0.500, 80):
        a = np.exp(-cfg.TS / tau)
        for u0 in np.linspace(0.0, 0.25, 26):
            # Régression linéaire : v[k+1] - a*v[k] = K * (1 - a) * max(0, u[k] - u0)
            y = v[1:] - a * v[:-1]
            x = (1.0 - a) * np.maximum(0.0, u[:-1] - u0)
            denom = float(np.dot(x, x))
            if denom < 1e-9:
                continue
            k_est = float(np.clip(np.dot(x, y) / denom, 0.2, 3.0))
            v_hat = simuler_1er_ordre(u, k_est, tau, u0)
            rmse = float(np.sqrt(np.mean((v - v_hat) ** 2)))
            if rmse < best[0]:
                best = (rmse, k_est, float(tau), float(u0))

    return v_max, best[1], best[2], best[3], best[0]


def main():
    print(f"Acquisition des échelons sur {PORT}...")
    t, u, raw = acquerir_echelons(PORT)
    v_max, k_est, tau_est, u0_est, rmse = identifier(u, raw)

    params = {"V_MAX": v_max, "K": round(k_est, 4), "TAU": round(tau_est, 5), "U0": round(u0_est, 4)}
    with open("motor_params.json", "w", encoding="utf-8") as f:
        json.dump(params, f, indent=2)

    print(f"Paramètres identifiés (RMSE = {rmse:.4f}) : {params}")

    # Tracé de validation modèle vs mesure réelle
    v_hat = simuler_1er_ordre(u, k_est, tau_est, u0_est)
    fig, ax = plt.subplots(2, 1, sharex=True, figsize=(9, 6))
    ax[0].plot(t, raw / v_max, label="vitesse mesurée (normalisée)")
    ax[0].plot(t, v_hat, "--", lw=2, label=f"modèle 1er ordre (K={k_est:.2f}, τ={tau_est*1000:.1f} ms, u0={u0_est:.2f})")
    ax[0].set(ylabel="vitesse", title=f"Calibration moteur — V_MAX = {v_max} ADC (RMSE = {rmse:.3f})")
    ax[0].legend()
    ax[0].grid(alpha=0.3)
    ax[1].plot(t, u, color="tab:green")
    ax[1].set(ylabel="commande PWM", xlabel="temps [s]")
    ax[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig("calibration.png", dpi=150)

    if AUTO_CHAIN:
        subprocess.run([sys.executable, "train.py"], check=True)
        subprocess.run([sys.executable, "deploy.py", PORT], check=True)


if __name__ == "__main__":
    main()