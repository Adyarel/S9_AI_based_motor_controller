// ----------------------------------------------------- //
// LOUINEAU Ronan - GE5
// 30/11/26
// Version 1.5 : acquisition courant / vitesse ALTERNÉE
//               supporte échelon unique ('A') ET séquence multi-échelons ('S')
// ----------------------------------------------------- //

#define T_h 0.0001
#define TN_h 799      // TOP du timer 1 : période MLI = 2 * 799 / 16 MHz = 99,875 µs
#define Fclkio 16000000.0
#define NB_MAX 1400   // taille du tampon : 2 tableaux x 1400 x 2 octets = 5600 octets de SRAM
#define MAX_ETAPES 32 // nombre max d'échelons dans une séquence

volatile uint32_t somme_adc = 0;
volatile uint16_t min_adc = 1023;
volatile uint16_t max_adc = 0;
volatile uint16_t nb_valides = 0;

// --- Assignation des broches ---
const int PIN_ALIM = A9; // PK1 : tension fixe

#define ADMUX_COURANT ((1 << REFS0) | 6) // canal ADC14 = A14 (courant)
#define ADMUX_VITESSE ((1 << REFS0) | 7) // canal ADC15 = A15 (vitesse)

// Prédiviseur ADC /64 -> horloge ADC 250 kHz, une conversion = 52 µs
#define ADC_PRESCALER ((1 << ADPS2) | (1 << ADPS1))

volatile uint16_t tab_courant[NB_MAX];
volatile uint16_t tab_vitesse[NB_MAX];

// Tableaux de séquence multi-échelons
volatile uint32_t seq_fin_periodes[MAX_ETAPES];
volatile uint16_t seq_ocr[MAX_ETAPES];
volatile uint8_t  seq_nb_etapes = 0;
volatile uint8_t  seq_etape_courante = 0;

volatile uint16_t idx = 0;          // nombre de mesures enregistrées
volatile uint16_t nb_ech = 0;       // nombre de mesures demandé
volatile uint16_t n_dec = 1;        // 1 mesure toutes les n_dec périodes MLI
volatile uint16_t cpt_dec = 1;
volatile uint32_t periodes = 0;     // périodes MLI écoulées pendant l'acquisition
volatile uint16_t perdus = 0;       // déclenchements arrivés pendant le traitement
volatile uint8_t etape = 0;         // 0 : conversion du courant, 1 : conversion de la vitesse
volatile bool fini = true;

unsigned long t_debut_us = 0;
unsigned long t_fin_us = 0;


void setup() {
  Serial.begin(115200);
  pinMode(PIN_ALIM, OUTPUT);
  digitalWrite(PIN_ALIM, LOW); 
  delay(500);
  digitalWrite(PIN_ALIM, HIGH);

  // Configuration de la MLI (Timer 1, mode 9, phase et fréquence correctes)
  DDRB = 0xC0;  // PB7 et PB6 sortie, MLI sur OC1B = PB6
  DDRF = 0x00;

  TCCR1A = (1 << COM1B1) + (1 << WGM10);
  TCCR1B = (1 << ICNC1) + (1 << WGM13) + (1 << CS10);
  OCR1A = TN_h;
  OCR1B = 0;

  DDRA = 0x00;
  DDRC = 0x00;

  // Configuration de l'ADC
  ADMUX  = ADMUX_COURANT;
  ADCSRB = (1 << MUX5) | (1 << ADTS2) | (1 << ADTS1);
  DIDR2  = (1 << ADC14D) | (1 << ADC15D);
  ADCSRA = (1 << ADEN) | ADC_PRESCALER;
  ADCSRA |= (1 << ADSC);
  while (ADCSRA & (1 << ADSC)) { }
}


ISR(ADC_vect) {
  periodes++;

  // Changement de consigne PWM en mode séquence (avant ou à la fin d'un échelon)
  if (seq_nb_etapes > 1 && seq_etape_courante < seq_nb_etapes - 1) {
    if (periodes >= seq_fin_periodes[seq_etape_courante]) {
      seq_etape_courante++;
      OCR1B = seq_ocr[seq_etape_courante];
    }
  }

  uint16_t val = ADC;

  // On ignore la 1re conversion après changement de canal (si n_dec > 1)
  if (!(cpt_dec == n_dec && n_dec > 1)) {
    somme_adc += val;
    if (val < min_adc) min_adc = val;
    if (val > max_adc) max_adc = val;
    nb_valides++;
  }

  if (--cpt_dec == 0) {
    uint16_t resultat;
    if (nb_valides >= 3) {
      resultat = (somme_adc - min_adc - max_adc) / (nb_valides - 2);
    } else if (nb_valides > 0) {
      resultat = somme_adc / nb_valides;
    } else {
      resultat = val;
    }

    cpt_dec = n_dec;
    somme_adc = 0;
    min_adc = 1023;
    max_adc = 0;
    nb_valides = 0;

    if (etape == 0) {
      tab_courant[idx] = resultat;
      ADMUX = ADMUX_VITESSE;
      etape = 1;
    } else {
      tab_vitesse[idx] = resultat;
      ADMUX = ADMUX_COURANT;
      etape = 0;
      idx++;
      if (idx >= nb_ech) {
        ADCSRA &= ~((1 << ADATE) | (1 << ADIE));
        fini = true;
      }
    }
  }

  TIFR1 = (1 << TOV1);
}


