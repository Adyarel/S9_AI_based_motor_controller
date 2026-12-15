# ------------------------------------------------------------ #
# Description : Contrôleur temps réel en cascade (Vitesse ->
#               Courant -> PWM) supportant le mode 100% supervisé
#               et le mode hybride (PI cascade + Feedforward IA).
# ------------------------------------------------------------ #

from collections import deque
import os
import joblib
import numpy as np

DOSSIER_SCRIPT = (
    os.path.dirname(os.path.abspath(__file__))
    if "__file__" in globals()
    else os.getcwd()
)


class CorrecteurPI:
    """Correcteur PI discret avec anti-windup (utilisé en mode hybride)."""

    def __init__(self, kp, ki, out_min, out_max):
        self.kp = kp
        self.ki = ki
        self.out_min = out_min
        self.out_max = out_max
        self.integrale = 0.0

    def reset(self):
        self.integrale = 0.0

    def calculer(self, erreur, dt):
        p = self.kp * erreur
        self.integrale += self.ki * erreur * dt
        self.integrale = float(np.clip(self.integrale, self.out_min, self.out_max))
        sortie = p + self.integrale
        return float(np.clip(sortie, self.out_min, self.out_max))


class ControleurCascadeMoteur:
    """
    Contrôleur en cascade prêt pour l'exécution temps réel sous Python.
    - mode="supervise" : commande 100% apprentissage supervisé
    - mode="hybride"   : commande supervisée (Feedforward) + PI en cascade (résiduel)
    """

    def __init__(
        self,
        chemin_modele="modele_cascade_moteur.joblib",
        mode="supervise",
        te=0.0011985,
        i_max=0.25,
        gains_pi_vitesse=(0.03, 0.4),
        gains_pi_courant=(120.0, 1800.0),
    ):
        if mode not in ("supervise", "hybride"):
            raise ValueError("Le mode doit être 'supervise' ou 'hybride'.")

        chemin_abs = (
            chemin_modele
            if os.path.isabs(chemin_modele)
            else os.path.join(DOSSIER_SCRIPT, chemin_modele)
        )
        bundle = joblib.load(chemin_abs)

        self.modele_vitesse = bundle["modele_vitesse"]
        self.modele_courant = bundle["modele_courant"]
        self.mode = mode
        self.te = te
        self.i_max = min(i_max, bundle.get("i_max_securite", i_max))

        # Correcteurs PI prêts pour le basculement en mode hybride
        self.pi_vitesse = CorrecteurPI(*gains_pi_vitesse, out_min=-self.i_max, out_max=self.i_max)
        self.pi_courant = CorrecteurPI(*gains_pi_courant, out_min=-100.0, out_max=100.0)

        # Mémoires glissantes des états passés
        self.hist_w = deque([0.0, 0.0, 0.0], maxlen=3)
        self.hist_i = deque([0.0, 0.0], maxlen=2)

    def reset(self, w_init=0.0, i_init=0.0):
        """Réinitialise les états passés et les intégrateurs avant un nouvel essai."""
        self.hist_w = deque([w_init, w_init, w_init], maxlen=3)
        self.hist_i = deque([i_init, i_init], maxlen=2)
        self.pi_vitesse.reset()
        self.pi_courant.reset()

    def pas_de_calcul(self, omega_ref, omega_mes, i_mes, dt=None):
        """
        Calcule la consigne de courant I_ref et le rapport cyclique PWM (%)
        à partir de la consigne de vitesse et des capteurs à l'instant t.

        Retourne : (pwm_pct, i_ref)
        """
        dt = self.te if dt is None else dt

        # Mise à jour des historiques : hist[-1] = t, hist[-2] = t-1, hist[-3] = t-2
        self.hist_w.append(float(omega_mes))
        self.hist_i.append(float(i_mes))

        w_t, w_t1, w_t2 = self.hist_w[-1], self.hist_w[-2], self.hist_w[-3]
        i_t, i_t1 = self.hist_i[-1], self.hist_i[-2]

        # 1. BOUCLE EXTERNE : Vitesse -> Consigne de courant I_ref
        X_vit = np.array([[omega_ref, w_t, w_t1, w_t2, i_t, i_t1]], dtype=float)
        i_ref_ia = float(self.modele_vitesse.predict(X_vit)[0])

        if self.mode == "hybride":
            err_w = omega_ref - w_t
            i_ref_pi = self.pi_vitesse.calculer(err_w, dt)
            i_ref = i_ref_ia + i_ref_pi
        else:
            i_ref = i_ref_ia

        # Saturation de sécurité sur le courant admissible par le moteur
        i_ref = float(np.clip(i_ref, 0.0, self.i_max))

        # 2. BOUCLE INTERNE : Courant -> Rapport cyclique PWM (%)
        X_cur = np.array([[i_ref, i_t, i_t1, w_t, w_t1]], dtype=float)
        pwm_ia = float(self.modele_courant.predict(X_cur)[0])

        if self.mode == "hybride":
            err_i = i_ref - i_t
            pwm_pi = self.pi_courant.calculer(err_i, dt)
            pwm_cmd = pwm_ia + pwm_pi
        else:
            pwm_cmd = pwm_ia

        pwm_cmd = float(np.clip(pwm_cmd, 0.0, 100.0))
        return pwm_cmd, i_ref