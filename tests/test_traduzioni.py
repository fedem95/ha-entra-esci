"""Ogni pagina e ogni campo della configurazione ha il suo testo, in tutte le lingue."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.giri import config_flow as cf
from custom_components.giri.const import PREDEFINITI_OPZIONI, PREDEFINITI_TEMPI
from custom_components.giri.motore import SEGNAPOSTO, TESTI
from custom_components.giri.pannello import RIFIUTI

BASE = Path(cf.__file__).parent
PERSONA = {"persona", "servizio", "box", "gps"}
CAMPI = {
    "config": {
        "user": set(cf.CASA), "persona": PERSONA, "facoltative": set(cf.FACOLTATIVE),
        "osservazione": set(cf.OSSERVATI), "altro": set(),
    },
    "options": {
        "init": set(), "casa": set(cf.CASA), "facoltative": set(cf.FACOLTATIVE), "osservati": set(cf.OSSERVATI),
        "persone": set(), "persona": PERSONA, "scegli": {"chi"}, "togli": {"chi"},
        "modifica": {"nome", "servizio", "box", "gps"},
        "tempi": {*PREDEFINITI_TEMPI, *PREDEFINITI_OPZIONI}, "testi": set(TESTI), "modalita": {"modalita", "specchio"},
    },
}


@pytest.mark.parametrize("nome", ["strings.json", "translations/it.json", "translations/en.json"])
def test_testi_completi(nome: str) -> None:
    s = json.loads((BASE / nome).read_text())
    for flusso, passi in CAMPI.items():
        assert set(s[flusso]["step"]) == set(passi)
        for passo, campi in passi.items():
            assert set(s[flusso]["step"][passo].get("data", {})) == campi, f"{flusso}.{passo}"
            menu = s[flusso]["step"][passo].get("menu_options", {})
            assert not set(menu) - set(passi) - {"attiva"}, f"{flusso}.{passo}"
    errori = s["options"]["error"]
    assert {"segnaposto", "persona_doppia", "persona_senza_utente", *RIFIUTI} <= set(errori)
    # I segnaposto accettati sono spiegati accanto al campo
    aiuti = s["options"]["step"]["testi"]["data_description"]
    for chiave, parole in SEGNAPOSTO.items():
        for parola in parole:
            assert f"[{parola}]" in aiuti[chiave] and f"[{parola}]" in TESTI[chiave]
