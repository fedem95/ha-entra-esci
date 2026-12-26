"""Admin Panel: la pagina nel menu laterale e i comandi websocket che usa."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .collegamento import SEGNALE, CambioRifiutato, Giri
from .const import (
    DOMAIN,
    MODALITA_ATTIVA,
    MODALITA_OSSERVAZIONE,
    PANNELLO_STATICO,
    PANNELLO_URL,
    PREDEFINITI_OPZIONI,
    PREDEFINITI_TEMPI,
)

_LOGGER = logging.getLogger(__name__)

RIFIUTI = {
    "giro_in_corso": "C'è un giro in corso o una domanda aperta: riprova quando tutti hanno finito",
    "yaml_non_cambiato": "Non sono riuscito a spegnere o riaccendere le automazioni dei vecchi giri: non ho cambiato niente",
}

CARTELLA = Path(__file__).parent / "pannello"
FILE_JS = "giri-pannello.js"
_PRONTO = f"{DOMAIN}_pannello_pronto"


def _giri(hass: HomeAssistant) -> Giri | None:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None


async def prepara(hass: HomeAssistant) -> None:
    """Una volta per avvio di Home Assistant: file statici e comandi websocket."""
    if hass.data.get(_PRONTO):
        return
    hass.data[_PRONTO] = True
    for comando in (ws_iscriviti, ws_registro, ws_azzera, ws_annulla, ws_imposta, ws_modalita):
        websocket_api.async_register_command(hass, comando)
    if getattr(hass, "http", None) is not None:
        from homeassistant.components.http import StaticPathConfig

        await hass.http.async_register_static_paths(
            [StaticPathConfig(PANNELLO_STATICO, str(CARTELLA), cache_headers=False)]
        )


async def mostra(hass: HomeAssistant, versione: str) -> None:
    """La voce «Admin Panel» nel menu laterale (solo amministratori)."""
    if "frontend" not in hass.config.components or getattr(hass, "http", None) is None:
        return
    from homeassistant.components import panel_custom
    from homeassistant.components.frontend import DATA_PANELS

    if PANNELLO_URL in hass.data.get(DATA_PANELS, {}):
        return  # rimasta al suo posto durante una ricarica

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="giri-pannello",
        frontend_url_path=PANNELLO_URL,
        module_url=f"{PANNELLO_STATICO}/{FILE_JS}?v={versione}",
        sidebar_title="Admin Panel",
        sidebar_icon="mdi:home-switch-outline",
        require_admin=True,
        config={},
    )


@callback
def togli(hass: HomeAssistant) -> None:
    if "frontend" not in hass.config.components:
        return
    from homeassistant.components import frontend

    frontend.async_remove_panel(hass, PANNELLO_URL, warn_if_unknown=False)


def _manca(connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_error(msg["id"], "non_configurato", "Giri non è configurato")


@websocket_api.websocket_command({vol.Required("type"): "giri/iscriviti"})
@websocket_api.require_admin
@callback
def ws_iscriviti(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Lo stato dei giri subito, e di nuovo a ogni cambiamento."""
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    entry_id = giri.entry.entry_id

    @callback
    def invia() -> None:
        attuale = _giri(hass)
        if attuale is not None:
            connection.send_message(websocket_api.event_message(msg["id"], attuale.fotografia()))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, f"{SEGNALE}_{entry_id}", invia)
    connection.send_result(msg["id"])
    invia()


@websocket_api.websocket_command(
    {vol.Required("type"): "giri/registro", vol.Optional("ore", default=24): vol.Coerce(float)}
)
@websocket_api.require_admin
@callback
def ws_registro(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    connection.send_result(msg["id"], {"righe": giri.registro_leggibile(msg["ore"])})


@websocket_api.websocket_command(
    {vol.Required("type"): "giri/azzera", vol.Optional("registro", default=False): bool}
)
@websocket_api.require_admin
@callback
def ws_azzera(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    giri.azzera(msg["registro"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "giri/annulla",
        vol.Required("tipo"): vol.In(["box", "casa"]),
        vol.Optional("persona", default=""): str,
        vol.Optional("reimposta", default=False): bool,
    }
)
@websocket_api.require_admin
@callback
def ws_annulla(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    if giri.osservazione:
        connection.send_error(
            msg["id"], "osservazione", "In osservazione i giri li annullano gli script YAML, dalla card Attività"
        )
        return
    utente = connection.user.id if connection.user else None
    if msg["tipo"] == "box":
        giri.motore.box_annulla(utente, persona=msg["persona"], reimposta=msg["reimposta"])
    else:
        giri.motore.casa_annulla(utente, reimposta=msg["reimposta"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "giri/imposta",
        vol.Optional("tempi", default={}): {vol.In(list(PREDEFINITI_TEMPI)): vol.All(int, vol.Range(min=1, max=3600))},
        vol.Optional("opzioni", default={}): {vol.In(list(PREDEFINITI_OPZIONI)): bool},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_imposta(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    if giri.osservazione:
        connection.send_error(
            msg["id"], "osservazione", "In osservazione tempi e funzioni restano uguali a quelli dello YAML"
        )
        return
    await giri.imposta(msg["tempi"], msg["opzioni"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "giri/modalita",
        vol.Required("modalita"): vol.In([MODALITA_OSSERVAZIONE, MODALITA_ATTIVA]),
        vol.Required("specchio"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_modalita(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    giri = _giri(hass)
    if giri is None:
        _manca(connection, msg)
        return
    try:
        await giri.cambia_modalita(msg["modalita"], msg["specchio"])
    except CambioRifiutato as err:
        connection.send_error(msg["id"], err.motivo, RIFIUTI[err.motivo])
        return
    connection.send_result(msg["id"])
