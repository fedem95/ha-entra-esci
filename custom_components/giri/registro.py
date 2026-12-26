"""Registro del confronto fra l'integrazione e i giri YAML.

Ogni azione sulla casa diventa una «firma» (servizio, bersaglio e testi normalizzati). Le azioni
dell'integrazione (fonte ``giri``) e quelle dei giri YAML (fonte ``yaml``) con la stessa firma,
a pochi secondi l'una dall'altra, si accoppiano: sono **concordi**. Quello che resta spaiato dopo
un minuto è una **differenza**: ``solo_giri`` (l'integrazione l'avrebbe fatto, lo YAML no) o
``solo_yaml`` (lo YAML l'ha fatto, l'integrazione no).
"""

from __future__ import annotations

import json
from typing import Any

FINESTRA = 30.0  # secondi entro cui due azioni uguali si accoppiano
ATTESA = 60.0  # dopo quanto un'azione spaiata diventa una differenza
GIORNI = 45
MASSIMO = 20000


def _entita(dati: dict[str, Any]) -> list[str]:
    valore = dati.get("entity_id")
    if valore is None:
        return []
    if isinstance(valore, str):
        return [valore]
    return sorted(valore)


def firma(dominio: str, servizio: str, dati: dict[str, Any]) -> tuple[str, str]:
    """Firma confrontabile e testo leggibile di un'azione."""
    if dominio == "notify":
        extra = dati.get("data") or {}
        tag = extra.get("tag", "")
        if dati.get("message") == "clear_notification":
            return f"notify|{servizio}|ritira|{tag}", f"{servizio}: ritira «{tag}»"
        azioni = ",".join(f"{a.get('action')}={a.get('title')}" for a in extra.get("actions", []))
        urgente = (extra.get("push") or {}).get("interruption-level", "")
        url = json.dumps(extra.get("url"), sort_keys=True) if extra.get("url") else ""
        testo = f"{servizio}: «{dati.get('title', '')}» {dati.get('message')}"
        if azioni:
            testo += f" [{azioni}]"
        return (
            f"notify|{servizio}|{dati.get('title', '')}|{dati.get('message')}|{tag}|{azioni}|{urgente}|{url}",
            testo,
        )
    if dominio == "logbook":
        return f"diario|{dati.get('name')}|{dati.get('message')}", f"diario: {dati.get('name')} — {dati.get('message')}"
    if dominio == "alarm_control_panel":
        return f"antifurto|{servizio}", f"antifurto: {servizio}"
    if dominio == "scene" and servizio == "create":
        return f"scena|create|{dati.get('scene_id')}", f"fotografia {dati.get('scene_id')}"
    if dominio == "script":
        variabili = json.dumps(dati.get("variables") or {}, sort_keys=True)
        entita = ",".join(_entita(dati))
        return f"script|{servizio}|{entita}|{variabili}", f"script {entita} {variabili}"
    entita = ",".join(_entita(dati))
    return f"{dominio}|{servizio}|{entita}", f"{dominio}.{servizio} {entita}"


class Registro:
    """Le azioni delle due fonti, accoppiate."""

    def __init__(self) -> None:
        self.voci: list[dict[str, Any]] = []
        self.contatori = {"concordi": 0, "solo_giri": 0, "solo_yaml": 0}
        self.dal: float | None = None
        self._prossimo = 1

    # Persistenza

    def esporta(self) -> dict[str, Any]:
        return {
            "voci": self.voci,
            "contatori": self.contatori,
            "dal": self.dal,
            "prossimo": self._prossimo,
        }

    def importa(self, dati: dict[str, Any] | None) -> None:
        if not dati:
            return
        self.voci = list(dati.get("voci", []))
        self.contatori.update(dati.get("contatori", {}))
        self.dal = dati.get("dal")
        self._prossimo = int(dati.get("prossimo", len(self.voci) + 1))

    def azzera(self, adesso: float) -> None:
        self.voci = []
        self.contatori = {"concordi": 0, "solo_giri": 0, "solo_yaml": 0}
        self.dal = adesso

    # Registrazione

    def aggiungi(
        self,
        fonte: str,
        dominio: str,
        servizio: str,
        dati: dict[str, Any],
        adesso: float,
        confronta: bool = True,
    ) -> dict[str, Any]:
        """Una riga nel registro. Con ``confronta`` falso (modalità attiva) non c'è uno YAML con cui
        confrontarsi: l'azione è semplicemente «eseguita» e i contatori restano fermi."""
        chiave, testo = firma(dominio, servizio, dati)
        if self.dal is None:
            self.dal = adesso
        voce = {
            "id": self._prossimo,
            "t": adesso,
            "fonte": fonte,
            "firma": chiave,
            "testo": testo,
            "esito": None if confronta else "eseguita",
            "con": None,
        }
        self._prossimo += 1
        if not confronta:
            self.voci.append(voce)
            return voce
        altra = "yaml" if fonte == "giri" else "giri"
        for v in self.voci:
            if (
                v["esito"] is None
                and v["fonte"] == altra
                and v["firma"] == chiave
                and abs(v["t"] - adesso) <= FINESTRA
            ):
                v["esito"] = voce["esito"] = "concorde"
                v["con"], voce["con"] = voce["id"], v["id"]
                self.contatori["concordi"] += 1
                break
        self.voci.append(voce)
        return voce

    def chiudi_scadute(self, adesso: float) -> list[dict[str, Any]]:
        """Le azioni rimaste spaiate da più di un minuto diventano differenze."""
        nuove = []
        for v in self.voci:
            if v["esito"] is None and adesso - v["t"] > ATTESA:
                v["esito"] = f"solo_{v['fonte']}"
                self.contatori[v["esito"]] += 1
                nuove.append(v)
        return nuove

    def lascia_in_sospeso(self) -> None:
        """Passando alla modalità attiva il confronto si ferma: quello che aspettava una coppia non
        è una differenza."""
        for v in self.voci:
            if v["esito"] is None:
                v["esito"] = "eseguita"

    def pota(self, adesso: float) -> None:
        limite = adesso - GIORNI * 86400
        self.voci = [v for v in self.voci if v["t"] >= limite][-MASSIMO:]

    # Lettura

    @property
    def differenze(self) -> int:
        return self.contatori["solo_giri"] + self.contatori["solo_yaml"]

    def ultime_differenze(self, quante: int = 10) -> list[dict[str, Any]]:
        return [v for v in self.voci if v["esito"] in ("solo_giri", "solo_yaml")][-quante:]

    def cerca(self, dal: float, solo_differenze: bool = False) -> list[dict[str, Any]]:
        voci = [v for v in self.voci if v["t"] >= dal]
        if solo_differenze:
            voci = [v for v in voci if v["esito"] in ("solo_giri", "solo_yaml")]
        return voci
