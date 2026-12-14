%% Initialisation des paramètres du MCC (Modèle 1er ordre)
clear; clc;

% 1. Vos paramètres imposés
K   = 1.14;    % Gain statique [rad/(s.V)] (ou unité de vitesse / V)
tau = 53e-3;   % Constante de temps électromécanique [s]

% 2. Choix des paramètres de base
R = 14;       % Résistance d'induit [Ohm]
f = 1e-4;      % Coefficient de frottement visqueux faible [N.m.s/rad]

% 3. Sécurité physique (4*R*f*K^2 <= 1)
if (4 * R * f * K^2) > 0.99
    f = 0.1 / (4 * R * K^2);
end

% 4. Calcul avec la GRANDE racine (+) pour un vrai couplage électromécanique
Ke = (1 + sqrt(1 - 4 * R * f * K^2)) / (2 * K); % Vaut ~0.877 SI
Kt = Ke;
J  = (tau * (R * f + Ke^2)) / R;                % Vaut ~0.0408 kg.m^2

% 5. Paramètres de perturbation (ex: couple résistant faible adapté au moteur)
Cr = 0.2;      % Couple résistant de perturbation [N.m] (à ajuster selon votre échelon U)

% 6. Affichage et vérification
fprintf('--- Paramètres chargés dans le Workspace ---\n');
fprintf('R  = %.4f Ohm\n', R);
fprintf('f  = %.4e N.m.s/rad\n', f);
fprintf('Ke = Kt = %.4f SI\n', Ke);
fprintf('J  = %.4e kg.m^2\n\n', J);

K_verif   = Kt / (R * f + Ke * Kt);
tau_verif = (R * J) / (R * f + Ke * Kt);
fprintf('Vérification : K = %.4f (cible: %.4f) | tau = %.4f s (cible: %.4f s)\n', ...
        K_verif, K, tau_verif, tau);