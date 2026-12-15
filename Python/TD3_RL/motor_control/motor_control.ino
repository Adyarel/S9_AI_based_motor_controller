// ---------------------------------------------------------------------------
// Commande moteur CC — Arduino Mega 2560 (ATmega2560)
// Le PC exécute la politique TD3 ; l'Arduino se contente de mesurer et d'appliquer le PWM.
//
// Protocole binaire (little-endian), cadencé par l'Arduino :
//   PC -> Arduino : 'G' une seule fois, pour démarrer
//   puis à chaque période TS_US :
//     Arduino -> PC : vitesse brute      (uint16, ADC 0..1023)
//     PC -> Arduino : commande           (uint16, 0..65535 = 0..100 % du PWM)
// La commande reçue pendant une période est appliquée à l'instant d'échantillonnage suivant.
// ---------------------------------------------------------------------------

const uint16_t TN_H       = 799;            // TOP du timer 1 : fréquence MLI = 16 MHz / (2 · TN_H) ≈ 10 kHz
const uint32_t TS_US      = 10000;          // période d'échantillonnage [µs] : doit valoir TS (config.py)
const uint32_t TIMEOUT_US = 10 * TS_US;     // sans commande du PC pendant ce délai, le moteur est coupé
const uint8_t  N_MOY      = 24;              // lectures ADC moyennées par mesure
const uint8_t  PIN_ALIM = A9, PIN_VITESSE = A15;

void setup() {
  Serial.begin(115200);

  pinMode(PIN_ALIM, OUTPUT);                // alimentation de la carte de puissance
  digitalWrite(PIN_ALIM, LOW);
  delay(500);
  digitalWrite(PIN_ALIM, HIGH);

  DDRB |= _BV(PB6) | _BV(PB7);              // PB6 = OC1B (MLI), PB7 en sortie comme dans le code d'origine
  TCCR1A = _BV(COM1B1) | _BV(WGM10);        // mode 9 : MLI à phase et fréquence correctes
  TCCR1B = _BV(WGM13) | _BV(CS10);          // TOP = OCR1A, sans prédiviseur
  OCR1A = TN_H;
  OCR1B = 0;                                // moteur à l'arrêt
}

void loop() {
  static bool actif = false;
  static uint32_t prochain, dernierRx;

  if (!actif) {                             // attente du 'G' envoyé par le PC
    if (Serial.read() == 'G') { actif = true; prochain = dernierRx = micros(); }
    return;
  }
  if ((int32_t)(micros() - prochain) < 0) return;   // pas encore l'instant d'échantillonnage
  prochain += TS_US;

  while (Serial.available() >= 2) {         // applique la dernière commande reçue
    uint16_t cmd;
    Serial.readBytes((char*)&cmd, 2);
    OCR1B = (uint32_t)cmd * TN_H / 65535;
    dernierRx = micros();
  }
  if (micros() - dernierRx > TIMEOUT_US) OCR1B = 0; // sécurité : PC silencieux -> moteur coupé

  uint16_t somme = 0;
  for (uint8_t i = 0; i < N_MOY; i++) somme += analogRead(PIN_VITESSE);
  const uint16_t v = somme / N_MOY;
  Serial.write((const uint8_t*)&v, 2);
}
