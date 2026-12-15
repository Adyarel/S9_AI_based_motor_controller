"""Déploiement (option A) : exécute le profil défini dans consigne.py sur le moteur réel.
Usage :
    python deploy.py COM3        # profil défini dans consigne.py
    python deploy.py COM3 42     # graine fixe = 42 (si MODE == 'aleatoire')
"""
import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import struct
import sys
import time

import numpy as np
import serial
import torch

import config as cfg
from consigne import generer_consigne
from motor_env import Features, N_OBS
from networks import Actor

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM3"
SEED = int(sys.argv[2]) if len(sys.argv) > 2 else None

actor = Actor(N_OBS, 1)
actor.load_state_dict(torch.load("actor.pt", map_location="cpu"))
actor.eval()

refs = generer_consigne(cfg.TS, seed=SEED)
feat, u, log = Features(), 0.0, []

with serial.Serial(PORT, 115200, timeout=1) as ser:
    time.sleep(2.5)                                       # attente réinitialisation Arduino
    ser.reset_input_buffer()
    ser.write(b"G")                                       # démarrage de la boucle matérielle
    try:
        for k, ref in enumerate(refs):
            raw_bytes = ser.read(2)
            if len(raw_bytes) < 2:
                print(f"Timeout série à l'itération {k}, arrêt sécurisé.")
                break
            (raw,) = struct.unpack("<H", raw_bytes)
            v = min(raw / cfg.V_MAX, 1.0)
            with torch.no_grad():
                a = actor(torch.as_tensor(feat(v, float(ref), u))).item()
            u = float(np.clip(u + a * cfg.DU_MAX, 0, 1))
            ser.write(struct.pack("<H", round(u * 65535)))
            log.append((k * cfg.TS, float(ref), v, u))
    finally:
        ser.write(struct.pack("<H", 0))                   # coupure moteur garantie
        np.savetxt("mesure.csv", log, delimiter=",", header="t,ref,v,u", comments="")