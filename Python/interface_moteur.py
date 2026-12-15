# ------------------------------------------------------------ #
# Description : Interface graphique de START.py
#               (mesure simple, dataset, campagne multi-échelons
#                et génération des consignes)
#               Cible au choix : moteur réel (Arduino) ou simulation
#               Simulink (MATLAB) avec gestion des perturbations Cr(t).
#
# À placer dans le même dossier que START.py, puis :
#     python interface_moteur.py
#
# Chaque acquisition tourne dans un processus séparé : la fenêtre
# reste réactive et matplotlib garde son propre thread principal.
# ------------------------------------------------------------ #

import csv
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import ttk, filedialog, messagebox, font as tkfont

DOSSIER = os.path.dirname(os.path.abspath(__file__))
DOSSIER_GENERATION = os.path.join(DOSSIER, "dataset_generation_V2")
NB_ECHELONS_MAX = 32  # même limite que le mode manuel de dataset_generation.py


# ========================= Processus d'acquisition ========================= #
def executer_acquisition(nom_fonction, params_json, fichier_stop):
    """Exécuté dans le processus fils : appelle une fonction de START.py."""
    import _thread

    if DOSSIER not in sys.path:
        sys.path.insert(0, DOSSIER)
    import START

    def surveiller_arret():
        # L'interface crée ce fichier pour demander l'arrêt
        while not os.path.exists(fichier_stop):
            time.sleep(0.2)
        _thread.interrupt_main()  # équivalent d'un Ctrl+C

    threading.Thread(target=surveiller_arret, daemon=True).start()

    try:
        getattr(START, nom_fonction)(**json.loads(params_json))
    except KeyboardInterrupt:
        print("\n[ARRET] Acquisition interrompue depuis l'interface.")


# ================================ Interface ================================ #
FOND = "#f4f6f8"
CARTE = "#ffffff"
TEXTE = "#1f2933"
GRIS = "#6b7785"
ACCENT = "#1f6feb"
DANGER = "#c62828"


