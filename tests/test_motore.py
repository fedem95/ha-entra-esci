"""Il motore da solo, con una casa finta: niente Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from custom_components.giri.motore import Impostazioni, Motore, Persona


class CasaFinta:
    """Ambiente ed esecutore insieme: stati in un dizionario, azioni in una lista."""

    def __init__(self) -> None:
        self.ora = datetime(2026, 10, 10, 10, 0, tzinfo=UTC)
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
        if dominio == "light":
            entita = dati["entity_id"]
            for e in [entita] if isinstance(entita, str) else entita:
                self.stati[e] = "on" if servizio == "turn_on" else "off"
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


def _box(m: Motore, casa: CasaFinta, box: str, stato: str) -> None:
    casa.stati[box] = stato
    m.box_cambiato(box, stato)


def test_un_tasto_due_box_finisce_all_ultimo_chiuso() -> None:
    """Il caso del 28/11: un tasto solo, due box aperti, chiude prima quello dell'altra persona."""
    m, casa = _motore()
    m.box_esci("u-anna")
    _box(m, casa, "binary_sensor.box_anna", "on")
    _box(m, casa, "binary_sensor.box_bruno", "on")
    _box(m, casa, "binary_sensor.box_bruno", "off")
    assert m.s.box["anna"].fase == "esci_aperto"
    assert casa.stati["light.garage"] == "on"
    _box(m, casa, "binary_sensor.box_anna", "off")
    assert m.s.box["anna"].fase == "nessuna"
    assert casa.stati["light.garage"] == "off"
    assert "Box richiuso. Rimetto il Totale?" in casa.notifiche("notify.telefono_anna")


def test_due_uscite_la_domanda_va_all_ultima() -> None:
    m, casa = _motore()
    m.box_esci("u-anna")
    assert casa.stati["alarm_control_panel.casa"] == "armed_home"
    casa.ora += timedelta(minutes=1)
    m.box_esci("u-bruno")
    assert any("Anche Bruno sta uscendo" in t for t in casa.notifiche("notify.telefono_anna"))
    for box in ("binary_sensor.box_anna", "binary_sensor.box_bruno"):
        _box(m, casa, box, "on")
    _box(m, casa, "binary_sensor.box_anna", "off")
    # Il box di Bruno è ancora aperto: nessuno ha finito
    assert not any("Totale" in t for t in casa.notifiche("notify.telefono_anna") if "Box richiuso" in t)
    assert casa.stati["light.garage"] == "on"
    _box(m, casa, "binary_sensor.box_bruno", "off")
    assert any("non rimettere il Totale" in t for t in casa.notifiche("notify.telefono_anna"))
    assert "Box richiuso. Rimetto il Totale?" in casa.notifiche("notify.telefono_bruno")
    assert casa.stati["light.garage"] == "off"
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


def _motore_con_segno() -> tuple[Motore, CasaFinta]:
    m, casa = _motore()
    m.imp.segno = "input_datetime.comando"
    casa.stati["alarm_control_panel.casa"] = "disarmed"
    return m, casa


def test_segno_di_altri_script_niente_riga_doppia() -> None:
    """Buonanotte scrive la sua riga e lascia il segno: il diario dell'antifurto tace."""
    m, casa = _motore_con_segno()
    casa.attributi["input_datetime.comando"] = {"timestamp": casa.ora.timestamp() - 5}
    casa.stati["alarm_control_panel.casa"] = "armed_away"
    m.antifurto_cambiato("armed_away", "disarmed", "u-anna")
    assert casa.notifiche("logbook.log") == []


def test_segno_vecchio_la_riga_si_scrive() -> None:
    m, casa = _motore_con_segno()
    casa.attributi["input_datetime.comando"] = {"timestamp": casa.ora.timestamp() - 3600}
    casa.stati["alarm_control_panel.casa"] = "armed_away"
    m.antifurto_cambiato("armed_away", "disarmed", "u-anna")
    assert casa.notifiche("logbook.log") == ["Anna · Totale inserito"]


def test_senza_segno_configurato_la_riga_si_scrive() -> None:
    m, casa = _motore()
    casa.stati["alarm_control_panel.casa"] = "armed_away"
    m.antifurto_cambiato("armed_away", "disarmed", "u-anna")
    assert casa.notifiche("logbook.log") == ["Anna · Totale inserito"]


def _diario(casa: CasaFinta) -> list[str]:
    return [d["message"] for dom, srv, d in casa.azioni if (dom, srv) == ("logbook", "log")]


def test_domanda_ceduta_a_se_stessi_dice_cosa_e_successo() -> None:
    """Il caso del 10/12: rientro con No Box, box richiuso, poi esce di nuovo senza rispondere."""
    m, casa = _motore()
    m.box_entra("u-anna")
    _box(m, casa, "binary_sensor.box_anna", "on")
    _box(m, casa, "binary_sensor.box_anna", "off")
    assert m.fase_box() == "risposta"
    casa.ora += timedelta(minutes=15)
    m.box_esci("u-anna")
    assert "Anna · Rientro in macchina delle 10:00 → box richiuso, poi uscita in macchina" in _diario(casa)
    assert not any("lasciato" in t for t in _diario(casa))


def test_domanda_ceduta_a_un_altro_resta_lasciato_a() -> None:
    m, casa = _motore()
    m.box_entra("u-anna")
    _box(m, casa, "binary_sensor.box_anna", "on")
    _box(m, casa, "binary_sensor.box_anna", "off")
    casa.ora += timedelta(minutes=15)
    m.box_esci("u-bruno")
    assert "Anna · Rientro in macchina delle 10:00 → box richiuso, Totale lasciato a Bruno" in _diario(casa)
