"""Lo specchio: in modalità attiva tiene aggiornati gli aiutanti dei vecchi giri YAML.

Card, script e automazioni che leggono ancora quegli aiutanti continuano a funzionare senza
modifiche. I nomi sono fissi (vedi ``GUIDA.md``); quelli che in casa non esistono si saltano.
Lo specchio scrive soltanto gli aiutanti: non tocca mai la casa e non finisce nel registro.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .motore import ATTESA, CASA, RISPOSTA_BOX, Motore

_LOGGER = logging.getLogger(__name__)


class Specchio:
    """Copia lo stato del motore negli aiutanti, scrivendo solo quello che è cambiato."""

    def __init__(self, hass: HomeAssistant, motore: Motore) -> None:
        self.hass = hass
        self.motore = motore
        self._in_corso = False
        self._ancora = False

    def valori(self) -> list[tuple[str, Any]]:
        """Aiutante e valore, nell'ordine in cui scriverli: le fasi per ultime, così chi reagisce
        a una fase trova già pronti descrizioni e timer."""
        m, s = self.motore, self.motore.s
        persone = m.imp.persone
        return [
            *((f"input_text.box_descrizione_{p.chiave}", m.descrizione_box(p.chiave)) for p in persone),
            ("input_text.box_descrizione", s.box_descrizione),
            ("input_text.casa_descrizione", s.casa_descrizione),
            ("input_boolean.box_rimettere_totale", s.rimettere_totale),
            ("input_boolean.box_chiudi", s.box_chiudi),
            ("input_boolean.casa_chiudi", s.casa_chiudi),
            ("input_boolean.casa_era_totale", s.casa_era_totale),
            ("input_boolean.totale_in_sospeso", s.sospeso),
            *((f"timer.box_{p.chiave}", s.scadenze.get(ATTESA + p.chiave)) for p in persone),
            ("timer.box", s.scadenze.get(RISPOSTA_BOX)),
            ("timer.casa", s.scadenze.get(CASA)),
            *((f"input_select.box_fase_{p.chiave}", s.box[p.chiave].fase) for p in persone),
            ("input_select.box_fase", m.fase_box()),
            ("input_select.casa_fase", s.casa_fase),
        ]

    def trovati(self) -> list[str]:
        """Gli aiutanti che in questa casa esistono davvero."""
        return [e for e, _ in self.valori() if self.hass.states.get(e) is not None]

    @callback
    def aggiorna(self) -> None:
        """Da chiamare a ogni cambiamento: due aggiornamenti insieme non si accavallano."""
        if self._in_corso:
            self._ancora = True
            return
        self._in_corso = True
        self.hass.async_create_task(self._scrivi(), "giri_specchio")

    async def _scrivi(self) -> None:
        try:
            while True:
                self._ancora = False
                for entita, valore in self.valori():
                    await self._allinea(entita, valore)
                if not self._ancora:
                    return
        finally:
            self._in_corso = False

    async def _allinea(self, entita: str, valore: Any) -> None:
        stato = self.hass.states.get(entita)
        if stato is None or stato.state == "unavailable":
            return
        dominio = entita.split(".", 1)[0]
        dati: dict[str, Any] = {"entity_id": entita}
        if dominio == "input_select":
            if stato.state == valore:
                return
            servizio, dati["option"] = "select_option", valore
        elif dominio == "input_text":
            if stato.state == valore or (stato.state == "unknown" and not valore):
                return
            servizio, dati["value"] = "set_value", valore
        elif dominio == "input_boolean":
            if (stato.state == "on") == valore:
                return
            servizio = "turn_on" if valore else "turn_off"
        else:
            manca = None if valore is None else valore - dt_util.utcnow().timestamp()
            if manca is None or manca <= 0:
                if stato.state == "idle":
                    return
                servizio = "cancel"
            else:
                fine = dt_util.parse_datetime(str(stato.attributes.get("finishes_at") or ""))
                if stato.state == "active" and fine and abs(fine.timestamp() - valore) < 2:
                    return
                servizio, dati["duration"] = "start", timedelta(seconds=max(1, round(manca)))
        try:
            await self.hass.services.async_call(dominio, servizio, dati, blocking=True)
        except Exception:  # noqa: BLE001 - un aiutante che non risponde non deve fermare i giri
            _LOGGER.warning("Giri: non riesco ad aggiornare %s", entita, exc_info=True)
