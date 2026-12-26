"""Quello che succede quando l'integrazione si ricarica o Home Assistant riparte a metà di un giro."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Context, CoreState, HomeAssistant, ServiceCall
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.giri import pannello
from custom_components.giri.const import DOMAIN

DATI = {
    "persone": [
        {"chiave": "anna", "nome": "Anna", "persona": "person.anna", "servizio": "notify.telefono_anna",
         "box": "binary_sensor.box_anna", "gps": ""},
    ],
    "antifurto": "alarm_control_panel.casa",
    "porta": "binary_sensor.porta",
    "luce_garage": "light.garage",
    "diario": "input_text.diario",
    "luci_box": ["light.salotto"],
    "modalita": "attiva",
}


@pytest.fixture
async def chiamate(hass: HomeAssistant) -> list[tuple[str, dict[str, Any]]]:
    fatte: list[tuple[str, dict[str, Any]]] = []

    def finto(nome: str):
        async def _srv(call: ServiceCall) -> None:
            fatte.append((nome, dict(call.data)))
            if nome == "scene.create":
                hass.states.async_set(f"scene.{call.data['scene_id']}", "scening")
        return _srv

    for nome in ("notify.telefono_anna", "logbook.log", "light.turn_on", "light.turn_off", "scene.create",
                 "scene.turn_on", "alarm_control_panel.alarm_arm_home", "alarm_control_panel.alarm_arm_away"):
        hass.services.async_register(*nome.split("."), finto(nome))
    hass.states.async_set("person.anna", "home", {"user_id": "u-anna", "friendly_name": "Anna"})
    hass.states.async_set("alarm_control_panel.casa", "armed_home")
    hass.states.async_set("binary_sensor.box_anna", "off")
    return fatte


async def _entry(hass: HomeAssistant, **altro: Any) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, data={**DATI, **altro})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def _tasto(hass: HomeAssistant, **dati: Any) -> None:
    await hass.services.async_call("giri", "tasto", dati, blocking=True, context=Context(user_id="u-anna"))


async def _finisci(hass: HomeAssistant) -> None:
    for _ in range(50):
        await hass.async_block_till_done()


def _messaggi(chiamate: list[tuple[str, dict[str, Any]]]) -> list[str]:
    return [d["message"] for n, d in chiamate if n in ("notify.telefono_anna", "logbook.log")]


async def test_il_pannello_aperto_vede_la_modalita_nuova(hass: HomeAssistant, chiamate, hass_ws_client) -> None:
    await _entry(hass, modalita="osservazione")
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "giri/iscriviti"})
    assert (await ws.receive_json())["success"]
    assert (await ws.receive_json())["event"]["modalita"] == "osservazione"
    await ws.send_json({"id": 2, "type": "giri/modalita", "modalita": "attiva", "specchio": False})
    viste = []
    try:
        while "attiva" not in viste:
            async with asyncio.timeout(1):
                m = await ws.receive_json()
            viste.append(m["event"]["modalita"] if m["type"] == "event" else m["type"])
    except TimeoutError:
        pass
    assert viste[-1] == "attiva"


async def test_la_voce_di_menu_resta_durante_la_ricarica(hass: HomeAssistant, chiamate, monkeypatch) -> None:
    """Chi salva o cambia modalità sta guardando il pannello: non deve sparirgli sotto."""
    tolte = []
    monkeypatch.setattr(pannello, "togli", lambda _hass: tolte.append(1))
    e = await _entry(hass)
    hass.config_entries.async_update_entry(e, options={"attesa_minuti": 8})
    await hass.async_block_till_done()
    assert e.runtime_data.imp.attesa == 480 and tolte == []
    assert await hass.config_entries.async_unload(e.entry_id)
    assert tolte == [1]


async def test_ricarica_mentre_la_centrale_conferma(hass: HomeAssistant, chiamate, freezer) -> None:
    """«Inserisci Totale» premuto e integrazione ricaricata nei secondi di attesa: la conferma arriva lo stesso."""
    e = await _entry(hass)
    await _tasto(hass, tasto="box_esci")
    m = e.runtime_data.motore
    m.box_cambiato("binary_sensor.box_anna", "on")
    m.box_cambiato("binary_sensor.box_anna", "off")
    m.risposta("BOX_TOTALE")
    await _finisci(hass)
    assert await hass.config_entries.async_reload(e.entry_id)
    chiamate.clear()
    hass.states.async_set("alarm_control_panel.casa", "armed_away")
    await _finisci(hass)
    assert "Totale inserito." in _messaggi(chiamate)
    assert e.runtime_data.motore.fermo()


async def test_ricarica_senza_risposta_della_centrale(hass: HomeAssistant, chiamate, freezer) -> None:
    e = await _entry(hass)
    await _tasto(hass, tasto="box_esci")
    m = e.runtime_data.motore
    m.box_cambiato("binary_sensor.box_anna", "on")
    m.box_cambiato("binary_sensor.box_anna", "off")
    m.risposta("BOX_TOTALE")
    await _finisci(hass)
    assert await hass.config_entries.async_reload(e.entry_id)
    chiamate.clear()
    freezer.tick(timedelta(seconds=30))
    async_fire_time_changed(hass)
    await _finisci(hass)
    assert any("non ha inserito il Totale" in x for x in _messaggi(chiamate))
    assert e.runtime_data.motore.fermo()


async def test_annulla_e_reimposta_dopo_una_ricarica(hass: HomeAssistant, chiamate) -> None:
    """La fotografia della casa è una scena di Home Assistant: ricaricando l'integrazione c'è ancora."""
    e = await _entry(hass)
    await _tasto(hass, tasto="box_esci", chiudi_casa=True)
    await _finisci(hass)
    assert await hass.config_entries.async_reload(e.entry_id)
    chiamate.clear()
    await _tasto(hass, tasto="box_annulla", reimposta=True)
    await _finisci(hass)
    assert ("scene.turn_on", {"entity_id": ["scene.foto_box"]}) in [
        (n, {"entity_id": [d["entity_id"]] if isinstance(d.get("entity_id"), str) else d.get("entity_id")})
        for n, d in chiamate
    ]


async def test_scadenze_passate_durante_il_riavvio(hass: HomeAssistant, chiamate, freezer) -> None:
    """I 10 minuti finiscono mentre Home Assistant riparte: la domanda aspetta che sia tutto pronto."""
    hass.states.async_set("alarm_control_panel.casa", "armed_away")
    e = await _entry(hass)
    await _tasto(hass, tasto="box_esci")
    hass.states.async_set("alarm_control_panel.casa", "armed_home")
    await _finisci(hass)
    assert await hass.config_entries.async_unload(e.entry_id)
    freezer.tick(timedelta(minutes=11))
    chiamate.clear()
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(e.entry_id)
    async_fire_time_changed(hass)
    await _finisci(hass)
    assert _messaggi(chiamate) == []
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    async_fire_time_changed(hass)
    await _finisci(hass)
    assert any("Il box non si è aperto" in x for x in _messaggi(chiamate))