// Fonction commune d'acquisition (1 étape pour 'A', N étapes pour 'S')
void executer_acquisition(uint16_t n, uint16_t nb) {
  n_dec = n;
  nb_ech = nb;
  cpt_dec = 1;
  idx = 0;
  periodes = 0;
  perdus = 0;
  etape = 0;
  seq_etape_courante = 0;
  fini = false;

  somme_adc = 0;
  min_adc = 1023;
  max_adc = 0;
  nb_valides = 0;

  ADMUX = ADMUX_COURANT;
  ADCSRA |= (1 << ADIF);

  noInterrupts();
  TIFR1 = (1 << TOV1);
  t_debut_us = micros();
  OCR1B = seq_ocr[0];
  ADCSRA |= (1 << ADATE) | (1 << ADIE);
  interrupts();

  while (!fini) { }
  t_fin_us = micros();
  OCR1B = 0; // moteur coupé en fin d'acquisition

  // En-tête unifié : DEBUT,<ocr_initial>,<n_dec>,<nb>,<TN_h>
  Serial.print("DEBUT,");
  Serial.print(seq_ocr[0]);
  Serial.print(',');
  Serial.print(n);
  Serial.print(',');
  Serial.print(nb);
  Serial.print(',');
  Serial.println(TN_h);

  for (uint16_t k = 0; k < nb; k++) {
    Serial.print(tab_courant[k]);
    Serial.print(',');
    Serial.println(tab_vitesse[k]);
  }

  Serial.print("FIN,");
  Serial.print(perdus);
  Serial.print(',');
  Serial.print(t_fin_us - t_debut_us);
  Serial.print(',');
  Serial.println(periodes);
}


void recevoirCommande() {
  if (Serial.available() > 0) {
    char message[512];
    size_t n = Serial.readBytesUntil('\n', message, sizeof(message) - 1);
    message[n] = '\0';

    while (n > 0 && (message[n - 1] == '\r' || message[n - 1] == ' ')) {
      message[--n] = '\0';
    }
    if (n == 0) return;

    // 1) Commande d'acquisition simple : "A,<OCR1B>,<N>,<NB>"
    if (message[0] == 'A') {
      unsigned int v, nd, nb;
      if (sscanf(message, "A,%u,%u,%u", &v, &nd, &nb) != 3
          || v > TN_h || nd < 1 || nb < 1 || nb > NB_MAX) {
        Serial.println("ERR,commande A invalide");
        return;
      }
      seq_nb_etapes = 1;
      seq_ocr[0] = v;
      seq_fin_periodes[0] = 0xFFFFFFFFUL;
      executer_acquisition(nd, nb);
      return;
    }

    // 2) Commande d'acquisition multi-échelons : "S,<N>,<NB>,<NB_ETAPES>,<P1>,<OCR1>,<P2>,<OCR2>,..."
    if (message[0] == 'S') {
      char *tok = strtok(message + 2, ",");
      if (!tok) { Serial.println("ERR,S manque n_dec"); return; }
      unsigned int nd = atoi(tok);

      tok = strtok(NULL, ",");
      if (!tok) { Serial.println("ERR,S manque nb"); return; }
      unsigned int nb = atoi(tok);

      tok = strtok(NULL, ",");
      if (!tok) { Serial.println("ERR,S manque nb_etapes"); return; }
      unsigned int nb_et = atoi(tok);

      if (nd < 1 || nb < 1 || nb > NB_MAX || nb_et < 1 || nb_et > MAX_ETAPES) {
        Serial.println("ERR,parametres S hors limites");
        return;
      }

      for (unsigned int i = 0; i < nb_et; i++) {
        char *tok_p = strtok(NULL, ",");
        char *tok_v = strtok(NULL, ",");
        if (!tok_p || !tok_v) {
          Serial.println("ERR,S etapes incompletes");
          return;
        }
        uint32_t p_fin = strtoul(tok_p, NULL, 10);
        unsigned int ocr_val = atoi(tok_v);
        if (ocr_val > TN_h) {
          Serial.println("ERR,S OCR1B > TOP");
          return;
        }
        seq_fin_periodes[i] = p_fin;
        seq_ocr[i] = ocr_val;
      }

      seq_nb_etapes = nb_et;
      executer_acquisition(nd, nb);
      return;
    }

    // 3) Consigne directe : "<OCR1B>"
    for (unsigned int i = 0; i < n; i++) {
      if (!isDigit(message[i])) return;
    }

    int valeur = constrain(atoi(message), 0, TN_h);
    OCR1B = valeur;
    Serial.print("Nouveau OCR1B = ");
    Serial.println(OCR1B);
  }
}


void loop() {
  recevoirCommande();
}