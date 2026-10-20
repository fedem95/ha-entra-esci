"""Diagnostica: stato del motore e registro completo del confronto."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import GiriConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: GiriConfigEntry) -> dict[str, Any]:
    giri = entry.runtime_data
    return {
        "modalita": giri.modalita,
        "stato": giri.motore.s.esporta(),
        "registro": giri.leggi_registro(ore=24 * 60, solo_differenze=False),
    }
