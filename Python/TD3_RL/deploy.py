"""Déploiement (option A) : le PC exécute l'acteur appris et pilote l'Arduino par liaison série.
Usage : python deploy.py COM4        (la mesure est enregistrée dans mesure.csv)"""
import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import struct
import sys
import time

import numpy as np
import serial
import torch

import config as cfg
from motor_env import Features, N_OBS
from networks import Actor

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM4"
DUREE = 10.0                                              # durée de l'essai [s]


def consigne(t):
    """Profil de test : échelons de 2 s."""
    return [0.3, 0.7, 0.5, 0.9][int(t // 2) % 4]


actor = Actor(N_OBS, 1)
actor.load_state_dict(torch.load("actor.pt", map_location="cpu"))
actor.eval()
feat, u, log = Features(), 0.0, []

with serial.Serial(PORT, 115200, timeout=1) as ser:
    time.sleep(2.5)                                       # l'ouverture du port réinitialise la carte
    ser.reset_input_buffer()
    ser.write(b"G")                                       # l'Arduino commence à cadencer la boucle
    try:
        for k in range(int(DUREE / cfg.TS)):
            raw_bytes = ser.read(2)
            if len(raw_bytes) < 2:
                print(f"Timeout série à l'itération {k}, arrêt sécurisé.")
                break
            (raw,) = struct.unpack("<H", raw_bytes)       # vitesse brute mesurée par l'Arduino
            v, ref = min(raw / cfg.V_MAX, 1.0), consigne(k * cfg.TS)
            with torch.no_grad():
                a = actor(torch.as_tensor(feat(v, ref, u))).item()
            u = float(np.clip(u + a * cfg.DU_MAX, 0, 1))  # même règle d'intégration que dans l'environnement
            ser.write(struct.pack("<H", round(u * 65535)))
            log.append((k * cfg.TS, ref, v, u))
    finally:
        ser.write(struct.pack("<H", 0))                   # moteur coupé
        np.savetxt("mesure.csv", log, delimiter=",", header="t,ref,v,u", comments="")