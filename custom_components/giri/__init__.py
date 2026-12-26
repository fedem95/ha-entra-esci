"""Giri: i giri Entra/Esci di casa (box per persona, casa a piedi, Totale all'ultimo)."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.loader import async_get_integration

from . import pannello
from .collegamento import SEGNALE, Giri
from .const import DOMAIN, SERVIZIO_AZZERA, SERVIZIO_REGISTRO, SERVIZIO_TASTO, TASTI

PLATFORMS = [Platform.SENSOR]
_IN_RICARICA = f"{DOMAIN}_in_ricarica"

type GiriConfigEntry = ConfigEntry[Giri]

SCHEMA_REGISTRO = vol.Schema(
    {
        vol.Optional("ore", default=24): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=24 * 60)),
        vol.Optional("solo_differenze", default=False): cv.boolean,
    }
)
SCHEMA_AZZERA = vol.Schema({vol.Optional("registro", default=False): cv.boolean})
SCHEMA_TASTO = vol.Schema(
    {
        vol.Required("tasto"): vol.In(TASTI),
        vol.Optional("chiudi_casa", default=False): cv.boolean,
        vol.Optional("forza", default=False): cv.boolean,
        vol.Optional("reimposta", default=False): cv.boolean,
        vol.Optional("persona", default=""): cv.string,
        # Dai vecchi script: «chiudi il giro, il Totale è stato inserito a mano». Lo fa già il motore.
        vol.Optional("totale_a_mano", default=False): cv.boolean,
    }
)


def _giri(hass: HomeAssistant) -> Giri:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise ServiceValidationError("Giri non è configurato")


async def async_setup_entry(hass: HomeAssistant, entry: GiriConfigEntry) -> bool:
    giri = Giri(hass, entry)
    await giri.avvia()
    entry.runtime_data = giri
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_ricarica))

    async def registro(call: ServiceCall) -> ServiceResponse:
        return _giri(hass).leggi_registro(call.data["ore"], call.data["solo_differenze"])

    async def azzera(call: ServiceCall) -> None:
        _giri(hass).azzera(call.data["registro"])

    async def tasto(call: ServiceCall) -> None:
        g = _giri(hass)
        if g.osservazione:
            raise ServiceValidationError(
                "Giri è in osservazione: i tasti li gestiscono ancora gli script YAML"
            )
        g.tasto(call.data["tasto"], call.context.user_id, dict(call.data))

    hass.services.async_register(
        DOMAIN, SERVIZIO_REGISTRO, registro, schema=SCHEMA_REGISTRO, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(DOMAIN, SERVIZIO_AZZERA, azzera, schema=SCHEMA_AZZERA)
    hass.services.async_register(DOMAIN, SERVIZIO_TASTO, tasto, schema=SCHEMA_TASTO)

    await pannello.prepara(hass)
    versione = (await async_get_integration(hass, DOMAIN)).version or "0"
    await pannello.mostra(hass, str(versione))

    @callback
    def pronta() -> None:
        """Il pannello già aperto si aggiorna appena la voce è di nuovo in funzione."""
        if entry.state is ConfigEntryState.LOADED:
            async_dispatcher_send(hass, f"{SEGNALE}_{entry.entry_id}")

    entry.async_on_unload(entry.async_on_state_change(pronta))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GiriConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        if not hass.data.get(_IN_RICARICA):
            pannello.togli(hass)
        await entry.runtime_data.ferma()
        if not [e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id]:
            for servizio in (SERVIZIO_REGISTRO, SERVIZIO_AZZERA, SERVIZIO_TASTO):
                hass.services.async_remove(DOMAIN, servizio)
    return ok


async def _ricarica(hass: HomeAssistant, entry: GiriConfigEntry) -> None:
    """Configurazione cambiata. La voce di menu resta: chi ha salvato può essere lì a guardarla."""
    hass.data[_IN_RICARICA] = True
    try:
        await hass.config_entries.async_reload(entry.entry_id)
    finally:
        hass.data.pop(_IN_RICARICA, None)
