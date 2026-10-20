"""Comandi websocket del pannello Entra/Esci."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.giri.const import DOMAIN

DATI = {
    "persone": [
        {"chiave": "anna", "nome": "Anna", "persona": "person.anna", "servizio": "notify.telefono_anna",
         "box": "binary_sensor.box_anna", "gps": ""},
    ],
    "antifurto": "alarm_control_panel.casa",
    "porta": "binary_sensor.porta",
    "diario": "input_text.diario",
}


async def _prepara(hass: HomeAssistant, modalita: str) -> MockConfigEntry:
    hass.states.async_set("person.anna", "home", {"user_id": "u-anna"})
    hass.states.async_set("alarm_control_panel.casa", "armed_away")
    entry = MockConfigEntry(domain=DOMAIN, data={**DATI, "modalita": modalita})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_iscrizione_e_blocchi_in_osservazione(hass: HomeAssistant, hass_ws_client) -> None:
    await _prepara(hass, "osservazione")
    ws = await hass_ws_client(hass)

    await ws.send_json({"id": 1, "type": "giri/iscriviti"})
    assert (await ws.receive_json())["success"]
    evento = (await ws.receive_json())["event"]
    assert evento["osservazione"] is True
    assert evento["persone"][0]["nome"] == "Anna"
    assert evento["tempi"]["attesa_minuti"] == 10
    assert evento["opzioni"] == {"cedi_domanda": True, "riprova_in_cammino": True, "passa_a_no_box": True}

    await ws.send_json({"id": 2, "type": "giri/imposta", "tempi": {"attesa_minuti": 12}})
    risposta = await ws.receive_json()
    assert not risposta["success"] and risposta["error"]["code"] == "osservazione"

    await ws.send_json({"id": 3, "type": "giri/annulla", "tipo": "casa"})
    risposta = await ws.receive_json()
    assert not risposta["success"] and risposta["error"]["code"] == "osservazione"

    await ws.send_json({"id": 4, "type": "giri/registro", "ore": 2})
    assert (await ws.receive_json())["result"] == {"righe": []}


async def test_imposta_in_modalita_attiva(hass: HomeAssistant, hass_ws_client) -> None:
    entry = await _prepara(hass, "attiva")
    ws = await hass_ws_client(hass)
    await ws.send_json(
        {"id": 1, "type": "giri/imposta", "tempi": {"attesa_minuti": 12}, "opzioni": {"cedi_domanda": False}}
    )
    assert (await ws.receive_json())["success"]
    await hass.async_block_till_done()
    assert entry.options["attesa_minuti"] == 12
    giri = entry.runtime_data
    assert giri.imp.attesa == 12 * 60
    assert giri.imp.cedi_domanda is False
