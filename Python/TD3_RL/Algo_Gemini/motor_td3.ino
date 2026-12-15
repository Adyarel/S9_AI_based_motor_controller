// ATmega2560 - Interface temps réel MLI & ADC pour commande IA (Option A)
#define PIN_ALIM A9
#define ADMUX_COURANT ((1 << REFS0) | 6) // ADC14 (A14)
#define ADMUX_VITESSE ((1 << REFS0) | 7) // ADC15 (A15)
#define ADC_PRESCALER ((1 << ADPS2) | (1 << ADPS1)) // /64 -> 250 kHz

volatile uint16_t pwm_top = 799;
volatile uint16_t i_max_adc = 850;
volatile uint16_t mes_courant = 0;
volatile uint16_t mes_vitesse = 0;
volatile bool defaut_courant = false;

volatile uint32_t somme_adc = 0;
volatile uint16_t min_adc = 1023, max_adc = 0;
volatile uint8_t cpt_ech = 0, canal = 0;
unsigned long dernier_msg_ms = 0;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_ALIM, OUTPUT);
  digitalWrite(PIN_ALIM, LOW);
  delay(200);
  digitalWrite(PIN_ALIM, HIGH);

  // Timer 1 : MLI Phase & Fréquence correctes (Mode 9), sortie OC1B (PB6)
  DDRB |= (1 << PB7) | (1 << PB6);
  TCCR1A = (1 << COM1B1) | (1 << WGM10);
  TCCR1B = (1 << ICNC1) | (1 << WGM13) | (1 << CS10);
  OCR1A = pwm_top;
  OCR1B = 0;

  // ADC déclenché sur Timer 1 Overflow (TOV1)
  ADMUX = ADMUX_COURANT;
  ADCSRB = (1 << MUX5) | (1 << ADTS2) | (1 << ADTS1);
  DIDR2 = (1 << ADC14D) | (1 << ADC15D);
  ADCSRA = (1 << ADEN) | (1 << ADATE) | (1 << ADIE) | ADC_PRESCALER;
  TIFR1 = (1 << TOV1);
}

ISR(ADC_vect) {
  uint16_t val = ADC;
  if (cpt_ech > 0) { // Ignore 1re conversion après changement de multiplexeur
    somme_adc += val;
    if (val < min_adc) min_adc = val;
    if (val > max_adc) max_adc = val;
  }

  if (++cpt_ech >= 6) { // Moyenne élaguée sur 5 échantillons valides (rejette min et max)
    uint16_t filtre = (somme_adc - min_adc - max_adc) / 3;
    somme_adc = 0; min_adc = 1023; max_adc = 0; cpt_ech = 0;

    if (canal == 0) {
      mes_courant = filtre;
      if (filtre > i_max_adc) {
        OCR1B = 0;
        defaut_courant = true;
      }
      ADMUX = ADMUX_VITESSE;
      canal = 1;
    } else {
      mes_vitesse = filtre;
      ADMUX = ADMUX_COURANT;
      canal = 0;
    }
  }
  TIFR1 = (1 << TOV1);
}

void loop() {
  // Sécurité watchdog : coupe le moteur si le PC ne répond plus (> 100 ms)
  if (OCR1B > 0 && (millis() - dernier_msg_ms > 100)) {
    OCR1B = 0;
  }

  if (!Serial.available()) return;
  char buf[48];
  size_t n = Serial.readBytesUntil('\n', buf, sizeof(buf) - 1);
  buf[n] = '\0';
  dernier_msg_ms = millis();

  unsigned int p1, p2;
  if (sscanf(buf, "U,%u", &p1) == 1) {
    if (defaut_courant) {
      OCR1B = 0;
      Serial.println("ERR,SURINTENSITE");
      return;
    }
    OCR1B = constrain(p1, 0, pwm_top);
    noInterrupts();
    uint16_t c = mes_courant, v = mes_vitesse;
    interrupts();
    Serial.print("M,"); Serial.print(c); Serial.print(','); Serial.println(v);
  } else if (sscanf(buf, "C,%u,%u", &p1, &p2) == 2 && p1 >= 100) {
    noInterrupts();
    OCR1B = 0;
    pwm_top = p1;
    i_max_adc = p2;
    OCR1A = pwm_top;
    defaut_courant = false;
    interrupts();
    Serial.println("OK,CFG");
  }
}