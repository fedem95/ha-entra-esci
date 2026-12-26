"""Collegamento fra il motore e Home Assistant: stati, azioni, eventi, scadenze, memoria."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import CALLBACK_TYPE, Context, Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    AVVISO_YAML,
    CONF_ANTIFURTO,
    CONF_ATTESA,
    CONF_BOX,
    CONF_CANCELLETTO,
    CONF_CASA_CHIUSA,
    CONF_CEDI,
    CONF_CHIAVE,
    CONF_CONFERMA,
    CONF_DIARIO,
    CONF_DOPO_PORTA,
    CONF_ERA_TOTALE,
    CONF_FASCIA,
    CONF_FINESTRA,
    CONF_GPS,
    CONF_LED_SALA,
    CONF_LUCE_GARAGE,
    CONF_LUCE_LUNGA,
    CONF_LUCE_TAVOLO,
    CONF_LUCE_VIALETTO,
    CONF_LUCI_BOX,
    CONF_LUCI_CASA,
    CONF_MODALITA,
    CONF_NOBOX,
    CONF_NOME,
    CONF_OSS_AUTOMAZIONI,
    CONF_PERSONA,
    CONF_PERSONE,
    CONF_PORTA,
    CONF_RIPROVA,
    CONF_RISPOSTA,
    CONF_SCRIPT_ARRIVO,
    CONF_SCRIPT_FARETTI,
    CONF_SCRIPT_TAPPARELLE,
    CONF_SERVIZIO,
    CONF_SOLE,
    CONF_SPECCHIO,
    CONF_TAPPARELLE,
    CONF_SEGNO,
    CONF_TESTI,
    CONF_URL,
    DOMAIN,
    MODALITA_ATTIVA,
    MODALITA_OSSERVAZIONE,
    PREDEFINITI_OPZIONI,
    PREDEFINITI_TEMPI,
    SCRIPT_OSSERVATI,
    TAG_GIRI,
)
from .motore import Impostazioni, Motore, Persona
from .registro import Registro
from .specchio import Specchio

_LOGGER = logging.getLogger(__name__)

SEGNALE = f"{DOMAIN}_aggiornato"
EVENTO_AUTOMAZIONE = "automation_triggered"
EVENTO_RISPOSTA = "mobile_app_notification_action"
TEMPO_CHIUSURA = 10  # secondi: quanto aspettare i comandi in coda prima di ricaricarsi
TEMPO_AZIONE = 30  # secondi: un servizio che non risponde non deve bloccare i giri


class CambioRifiutato(Exception):
    """La modalità non si può cambiare adesso; ``motivo`` è la chiave del messaggio."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


def impostazioni(entry: ConfigEntry) -> Impostazioni:
    """Le impostazioni del motore dalla voce di configurazione."""
    c = {**entry.data, **entry.options}
    tempi = {k: c.get(k, v) for k, v in PREDEFINITI_TEMPI.items()}
    return Impostazioni(
        persone=[
            Persona(
                chiave=p[CONF_CHIAVE],
                nome=p[CONF_NOME],
                persona=p[CONF_PERSONA],
                servizio=p[CONF_SERVIZIO],
                box=p.get(CONF_BOX) or "",
                gps=p.get(CONF_GPS) or "",
            )
            for p in c[CONF_PERSONE]
        ],
        antifurto=c[CONF_ANTIFURTO],
        porta=c[CONF_PORTA],
        cancelletto=c.get(CONF_CANCELLETTO) or "",
        luce_garage=c.get(CONF_LUCE_GARAGE) or "",
        luce_tavolo=c.get(CONF_LUCE_TAVOLO) or "",
        led_sala=c.get(CONF_LED_SALA) or "",
        luce_vialetto=c.get(CONF_LUCE_VIALETTO) or "",
        casa_chiusa=c.get(CONF_CASA_CHIUSA) or "",
        fascia=c.get(CONF_FASCIA) or "",
        sole=c.get(CONF_SOLE, "sun.sun") or "",
        script_tapparelle=c.get(CONF_SCRIPT_TAPPARELLE) or "",
        script_arrivo=c.get(CONF_SCRIPT_ARRIVO) or "",
        script_faretti=c.get(CONF_SCRIPT_FARETTI) or "",
        tapparelle=list(c.get(CONF_TAPPARELLE) or []),
        luci_box=list(c.get(CONF_LUCI_BOX) or []),
        luci_casa=list(c.get(CONF_LUCI_CASA) or []),
        diario=c.get(CONF_DIARIO) or "",
        url=c.get(CONF_URL) or "",
        segno=c.get(CONF_SEGNO) or "",
        attesa=int(tempi[CONF_ATTESA]) * 60,
        risposta=int(tempi[CONF_RISPOSTA]) * 60,
        luce_lunga=int(tempi[CONF_LUCE_LUNGA]) * 60,
        dopo_porta=int(tempi[CONF_DOPO_PORTA]),
        conferma=int(tempi[CONF_CONFERMA]),
        era_totale=int(tempi[CONF_ERA_TOTALE]),
        finestra=int(tempi[CONF_FINESTRA]),
        cedi_domanda=bool(c.get(CONF_CEDI, PREDEFINITI_OPZIONI[CONF_CEDI])),
        riprova_in_cammino=bool(c.get(CONF_RIPROVA, PREDEFINITI_OPZIONI[CONF_RIPROVA])),
        passa_a_no_box=bool(c.get(CONF_NOBOX, PREDEFINITI_OPZIONI[CONF_NOBOX])),
        testi=dict(c.get(CONF_TESTI) or {}),
    )


