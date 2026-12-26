"""Costanti dell'integrazione Giri."""

from __future__ import annotations

DOMAIN = "giri"

# Persone
CONF_PERSONE = "persone"
CONF_CHIAVE = "chiave"
CONF_NOME = "nome"
CONF_PERSONA = "persona"
CONF_SERVIZIO = "servizio"
CONF_BOX = "box"
CONF_GPS = "gps"

# Casa
CONF_ANTIFURTO = "antifurto"
CONF_PORTA = "porta"
CONF_CANCELLETTO = "cancelletto"
CONF_LUCE_GARAGE = "luce_garage"
CONF_LUCE_TAVOLO = "luce_tavolo"
CONF_LED_SALA = "led_sala"
CONF_LUCE_VIALETTO = "luce_vialetto"
CONF_CASA_CHIUSA = "casa_chiusa"
CONF_FASCIA = "fascia_oraria"
CONF_SOLE = "sole"
CONF_SCRIPT_TAPPARELLE = "script_tapparelle_notte"
CONF_SCRIPT_ARRIVO = "script_apri_casa_arrivo"
CONF_SCRIPT_FARETTI = "script_faretti_vialetto"
CONF_TAPPARELLE = "tapparelle"
CONF_LUCI_BOX = "luci_box"
CONF_LUCI_CASA = "luci_casa"
CONF_DIARIO = "diario"
CONF_URL = "url_antifurto"
CONF_SEGNO = "segno_comando"

CONF_TESTI = "testi"

# Modalità
CONF_MODALITA = "modalita"
CONF_SPECCHIO = "specchio"
MODALITA_OSSERVAZIONE = "osservazione"
MODALITA_ATTIVA = "attiva"

# Tempi
CONF_ATTESA = "attesa_minuti"
CONF_RISPOSTA = "risposta_minuti"
CONF_LUCE_LUNGA = "luce_lunga_minuti"
CONF_DOPO_PORTA = "dopo_porta_secondi"
CONF_CONFERMA = "conferma_secondi"
CONF_ERA_TOTALE = "era_totale_secondi"
CONF_FINESTRA = "finestra_comando_secondi"

PREDEFINITI_TEMPI = {
    CONF_ATTESA: 10,
    CONF_RISPOSTA: 30,
    CONF_LUCE_LUNGA: 30,
    CONF_DOPO_PORTA: 15,
    CONF_CONFERMA: 20,
    CONF_ERA_TOTALE: 180,
    CONF_FINESTRA: 60,
}

# Funzioni che si possono spegnere (accese = come i giri YAML del 15/10)
CONF_CEDI = "cedi_domanda"
CONF_RIPROVA = "riprova_in_cammino"
CONF_NOBOX = "passa_a_no_box"

PREDEFINITI_OPZIONI = {
    CONF_CEDI: True,
    CONF_RIPROVA: True,
    CONF_NOBOX: True,
}

PANNELLO_URL = "entra-esci"
PANNELLO_STATICO = "/giri_statico"

# Osservazione: gli script e le automazioni YAML che oggi fanno i giri
CONF_OSS_BOX_ESCI = "oss_box_esci"
CONF_OSS_BOX_ENTRA = "oss_box_entra"
CONF_OSS_BOX_ANNULLA = "oss_box_annulla"
CONF_OSS_CASA_ESCI = "oss_casa_esci"
CONF_OSS_CASA_ENTRA = "oss_casa_entra"
CONF_OSS_CASA_ANNULLA = "oss_casa_annulla"
CONF_OSS_AUTOMAZIONI = "oss_automazioni"

SCRIPT_OSSERVATI = {
    CONF_OSS_BOX_ESCI: "box_esci",
    CONF_OSS_BOX_ENTRA: "box_entra",
    CONF_OSS_BOX_ANNULLA: "box_annulla",
    CONF_OSS_CASA_ESCI: "casa_esci",
    CONF_OSS_CASA_ENTRA: "casa_entra",
    CONF_OSS_CASA_ANNULLA: "casa_annulla",
}

# Tag delle notifiche che appartengono ai giri (per il confronto)
TAG_GIRI = ("box", "box_avviso", "casa", "cancelletto", "totale_avviso", "tapparelle_non_chiuse")

SCENA_FOTO_BOX = "foto_box"
SCENA_FOTO_CASA = "foto_casa"

AVVISO_YAML = "yaml_acceso"

SERVIZIO_REGISTRO = "registro"
SERVIZIO_AZZERA = "azzera"
SERVIZIO_TASTO = "tasto"

TASTI = ("box_esci", "box_entra", "box_annulla", "casa_esci", "casa_entra", "casa_annulla")
