# ------------------------------------------------------------ #
# Description : Entraînement des deux boucles de la cascade :
#               - Option A : régression directe (Ridge, Poly2, MLP)
#               - Option B : PID adaptatif à gains positifs
#                            [Kp(X), Ki(X), Kd(X)] inspiré de
#                            Michel Owayjan (TD3 / Adaptive PID).
# ------------------------------------------------------------ #

import os
import joblib
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler


def _softplus(z):
    z_clip = np.clip(z, -20.0, 20.0)
    return np.log1p(np.exp(z_clip))


def _sigmoid(z):
    z_clip = np.clip(z, -20.0, 20.0)
    return 1.0 / (1.0 + np.exp(-z_clip))


class ModelePIDAdaptatif:
    """
    Option B (inspirée des travaux de Michel Owayjan) :
    Prédit 3 gains adaptatifs positifs [Kp(X), Ki(X), Kd(X)] à partir
    de l'état normalisé X, puis calcule :
        u_hat = u_base + Kp(X)*e + Ki(X)*Ie + Kd(X)*de
    """

    def __init__(self, n_hidden=24, lr=0.005, epochs=180, batch_size=512, l2=1e-4, seed=42):
        self.n_hidden = n_hidden
        self.lr = lr
        self.epochs = epochs
        self.batch_size = batch_size
        self.l2 = l2
        self.seed = seed
        self.mean_ = None
        self.scale_ = None
        self.W1 = None
        self.b1 = None
        self.W2 = None
        self.b2 = None

    def _normaliser(self, X):
        return (X - self.mean_) / self.scale_

    def predire_gains(self, X):
        """Retourne un tableau (N, 3) contenant [Kp, Ki, Kd] > 0."""
        Xn = self._normaliser(X)
        h = np.tanh(Xn @ self.W1 + self.b1)
        gains = _softplus(h @ self.W2 + self.b2)
        return gains

    def predict(self, X, pid_terms):
        """
        pid_terms : colonnes [e, Ie, de, u_base]
        """
        gains = self.predire_gains(X)
        e, ie, de, u_base = pid_terms[:, 0], pid_terms[:, 1], pid_terms[:, 2], pid_terms[:, 3]
        return u_base + gains[:, 0] * e + gains[:, 1] * ie + gains[:, 2] * de

    def fit(self, X, pid_terms, y):
        rng = np.random.default_rng(self.seed)
        self.mean_ = X.mean(axis=0)
        self.scale_ = np.where(X.std(axis=0) < 1e-8, 1.0, X.std(axis=0))
        Xn = self._normaliser(X)

        n_samples, n_features = Xn.shape
        self.W1 = rng.normal(0.0, 0.15 / np.sqrt(n_features), size=(n_features, self.n_hidden))
        self.b1 = np.zeros(self.n_hidden)
        self.W2 = rng.normal(0.0, 0.05, size=(self.n_hidden, 3))
        self.b2 = np.array([-1.5, -1.5, -2.5])  # démarre avec de petits gains positifs

        # États Adam
        params = [self.W1, self.b1, self.W2, self.b2]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]
        t_step = 0

        e = pid_terms[:, 0]
        ie = pid_terms[:, 1]
        de = pid_terms[:, 2]
        u_base = pid_terms[:, 3]
        P_mat = np.column_stack([e, ie, de])

        for _ in range(self.epochs):
            perm = rng.permutation(n_samples)
            for start in range(0, n_samples, self.batch_size):
                idx = perm[start : start + self.batch_size]
                xb = Xn[idx]
                pb = P_mat[idx]
                ub = u_base[idx]
                yb = y[idx]
                bs = len(idx)

                # Passe avant
                z1 = xb @ self.W1 + self.b1
                h = np.tanh(z1)
                z2 = h @ self.W2 + self.b2
                gains = _softplus(z2)
                y_hat = ub + np.sum(gains * pb, axis=1)

                # Gradient MSE
                err = (y_hat - yb) * (2.0 / bs)
                d_gains = err[:, None] * pb
                d_z2 = d_gains * _sigmoid(z2)

                dW2 = h.T @ d_z2 + self.l2 * self.W2
                db2 = np.sum(d_z2, axis=0)
                dh = d_z2 @ self.W2.T
                dz1 = dh * (1.0 - h ** 2)
                dW1 = xb.T @ dz1 + self.l2 * self.W1
                db1 = np.sum(dz1, axis=0)

                grads = [dW1, db1, dW2, db2]
                t_step += 1
                for i_p, (p, g) in enumerate(zip(params, grads)):
                    m[i_p] = 0.9 * m[i_p] + 0.1 * g
                    v[i_p] = 0.999 * v[i_p] + 0.001 * (g ** 2)
                    m_hat = m[i_p] / (1.0 - 0.9 ** t_step)
                    v_hat = v[i_p] / (1.0 - 0.999 ** t_step)
                    p -= self.lr * m_hat / (np.sqrt(v_hat) + 1e-8)

        return self