def tempi_e_opzioni(entry: ConfigEntry) -> tuple[dict[str, int], dict[str, bool]]:
    c = {**entry.data, **entry.options}
    tempi = {k: int(c.get(k, v)) for k, v in PREDEFINITI_TEMPI.items()}
    opzioni = {k: bool(c.get(k, v)) for k, v in PREDEFINITI_OPZIONI.items()}
    return tempi, opzioni


class AmbienteHA:
    """Il motore legge la casa da qui."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def stato(self, entity_id: str) -> str | None:
        if not entity_id:
            return None
        s = self.hass.states.get(entity_id)
        return s.state if s else None

    def attributo(self, entity_id: str, nome: str) -> Any:
        s = self.hass.states.get(entity_id) if entity_id else None
        return s.attributes.get(nome) if s else None

    def ultimo_cambio(self, entity_id: str) -> datetime | None:
        s = self.hass.states.get(entity_id) if entity_id else None
        return s.last_changed if s else None

    def adesso(self) -> datetime:
        return dt_util.now()


class Giri:
    """L'integrazione accesa: motore, registro, ascolti e memoria."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        c = {**entry.data, **entry.options}
        self.modalita = c.get(CONF_MODALITA, MODALITA_OSSERVAZIONE)
        self.imp = impostazioni(entry)
        self.registro = Registro()
        self.motore = Motore(self.imp, AmbienteHA(hass), self, self._cambiato)
        self._store_stato: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.stato")
        self._store_registro: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.registro")
        self._annulla: list[CALLBACK_TYPE] = []
        self._sveglia: CALLBACK_TYPE | None = None
        self._partito = False
        self._coda: asyncio.Queue[tuple[str, str, dict[str, Any], dict[str, Any]]] = asyncio.Queue()
        self.specchio = (
            Specchio(hass, self.motore)
            if self.modalita == MODALITA_ATTIVA and c.get(CONF_SPECCHIO, False)
            else None
        )
        self._lavoratore: asyncio.Task | None = None
        self._contesti_giri: dict[str, float] = {}
        # Osservazione: quale script YAML corrisponde a quale tasto
        self._script_osservati = {
            c[k].removeprefix("script."): tasto for k, tasto in SCRIPT_OSSERVATI.items() if c.get(k)
        }
        self._automazioni_osservate = set(c.get(CONF_OSS_AUTOMAZIONI) or [])
        luci = {self.imp.luce_garage, self.imp.luce_tavolo, self.imp.led_sala}
        luci |= set(self.imp.luci_box) | set(self.imp.luci_casa)
        self._luci = {x for x in luci if x}
        self._script_esterni = {
            x for x in (self.imp.script_tapparelle, self.imp.script_arrivo, self.imp.script_faretti) if x
        }
        self._servizi_notifica = {p.servizio.removeprefix("notify.") for p in self.imp.persone}

    @property
    def osservazione(self) -> bool:
        return self.modalita != MODALITA_ATTIVA

    # ------------------------------------------------------------ avvio e fine

    async def avvia(self) -> None:
        dati = await self._store_stato.async_load()
        if dati:
            self.motore.carica(dati)
        self.registro.importa(await self._store_registro.async_load())
        self.registro.pota(self._ts())
        hass = self.hass
        seguite = [self.imp.antifurto, self.imp.porta, *(p.box for p in self.imp.persone if p.box)]
        self._annulla.append(async_track_state_change_event(hass, seguite, self._stato_cambiato))
        self._annulla.append(hass.bus.async_listen(EVENTO_RISPOSTA, self._risposta))
        if self.osservazione:
            self._annulla.append(hass.bus.async_listen(EVENT_CALL_SERVICE, self._chiamata))
            self._annulla.append(hass.bus.async_listen(EVENTO_AUTOMAZIONE, self._automazione))
        else:
            self.registro.lascia_in_sospeso()
            self._lavoratore = hass.async_create_background_task(self._esegui_coda(), f"{DOMAIN}_esecutore")
            if self._automazioni_osservate:
                self._annulla.append(
                    async_track_state_change_event(hass, list(self._automazioni_osservate), self._controlla_yaml)
                )
            self._controlla_yaml()
            if self.specchio:
                self.specchio.aggiorna()
        self._annulla.append(
            async_track_time_interval(hass, self._ogni_minuto, timedelta(seconds=30))
        )
        self._annulla.append(async_at_started(hass, self._parti))

    @callback
    def _parti(self, _hass: HomeAssistant) -> None:
        """Le scadenze passate durante un riavvio aspettano che Home Assistant sia pronto: prima,
        notifiche e centrale potrebbero non esserci ancora."""
        self._partito = True
        self._programma()

    async def ferma(self) -> None:
        if self._lavoratore:
            # Salvando la configurazione i comandi già decisi si finiscono, non si perdono
            try:
                async with asyncio.timeout(TEMPO_CHIUSURA):
                    await self._coda.join()
            except TimeoutError:
                _LOGGER.warning("Giri: fermata con comandi ancora in coda")
        for annulla in self._annulla:
            annulla()
        self._annulla.clear()
        if self._sveglia:
            self._sveglia()
            self._sveglia = None
        if self._lavoratore:
            self._lavoratore.cancel()
        ir.async_delete_issue(self.hass, DOMAIN, AVVISO_YAML)
        await self._store_stato.async_save(self.motore.s.esporta())
        await self._store_registro.async_save(self.registro.esporta())

    # ----------------------------------------------------------------- utilità

    def _ts(self) -> float:
        return dt_util.now().timestamp()

    @callback
    def _cambiato(self) -> None:
        self._store_stato.async_delay_save(self.motore.s.esporta, 2)
        self._programma()
        if self.specchio:
            self.specchio.aggiorna()
        async_dispatcher_send(self.hass, f"{SEGNALE}_{self.entry.entry_id}")

    def _salva_registro(self) -> None:
        self._store_registro.async_delay_save(self.registro.esporta, 30)
        async_dispatcher_send(self.hass, f"{SEGNALE}_{self.entry.entry_id}")

    @callback
    def _programma(self) -> None:
        """Una sola sveglia, sulla prossima scadenza del motore."""
        if self._sveglia:
            self._sveglia()
            self._sveglia = None
        prossima = self.motore.prossima_scadenza()
        if prossima is None or not self._partito:
            return
        quando = dt_util.utc_from_timestamp(max(prossima, self._ts()))
        self._sveglia = async_track_point_in_utc_time(self.hass, self._svegliati, quando)

    @callback
    def _svegliati(self, _now: datetime) -> None:
        self._sveglia = None
        for chiave in self.motore.scadute(self._ts() + 0.001):
            self.motore.scaduto(chiave)
        self._programma()

    @callback
    def _ogni_minuto(self, _now: datetime) -> None:
        adesso = self._ts()
        if self.registro.chiudi_scadute(adesso):
            self._salva_registro()
        for ctx, t in list(self._contesti_giri.items()):
            if adesso - t > 7200:
                del self._contesti_giri[ctx]

    # ---------------------------------------------------- esecutore del motore

    def servizio(self, dominio: str, servizio: str, dati: dict[str, Any]) -> None:
        """Il motore vuole fare qualcosa: si registra sempre, si esegue solo in modalità attiva."""
        voce = self.registro.aggiungi(
            "giri", dominio, servizio, dati, self._ts(), confronta=self.osservazione
        )
        self._salva_registro()
        if not self.osservazione:
            self._coda.put_nowait((dominio, servizio, dati, voce))

    async def _esegui_coda(self) -> None:
        """Una azione alla volta, nell'ordine del motore. Se una non riesce si passa alla prossima,
        come con continue_on_error negli script, e nel registro resta «non riuscita»."""
        while True:
            dominio, servizio, dati, voce = await self._coda.get()
            try:
                async with asyncio.timeout(TEMPO_AZIONE):
                    await self.hass.services.async_call(
                        dominio, servizio, dati, blocking=True, context=Context()
                    )
            except Exception:  # noqa: BLE001
                _LOGGER.warning("Giri: %s.%s non riuscito", dominio, servizio, exc_info=True)
                voce["esito"] = "fallita"
                self._salva_registro()
            finally:
                self._coda.task_done()

    # ------------------------------------------------------------------ eventi

    @callback
    def _stato_cambiato(self, event: Event) -> None:
        eid = event.data["entity_id"]
        nuovo = event.data.get("new_state")
        vecchio = event.data.get("old_state")
        n = nuovo.state if nuovo else None
        v = vecchio.state if vecchio else None
        if n == v:
            return
        m = self.motore
        if eid == self.imp.antifurto:
            m.antifurto_cambiato(n, v, nuovo.context.user_id if nuovo else None)
        elif eid == self.imp.porta:
            m.porta_cambiata(n)
        elif any(p.box == eid for p in self.imp.persone):
            m.box_cambiato(eid, n)

    @callback
    def _risposta(self, event: Event) -> None:
        azione = event.data.get("action")
        if azione:
            self.motore.risposta(str(azione))

    @callback
    def _automazione(self, event: Event) -> None:
        if event.data.get("entity_id") in self._automazioni_osservate:
            self._contesti_giri[event.context.id] = self._ts()

    @callback
    def _chiamata(self, event: Event) -> None:
        """Osservazione: i tasti dei giri YAML e le azioni che i giri YAML fanno sulla casa."""
        dominio = event.data.get("domain")
        servizio = event.data.get("service")
        dati = dict(event.data.get("service_data") or {})
        ctx = event.context
        if dominio == "script" and servizio in self._script_osservati:
            self._contesti_giri[ctx.id] = self._ts()
            self.tasto(self._script_osservati[servizio], ctx.user_id, dati)
            return
        if ctx.id not in self._contesti_giri:
            return
        if self._da_confrontare(dominio, servizio, dati):
            self.registro.aggiungi("yaml", dominio, servizio, dati, self._ts())
            self._salva_registro()

    def _da_confrontare(self, dominio: str, servizio: str, dati: dict[str, Any]) -> bool:
        entita = dati.get("entity_id")
        entita = [entita] if isinstance(entita, str) else list(entita or [])
        if dominio == "notify":
            tag = (dati.get("data") or {}).get("tag", "")
            return servizio in self._servizi_notifica and tag in TAG_GIRI
        if dominio == "logbook":
            return servizio == "log" and dati.get("entity_id") == self.imp.diario
        if dominio == "alarm_control_panel":
            return self.imp.antifurto in entita
        if dominio == "light":
            return bool(entita) and set(entita) <= self._luci
        if dominio == "lock":
            return self.imp.cancelletto in entita
        if dominio == "scene":
            if servizio == "create":
                return dati.get("scene_id") in ("foto_box", "foto_casa")
            return any(e in ("scene.foto_box", "scene.foto_casa") for e in entita)
        if dominio == "script" and servizio == "turn_on":
            return bool(entita) and set(entita) <= self._script_esterni
        return False

    # ---------------------------------------------------------------- modalità

    def yaml_accese(self) -> list[str]:
        """Le automazioni dei vecchi giri ancora accese."""
        return sorted(e for e in self._automazioni_osservate if self.hass.states.is_state(e, "on"))

    @callback
    def _controlla_yaml(self, _event: Event | None = None) -> None:
        """In modalità attiva le automazioni dei vecchi giri devono restare spente, altrimenti ogni
        azione si farebbe due volte: se una si riaccende compare un avviso nelle Riparazioni."""
        accese = self.yaml_accese()
        if accese:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                AVVISO_YAML,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=AVVISO_YAML,
                translation_placeholders={"automazioni": ", ".join(accese)},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, AVVISO_YAML)
        async_dispatcher_send(self.hass, f"{SEGNALE}_{self.entry.entry_id}")

    async def prepara_modalita(self, nuova: str) -> None:
        """Prima di cambiare modalità: a giri fermi, e con le automazioni dei vecchi giri spente
        (modalità attiva) o riaccese (osservazione)."""
        if nuova == self.modalita:
            return
        if not self.motore.fermo() or not self._coda.empty():
            raise CambioRifiutato("giro_in_corso")
        automazioni = [e for e in self._automazioni_osservate if self.hass.states.get(e) is not None]
        if not automazioni:
            return
        attiva = nuova == MODALITA_ATTIVA
        try:
            await self.hass.services.async_call(
                "automation",
                "turn_off" if attiva else "turn_on",
                {"entity_id": automazioni},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Giri: automazioni dei vecchi giri non cambiate", exc_info=True)
            raise CambioRifiutato("yaml_non_cambiato") from err
        if bool(self.yaml_accese()) == attiva:
            raise CambioRifiutato("yaml_non_cambiato")

    async def cambia_modalita(self, nuova: str, specchio: bool) -> None:
        await self.prepara_modalita(nuova)
        self.hass.config_entries.async_update_entry(
            self.entry, options={**self.entry.options, CONF_MODALITA: nuova, CONF_SPECCHIO: specchio}
        )

    # ------------------------------------------------------------------- tasti

    @callback
    def tasto(self, tasto: str, utente: str | None, dati: dict[str, Any]) -> None:
        m = self.motore
        si = lambda k: bool(dati.get(k, False)) and str(dati.get(k)).lower() not in ("false", "0", "")  # noqa: E731
        if tasto == "box_esci":
            m.box_esci(utente, chiudi_casa=si("chiudi_casa"))
        elif tasto == "box_entra":
            m.box_entra(utente)
        elif tasto == "box_annulla":
            if si("totale_a_mano"):
                return  # lo fa il diario dell'antifurto, dentro il motore
            m.box_annulla(utente, persona=str(dati.get("persona") or ""), reimposta=si("reimposta"))
        elif tasto == "casa_esci":
            m.casa_esci(utente, chiudi_casa=si("chiudi_casa"))
        elif tasto == "casa_entra":
            m.casa_entra(utente, forza=si("forza"))
        elif tasto == "casa_annulla":
            if si("totale_a_mano"):
                return
            m.casa_annulla(utente, reimposta=si("reimposta"))

    # ----------------------------------------------------------------- servizi

    def leggi_registro(self, ore: float, solo_differenze: bool) -> dict[str, Any]:
        dal = self._ts() - ore * 3600
        voci = self.registro.cerca(dal, solo_differenze)
        return {
            "modalita": self.modalita,
            "dal": _iso(self.registro.dal),
            "contatori": dict(self.registro.contatori),
            "voci": [{**v, "t": _iso(v["t"])} for v in voci],
        }

    @callback
    def azzera(self, registro: bool) -> None:
        self.motore.azzera()
        if registro:
            self.registro.azzera(self._ts())
            self._salva_registro()

    # ----------------------------------------------------------------- pannello

    def fotografia(self) -> dict[str, Any]:
        """Lo stato completo per il pannello."""
        tempi, opzioni = tempi_e_opzioni(self.entry)
        r = self.registro
        return {
            "modalita": self.modalita,
            "osservazione": self.osservazione,
            "adesso": self._ts(),
            **self.motore.fotografia(),
            "tempi": tempi,
            "opzioni": opzioni,
            "diario": self.imp.diario,
            "specchio": bool({**self.entry.data, **self.entry.options}.get(CONF_SPECCHIO, False)),
            "vecchi_giri": bool(self._automazioni_osservate or self._script_osservati),
            "yaml_accese": [] if self.osservazione else self.yaml_accese(),
            "confronto": {
                "dal": r.dal,
                **r.contatori,
                "ultime": [
                    {"t": v["t"], "esito": v["esito"], "testo": v["testo"]} for v in r.ultime_differenze(10)
                ],
            },
        }

    def registro_leggibile(self, ore: float) -> list[dict[str, Any]]:
        """Il registro delle ultime ore, con le coppie concordi in una riga sola."""
        voci = self.registro.cerca(self._ts() - ore * 3600)
        righe = []
        for v in voci:
            if v["esito"] == "concorde" and v["fonte"] == "yaml":
                continue  # la riga la porta la sua compagna dell'integrazione
            esito = v["esito"] or "in_attesa"
            righe.append({"t": v["t"], "testo": v["testo"], "esito": esito, "fonte": v["fonte"]})
        return righe

    async def imposta(self, tempi: dict[str, int], opzioni: dict[str, bool]) -> None:
        """Nuovi tempi e funzioni: si salvano nelle opzioni e l'integrazione riparte."""
        nuove = dict(self.entry.options)
        nuove.update({k: int(v) for k, v in tempi.items() if k in PREDEFINITI_TEMPI})
        nuove.update({k: bool(v) for k, v in opzioni.items() if k in PREDEFINITI_OPZIONI})
        self.hass.config_entries.async_update_entry(self.entry, options=nuove)


def _iso(ts: float | None) -> str | None:
    return dt_util.as_local(dt_util.utc_from_timestamp(ts)).isoformat(timespec="seconds") if ts else None


__all__ = ["CambioRifiutato", "Giri", "SEGNALE", "MODALITA_OSSERVAZIONE"]
