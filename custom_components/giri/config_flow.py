"""Configurazione dei giri: casa, persone, osservazione dei giri YAML; opzioni per tempi e modalità."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)

from .const import (
    CONF_ANTIFURTO,
    CONF_BOX,
    CONF_CANCELLETTO,
    CONF_CASA_CHIUSA,
    CONF_CHIAVE,
    CONF_DIARIO,
    CONF_FASCIA,
    CONF_GPS,
    CONF_LED_SALA,
    CONF_LUCE_GARAGE,
    CONF_LUCE_TAVOLO,
    CONF_LUCE_VIALETTO,
    CONF_LUCI_BOX,
    CONF_LUCI_CASA,
    CONF_MODALITA,
    CONF_NOME,
    CONF_OSS_AUTOMAZIONI,
    CONF_PERSONA,
    CONF_PERSONE,
    CONF_PORTA,
    CONF_SCRIPT_ARRIVO,
    CONF_SCRIPT_FARETTI,
    CONF_SCRIPT_TAPPARELLE,
    CONF_SERVIZIO,
    CONF_SOLE,
    CONF_TAPPARELLE,
    CONF_SEGNO,
    CONF_URL,
    DOMAIN,
    MODALITA_ATTIVA,
    MODALITA_OSSERVAZIONE,
    PREDEFINITI_OPZIONI,
    PREDEFINITI_TEMPI,
    SCRIPT_OSSERVATI,
)


def _entita(dominio: str, multipla: bool = False) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(domain=dominio, multiple=multipla))


def _modalita() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=[MODALITA_OSSERVAZIONE, MODALITA_ATTIVA],
            translation_key=CONF_MODALITA,
            mode=SelectSelectorMode.LIST,
        )
    )


def _schema_casa(d: dict[str, Any]) -> vol.Schema:
    def opt(chiave: str) -> vol.Optional:
        return vol.Optional(chiave, description={"suggested_value": d.get(chiave)})

    return vol.Schema(
        {
            vol.Required(CONF_ANTIFURTO, default=d.get(CONF_ANTIFURTO, vol.UNDEFINED)): _entita("alarm_control_panel"),
            vol.Required(CONF_PORTA, default=d.get(CONF_PORTA, vol.UNDEFINED)): _entita("binary_sensor"),
            opt(CONF_CANCELLETTO): _entita("lock"),
            opt(CONF_LUCE_GARAGE): _entita("light"),
            opt(CONF_LUCE_TAVOLO): _entita("light"),
            opt(CONF_LED_SALA): _entita("light"),
            opt(CONF_LUCE_VIALETTO): _entita("light"),
            opt(CONF_CASA_CHIUSA): _entita("binary_sensor"),
            opt(CONF_FASCIA): _entita("sensor"),
            vol.Optional(CONF_SOLE, default=d.get(CONF_SOLE, "sun.sun")): _entita("sun"),
            opt(CONF_SCRIPT_TAPPARELLE): _entita("script"),
            opt(CONF_SCRIPT_ARRIVO): _entita("script"),
            opt(CONF_SCRIPT_FARETTI): _entita("script"),
            opt(CONF_TAPPARELLE): _entita("cover", True),
            opt(CONF_LUCI_BOX): _entita("light", True),
            opt(CONF_LUCI_CASA): _entita("light", True),
            vol.Required(CONF_DIARIO, default=d.get(CONF_DIARIO, vol.UNDEFINED)): EntitySelector(),
            opt(CONF_URL): TextSelector(),
            opt(CONF_SEGNO): _entita("input_datetime"),
            vol.Required(CONF_MODALITA, default=d.get(CONF_MODALITA, MODALITA_OSSERVAZIONE)): _modalita(),
        }
    )


class GiriConfigFlow(ConfigFlow, domain=DOMAIN):
    """Casa, poi una persona alla volta, poi gli script YAML da osservare."""

    VERSION = 1

    def __init__(self) -> None:
        self._dati: dict[str, Any] = {CONF_PERSONE: []}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GiriOptionsFlow:
        return GiriOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            self._dati.update(user_input)
            return await self.async_step_persona()
        return self.async_show_form(step_id="user", data_schema=_schema_casa({}))

    async def async_step_persona(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        if user_input is not None:
            stato = self.hass.states.get(user_input[CONF_PERSONA])
            chiave = user_input[CONF_PERSONA].split(".", 1)[1]
            if stato is None or not stato.attributes.get("user_id"):
                errori[CONF_PERSONA] = "persona_senza_utente"
            elif any(p[CONF_CHIAVE] == chiave for p in self._dati[CONF_PERSONE]):
                errori[CONF_PERSONA] = "persona_doppia"
            else:
                self._dati[CONF_PERSONE].append(
                    {
                        CONF_CHIAVE: chiave,
                        CONF_NOME: stato.attributes.get("friendly_name", chiave.title()),
                        CONF_PERSONA: user_input[CONF_PERSONA],
                        CONF_SERVIZIO: user_input[CONF_SERVIZIO],
                        CONF_BOX: user_input.get(CONF_BOX, ""),
                        CONF_GPS: user_input.get(CONF_GPS, ""),
                    }
                )
                return await self.async_step_altra()
        servizi = sorted(f"notify.{s}" for s in self.hass.services.async_services_for_domain("notify"))
        schema = vol.Schema(
            {
                vol.Required(CONF_PERSONA): _entita("person"),
                vol.Required(CONF_SERVIZIO): SelectSelector(
                    SelectSelectorConfig(options=servizi, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
                ),
                vol.Optional(CONF_BOX): _entita("binary_sensor"),
                vol.Optional(CONF_GPS): _entita("device_tracker"),
            }
        )
        return self.async_show_form(step_id="persona", data_schema=schema, errors=errori)

    async def async_step_altra(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="altra", menu_options=["persona", "osservazione"])

    async def async_step_osservazione(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._dati.update(user_input)
            return self.async_create_entry(title="Admin Panel", data=self._dati)
        schema = {vol.Optional(k): _entita("script") for k in SCRIPT_OSSERVATI}
        schema[vol.Optional(CONF_OSS_AUTOMAZIONI)] = _entita("automation", True)
        return self.async_show_form(step_id="osservazione", data_schema=vol.Schema(schema))


class GiriOptionsFlow(OptionsFlow):
    """Modalità, tempi e indirizzo del pop-up Antifurto."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        attuali = {**self.config_entry.data, **self.config_entry.options}
        schema: dict[Any, Any] = {
            vol.Required(CONF_MODALITA, default=attuali.get(CONF_MODALITA, MODALITA_OSSERVAZIONE)): _modalita(),
            vol.Optional(CONF_URL, description={"suggested_value": attuali.get(CONF_URL)}): TextSelector(),
            vol.Optional(CONF_SEGNO, description={"suggested_value": attuali.get(CONF_SEGNO)}): _entita(
                "input_datetime"
            ),
        }
        for chiave, predefinito in PREDEFINITI_TEMPI.items():
            schema[vol.Required(chiave, default=attuali.get(chiave, predefinito))] = NumberSelector(
                NumberSelectorConfig(min=1, max=3600, step=1, mode=NumberSelectorMode.BOX)
            )
        for chiave, predefinito in PREDEFINITI_OPZIONI.items():
            schema[vol.Required(chiave, default=attuali.get(chiave, predefinito))] = BooleanSelector()
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