class Interface(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Acquisition moteur CC")
        self.geometry("1120x900")
        self.minsize(920, 720)
        self.configure(bg=FOND)

        self.processus = None
        self.fichier_stop = None
        self.arret_demande = False
        self.file_messages = queue.Queue()
        self.sequences = []          # liste de listes [(durée_ms, pwm_pct), ...]
        self.non_enregistre = False  # consignes modifiées depuis le dernier CSV

        # Cible et paramètres Simulink / Perturbation Cr
        self.mode_sim = tk.BooleanVar(value=False)               # False = moteur réel, True = Simulink
        self.modele_sim = tk.StringVar(value="modele_moteur_2")  # nom du modèle Simulink
        self.mode_cr = tk.StringVar(value="aucune")
        self.mode_cr_manuel = False
        self.cr_constante = tk.StringVar(value="0.04")
        self.cr_t_debut = tk.StringVar(value="1.0")
        self.cr_t_fin = tk.StringVar(value="")
        self.cr_min = tk.StringVar(value="0.01")
        self.cr_max = tk.StringVar(value="0.07")
        self.cr_marge = tk.StringVar(value="0.20")

        self._styles()
        self._construire()
        self.protocol("WM_DELETE_WINDOW", self._fermer)
        self.after(100, self._actualiser)
        if sys.platform == "win32":
            self.state("zoomed")

    # ------------------------------ Apparence ------------------------------ #
    def _styles(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        police = ("Segoe UI", 10)
        s.configure(".", font=police, background=FOND, foreground=TEXTE)
        s.configure("Carte.TFrame", background=CARTE)
        s.configure("Carte.TLabel", background=CARTE)
        s.configure("Aide.TLabel", background=CARTE, foreground=GRIS, font=("Segoe UI", 9))
        s.configure("Titre.TLabel", font=("Segoe UI", 17, "bold"))
        s.configure("Sous.TLabel", foreground=GRIS)
        s.configure("Carte.TCheckbutton", background=CARTE)
        s.map("Carte.TCheckbutton", background=[("active", CARTE)])
        s.configure("TEntry", padding=4, fieldbackground="white")
        s.configure("TCombobox", padding=3, fieldbackground="white")
        s.configure("TNotebook", borderwidth=0)
        s.configure("TNotebook.Tab", padding=(18, 8), background="#e3e8ee")
        s.map("TNotebook.Tab",
              background=[("selected", CARTE)],
              foreground=[("selected", ACCENT)],
              expand=[("selected", (0, 0, 0, 0))])
        s.configure("TButton", padding=(12, 5))
        s.configure("Carte.TRadiobutton", background=CARTE)
        s.map("Carte.TRadiobutton", background=[("active", CARTE)])
        s.configure("Cible.TFrame", background=CARTE, relief="solid", borderwidth=1)
        s.configure("Section.TLabel", background=CARTE, font=("Segoe UI", 10, "bold"))
        hauteur = tkfont.Font(font=police).metrics("linespace") + 6
        s.configure("Treeview", rowheight=hauteur, background="white", fieldbackground="white")
        for nom, couleur, survol in (("Lancer", ACCENT, "#1a5fcc"), ("Stop", DANGER, "#a31f1f")):
            s.configure(f"{nom}.TButton", background=couleur, foreground="white",
                        font=("Segoe UI", 10, "bold"), borderwidth=0)
            s.map(f"{nom}.TButton",
                  background=[("disabled", "#c3cad2"), ("active", survol)],
                  foreground=[("disabled", "white")])

    # ---------------------------- Construction ----------------------------- #
    def _construire(self):
        racine = ttk.Frame(self, padding=18)
        racine.pack(fill="both", expand=True)

        ttk.Label(racine, text="Acquisition moteur CC", style="Titre.TLabel").pack(anchor="w")
        ttk.Label(racine, text="Choisis une cible, renseigne les paramètres, puis lance.",
                  style="Sous.TLabel").pack(anchor="w", pady=(0, 12))

        self._barre_cible(racine)

        self.onglets = ttk.Notebook(racine)
        self.onglets.pack(fill="x")
        self._onglet_simple()
        self._onglet_dataset()
        self._onglet_multi()
        self._onglet_consignes()
        self.onglets.bind("<<NotebookTabChanged>>", lambda e: self._changement_onglet())

        barre = ttk.Frame(racine)
        barre.pack(fill="x", pady=12)
        self.btn_lancer = ttk.Button(barre, text="▶  Lancer", style="Lancer.TButton",
                                     command=self._lancer)
        self.btn_lancer.pack(side="left")
        self.btn_stop = ttk.Button(barre, text="■  Arrêter", style="Stop.TButton",
                                   command=self._arreter, state="disabled")
        self.btn_stop.pack(side="left", padx=8)
        self.etat = ttk.Label(barre, text="Prêt", style="Sous.TLabel")
        self.etat.pack(side="left", padx=8)
        ttk.Button(barre, text="Ouvrir le dossier", command=self._ouvrir_dossier).pack(side="right")

        entete = ttk.Frame(racine)
        entete.pack(fill="x")
        ttk.Label(entete, text="Console", font=("Segoe UI", 10, "bold")).pack(side="left")
        ttk.Button(entete, text="Effacer", command=self._effacer).pack(side="right")

        cadre = ttk.Frame(racine)
        cadre.pack(fill="both", expand=True, pady=(6, 0))
        self.console = tk.Text(cadre, height=6, bg="#1e242c", fg="#dbe2ea", relief="flat",
                               font=("Consolas", 10), padx=10, pady=8, wrap="word",
                               state="disabled")
        defil = ttk.Scrollbar(cadre, command=self.console.yview)
        self.console.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.console.pack(side="left", fill="both", expand=True)

    def _barre_cible(self, parent):
        """Choix de la cible (Arduino / Simulink) et de la perturbation Cr(t)."""
        cadre = ttk.Frame(parent, style="Cible.TFrame", padding=(12, 8))
        cadre.pack(fill="x", pady=(0, 10))

        # Ligne 1 : Cible matérielle ou simulation + modèle Simulink
        ligne1 = ttk.Frame(cadre, style="Carte.TFrame")
        ligne1.pack(fill="x")
        ttk.Label(ligne1, text="Cible", style="Section.TLabel").pack(side="left")
        for texte, valeur in (("Moteur réel (Arduino)", False), ("Simulation Simulink", True)):
            ttk.Radiobutton(ligne1, text=texte, value=valeur, variable=self.mode_sim,
                            style="Carte.TRadiobutton", command=self._maj_cible).pack(
                side="left", padx=(14, 0))
        ttk.Label(ligne1, text="Modèle", style="Carte.TLabel").pack(side="left", padx=(24, 6))
        self.entree_modele = ttk.Entry(ligne1, textvariable=self.modele_sim, width=20)
        self.entree_modele.pack(side="left")
        self.aide_cible = ttk.Label(ligne1, text="", style="Aide.TLabel")
        self.aide_cible.pack(side="left", padx=14)

        # Ligne 2 : Perturbation de couple Cr(t) (Simulation uniquement)
        ligne2 = ttk.Frame(cadre, style="Carte.TFrame")
        ligne2.pack(fill="x", pady=(8, 0))
        ttk.Label(ligne2, text="Perturbation Cr", style="Section.TLabel").pack(side="left")
        self.combo_cr = ttk.Combobox(
            ligne2,
            textvariable=self.mode_cr,
            values=("aucune", "constante", "aleatoire"),
            state="readonly",
            width=12,
        )
        self.combo_cr.pack(side="left", padx=(10, 12))
        self.combo_cr.bind("<<ComboboxSelected>>", lambda e: self._on_mode_cr_change())

        # Sous-cadre dynamique selon le mode Cr choisi
        self.zone_params_cr = ttk.Frame(ligne2, style="Carte.TFrame")
        self.zone_params_cr.pack(side="left", fill="x", expand=True)

        # Widgets pour mode_cr = "constante"
        self.cadre_cr_const = ttk.Frame(self.zone_params_cr, style="Carte.TFrame")
        ttk.Label(self.cadre_cr_const, text="Couple Cr (N.m)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_const, textvariable=self.cr_constante, width=7).pack(side="left", padx=(4, 12))
        ttk.Label(self.cadre_cr_const, text="t début (s)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_const, textvariable=self.cr_t_debut, width=6).pack(side="left", padx=(4, 12))
        ttk.Label(self.cadre_cr_const, text="t fin (s)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_const, textvariable=self.cr_t_fin, width=6).pack(side="left", padx=(4, 8))
        ttk.Label(self.cadre_cr_const, text="(t fin vide = jusqu'à la fin)", style="Aide.TLabel").pack(side="left")

        # Widgets pour mode_cr = "aleatoire"
        self.cadre_cr_alea = ttk.Frame(self.zone_params_cr, style="Carte.TFrame")
        ttk.Label(self.cadre_cr_alea, text="Cr min (N.m)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_alea, textvariable=self.cr_min, width=7).pack(side="left", padx=(4, 10))
        ttk.Label(self.cadre_cr_alea, text="Cr max (N.m)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_alea, textvariable=self.cr_max, width=7).pack(side="left", padx=(4, 10))
        ttk.Label(self.cadre_cr_alea, text="Garde PWM (s)", style="Carte.TLabel").pack(side="left")
        ttk.Entry(self.cadre_cr_alea, textvariable=self.cr_marge, width=6).pack(side="left", padx=(4, 8))
        ttk.Label(self.cadre_cr_alea, text="(écart min avec fronts PWM)", style="Aide.TLabel").pack(side="left")

        # Label pour mode_cr = "aucune" ou mode moteur réel
        self.lbl_cr_info = ttk.Label(self.zone_params_cr, text="", style="Aide.TLabel")

        self._maj_cible()

    def _on_mode_cr_change(self):
        self.mode_cr_manuel = True
        self._maj_panneau_cr()

    def _maj_panneau_cr(self):
        self.cadre_cr_const.pack_forget()
        self.cadre_cr_alea.pack_forget()
        self.lbl_cr_info.pack_forget()

        if not self.mode_sim.get():
            self.combo_cr.configure(state="disabled")
            self.lbl_cr_info.configure(text="Disponible uniquement en simulation Simulink")
            self.lbl_cr_info.pack(side="left")
            return

        self.combo_cr.configure(state="readonly")
        mode = self.mode_cr.get()
        if mode == "constante":
            self.cadre_cr_const.pack(side="left")
        elif mode == "aleatoire":
            self.cadre_cr_alea.pack(side="left")
        else:
            self.lbl_cr_info.configure(text="Aucune perturbation de couple appliquée (Cr = 0 N.m)")
            self.lbl_cr_info.pack(side="left")

    def _maj_cible(self):
        sim = self.mode_sim.get()
        self.entree_modele.configure(state="normal" if sim else "disabled")
        self.aide_cible.configure(
            text="les temps de repos sont ignorés en simulation" if sim else ""
        )
        self._maj_panneau_cr()

    def _changement_onglet(self):
        onglet = self.onglets.index(self.onglets.select())
        if not self.mode_cr_manuel:
            # Par défaut : aléatoire sur multi-échelons, aucune sur échelon simple / dataset
            self.mode_cr.set("aleatoire" if onglet == 2 else "aucune")
            self._maj_panneau_cr()
        self._maj_boutons()

    def _nouvel_onglet(self, titre):
        page = ttk.Frame(self.onglets, style="Carte.TFrame", padding=16)
        page.columnconfigure(2, weight=1)
        self.onglets.add(page, text=titre)
        return page

    def _champ(self, page, ligne, libelle, defaut, aide):
        ttk.Label(page, text=libelle, style="Carte.TLabel").grid(row=ligne, column=0, sticky="w", pady=4)
        var = tk.StringVar(value=defaut)
        ttk.Entry(page, textvariable=var, width=22).grid(row=ligne, column=1, sticky="w", padx=14)
        ttk.Label(page, text=aide, style="Aide.TLabel").grid(row=ligne, column=2, sticky="w")
        return var

    def _case(self, page, ligne, libelle):
        var = tk.BooleanVar(value=False)
        ttk.Checkbutton(page, text=libelle, variable=var, style="Carte.TCheckbutton").grid(
            row=ligne, column=1, columnspan=2, sticky="w", padx=14, pady=3)
        return var

    def _onglet_simple(self):
        p = self._nouvel_onglet("Mesure simple")
        self.s_pwm = self._champ(p, 0, "PWM (%)", "50", "entre 0 et 100")
        self.s_duree = self._champ(p, 1, "Durée (s)", "2", "durée de la mesure")
        self.s_nom = self._champ(p, 2, "Nom du test", "moteur_1", "dossier de sauvegarde")
        self.s_repos = self._champ(p, 3, "Repos avant (s)", "0", "arrêt avant l'échelon")

    def _onglet_dataset(self):
        p = self._nouvel_onglet("Dataset classique")
        self.d_debut = self._champ(p, 0, "PWM de départ (%)", "20", "entre 0 et 100")
        self.d_fin = self._champ(p, 1, "PWM de fin (%)", "100", "entre 0 et 100")
        self.d_pas = self._champ(p, 2, "Pas (%)", "10", "écart entre deux essais")
        self.d_duree = self._champ(p, 3, "Durée par mesure (s)", "1.5", "")
        self.d_nom = self._champ(p, 4, "Nom du test", "", "vide = date et heure")
        self.d_repos = self._champ(p, 5, "Repos entre essais (s)", "0", "")
        self.d_courbes = self._case(p, 6, "Afficher les courbes à la fin")
        self.d_model = self._case(p, 7, "Lancer le prétraitement / modèle à la fin")

    def _onglet_multi(self):
        p = self._nouvel_onglet("Multi-échelons")
        ttk.Button(p, text="⚡  Génération automatique", style="Lancer.TButton",
                   command=self._generation_auto).grid(row=0, column=1, sticky="w", padx=14, pady=(0, 2))
        ttk.Label(p, text="maximums réglables dans l'onglet « Consignes »", style="Aide.TLabel").grid(
            row=0, column=2, sticky="w")

        ttk.Label(p, text="Fichier CSV", style="Carte.TLabel").grid(row=2, column=0, sticky="w", pady=4)
        ligne = ttk.Frame(p, style="Carte.TFrame")
        ligne.grid(row=2, column=1, columnspan=2, sticky="we", padx=14)
        self.m_csv = tk.StringVar()
        ttk.Entry(ligne, textvariable=self.m_csv).pack(side="left", fill="x", expand=True)
        ttk.Button(ligne, text="Parcourir…", command=self._choisir_csv).pack(side="left", padx=(8, 0))

        self.m_nom = self._champ(p, 3, "Nom du test", "", "vide = date et heure")
        self.m_duree = self._champ(p, 4, "Durée max d'une séquence (s)", "7.5", "fixe n_dec (Te constant)")
        self.m_repos = self._champ(p, 5, "Repos entre séquences (s)", "2", "")
        self.m_courbes = self._case(p, 6, "Afficher les courbes à la fin")
        self.m_model = self._case(p, 7, "Lancer le prétraitement / modèle à la fin")

    def _onglet_consignes(self):
        p = ttk.Frame(self.onglets, style="Carte.TFrame", padding=12)
        self.onglets.add(p, text="Consignes")
        p.columnconfigure(2, weight=1)

        # Colonne 1 : réglages de génération
        g = ttk.Frame(p, style="Carte.TFrame")
        g.grid(row=0, column=0, sticky="nw")
        ttk.Label(g, text="Maximums à ne pas dépasser", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self.g_vars = {}

        def champ(parent, ligne, cle, libelle, defaut, var=None):
            ttk.Label(parent, text=libelle, style="Carte.TLabel").grid(row=ligne, column=0, sticky="w")
            var = var or tk.StringVar(value=defaut)
            self.g_vars[cle] = var
            ttk.Entry(parent, textvariable=var, width=8).grid(row=ligne, column=1, padx=10, pady=1, sticky="e")

        champ(g, 1, "nb_echantillons", "Nombre de séquences", "10")
        champ(g, 2, "commande_nb_max", "Échelons max", "10")
        champ(g, 3, "duree_max_ms", "Durée max échelon (ms)", "1000")
        champ(g, 4, "duree_seq", "Durée max séquence (s)", "", var=self.m_duree)
        champ(g, 5, "pwm_max_pct", "PWM max (%)", "90")
        champ(g, 6, "delta_pwm_max", "Saut PWM max (%)", "30")
        ttk.Button(g, text="⚡  Génération automatique", style="Lancer.TButton",
                   command=self._generation_auto).grid(
            row=7, column=0, columnspan=2, sticky="we", pady=(8, 4), padx=(0, 10))

        mini = ttk.Frame(g, style="Carte.TFrame")
        champ(mini, 0, "commande_nb_min", "Échelons min", "5")
        champ(mini, 1, "duree_min_ms", "Durée min échelon (ms)", "500")
        champ(mini, 2, "pwm_min_pct", "PWM min (%)", "10")
        voir = tk.BooleanVar(value=False)
        ttk.Checkbutton(g, text="Régler aussi les minimums", variable=voir, style="Carte.TCheckbutton",
                        command=lambda: mini.grid(row=9, column=0, columnspan=2, sticky="w")
                        if voir.get() else mini.grid_remove()).grid(row=8, column=0, columnspan=2, sticky="w")

        # Colonne 2 : édition de la séquence choisie
        e = ttk.Frame(p, style="Carte.TFrame")
        e.grid(row=0, column=1, sticky="ns", padx=(12, 12))
        haut = ttk.Frame(e, style="Carte.TFrame")
        haut.pack(fill="x")
        ttk.Label(haut, text="Séquence", style="Section.TLabel").pack(side="left")
        self.choix_seq = ttk.Combobox(haut, state="readonly", width=5)
        self.choix_seq.pack(side="left", padx=6)
        self.choix_seq.bind("<<ComboboxSelected>>", lambda ev: self._afficher_sequence())
        ttk.Button(haut, text="+", width=2, command=self._nouvelle_sequence).pack(side="left")
        ttk.Button(haut, text="−", width=2, command=self._supprimer_sequence).pack(side="left", padx=4)

        cadre_table = ttk.Frame(e, style="Carte.TFrame")
        cadre_table.pack(fill="both", expand=True, pady=6)
        self.table = ttk.Treeview(cadre_table, columns=("n", "duree", "pwm"), show="headings",
                                  height=8, selectmode="browse")
        for col, titre, largeur in (("n", "N°", 40), ("duree", "Durée (ms)", 110), ("pwm", "PWM (%)", 90)):
            self.table.heading(col, text=titre)
            self.table.column(col, width=largeur, anchor="center")
        defil = ttk.Scrollbar(cadre_table, command=self.table.yview)
        self.table.configure(yscrollcommand=defil.set)
        defil.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", lambda ev: self._reprendre_echelon())

        saisie = ttk.Frame(e, style="Carte.TFrame")
        saisie.pack(fill="x")
        self.e_duree, self.e_pwm = tk.StringVar(value="500"), tk.StringVar(value="30")
        for texte, var in (("Durée (ms)", self.e_duree), ("PWM (%)", self.e_pwm)):
            ttk.Label(saisie, text=texte, style="Carte.TLabel").pack(side="left")
            ttk.Entry(saisie, textvariable=var, width=7).pack(side="left", padx=(4, 10))
        boutons = ttk.Frame(e, style="Carte.TFrame")
        boutons.pack(fill="x", pady=(6, 0))
        for texte, action in (("Ajouter", self._ajouter), ("Modifier", self._modifier),
                              ("Retirer", self._retirer)):
            ttk.Button(boutons, text=texte, command=action).pack(side="left", expand=True, fill="x")

        # Colonne 3 : aperçu graphique
        d = ttk.Frame(p, style="Carte.TFrame")
        d.grid(row=0, column=2, sticky="nsew")
        self.resume = ttk.Label(d, text="Aucune consigne", style="Aide.TLabel")
        self.resume.pack(anchor="w")
        self.graphe = tk.Canvas(d, width=240, height=230, bg="white",
                                highlightthickness=1, highlightbackground="#d5dbe1")
        self.graphe.pack(fill="both", expand=True, pady=6)
        self.graphe.bind("<Configure>", lambda ev: self._tracer_apercu())
        bas = ttk.Frame(d, style="Carte.TFrame")
        bas.pack(fill="x")
        ttk.Button(bas, text="Charger un CSV…", command=self._charger).pack(fill="x")
        ttk.Button(bas, text="Enregistrer mes retouches", command=self._enregistrer).pack(fill="x", pady=(4, 0))

    # ----------------------------- Consignes ------------------------------ #
    def _reglages_generation(self):
        v, n = self.g_vars, self._nombre
        r = {
            "nb_echantillons": n(v["nb_echantillons"], "Nombre de séquences", mini=1, maxi=1000, entier=True),
            "commande_nb_min": n(v["commande_nb_min"], "Échelons min", mini=1, maxi=NB_ECHELONS_MAX, entier=True),
            "commande_nb_max": n(v["commande_nb_max"], "Échelons max", mini=1, maxi=NB_ECHELONS_MAX, entier=True),
            "duree_min_ms": n(v["duree_min_ms"], "Durée min échelon", mini=1, entier=True),
            "duree_max_ms": n(v["duree_max_ms"], "Durée max échelon", mini=1, entier=True),
            "pwm_min_pct": n(v["pwm_min_pct"], "PWM min", maxi=100, entier=True),
            "pwm_max_pct": n(v["pwm_max_pct"], "PWM max", maxi=100, entier=True),
            "delta_pwm_max": n(v["delta_pwm_max"], "Saut PWM max", maxi=100, entier=True),
        }
        if r["duree_min_ms"] > r["duree_max_ms"]:
            raise ValueError(f"La durée max d'un échelon doit être d'au moins {r['duree_min_ms']} ms (minimum).")
        if r["pwm_min_pct"] > r["pwm_max_pct"]:
            raise ValueError(f"Le PWM max doit être d'au moins {r['pwm_min_pct']} % (minimum).")
        r["commande_nb_min"] = min(r["commande_nb_min"], r["commande_nb_max"])
        return r

    def _creer_sequences(self):
        """Séquences aléatoires toutes différentes, respectant tous les maximums."""
        r = self._reglages_generation()
        limite_ms = self._nombre(self.m_duree, "Durée max séquence", strict=True) * 1000
        module = self._module_generation()
        nombre = r.pop("nb_echantillons")

        possibles = int(limite_ms // r["duree_min_ms"])
        if possibles < 1:
            raise ValueError("La durée max d'une séquence est plus courte qu'un seul échelon.")
        r["commande_nb_max"] = min(r["commande_nb_max"], possibles)
        r["commande_nb_min"] = min(r["commande_nb_min"], r["commande_nb_max"])

        sequences, vues = [], set()
        for _ in range(nombre * 200):
            seq = module.create_echantillon(**r)
            while sum(d for d, _ in seq) > limite_ms:
                seq.pop()
            if tuple(seq) not in vues:
                vues.add(tuple(seq))
                sequences.append(seq)
            if len(sequences) == nombre:
                return sequences
        raise ValueError(f"Impossible de créer {nombre} séquences différentes : élargis les limites.")

    def _ecrire_csv(self, chemin):
        module = self._module_generation()
        if os.path.exists(chemin):
            os.remove(chemin)
        colonnes = max(len(s) for s in self.sequences)
        for i, seq in enumerate(self.sequences):
            module.save_echantillon(seq, chemin, ajouter_entete=(i == 0), nb_colonnes_entete=colonnes)
        self.non_enregistre = False
        self.m_csv.set(chemin)
        self._tracer_apercu()
        self._ecrire(f"\nConsignes enregistrées : {chemin}\n")

    @staticmethod
    def _dossier_echantillons():
        dossier = os.path.join(DOSSIER_GENERATION, "echantillons")
        os.makedirs(dossier, exist_ok=True)
        return dossier

    def _generation_auto(self):
        """Un clic : génère, enregistre et sélectionne le CSV (sans lancer le moteur)."""
        if not self._confirmer_abandon():
            return
        try:
            sequences = self._creer_sequences()
            self.sequences = sequences
            nom = datetime.now().strftime("echantillons_%Y%m%d_%H%M%S_%f.csv")
            self._ecrire_csv(os.path.join(self._dossier_echantillons(), nom))
        except (ValueError, OSError) as erreur:
            messagebox.showwarning("Génération impossible", str(erreur))
            return
        self._afficher_liste(0)

    def _module_generation(self):
        if DOSSIER not in sys.path:
            sys.path.insert(0, DOSSIER)
        try:
            from dataset_generation_V2 import dataset_generation
        except ImportError as erreur:
            raise ValueError(f"Impossible d'importer dataset_generation_V2/dataset_generation.py :\n{erreur}")
        return dataset_generation

    def _confirmer_abandon(self):
        return not self.non_enregistre or messagebox.askyesno(
            "Consignes non enregistrées", "Remplacer les consignes non enregistrées ?")

    def _index(self):
        return self.choix_seq.current()

    def _afficher_liste(self, index):
        self.choix_seq["values"] = [str(i + 1) for i in range(len(self.sequences))]
        if self.sequences:
            self.choix_seq.current(max(0, min(index, len(self.sequences) - 1)))
        else:
            self.choix_seq.set("")
        self._afficher_sequence()

    def _afficher_sequence(self, selection=None):
        self.table.delete(*self.table.get_children())
        if self.sequences:
            for i, (duree, pwm) in enumerate(self.sequences[self._index()]):
                self.table.insert("", "end", iid=str(i), values=(i + 1, duree, pwm))
            if selection is not None and self.table.exists(str(selection)):
                self.table.selection_set(str(selection))
                self.table.see(str(selection))
        self._tracer_apercu()

    def _reprendre_echelon(self):
        choix = self.table.selection()
        if choix:
            duree, pwm = self.sequences[self._index()][int(choix[0])]
            self.e_duree.set(str(duree))
            self.e_pwm.set(str(pwm))

    def _erreur_sequence(self, seq):
        """Contraintes du mode manuel : durée min, PWM 0-100, saut max."""
        duree_min = self._nombre(self.g_vars["duree_min_ms"], "Durée min", mini=1, entier=True)
        delta = self._nombre(self.g_vars["delta_pwm_max"], "Saut PWM max", maxi=100, entier=True)
        if not 1 <= len(seq) <= NB_ECHELONS_MAX:
            return f"une séquence doit contenir de 1 à {NB_ECHELONS_MAX} échelons."
        for i, (duree, pwm) in enumerate(seq):
            if duree < duree_min:
                return f"échelon {i + 1} : la durée doit être d'au moins {duree_min} ms."
            if not 0 <= pwm <= 100:
                return f"échelon {i + 1} : le PWM doit être entre 0 et 100 %."
            if i and abs(pwm - seq[i - 1][1]) > delta:
                return f"échelons {i} et {i + 1} : saut de PWM supérieur à {delta} %."
        return None

    def _editer(self, operation):
        """Applique une modification à une copie, et ne la garde que si elle est valide."""
        if not self.sequences:
            self.sequences = [[]]
            self._afficher_liste(0)
        index = self._index()
        seq = list(self.sequences[index])
        choix = self.table.selection()
        position = int(choix[0]) if choix else None
        try:
            if operation == "retirer":
                if position is None:
                    return
                if len(seq) == 1:
                    raise ValueError("Pour retirer le dernier échelon, supprime la séquence (−).")
                del seq[position]
                position = None
            else:
                echelon = (self._nombre(self.e_duree, "Durée", mini=1, entier=True),
                           self._nombre(self.e_pwm, "PWM", maxi=100, entier=True))
                if operation == "modifier":
                    if position is None:
                        raise ValueError("Sélectionne d'abord un échelon dans le tableau.")
                    seq[position] = echelon
                else:
                    seq.append(echelon)
                    position = None
                erreur = self._erreur_sequence(seq)
                if erreur:
                    raise ValueError(erreur[0].upper() + erreur[1:])
        except ValueError as erreur:
            messagebox.showwarning("Échelon à corriger", str(erreur))
            return
        self.sequences[index] = seq
        self.non_enregistre = True
        self._afficher_sequence(position)

    def _ajouter(self):
        self._editer("ajouter")

    def _modifier(self):
        self._editer("modifier")

    def _retirer(self):
        self._editer("retirer")

    def _nouvelle_sequence(self):
        if not self.sequences or self.sequences[-1]:
            self.sequences.append([])
            self.non_enregistre = True
        self._afficher_liste(len(self.sequences) - 1)

    def _supprimer_sequence(self):
        if self.sequences:
            index = self._index()
            del self.sequences[index]
            self.non_enregistre = bool(self.sequences)
            self._afficher_liste(index)

    def _tracer_apercu(self):
        c = self.graphe
        c.delete("all")
        if not self.sequences:
            self.resume.configure(text="Aucune consigne")
            c.create_text(c.winfo_width() / 2, c.winfo_height() / 2, fill=GRIS,
                          text="Clique sur « Génération automatique »")
            return
        seq = self.sequences[self._index()]
        total = sum(d for d, _ in seq)
        etat = "\nNon enregistré" if self.non_enregistre else ""
        self.resume.configure(
            text=f"{len(seq)} échelons  •  {total / 1000:.2f} s  •  {len(self.sequences)} séquence(s){etat}")
        larg, haut = c.winfo_width(), c.winfo_height()
        x0, y0, x1, y1 = 38, 12, larg - 12, haut - 24
        for pwm in (0, 25, 50, 75, 100):
            y = y1 - (y1 - y0) * pwm / 100
            c.create_line(x0, y, x1, y, fill="#e5e9ee")
            c.create_text(x0 - 6, y, text=str(pwm), anchor="e", fill=GRIS)
        c.create_text(x0, y1 + 12, text="0 s", anchor="w", fill=GRIS)
        c.create_text(x1, y1 + 12, text=f"{total / 1000:.2f} s", anchor="e", fill=GRIS)
        if total <= 0:
            return
        points, temps = [], 0
        for duree, pwm in seq:
            y = y1 - (y1 - y0) * pwm / 100
            points += [x0 + (x1 - x0) * temps / total, y]
            temps += duree
            points += [x0 + (x1 - x0) * temps / total, y]
        c.create_line(*points, fill=ACCENT, width=2)

    @staticmethod
    def _lire_csv(chemin):
        """Lit un CSV nb_commandes,duree1_ms,pwm1_pct,..."""
        try:
            with open(chemin, newline="", encoding="utf-8-sig") as f:
                lignes = [l for l in csv.reader(f) if l and l[0].strip()]
            if lignes and lignes[0][0].strip() == "nb_commandes":
                lignes = lignes[1:]
            sequences = []
            for ligne in lignes:
                nb = int(ligne[0])
                seq = [(int(ligne[1 + 2 * i]), int(ligne[2 + 2 * i])) for i in range(nb)]
                sequences.append(seq)
        except (OSError, ValueError, IndexError, csv.Error) as erreur:
            raise ValueError(f"CSV illisible : {chemin}\n{erreur}")
        if not sequences or not all(sequences):
            raise ValueError(f"Aucune séquence exploitable dans :\n{chemin}")
        if any(d <= 0 or not 0 <= p <= 100 for s in sequences for d, p in s):
            raise ValueError("Le CSV contient une durée nulle ou un PWM hors de 0-100 %.")
        return sequences

    def _charger(self):
        chemin = filedialog.askopenfilename(initialdir=DOSSIER, filetypes=[("Fichiers CSV", "*.csv")])
        if not chemin or not self._confirmer_abandon():
            return
        try:
            self.sequences = self._lire_csv(chemin)
        except ValueError as erreur:
            messagebox.showwarning("Lecture impossible", str(erreur))
            return
        self.non_enregistre = False
        self.m_csv.set(chemin)
        self._afficher_liste(0)

    def _enregistrer(self):
        try:
            if not self.sequences:
                raise ValueError("Aucune consigne à enregistrer.")
            for i, seq in enumerate(self.sequences, start=1):
                erreur = self._erreur_sequence(seq)
                if erreur:
                    raise ValueError(f"Séquence {i}, {erreur}")
        except ValueError as erreur:
            messagebox.showwarning("Enregistrement impossible", str(erreur))
            return
        chemin = filedialog.asksaveasfilename(
            initialdir=self._dossier_echantillons(), defaultextension=".csv",
            filetypes=[("Fichiers CSV", "*.csv")],
            initialfile=datetime.now().strftime("echantillons_%Y%m%d_%H%M%S.csv"))
        if not chemin:
            return
        try:
            self._ecrire_csv(chemin)
        except (ValueError, OSError) as erreur:
            messagebox.showwarning("Enregistrement impossible", str(erreur))
            return
        self.onglets.select(2)

    # ------------------------------ Validation ----------------------------- #
    @staticmethod
    def _nombre(var, libelle, mini=0.0, maxi=None, entier=False, strict=False):
        texte = var.get().strip().replace(",", ".")
        try:
            valeur = int(texte) if entier else float(texte)
        except ValueError:
            genre = "un nombre entier" if entier else "un nombre"
            raise ValueError(f"« {libelle} » doit être {genre}.")
        if not (mini < valeur if strict else mini <= valeur) or valeur == float("inf"):
            signe = "supérieur à" if strict else "au moins égal à"
            raise ValueError(f"« {libelle} » doit être {signe} {mini:g}.")
        if maxi is not None and valeur > maxi:
            raise ValueError(f"« {libelle} » ne doit pas dépasser {maxi:g}.")
        return valeur

    @staticmethod
    def _nom(var, obligatoire=False):
        nom = var.get().strip()
        if not nom:
            if obligatoire:
                raise ValueError("Le nom du test est obligatoire.")
            return None
        if any(c in '<>:"/\\|?*' for c in nom) or nom in (".", ".."):
            raise ValueError('Le nom du test ne doit pas contenir < > : " / \\ | ? *')
        return nom

    def _parametres_perturbation(self):
        """Valide et retourne les arguments de perturbation Cr pour START.py."""
        n = self._nombre
        mode = self.mode_cr.get().strip()
        params = {"mode_cr": mode}

        if mode == "constante":
            params["cr_constante_nm"] = n(self.cr_constante, "Couple Cr (N.m)", mini=0.0)
            t_deb = n(self.cr_t_debut, "t début Cr (s)", mini=0.0)
            params["t_debut_cr_s"] = t_deb

            t_fin_txt = self.cr_t_fin.get().strip()
            if t_fin_txt:
                t_fin = n(self.cr_t_fin, "t fin Cr (s)", strict=True)
                if t_fin <= t_deb:
                    raise ValueError("« t fin Cr (s) » doit être supérieur à « t début Cr (s) ».")
                params["t_fin_cr_s"] = t_fin
            else:
                params["t_fin_cr_s"] = None

        elif mode == "aleatoire":
            c_min = n(self.cr_min, "Cr min (N.m)", mini=0.0)
            c_max = n(self.cr_max, "Cr max (N.m)", mini=0.0)
            if c_min > c_max:
                raise ValueError("« Cr max (N.m) » doit être supérieur ou égal à « Cr min (N.m) ».")
            params["cr_min_nm"] = c_min
            params["cr_max_nm"] = c_max
            params["marge_garde_s"] = n(self.cr_marge, "Garde PWM (s)", mini=0.0)

        return params

    def _parametres(self):
        """Renvoie (fonction de START.py, arguments) en ajoutant la cible et Cr."""
        fonction, params = self._parametres_onglet()
        sim = self.mode_sim.get()
        params["simulation"] = sim
        if sim:
            modele = self.modele_sim.get().strip()
            if not modele:
                raise ValueError("Indique le nom du modèle Simulink.")
            if modele.lower().endswith(".slx"):
                modele = modele[:-4]
            params["modele_simulink"] = modele
            params.update(self._parametres_perturbation())
        return fonction, params

    def _parametres_onglet(self):
        """Renvoie (nom de la fonction de START.py, arguments) selon l'onglet."""
        n = self._nombre
        onglet = self.onglets.index(self.onglets.select())

        if onglet == 0:
            return "start_1", {
                "pwm_prct": n(self.s_pwm, "PWM", maxi=100, entier=True),
                "duree_s": n(self.s_duree, "Durée", strict=True),
                "nom_du_test": self._nom(self.s_nom, obligatoire=True),
                "repos_s": n(self.s_repos, "Repos avant"),
            }

        if onglet == 1:
            params = {
                "pwm_prct_debut": n(self.d_debut, "PWM de départ", maxi=100, entier=True),
                "pwm_prct_fin": n(self.d_fin, "PWM de fin", maxi=100, entier=True),
                "pas_pwm_info": n(self.d_pas, "Pas", maxi=100, entier=True, strict=True),
                "duree_de_1_mesure_s": n(self.d_duree, "Durée par mesure", strict=True),
                "nom_du_test": self._nom(self.d_nom),
                "repos_s": n(self.d_repos, "Repos entre essais"),
                "afficher_courbes": self.d_courbes.get(),
                "lancer_model": self.d_model.get(),
            }
            if params["pwm_prct_fin"] < params["pwm_prct_debut"]:
                raise ValueError("Le PWM de fin doit être supérieur ou égal au PWM de départ.")
            return "start_1_data_set", params

        params = {
            "nom_du_test": self._nom(self.m_nom),
            "duree_max_dataset_s": n(self.m_duree, "Durée max d'une séquence", strict=True),
            "repos_s": n(self.m_repos, "Repos entre séquences"),
            "afficher_courbes": self.m_courbes.get(),
            "lancer_model": self.m_model.get(),
        }
        fichier = self.m_csv.get().strip()
        if not fichier:
            raise ValueError("Aucune consigne : clique sur « Génération automatique » ou choisis un CSV.")
        chemin = os.path.join(DOSSIER, fichier)
        if not os.path.isfile(chemin):
            raise ValueError(f"Fichier d'échantillons introuvable :\n{chemin}")
        params["csv_echantillon"] = chemin
        return "start_multi_echelon", params

    def _avertissements(self, params):
        """Points à confirmer avant de démarrer une campagne multi-échelons."""
        messages = []
        limite = params["duree_max_dataset_s"]
        longues = [i for i, s in enumerate(self._lire_csv(params["csv_echantillon"]), start=1)
                   if sum(d for d, _ in s) / 1000 > limite]
        if longues:
            messages.append(f"{len(longues)} séquence(s) dépassent la durée max de {limite:g} s "
                            f"(première : n°{longues[0]}).")
        if self.non_enregistre:
            messages.append("Des retouches non enregistrées ne seront pas utilisées.")
        return messages

    # ------------------------------- Actions ------------------------------- #
    def _lancer(self):
        if self.processus is not None:
            return
        try:
            fonction, params = self._parametres()
            alertes = self._avertissements(params) if fonction == "start_multi_echelon" else []
        except ValueError as erreur:
            messagebox.showwarning("Paramètre à corriger", str(erreur))
            return
        if alertes and not messagebox.askyesno(
                "À vérifier", "\n\n".join(alertes) + "\n\nLancer quand même ?"):
            return

        self.fichier_stop = os.path.join(tempfile.gettempdir(),
                                         f"stop_moteur_{os.getpid()}_{time.time_ns()}")
        self.arret_demande = False
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        commande = [sys.executable, os.path.abspath(__file__), "--acquisition",
                    fonction, json.dumps(params), self.fichier_stop]

        self._ecrire(f"\n>>> {fonction}({', '.join(f'{k}={v!r}' for k, v in params.items())})\n")
        self.processus = subprocess.Popen(
            commande, cwd=DOSSIER, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace")
        threading.Thread(target=self._lire_sortie, args=(self.processus,), daemon=True).start()

        self.btn_stop.configure(state="normal", text="■  Arrêter")
        self.etat.configure(text="Acquisition en cours…", foreground=ACCENT)
        self._maj_boutons()

    def _maj_boutons(self):
        libre = self.processus is None and self.onglets.index(self.onglets.select()) != 3
        self.btn_lancer.configure(state="normal" if libre else "disabled")

    def _lire_sortie(self, processus):
        for ligne in processus.stdout:
            self.file_messages.put(ligne)

    def _arreter(self):
        if self.processus is None:
            return
        if not self.arret_demande:
            self.arret_demande = True
            open(self.fichier_stop, "w").close()
            self.etat.configure(text="Arrêt demandé…", foreground=DANGER)
            self.btn_stop.configure(text="Forcer l'arrêt")
        elif messagebox.askyesno(
                "Forcer l'arrêt",
                "Le programme va être tué sans pouvoir remettre le PWM à 0.\n"
                + ("MATLAB / Simulink peut rester ouvert en arrière-plan : ferme-le si besoin."
                   if self.mode_sim.get() else
                   "Le moteur peut continuer à tourner : coupe son alimentation.")
                + "\n\nContinuer ?"):
            if self.processus is not None:
                self.processus.kill()

    def _actualiser(self):
        while not self.file_messages.empty():
            self._ecrire(self.file_messages.get())

        if self.processus is not None and self.processus.poll() is not None \
                and self.file_messages.empty():
            code = self.processus.returncode
            self.processus = None
            if os.path.exists(self.fichier_stop):
                os.remove(self.fichier_stop)
            if self.arret_demande:
                self.etat.configure(text="Arrêtée", foreground=DANGER)
            elif code == 0:
                self.etat.configure(text="Terminé", foreground="#2e7d32")
            else:
                self.etat.configure(text="Erreur (voir la console)", foreground=DANGER)
            self._maj_boutons()
            self.btn_stop.configure(state="disabled", text="■  Arrêter")

        self.after(100, self._actualiser)

    def _ecrire(self, texte):
        self.console.configure(state="normal")
        self.console.insert("end", texte)
        self.console.see("end")
        self.console.configure(state="disabled")

    def _effacer(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def _choisir_csv(self):
        chemin = filedialog.askopenfilename(
            initialdir=DOSSIER, filetypes=[("Fichiers CSV", "*.csv"), ("Tous", "*.*")])
        if chemin:
            self.m_csv.set(chemin)

    def _ouvrir_dossier(self):
        if sys.platform == "win32":
            os.startfile(DOSSIER)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", DOSSIER])

    def _fermer(self):
        if self.processus is not None:
            messagebox.showinfo("Acquisition en cours",
                                "Arrête d'abord l'acquisition avant de fermer la fenêtre.")
            return
        self.destroy()


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--acquisition":
        executer_acquisition(*sys.argv[2:])
    else:
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                pass
        Interface().mainloop()