"""Sensori dei giri: uno per persona (Box), Casa, il giro Box intero e l'osservazione."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import GiriConfigEntry
from .collegamento import SEGNALE, Giri
from .const import DOMAIN
from .motore import ATTESA, CASA, NESSUNA, RISPOSTA_BOX


async def async_setup_entry(
    hass: HomeAssistant, entry: GiriConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    giri = entry.runtime_data
    entita: list[SensorEntity] = [GiroPersona(giri, p.chiave) for p in giri.imp.persone]
    entita += [GiroBox(giri), GiroCasa(giri), Osservazione(giri)]
    # Una persona tolta dalla configurazione si porta via il suo sensore
    registro = er.async_get(hass)
    attuali = {e.unique_id for e in entita}
    for voce in er.async_entries_for_config_entry(registro, entry.entry_id):
        if voce.unique_id not in attuali:
            registro.async_remove(voce.entity_id)
    async_add_entities(entita)


def _iso(ts: float | None) -> str | None:
    return dt_util.as_local(dt_util.utc_from_timestamp(ts)).isoformat(timespec="seconds") if ts else None


class Base(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, giri: Giri, chiave: str) -> None:
        self.giri = giri
        self._attr_unique_id = f"{giri.entry.entry_id}_{chiave}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, giri.entry.entry_id)},
            name="Giri",
            manufacturer="Admin Panel",
            model="Entra/Esci",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{SEGNALE}_{self.giri.entry.entry_id}", self._aggiorna
            )
        )

    @callback
    def _aggiorna(self) -> None:
        self.async_write_ha_state()


class GiroPersona(Base):
    _attr_icon = "mdi:garage-variant"

    def __init__(self, giri: Giri, chiave: str) -> None:
        super().__init__(giri, f"box_{chiave}")
        self.chiave = chiave
        self._attr_name = f"Box {giri.motore.persona(chiave).nome}"

    @property
    def native_value(self) -> str:
        return self.giri.motore.s.box[self.chiave].fase

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        m = self.giri.motore
        return {
            "descrizione": m.descrizione_box(self.chiave),
            "scade": _iso(m.s.scadenze.get(ATTESA + self.chiave)),
        }


class GiroBox(Base):
    _attr_icon = "mdi:garage-alert-variant"
    _attr_name = "Box"

    def __init__(self, giri: Giri) -> None:
        super().__init__(giri, "box")

    @property
    def native_value(self) -> str:
        return self.giri.motore.fase_box()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        m = self.giri.motore
        return {
            "domanda": m.s.box_descrizione if m.s.box_risposta else "",
            "scade": _iso(m.s.scadenze.get(RISPOSTA_BOX)),
            "totale_in_sospeso": m.s.sospeso,
            "rimettere_totale": m.s.rimettere_totale,
            "in_cammino": [a["testo"] for a in m.in_cammino()],
        }


class GiroCasa(Base):
    _attr_icon = "mdi:home-import-outline"
    _attr_name = "Casa"

    def __init__(self, giri: Giri) -> None:
        super().__init__(giri, "casa")

    @property
    def native_value(self) -> str:
        return self.giri.motore.s.casa_fase

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        m = self.giri.motore
        return {
            "descrizione": m.s.casa_descrizione if m.s.casa_fase != NESSUNA else "",
            "scade": _iso(m.s.scadenze.get(CASA)),
        }


class Osservazione(Base):
    """Quante volte l'integrazione non ha fatto la stessa cosa dei giri YAML."""

    _attr_icon = "mdi:compare-horizontal"
    _attr_name = "Differenze"
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "differenze"

    def __init__(self, giri: Giri) -> None:
        super().__init__(giri, "osservazione")

    @property
    def native_value(self) -> int:
        return self.giri.registro.differenze

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.giri.registro
        return {
            "modalita": self.giri.modalita,
            "dal": _iso(r.dal),
            **r.contatori,
            "ultime": [
                {"t": _iso(v["t"]), "esito": v["esito"], "azione": v["testo"]}
                for v in r.ultime_differenze(10)
            ],
        }
