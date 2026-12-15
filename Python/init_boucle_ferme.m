% Vide les variables persistantes du bloc fonction avant chaque Run
clear functions;

% Ajoute le dossier du projet au PYTHONPATH de MATLAB
dossier_projet = 'C:\Chemin\Vers\Ton\Dossier_Moteur';
if count(py.sys.path, dossier_projet) == 0
    insert(py.sys.path, int32(0), dossier_projet);
end