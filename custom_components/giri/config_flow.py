"""Configurazione dei giri.

Primo avvio: la casa (l'indispensabile), le persone una alla volta, poi un menu per aggiungere le
cose facoltative e per scegliere se confrontarsi prima con dei giri YAML o cominciare subito.
Dopo, dal menu delle opzioni si cambia tutto senza rifare la configurazione.
"""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)

from .collegamento import CambioRifiutato, Giri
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
    CONF_SEGNO,
    CONF_SERVIZIO,
    CONF_SOLE,
    CONF_SPECCHIO,
    CONF_TAPPARELLE,
    CONF_TESTI,
    CONF_URL,
    DOMAIN,
    MODALITA_ATTIVA,
    MODALITA_OSSERVAZIONE,
    PREDEFINITI_OPZIONI,
    PREDEFINITI_TEMPI,
    SCRIPT_OSSERVATI,
)
from .motore import SEGNAPOSTO, TESTI

CAMPO_CHI = "chi"

# Campo → dominio dell'entità. I campi in MULTIPLI ne accettano più di una.
CASA = {
    CONF_ANTIFURTO: "alarm_control_panel",
    CONF_PORTA: "binary_sensor",
    CONF_LUCE_GARAGE: "light",
    CONF_DIARIO: "input_text",
    CONF_URL: None,
}
FACOLTATIVE = {
    CONF_CANCELLETTO: "lock",
    CONF_LUCE_VIALETTO: "light",
    CONF_SCRIPT_FARETTI: "script",
    CONF_LED_SALA: "light",
    CONF_LUCE_TAVOLO: "light",
    CONF_CASA_CHIUSA: "binary_sensor",
    CONF_SCRIPT_TAPPARELLE: "script",
    CONF_SCRIPT_ARRIVO: "script",
    CONF_TAPPARELLE: "cover",
    CONF_LUCI_BOX: "light",
    CONF_LUCI_CASA: "light",
    CONF_FASCIA: "sensor",
    CONF_SOLE: "sun",
    CONF_SEGNO: "input_datetime",
}
OSSERVATI = {**dict.fromkeys(SCRIPT_OSSERVATI, "script"), CONF_OSS_AUTOMAZIONI: "automation"}
MULTIPLI = {CONF_TAPPARELLE, CONF_LUCI_BOX, CONF_LUCI_CASA, CONF_OSS_AUTOMAZIONI}
OBBLIGATORI = {CONF_ANTIFURTO, CONF_PORTA}
INIZIALI = {CONF_SOLE: "sun.sun"}


def _schema(campi: dict[str, str | None], attuali: dict[str, Any]) -> vol.Schema:
    """Un modulo di entità, già riempito con i valori attuali."""
    schema: dict[Any, Any] = {}
    for chiave, dominio in campi.items():
        valore = attuali.get(chiave, INIZIALI.get(chiave)) or None
        segno = vol.Required if chiave in OBBLIGATORI else vol.Optional
        schema[segno(chiave, description={"suggested_value": valore})] = (
            TextSelector()
            if dominio is None
            else EntitySelector(EntitySelectorConfig(domain=dominio, multiple=chiave in MULTIPLI))
        )
    return vol.Schema(schema)


def _pieni(campi: dict[str, Any], user_input: dict[str, Any]) -> dict[str, Any]:
    """Tutti i campi del modulo, anche quelli svuotati: vuoto vuol dire «non usare»."""
    return {k: user_input.get(k) or ([] if k in MULTIPLI else "") for k in campi}


def _schema_persona(hass: HomeAssistant, attuale: dict[str, Any] | None = None) -> vol.Schema:
    """Una persona nuova, oppure una già presente (lì la persona non cambia, il nome sì)."""
    servizi = sorted(f"notify.{s}" for s in hass.services.async_services_for_domain("notify"))
    d = attuale or {}

    def con(chiave: str) -> dict[str, Any]:
        return {"suggested_value": d.get(chiave) or None}

    schema: dict[Any, Any] = {}
    if attuale is None:
        schema[vol.Required(CONF_PERSONA)] = EntitySelector(EntitySelectorConfig(domain="person"))
    else:
        schema[vol.Required(CONF_NOME, description=con(CONF_NOME))] = TextSelector()
    schema[vol.Required(CONF_SERVIZIO, description=con(CONF_SERVIZIO))] = SelectSelector(
        SelectSelectorConfig(options=servizi, mode=SelectSelectorMode.DROPDOWN, custom_value=True)
    )
    schema[vol.Optional(CONF_BOX, description=con(CONF_BOX))] = EntitySelector(
        EntitySelectorConfig(domain="binary_sensor")
    )
    schema[vol.Optional(CONF_GPS, description=con(CONF_GPS))] = EntitySelector(
        EntitySelectorConfig(domain="device_tracker")
    )
    return vol.Schema(schema)


