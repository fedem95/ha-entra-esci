"""Configurazione guidata: casa, due persone, osservazione."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.giri.const import DOMAIN


async def test_configurazione_completa(hass: HomeAssistant) -> None:
    hass.states.async_set("person.anna", "home", {"user_id": "u-anna", "friendly_name": "Anna"})
    hass.states.async_set("person.bruno", "not_home", {"user_id": "u-bruno", "friendly_name": "Bruno"})
    hass.states.async_set("person.ospite", "home", {"friendly_name": "Ospite"})

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "antifurto": "alarm_control_panel.casa",
            "porta": "binary_sensor.porta",
            "luce_garage": "light.garage",
            "diario": "input_text.diario",
        },
    )
    assert result["step_id"] == "persona"

    # Una persona senza utente non va bene: non si saprebbe chi preme
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"persona": "person.ospite", "servizio": "notify.telefono_ospite"}
    )
    assert result["errors"] == {"persona": "persona_senza_utente"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"persona": "person.anna", "servizio": "notify.telefono_anna", "box": "binary_sensor.box_anna"},
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "persona"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"persona": "person.bruno", "servizio": "notify.telefono_bruno", "box": "binary_sensor.box_bruno"},
    )
    # Le cose facoltative si aggiungono e si torna al menu
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "facoltative"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"cancelletto": "lock.cancelletto"})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "osservazione"})
    assert result["step_id"] == "osservazione"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"oss_box_esci": "script.box_esci", "oss_automazioni": ["automation.box"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["modalita"] == "osservazione"
    assert result["data"]["cancelletto"] == "lock.cancelletto"
    persone = result["data"]["persone"]
    assert [p["chiave"] for p in persone] == ["anna", "bruno"]
    assert persone[0]["nome"] == "Anna"
    await hass.async_block_till_done()

    assert hass.states.get("sensor.giri_box_anna").state == "nessuna"
    assert hass.states.get("sensor.giri_differenze").state == "0"


async def test_comincia_subito_col_minimo(hass: HomeAssistant) -> None:
    """Tre passi: antifurto e porta, una persona, «Comincia subito»."""
    hass.states.async_set("person.anna", "home", {"user_id": "u-anna", "friendly_name": "Anna"})
    flusso = hass.config_entries.flow
    r = await flusso.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await flusso.async_configure(
        r["flow_id"], {"antifurto": "alarm_control_panel.casa", "porta": "binary_sensor.porta"}
    )
    r = await flusso.async_configure(r["flow_id"], {"persona": "person.anna", "servizio": "notify.telefono_anna"})
    r = await flusso.async_configure(r["flow_id"], {"next_step_id": "attiva"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    giri = r["result"].runtime_data
    assert not giri.osservazione
    assert giri.imp.luce_garage == "" and giri.imp.sole == "sun.sun"
