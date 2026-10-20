"""Il motore da solo, con una casa finta: niente Home Assistant."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from custom_components.giri.motore import Impostazioni, Motore, Persona


class CasaFinta:
    """Ambiente ed esecutore insieme: stati in un dizionario, azioni in una lista."""

    def __init__(self) -> None:
        self.ora = datetime(2026, 10, 10, 10, 0, tzinfo=timezone.utc)
        self.stati: dict[str, str] = {
            "alarm_control_panel.casa": "armed_away",
            "person.anna": "home",
            "person.bruno": "home",
            "binary_sensor.box_anna": "off",
            "binary_sensor.box_bruno": "off",
        }
        self.attributi = {"person.anna": {"user_id": "u-anna"}, "person.bruno": {"user_id": "u-bruno"}}
        self.cambi: dict[str, datetime] = {}
        self.azioni: list[tuple[str, str, dict[str, Any]]] = []

    def stato(self, entity_id: str) -> str | None:
        return self.stati.get(entity_id)

    def attributo(self, entity_id: str, nome: str) -> Any:
        return self.attributi.get(entity_id, {}).get(nome)

    def ultimo_cambio(self, entity_id: str) -> datetime | None:
        return self.cambi.get(entity_id)

    def adesso(self) -> datetime:
        return self.ora

    def servizio(self, dominio: str, servizio: str, dati: dict[str, Any]) -> None:
        self.azioni.append((dominio, servizio, dati))
        if dominio == "alarm_control_panel":
            self.stati["alarm_control_panel.casa"] = {
                "alarm_arm_away": "armed_away", "alarm_arm_home": "armed_home"
            }[servizio]

    def notifiche(self, servizio: str) -> list[str]:
        return [d["message"] for dom, srv, d in self.azioni if f"{dom}.{srv}" == servizio]


def _motore() -> tuple[Motore, CasaFinta]:
    casa = CasaFinta()
    imp = Impostazioni(
        persone=[
            Persona("anna", "Anna", "person.anna", "notify.telefono_anna", "binary_sensor.box_anna"),
            Persona("bruno", "Bruno", "person.bruno", "notify.telefono_bruno", "binary_sensor.box_bruno"),
        ],
        antifurto="alarm_control_panel.casa", porta="binary_sensor.porta", cancelletto="", luce_garage="light.garage",
        luce_tavolo="", led_sala="", luce_vialetto="", casa_chiusa="", fascia="", sole="sun.sun",
        script_tapparelle="", script_arrivo="", script_faretti="", tapparelle=[], luci_box=[], luci_casa=[],
        diario="input_text.diario", url="",
    )
    return Motore(imp, casa, casa), casa


def test_due_uscite_la_domanda_va_all_ultima() -> None:
    m, casa = _motore()
    m.box_esci("u-anna")
    assert casa.stati["alarm_control_panel.casa"] == "armed_home"
    casa.ora += timedelta(minutes=1)
    m.box_esci("u-bruno")
    assert any("Anche Bruno sta uscendo" in t for t in casa.notifiche("notify.telefono_anna"))
    for box in ("binary_sensor.box_anna", "binary_sensor.box_bruno"):
        m.box_cambiato(box, "on")
    m.box_cambiato("binary_sensor.box_anna", "off")
    assert any("non rimettere il Totale" in t for t in casa.notifiche("notify.telefono_anna"))
    m.box_cambiato("binary_sensor.box_bruno", "off")
    assert "Box richiuso. Rimetto il Totale?" in casa.notifiche("notify.telefono_bruno")
    assert "Box richiuso. Rimetto il Totale?" not in casa.notifiche("notify.telefono_anna")
    assert m.fase_box() == "risposta"


def test_il_box_va_a_chi_aspetta_anche_se_non_e_suo() -> None:
    m, casa = _motore()
    m.box_esci("u-anna")
    m.box_cambiato("binary_sensor.box_bruno", "on")
    assert m.s.box["anna"].fase == "esci_aperto"


def test_utente_sconosciuto_ignorato() -> None:
    m, casa = _motore()
    m.box_esci("u-ladro")
    assert m.fase_box() == "nessuna"
    assert casa.azioni[-1][2]["message"].startswith("Box · Esci premuto da un utente che non è Anna né Bruno")


def test_stato_salvato_e_ricaricato() -> None:
    m, casa = _motore()
    m.box_entra("u-bruno")
    salvato = m.s.esporta()
    nuovo, _ = _motore()
    nuovo.carica(salvato)
    assert nuovo.s.box["bruno"].fase == "entra_attesa"
    assert nuovo.prossima_scadenza() == m.prossima_scadenza()