def _nuova_persona(
    hass: HomeAssistant, user_input: dict[str, Any], persone: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, str]]:
    stato = hass.states.get(user_input[CONF_PERSONA])
    chiave = user_input[CONF_PERSONA].split(".", 1)[1]
    if stato is None or not stato.attributes.get("user_id"):
        return None, {CONF_PERSONA: "persona_senza_utente"}
    if any(p[CONF_CHIAVE] == chiave for p in persone):
        return None, {CONF_PERSONA: "persona_doppia"}
    return {
        CONF_CHIAVE: chiave,
        CONF_NOME: stato.attributes.get("friendly_name", chiave.title()),
        CONF_PERSONA: user_input[CONF_PERSONA],
        CONF_SERVIZIO: user_input[CONF_SERVIZIO],
        CONF_BOX: user_input.get(CONF_BOX) or "",
        CONF_GPS: user_input.get(CONF_GPS) or "",
    }, {}


class GiriConfigFlow(ConfigFlow, domain=DOMAIN):
    """Il primo avvio."""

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
            self._dati.update(_pieni(CASA, user_input))
            return await self.async_step_persona()
        return self.async_show_form(step_id="user", data_schema=_schema(CASA, {}))

    async def async_step_persona(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        if user_input is not None:
            persona, errori = _nuova_persona(self.hass, user_input, self._dati[CONF_PERSONE])
            if persona:
                self._dati[CONF_PERSONE].append(persona)
                return await self.async_step_altro()
        return self.async_show_form(step_id="persona", data_schema=_schema_persona(self.hass), errors=errori)

    async def async_step_altro(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="altro", menu_options=["persona", "facoltative", "attiva", "osservazione"]
        )

    async def async_step_facoltative(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._dati.update(_pieni(FACOLTATIVE, user_input))
            return await self.async_step_altro()
        return self.async_show_form(step_id="facoltative", data_schema=_schema(FACOLTATIVE, self._dati))

    async def async_step_attiva(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Nessun giro YAML con cui confrontarsi: si comincia subito."""
        return self.async_create_entry(title="Admin Panel", data={**self._dati, CONF_MODALITA: MODALITA_ATTIVA})

    async def async_step_osservazione(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="Admin Panel",
                data={**self._dati, **_pieni(OSSERVATI, user_input), CONF_MODALITA: MODALITA_OSSERVAZIONE},
            )
        return self.async_show_form(step_id="osservazione", data_schema=_schema(OSSERVATI, {}))


class GiriOptionsFlow(OptionsFlow):
    """Tutto quello che si può cambiare dopo, una pagina alla volta."""

    def __init__(self) -> None:
        self._chi = ""

    @property
    def _attuali(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    @property
    def _persone(self) -> list[dict[str, Any]]:
        return [dict(p) for p in self._attuali[CONF_PERSONE]]

    def _salva(self, nuovi: dict[str, Any]) -> ConfigFlowResult:
        """Aggiunge alle opzioni già salvate, senza perdere quelle delle altre pagine."""
        return self.async_create_entry(data={**self.config_entry.options, **nuovi})

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["casa", "facoltative", "persone", "tempi", "testi", "osservati", "modalita"],
        )

    # ---------------------------------------------------------------- entità

    async def _entita(self, passo: str, campi: dict[str, str | None], user_input: dict[str, Any] | None):
        if user_input is not None:
            return self._salva(_pieni(campi, user_input))
        return self.async_show_form(step_id=passo, data_schema=_schema(campi, self._attuali))

    async def async_step_casa(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._entita("casa", CASA, user_input)

    async def async_step_facoltative(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._entita("facoltative", FACOLTATIVE, user_input)

    async def async_step_osservati(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._entita("osservati", OSSERVATI, user_input)

    # --------------------------------------------------------------- persone

    async def async_step_persone(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        opzioni = ["persona", "scegli"]
        if len(self._persone) > 1:
            opzioni.append("togli")
        return self.async_show_menu(step_id="persone", menu_options=opzioni)

    async def async_step_persona(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        if user_input is not None:
            persona, errori = _nuova_persona(self.hass, user_input, self._persone)
            if persona:
                return self._salva({CONF_PERSONE: [*self._persone, persona]})
        return self.async_show_form(step_id="persona", data_schema=_schema_persona(self.hass), errors=errori)

    def _scelta(self) -> vol.Schema:
        opzioni = [SelectOptionDict(value=p[CONF_CHIAVE], label=p[CONF_NOME]) for p in self._persone]
        return vol.Schema(
            {
                vol.Required(CAMPO_CHI): SelectSelector(
                    SelectSelectorConfig(options=opzioni, mode=SelectSelectorMode.LIST)
                )
            }
        )

    async def async_step_scegli(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._chi = user_input[CAMPO_CHI]
            return await self.async_step_modifica()
        return self.async_show_form(step_id="scegli", data_schema=self._scelta())

    async def async_step_modifica(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        persone = self._persone
        persona = next(p for p in persone if p[CONF_CHIAVE] == self._chi)
        if user_input is not None:
            persona.update(
                {k: user_input.get(k) or "" for k in (CONF_NOME, CONF_SERVIZIO, CONF_BOX, CONF_GPS)}
            )
            return self._salva({CONF_PERSONE: persone})
        return self.async_show_form(
            step_id="modifica",
            data_schema=_schema_persona(self.hass, persona),
            description_placeholders={"nome": persona[CONF_NOME]},
        )

    async def async_step_togli(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        if user_input is not None:
            giri = self._giri()
            if giri and not giri.motore.fermo():
                errori["base"] = "giro_in_corso"
            else:
                return self._salva(
                    {CONF_PERSONE: [p for p in self._persone if p[CONF_CHIAVE] != user_input[CAMPO_CHI]]}
                )
        return self.async_show_form(step_id="togli", data_schema=self._scelta(), errors=errori)

    # ------------------------------------------------------- tempi e funzioni

    async def async_step_tempi(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._salva(user_input)
        attuali = self._attuali
        schema: dict[Any, Any] = {}
        for chiave, predefinito in PREDEFINITI_TEMPI.items():
            schema[vol.Required(chiave, default=attuali.get(chiave, predefinito))] = NumberSelector(
                NumberSelectorConfig(min=1, max=3600, step=1, mode=NumberSelectorMode.BOX)
            )
        for chiave, predefinito in PREDEFINITI_OPZIONI.items():
            schema[vol.Required(chiave, default=attuali.get(chiave, predefinito))] = BooleanSelector()
        return self.async_show_form(step_id="tempi", data_schema=vol.Schema(schema))

    # ----------------------------------------------------------------- testi

    async def async_step_testi(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        mostrati = {**TESTI, **(self._attuali.get(CONF_TESTI) or {})}
        if user_input is not None:
            # Vuoto o uguale all'originale: si torna al testo predefinito
            scritti = {k: str(user_input.get(k) or "").strip() for k in TESTI}
            for chiave, testo in scritti.items():
                if set(re.findall(r"\[(\w+)\]", testo)) - set(SEGNAPOSTO.get(chiave, ())):
                    errori[chiave] = "segnaposto"
            if not errori:
                return self._salva({CONF_TESTI: {k: t for k, t in scritti.items() if t and t != TESTI[k]}})
            mostrati = scritti
        schema = {
            vol.Optional(k, description={"suggested_value": mostrati[k]}): TextSelector(
                TextSelectorConfig(multiline=len(TESTI[k]) > 60)
            )
            for k in TESTI
        }
        return self.async_show_form(step_id="testi", data_schema=vol.Schema(schema), errors=errori)

    # -------------------------------------------------------------- modalità

    def _giri(self) -> Giri | None:
        giri = getattr(self.config_entry, "runtime_data", None)
        return giri if isinstance(giri, Giri) else None

    async def async_step_modalita(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errori: dict[str, str] = {}
        if user_input is not None:
            try:
                if giri := self._giri():
                    await giri.prepara_modalita(user_input[CONF_MODALITA])
                return self._salva(user_input)
            except CambioRifiutato as err:
                errori["base"] = err.motivo
        attuali = {**self._attuali, **(user_input or {})}
        schema = {
            vol.Required(CONF_MODALITA, default=attuali.get(CONF_MODALITA, MODALITA_OSSERVAZIONE)): SelectSelector(
                SelectSelectorConfig(
                    options=[MODALITA_OSSERVAZIONE, MODALITA_ATTIVA],
                    translation_key=CONF_MODALITA,
                    mode=SelectSelectorMode.LIST,
                )
            ),
            vol.Required(CONF_SPECCHIO, default=bool(attuali.get(CONF_SPECCHIO, False))): BooleanSelector(),
        }
        return self.async_show_form(step_id="modalita", data_schema=vol.Schema(schema), errors=errori)