def _evaluer(y_vrai, y_pred):
    rmse = float(np.sqrt(mean_squared_error(y_vrai, y_pred)))
    mae = float(mean_absolute_error(y_vrai, y_pred))
    r2 = float(r2_score(y_vrai, y_pred))
    return {"rmse": rmse, "mae": mae, "r2": r2}


def _entrainer_une_boucle(nom_boucle, X_tr, PID_tr, y_tr, X_va, PID_va, y_va):
    """Entraîne les candidats Option A et Option B pour une boucle donnée."""
    print(f"\n--- Entraînement {nom_boucle} ---")
    candidats_opt_a = {
        "ridge": Pipeline([
            ("scaler", StandardScaler()),
            ("reg", Ridge(alpha=1.0)),
        ]),
        "poly2": Pipeline([
            ("scaler", StandardScaler()),
            ("poly", PolynomialFeatures(degree=2, include_bias=False)),
            ("reg", Ridge(alpha=5.0)),
        ]),
        "mlp": Pipeline([
            ("scaler", StandardScaler()),
            ("reg", MLPRegressor(
                hidden_layer_sizes=(32, 16),
                activation="tanh",
                max_iter=150,
                early_stopping=True,
                random_state=42,
            )),
        ]),
    }

    resultats_a = {}
    meilleur_nom = None
    meilleur_rmse = float("inf")

    for nom, modele in candidats_opt_a.items():
        modele.fit(X_tr, y_tr)
        pred = modele.predict(X_va)
        scores = _evaluer(y_va, pred)
        resultats_a[nom] = {"modele": modele, "scores": scores}
        print(f"  [Option A - {nom:<5}] RMSE={scores['rmse']:.5f} | MAE={scores['mae']:.5f} | R2={scores['r2']:.4f}")
        if scores["rmse"] < meilleur_rmse:
            meilleur_rmse = scores["rmse"]
            meilleur_nom = nom

    # Option B : PID adaptatif Owayjan
    modele_pid = ModelePIDAdaptatif(n_hidden=24, lr=0.005, epochs=180, seed=42)
    modele_pid.fit(X_tr, PID_tr, y_tr)
    pred_b = modele_pid.predict(X_va, PID_va)
    scores_b = _evaluer(y_va, pred_b)
    gains_moy = modele_pid.predire_gains(X_va).mean(axis=0)
    print(
        f"  [Option B - PID  ] RMSE={scores_b['rmse']:.5f} | MAE={scores_b['mae']:.5f} | "
        f"R2={scores_b['r2']:.4f} | Gains moy (Kp={gains_moy[0]:.4f}, Ki={gains_moy[1]:.4f}, Kd={gains_moy[2]:.6f})"
    )

    return {
        "option_a": resultats_a,
        "meilleur_option_a": meilleur_nom,
        "option_b": {"modele": modele_pid, "scores": scores_b},
    }


def entrainer_controleur_cascade(chemin_dataset="modeles_ia/dataset_cascade.joblib"):
    """Entraîne les deux étages de la cascade (Option A et Option B) et exporte le bundle."""
    racine = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
    chemin_pkl = chemin_dataset if os.path.isabs(chemin_dataset) else os.path.join(racine, chemin_dataset)

    data = joblib.load(chemin_pkl)
    tr, va = data["train"], data["val"]

    res_ext = _entrainer_une_boucle(
        "BOUCLE EXTERNE (Vitesse -> Courant I*)",
        tr["X_ext"], tr["PID_ext"], tr["y_ext"],
        va["X_ext"], va["PID_ext"], va["y_ext"],
    )
    res_int = _entrainer_une_boucle(
        "BOUCLE INTERNE (Courant -> PWM)",
        tr["X_int"], tr["PID_int"], tr["y_int"],
        va["X_int"], va["PID_int"], va["y_int"],
    )

    bundle = {
        "externe": res_ext,
        "interne": res_int,
        "meta": data["meta"],
    }

    dossier_sortie = os.path.dirname(chemin_pkl)
    chemin_modele = os.path.join(dossier_sortie, "controleur_cascade_ia.joblib")
    joblib.dump(bundle, chemin_modele)
    print(f"\n[TRAIN] Contrôleur cascade sauvegardé dans : {chemin_modele}")
    return chemin_modele


if __name__ == "__main__":
    entrainer_controleur_cascade()