"""Modalità attiva: passaggio dallo YAML e ritorno, aiutanti specchiati, registro, comandi a vuoto."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.giri.collegamento import CambioRifiutato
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
}
VECCHI = {"oss_automazioni": ["automation.vecchi_giri"], "oss_box_esci": "script.box_esci"}


class Chiamate(list):
    """I servizi della casa finta: registra le chiamate e, se chiesto, li fa fallire."""

    rotti: set[str]

    def nomi(self) -> list[str]:
        return [n for n, _ in self]


@pytest.fixture
async def chiamate(hass: HomeAssistant) -> Chiamate:
    c = Chiamate()
    c.rotti = set()

    def finto(nome: str):
        async def _srv(call: ServiceCall) -> None:
            c.append((nome, dict(call.data)))
            if nome in c.rotti:
                raise HomeAssistantError("rotto")
            if nome.startswith("alarm_control_panel."):
                stato = {"alarm_arm_home": "armed_home", "alarm_arm_away": "armed_away"}[call.service]
                hass.states.async_set("alarm_control_panel.casa", stato)
        return _srv

    for nome in ("notify.telefono_anna", "logbook.log", "light.turn_on", "light.turn_off", "lock.open",
                 "alarm_control_panel.alarm_arm_home", "alarm_control_panel.alarm_arm_away"):
        dominio, servizio = nome.split(".")
        hass.services.async_register(dominio, servizio, finto(nome))
    hass.states.async_set("person.anna", "home", {"user_id": "u-anna", "friendly_name": "Anna"})
    hass.states.async_set("alarm_control_panel.casa", "armed_away")
    hass.states.async_set("binary_sensor.box_anna", "off")
    return c


async def _entry(hass: HomeAssistant, modalita: str, **altro: Any) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, data={**DATI, "modalita": modalita, **altro})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def _vecchi_giri(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "1", "alias": "Vecchi giri", "triggers": [{"trigger": "event", "event_type": "mai"}], "actions": []}
    ]})
    await hass.async_block_till_done()


async def _box_esci(hass: HomeAssistant) -> None:
    await hass.services.async_call("giri", "tasto", {"tasto": "box_esci"}, blocking=True,
                                   context=Context(user_id="u-anna"))
    await hass.async_block_till_done(wait_background_tasks=False)


async def _svuota(hass: HomeAssistant, e: MockConfigEntry) -> None:
    for _ in range(50):
        await hass.async_block_till_done()


async def test_andata_e_ritorno(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """Un gesto solo per passare, uno per tornare: le automazioni dei vecchi giri seguono."""
    await _vecchi_giri(hass)
    e = await _entry(hass, "osservazione", **VECCHI)
    await e.runtime_data.cambia_modalita("attiva", True)
    await hass.async_block_till_done()
    assert not e.runtime_data.osservazione and e.runtime_data.specchio is not None
    assert hass.states.is_state("automation.vecchi_giri", "off")
    assert hass.states.get("sensor.giri_differenze").attributes["modalita"] == "attiva"

    await e.runtime_data.cambia_modalita("osservazione", True)
    await hass.async_block_till_done()
    assert e.runtime_data.osservazione and e.runtime_data.specchio is None
    assert hass.states.is_state("automation.vecchi_giri", "on")


async def test_non_si_passa_a_giro_aperto(hass: HomeAssistant, chiamate: Chiamate) -> None:
    await _vecchi_giri(hass)
    e = await _entry(hass, "osservazione", **VECCHI)
    e.runtime_data.motore.box_esci("u-anna")
    with pytest.raises(CambioRifiutato, match="giro_in_corso"):
        await e.runtime_data.cambia_modalita("attiva", False)
    assert e.runtime_data.osservazione
    assert hass.states.is_state("automation.vecchi_giri", "on")


async def test_dalla_pagina_modalita(hass: HomeAssistant, chiamate: Chiamate) -> None:
    await _vecchi_giri(hass)
    e = await _entry(hass, "osservazione", **VECCHI)
    r = await hass.config_entries.options.async_init(e.entry_id)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "modalita"})
    e.runtime_data.motore.box_esci("u-anna")
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"modalita": "attiva", "specchio": True})
    assert r["errors"] == {"base": "giro_in_corso"}
    e.runtime_data.motore.azzera()
    await hass.config_entries.options.async_configure(r["flow_id"], {"modalita": "attiva", "specchio": True})
    await hass.async_block_till_done()
    assert not e.runtime_data.osservazione
    assert hass.states.is_state("automation.vecchi_giri", "off")


async def test_dal_pannello(hass: HomeAssistant, chiamate: Chiamate, hass_ws_client) -> None:
    await _vecchi_giri(hass)
    e = await _entry(hass, "osservazione", **VECCHI)
    ws = await hass_ws_client(hass)
    msg = {"type": "giri/modalita", "modalita": "attiva", "specchio": False}
    e.runtime_data.motore.box_esci("u-anna")
    await ws.send_json({"id": 1, **msg})
    risposta = await ws.receive_json()
    assert not risposta["success"] and risposta["error"]["code"] == "giro_in_corso"
    e.runtime_data.motore.azzera()
    await ws.send_json({"id": 2, **msg})
    assert (await ws.receive_json())["success"]
    await hass.async_block_till_done()
    assert not e.runtime_data.osservazione


async def test_yaml_riacceso_avvisa(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """Se qualcuno riaccende una vecchia automazione le azioni si farebbero due volte: si vede subito."""
    await _vecchi_giri(hass)
    e = await _entry(hass, "attiva", **VECCHI)
    problemi = ir.async_get(hass)
    assert problemi.async_get_issue(DOMAIN, "yaml_acceso") is not None
    assert e.runtime_data.fotografia()["yaml_accese"] == ["automation.vecchi_giri"]
    await hass.services.async_call("automation", "turn_off", {"entity_id": "automation.vecchi_giri"}, blocking=True)
    await hass.async_block_till_done()
    assert problemi.async_get_issue(DOMAIN, "yaml_acceso") is None


async def test_il_confronto_si_ferma(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """In modalità attiva le azioni sono «eseguite», non differenze; se una fallisce le altre si fanno."""
    e = await _entry(hass, "attiva")
    chiamate.rotti = {"alarm_control_panel.alarm_arm_home"}
    await _box_esci(hass)
    await _svuota(hass, e)
    assert chiamate.nomi() == ["alarm_control_panel.alarm_arm_home", "light.turn_on"]
    r = e.runtime_data.registro
    r.chiudi_scadute(10**12)
    assert [v["esito"] for v in r.voci] == ["fallita", "eseguita"]
    assert r.differenze == 0 and r.contatori["concordi"] == 0


async def test_voci_vuote_niente_comandi(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """Una casa con il minimo: né luci, né cancelletto, né diario. Nessun comando a vuoto."""
    e = await _entry(hass, "attiva", luce_garage="", diario="")
    m = e.runtime_data.motore
    m.box_esci("u-anna", chiudi_casa=True)
    m.box_cambiato("binary_sensor.box_anna", "on")
    m.box_cambiato("binary_sensor.box_anna", "off")
    m.risposta("BOX_NO")
    hass.states.async_set("alarm_control_panel.casa", "disarmed")
    m.casa_entra("u-anna")
    m.porta_cambiata("on")
    await _svuota(hass, e)
    assert set(chiamate.nomi()) <= {"notify.telefono_anna", "alarm_control_panel.alarm_arm_home"}
    assert not any("Cancelletto" in str(d) for _, d in chiamate)
    assert m.fermo()


async def test_specchio(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """Gli aiutanti seguono il giro; quelli che non esistono si saltano; spento, non si toccano."""
    assert await async_setup_component(hass, "input_select", {"input_select": {
        "box_fase": {"options": ["nessuna", "in_corso", "risposta"], "initial": "nessuna"},
        "box_fase_anna": {"options": ["nessuna", "esci_attesa", "esci_aperto"], "initial": "nessuna"},
    }})
    assert await async_setup_component(hass, "input_text", {"input_text": {"box_descrizione_anna": {"max": 255}}})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"box_rimettere_totale": {}}})
    assert await async_setup_component(hass, "timer", {"timer": {"box_anna": {}, "box": {}}})
    e = await _entry(hass, "attiva", specchio=True)
    assert len(e.runtime_data.specchio.trovati()) == 6
    await _box_esci(hass)
    await _svuota(hass, e)
    stato = lambda x: hass.states.get(x).state  # noqa: E731
    assert (stato("input_select.box_fase"), stato("input_select.box_fase_anna")) == ("in_corso", "esci_attesa")
    assert stato("input_text.box_descrizione_anna").startswith("Uscita in macchina · ")
    assert stato("input_boolean.box_rimettere_totale") == "on"
    t = hass.states.get("timer.box_anna")
    assert t.state == "active" and t.attributes["duration"] in ("0:10:00", "0:09:59")

    e.runtime_data.motore.box_cambiato("binary_sensor.box_anna", "on")
    e.runtime_data.motore.box_cambiato("binary_sensor.box_anna", "off")
    await _svuota(hass, e)
    assert (stato("input_select.box_fase"), stato("input_select.box_fase_anna")) == ("risposta", "nessuna")
    assert (stato("timer.box_anna"), stato("timer.box")) == ("idle", "active")

    hass.config_entries.async_update_entry(e, options={"specchio": False})
    await hass.async_block_till_done()
    e.runtime_data.motore.risposta("BOX_NO")
    await _svuota(hass, e)
    assert stato("input_select.box_fase") == "risposta"
    await hass.services.async_call("timer", "cancel", {"entity_id": "timer.box"}, blocking=True)


async def test_riavvio_a_giro_aperto(hass: HomeAssistant, chiamate: Chiamate, freezer) -> None:
    """Ricaricata a metà giro, l'integrazione riprende da dov'era e finisce il giro."""
    e = await _entry(hass, "attiva")
    await _box_esci(hass)
    freezer.tick(timedelta(minutes=2))
    assert await hass.config_entries.async_reload(e.entry_id)
    m = e.runtime_data.motore
    assert m.s.box["anna"].fase == "esci_attesa" and m.attiva("attesa:anna")
    chiamate.clear()
    hass.states.async_set("binary_sensor.box_anna", "on")
    await _svuota(hass, e)
    hass.states.async_set("binary_sensor.box_anna", "off")
    await _svuota(hass, e)
    assert any(d.get("message") == "Box richiuso. Rimetto il Totale?" for _, d in chiamate)


async def test_salvare_non_perde_comandi(hass: HomeAssistant, chiamate: Chiamate) -> None:
    """Un comando lento è ancora in corso quando si salva la configurazione: anche quelli dopo si fanno."""
    e = await _entry(hass, "attiva")
    via = asyncio.Event()

    async def lento(call: ServiceCall) -> None:
        await via.wait()
        chiamate.append(("lento", dict(call.data)))

    hass.services.async_register("alarm_control_panel", "alarm_arm_home", lento)
    await hass.services.async_call("giri", "tasto", {"tasto": "box_esci"}, blocking=True,
                                   context=Context(user_id="u-anna"))
    ricarica = hass.async_create_task(hass.config_entries.async_reload(e.entry_id))
    await asyncio.sleep(0)
    via.set()
    assert await ricarica
    assert chiamate.nomi() == ["lento", "light.turn_on"]
    assert e.runtime_data.motore.s.box["anna"].fase == "esci_attesa"
