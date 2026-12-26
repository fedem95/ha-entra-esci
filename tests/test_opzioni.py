"""Dopo il primo avvio si cambia tutto dal menu delle opzioni, una pagina alla volta."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.giri.const import DOMAIN
from custom_components.giri.motore import TESTI

DATI = {
    "persone": [
        {"chiave": "anna", "nome": "Anna", "persona": "person.anna", "servizio": "notify.telefono_anna",
         "box": "binary_sensor.box_anna", "gps": ""},
        {"chiave": "bruno", "nome": "Bruno", "persona": "person.bruno", "servizio": "notify.telefono_bruno",
         "box": "binary_sensor.box_bruno", "gps": ""},
    ],
    "antifurto": "alarm_control_panel.casa",
    "porta": "binary_sensor.porta",
    "luce_garage": "light.garage",
    "diario": "input_text.diario",
    "modalita": "attiva",
}


@pytest.fixture
async def entry(hass: HomeAssistant) -> MockConfigEntry:
    for chi in ("anna", "bruno", "carla"):
        hass.states.async_set(f"person.{chi}", "home", {"user_id": f"u-{chi}", "friendly_name": chi.title()})
    hass.states.async_set("alarm_control_panel.casa", "armed_away")
    e = MockConfigEntry(domain=DOMAIN, data=DATI, options={"attesa_minuti": 7})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def _pagina(hass: HomeAssistant, entry: MockConfigEntry, *passi: str) -> dict[str, Any]:
    r = await hass.config_entries.options.async_init(entry.entry_id)
    assert r["type"] is FlowResultType.MENU
    for passo in passi:
        r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": passo})
    return r


async def _scrivi(hass: HomeAssistant, r: dict[str, Any], dati: dict[str, Any]) -> dict[str, Any]:
    r = await hass.config_entries.options.async_configure(r["flow_id"], dati)
    await hass.async_block_till_done()
    return r


async def test_ogni_pagina_si_apre(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    for passo in ("casa", "facoltative", "tempi", "testi", "osservati", "modalita"):
        r = await _pagina(hass, entry, passo)
        assert (r["type"], r["step_id"]) == (FlowResultType.FORM, passo)
        hass.config_entries.options.async_abort(r["flow_id"])


async def test_casa_si_cambia_e_si_svuota_senza_perdere_il_resto(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    r = await _pagina(hass, entry, "casa")
    r = await _scrivi(hass, r, {"antifurto": "alarm_control_panel.nuovo", "porta": "binary_sensor.porta"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    imp = entry.runtime_data.imp
    assert imp.antifurto == "alarm_control_panel.nuovo"
    assert imp.luce_garage == "" and imp.diario == ""  # svuotati
    assert imp.attesa == 7 * 60  # di un'altra pagina: resta
    assert [p.nome for p in imp.persone] == ["Anna", "Bruno"]


async def test_persone_aggiungi_modifica_togli(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    r = await _pagina(hass, entry, "persone", "persona")
    r = await _scrivi(hass, r, {"persona": "person.anna", "servizio": "notify.x"})
    assert r["errors"] == {"persona": "persona_doppia"}
    await _scrivi(hass, r, {"persona": "person.carla", "servizio": "notify.telefono_carla"})
    assert [p.chiave for p in entry.runtime_data.imp.persone] == ["anna", "bruno", "carla"]
    assert hass.states.get("sensor.giri_box_carla").state == "nessuna"

    r = await _pagina(hass, entry, "persone", "scegli")
    r = await _scrivi(hass, r, {"chi": "bruno"})
    assert r["step_id"] == "modifica"
    await _scrivi(hass, r, {"nome": "Papà", "servizio": "notify.altro"})
    bruno = entry.runtime_data.imp.persone[1]
    assert (bruno.chiave, bruno.nome, bruno.servizio, bruno.box) == ("bruno", "Papà", "notify.altro", "")
    assert bruno.persona == "person.bruno"

    r = await _pagina(hass, entry, "persone", "togli")
    await _scrivi(hass, r, {"chi": "bruno"})
    assert [p.chiave for p in entry.runtime_data.imp.persone] == ["anna", "carla"]
    assert er.async_get(hass).async_get("sensor.giri_box_bruno") is None
    assert er.async_get(hass).async_get("sensor.giri_box_anna") is not None


async def test_non_si_toglie_una_persona_a_giro_aperto(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.runtime_data.motore.box_esci("u-bruno")
    r = await _pagina(hass, entry, "persone", "togli")
    r = await _scrivi(hass, r, {"chi": "bruno"})
    assert r["errors"] == {"base": "giro_in_corso"}


async def test_testi_su_misura(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    r = await _pagina(hass, entry, "testi")
    nuovi = {**TESTI, "domanda_casa": "Metto l'allarme?", "altro_in_giro": "Occhio, [chi]!", "tasto_ignora": ""}
    sbagliati = {**nuovi, "domanda_box": "Ciao [nome]"}
    r = await _scrivi(hass, r, sbagliati)
    assert r["errors"] == {"domanda_box": "segnaposto"}
    await _scrivi(hass, r, nuovi)
    # Si salvano solo i testi cambiati: gli altri seguono quelli originali
    assert entry.options["testi"] == {"domanda_casa": "Metto l'allarme?", "altro_in_giro": "Occhio, [chi]!"}
    m = entry.runtime_data.motore
    assert m._t("altro_in_giro", chi="Anna sta uscendo") == "Occhio, Anna sta uscendo!"
    assert m._t("tasto_ignora") == "Ignora"


async def test_tempi(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    r = await _pagina(hass, entry, "tempi")
    dati = {str(k): k.default() for k in r["data_schema"].schema}
    assert dati["attesa_minuti"] == 7
    await _scrivi(hass, r, {**dati, "risposta_minuti": 45, "passa_a_no_box": False})
    imp = entry.runtime_data.imp
    assert (imp.attesa, imp.risposta, imp.passa_a_no_box) == (420, 2700, False)
