from dataclasses import dataclass

@dataclass
class Config:
    # Système physique (1er ordre : K en unités_vitesse / unités_PWM, tau en s)
    K: float = 1.14
    tau: float = 0.053
    ts: float = 0.005             # Période d'échantillonnage (5 ms modifiable)
    pwm_top: int = 799            # TOP Timer 1 (période MLI modifiable)
    vmes_max: float = 799.0       # Pleine échelle mesure vitesse
    delta_pwm_max: float = 60.0   # Variation max de PWM par pas Ts (limite courant)
    i_max_adc: int = 850          # Sécurité courant matériel Arduino (0-1023)

    # Perturbations & Bruit (activables/désactivables à volonté)
    use_noise: bool = True
    noise_std: float = 4.0        # Écart-type bruit ADC vitesse
    use_disturbance: bool = True
    disturbance_max: float = 80.0 # Perturbation de charge en échelon

    # Hyperparamètres TD3
    state_dim: int = 7
    action_dim: int = 1
    hidden_dim: int = 64
    gamma: float = 0.98
    polyak: float = 0.005
    lr: float = 3e-4
    batch_size: int = 128
    buffer_size: int = 100_000
    policy_noise: float = 0.2
    noise_clip: float = 0.4
    policy_delay: int = 2
    expl_noise: float = 0.15

    # Liaison Série (Option A)
    serial_port: str = "COM3"     # Ex: "COM3" (Windows) ou "/dev/ttyACM0" (Linux)
    baudrate: int = 115200