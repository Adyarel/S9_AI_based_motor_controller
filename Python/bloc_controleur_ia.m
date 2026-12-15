function [pwm_pct, i_star] = bloc_controleur_ia(w_cons, w_mes, i_mes)
    coder.extrinsic('py.controleur_cascade.ControleurCascade');
    persistent ctrl;
    if isempty(ctrl)
        % Initialise le contrôleur une seule fois au t = 0 de la simulation
        ctrl = py.controleur_cascade.ControleurCascade( ...
            pyargs('mode', 'option_a', 'i_max_A', 0.16));
    end
    res = ctrl.step(double(w_cons), double(w_mes), double(i_mes));
    pwm_pct = double(res{1});
    i_star  = double(res{2});
end