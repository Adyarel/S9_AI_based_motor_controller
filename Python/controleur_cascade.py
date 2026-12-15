# ------------------------------------------------------------ #
# Description : Contrôleur cascade temps réel pour moteur CC.
#               - Bascule à chaud entre Option A (commande directe)
#                 et Option B (PID adaptatif Owayjan Kp, Ki, Kd).
#               - Borne de courant I_max configurable à tout moment.
#               - Inférence vectorisée < 0.2 ms adaptée au PC Python.
# ------------------------------------------------------------ #

import os
import joblib
import numpy as np


class ControleurCascade:
    def __init__(
        self,
        chemin_modele="modeles_ia/controleur_cascade_ia.joblib",
        mode="option_a",
        sous_modele_a=None,
        i_min_A=0.0,
        i_max_A=0.16,
        pwm_min=0.0,
        pwm_max=100.0,
        te=None,
    ):
        """
        Paramètres :
        - mode          : "option_a" (commande directe) ou "option_b" (PID adaptatif Owayjan)
        - sous_modele_a : "ridge", "poly2", "mlp" (None = meilleur modèle validé automatiquement)
        - i_min_A       : borne basse de courant (A) (0.0 pour pont unidirectionnel, -i_max_A si 4 quadrants)
        - i_max_A       : borne haute de sécurité du courant moteur (A), modifiable via set_limite_courant()
        """
        racine = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
        chemin_pkl = chemin_modele if os.path.isabs(chemin_modele) else os.path.join(racine, chemin_modele)

        self.bundle = joblib.load(chemin_pkl)
        self.meta = self.bundle["meta"]
        self.te = float(te if te is not None else self.meta["te"])

        self.alpha_w = float(np.exp(-self.te / self.meta["tau_int_vitesse_s"]))
        self.alpha_i = float(np.exp(-self.te / self.meta["tau_int_courant_s"]))

        self.i_min_A = float(i_min_A)
        self.i_max_A = float(i_max_A)
        self.pwm_min = float(pwm_min)
        self.pwm_max = float(pwm_max)

        self.mode = None
        self.sous_modele_a = sous_modele_a
        self.set_mode(mode, sous_modele_a)
        self.reset()

    def set_mode(self, mode, sous_modele_a=None):
        """Permet de basculer dynamiquement entre 'option_a' et 'option_b'."""
        mode_norm = mode.lower().strip()
        if mode_norm not in ("option_a", "option_b"):
            raise ValueError("Le mode doit être 'option_a' ou 'option_b'.")
        self.mode = mode_norm
        if sous_modele_a is not None:
            self.sous_modele_a = sous_modele_a

        if self.mode == "option_a":
            nom_ext = self.sous_modele_a or self.bundle["externe"]["meilleur_option_a"]
            nom_int = self.sous_modele_a or self.bundle["interne"]["meilleur_option_a"]
            self.mod_ext = self.bundle["externe"]["option_a"][nom_ext]["modele"]
            self.mod_int = self.bundle["interne"]["option_a"][nom_int]["modele"]
        else:
            self.mod_ext = self.bundle["externe"]["option_b"]["modele"]
            self.mod_int = self.bundle["interne"]["option_b"]["modele"]

    def set_limite_courant(self, i_max_A, i_min_A=None):
        """Modifie à chaud la saturation de courant I* de la boucle externe."""
        self.i_max_A = float(i_max_A)
        if i_min_A is not None:
            self.i_min_A = float(i_min_A)

    def reset(self):
        """Réinitialise les états internes (intégrateurs, dérivées, retards)."""
        self.ie_w = 0.0
        self.e_w_prev = 0.0
        self.w_prev = 0.0

        self.ie_i = 0.0
        self.e_i_prev = 0.0
        self.i_prev = 0.0
        self.pwm_prev = 0.0
        self.initialise = False
        self.derniers_gains = {}

    def step(self, w_consigne, w_mesure, i_mesure):
        """
        Calcule un pas d'échantillonnage de la cascade complète :
            (w_consigne, w_mesure, i_mesure) -> (pwm_pct, i_consigne_A)
        """
        if not self.initialise:
            self.w_prev = float(w_mesure)
            self.i_prev = float(i_mesure)
            self.e_w_prev = float(w_consigne - w_mesure)
            self.initialise = True

        # ============================================================== #
        # 1. BOUCLE EXTERNE : Vitesse -> Consigne de courant I*          #
        # ============================================================== #
        e_w = float(w_consigne - w_mesure)
        de_w = (e_w - self.e_w_prev) / self.te
        ie_w_cand = self.alpha_w * self.ie_w + e_w * self.te

        x_ext = np.array(
            [[e_w, ie_w_cand, de_w, w_mesure, self.w_prev, i_mesure, self.i_prev]],
            dtype=float,
        )

        if self.mode == "option_a":
            i_star_brut = float(self.mod_ext.predict(x_ext)[0])
        else:
            pid_ext = np.array([[e_w, ie_w_cand, de_w, i_mesure]], dtype=float)
            i_star_brut = float(self.mod_ext.predict(x_ext, pid_ext)[0])
            gains_w = self.mod_ext.predire_gains(x_ext)[0]
            self.derniers_gains["externe"] = tuple(float(g) for g in gains_w)

        # Saturation sur la borne de courant réglable + anti-windup conditionnel
        i_star = float(np.clip(i_star_brut, self.i_min_A, self.i_max_A))
        if (self.i_min_A < i_star_brut < self.i_max_A) or (
            i_star_brut >= self.i_max_A and e_w < 0
        ) or (i_star_brut <= self.i_min_A and e_w > 0):
            self.ie_w = ie_w_cand

        # ============================================================== #
        # 2. BOUCLE INTERNE : Courant I* -> Commande PWM (%)             #
        # ============================================================== #
        e_i = float(i_star - i_mesure)
        de_i = (e_i - self.e_i_prev) / self.te
        ie_i_cand = self.alpha_i * self.ie_i + e_i * self.te

        x_int = np.array(
            [[e_i, ie_i_cand, de_i, i_mesure, self.i_prev, w_mesure, self.pwm_prev]],
            dtype=float,
        )

        if self.mode == "option_a":
            pwm_brut = float(self.mod_int.predict(x_int)[0])
        else:
            pid_int = np.array([[e_i, ie_i_cand, de_i, self.pwm_prev]], dtype=float)
            pwm_brut = float(self.mod_int.predict(x_int, pid_int)[0])
            gains_i = self.mod_int.predire_gains(x_int)[0]
            self.derniers_gains["interne"] = tuple(float(g) for g in gains_i)

        # Saturation PWM + anti-windup conditionnel
        pwm_cmd = float(np.clip(pwm_brut, self.pwm_min, self.pwm_max))
        if (self.pwm_min < pwm_brut < self.pwm_max) or (
            pwm_brut >= self.pwm_max and e_i < 0
        ) or (pwm_brut <= self.pwm_min and e_i > 0):
            self.ie_i = ie_i_cand

        # Mise à jour des mémoires pour l'instant suivant
        self.e_w_prev = e_w
        self.w_prev = float(w_mesure)
        self.e_i_prev = e_i
        self.i_prev = float(i_mesure)
        self.pwm_prev = pwm_cmd

        return pwm_cmd, i_star