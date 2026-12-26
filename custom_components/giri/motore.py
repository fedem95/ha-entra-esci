"""Logica dei giri Entra/Esci, senza dipendenze da Home Assistant.

Riproduce, regola per regola, gli script e le automazioni YAML da cui nasce:

- giro Box per persona (``esci_attesa`` → ``esci_aperto`` → fine; ``entra_attesa`` → ``entra_aperto`` → fine);
- giro Casa unico (uscita e rientro a piedi);
- regola dell'ultimo: la domanda «Rimetto il Totale?» va solo a chi finisce per ultimo, gli altri
  ricevono un avviso e il Totale resta «in sospeso»;
- chi parte prende la domanda rimasta in attesa;
- il Totale lo inserisce sempre una persona: qui si chiede soltanto.

Il motore legge lo stato della casa da un ``Ambiente`` e comanda la casa attraverso un
``Esecutore``: in osservazione l'esecutore si limita a registrare, in modalità attiva esegue.
Tutti i metodi pubblici sono sincroni e vanno chiamati dal loop di Home Assistant.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Protocol

NESSUNA = "nessuna"
SEP = " · "
FASI_BOX = ("esci_attesa", "esci_aperto", "entra_attesa", "entra_aperto")
FASI_CASA_IN_CAMMINO = ("esci_attesa", "esci_porta", "esci_uscito", "entra_attesa", "entra_dentro")

TOTALE = "armed_away"
NO_BOX = "armed_home"
DISINSERITO = "disarmed"
ALLARME = "triggered"

# I testi delle notifiche, tutti modificabili dalla configurazione.
# Segnaposto: [chi] = «Anna sta uscendo in macchina», [inserito] = «Totale inserito da Anna»
TESTI = {
    "domanda_box": "Box richiuso. Rimetto il Totale?",
    "domanda_casa": "Rimetto il Totale?",
    "box_non_aperto": "Il box non si è aperto. Rimetto il Totale?",
    "porta_non_aperta": "L'antifurto è disinserito. Rimetto il Totale?",
    "altro_in_giro": "[chi]. Non rimettere il Totale.",
    "titolo_ultimo": "Non rimettere il Totale",
    "totale_inserito": "Totale inserito.",
    "totale_non_inserito": "Totale non inserito: [chi].",
    "totale_rifiutato": (
        "La centrale non ha inserito il Totale: forse un box o una porta è ancora aperto. "
        "Inseriscilo dal pop-up Antifurto."
    ),
    "box_armato": "[inserito]: il tuo box è armato.",
    "giardino_armato": "I sensori del giardino sono attivi: disinserisci prima di passare.",
    "avviso_box": "[chi] e il suo box è armato.",
    "avviso_giardino": "[chi] e il giardino è armato.",
    "no_box_inserito": "No Box inserito: puoi aprire il box.",
    "cancelletto_muto": "Cancelletto non raggiungibile: non l'ho aperto. Usa il videocitofono.",
    "cancelletto_lontano": (
        "Cancelletto non aperto: il GPS non ti vede ancora vicino a casa. Riprova davanti al cancelletto."
    ),
    "tapparelle_ignote": (
        "Non conosco la posizione di tutte le tapparelle: non le ho chiuse. Controllale prima di uscire."
    ),
    "tasto_inserisci": "Inserisci Totale",
    "tasto_ignora": "Ignora",
    "tasto_no_box": "Passa a No Box",
}
SEGNAPOSTO = {
    "altro_in_giro": ("chi",),
    "totale_non_inserito": ("chi",),
    "avviso_box": ("chi",),
    "avviso_giardino": ("chi",),
    "box_armato": ("inserito",),
}

# Chiavi delle scadenze
ATTESA = "attesa:"  # + persona: 10 minuti senza che il box si apra
LUCE = "luce:"  # + persona: 30 minuti in esci_attesa
RISPOSTA_BOX = "risposta_box"
CASA = "casa"
LUCE_CASA = "luce_casa"
CONFERMA = "conferma"


class Ambiente(Protocol):
    """Quello che il motore ha bisogno di leggere della casa."""

    def stato(self, entity_id: str) -> str | None: ...

    def attributo(self, entity_id: str, nome: str) -> Any: ...

    def ultimo_cambio(self, entity_id: str) -> datetime | None: ...

    def adesso(self) -> datetime: ...


class Esecutore(Protocol):
    """Chi esegue (o registra) le azioni sulla casa."""

    def servizio(self, dominio: str, servizio: str, dati: dict[str, Any]) -> None: ...


@dataclass
class Persona:
    chiave: str
    nome: str
    persona: str
    servizio: str
    box: str
    gps: str = ""


@dataclass
class Impostazioni:
    persone: list[Persona]
    antifurto: str
    porta: str
    cancelletto: str
    luce_garage: str
    luce_tavolo: str
    led_sala: str
    luce_vialetto: str
    casa_chiusa: str
    fascia: str
    sole: str
    script_tapparelle: str
    script_arrivo: str
    script_faretti: str
    tapparelle: list[str]
    luci_box: list[str]
    luci_casa: list[str]
    diario: str
    url: str
    attesa: int = 600
    risposta: int = 1800
    luce_lunga: int = 1800
    dopo_porta: int = 15
    conferma: int = 20
    era_totale: int = 180
    finestra: int = 60
    # input_datetime che altri script (es. Buonanotte) aggiornano prima di comandare l'antifurto
    segno: str = ""
    # Funzioni che si possono spegnere
    cedi_domanda: bool = True  # chi parte prende la domanda rimasta in attesa
    riprova_in_cammino: bool = True  # domanda dei 10 minuti rimandata se qualcuno è per strada
    passa_a_no_box: bool = True  # tasto «Passa a No Box» quando il Totale viene inserito a mano
    # Solo i testi cambiati dall'utente; gli altri restano quelli di TESTI
    testi: dict[str, str] = field(default_factory=dict)


@dataclass
class GiroBox:
    fase: str = NESSUNA
    cosa: str = ""
    ora: str = ""


@dataclass
class Stato:
    """Tutto quello che va ricordato fra un evento e l'altro (e dopo un riavvio)."""

    box: dict[str, GiroBox] = field(default_factory=dict)
    rimettere_totale: bool = False
    scenario_all_arrivo: bool = False
    box_chiudi: bool = False
    box_risposta: bool = False
    box_descrizione: str = ""
    box_notifica: str = ""
    casa_fase: str = NESSUNA
    casa_descrizione: str = ""
    casa_notifica: str = ""
    casa_chiudi: bool = False
    casa_vuota: bool = False
    casa_era_totale: bool = False
    sospeso: bool = False
    comando: float = 0.0
    scadenze: dict[str, float] = field(default_factory=dict)

    def esporta(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def importa(cls, dati: dict[str, Any], chiavi: list[str]) -> Stato:
        dati = dict(dati)
        box = {k: GiroBox(**v) for k, v in dati.pop("box", {}).items() if k in chiavi}
        stato = cls(**{k: v for k, v in dati.items() if k in cls.__dataclass_fields__})
        stato.box = {k: box.get(k, GiroBox()) for k in chiavi}
        # Le scadenze di chi non c'è più (persona tolta dalla configurazione) si buttano
        stato.scadenze = {
            k: t for k, t in stato.scadenze.items() if ":" not in k or k.split(":", 1)[1] in chiavi
        }
        return stato


def _lista(valore: Any) -> list[str]:
    if valore is None:
        return []
    if isinstance(valore, str):
        return [valore]
    return list(valore)


class Motore:
    """La macchina a stati dei giri."""

    def __init__(
        self,
        imp: Impostazioni,
        amb: Ambiente,
        esec: Esecutore,
        al_cambio: Callable[[], None] | None = None,
    ) -> None:
        self.imp = imp
        self.amb = amb
        self.esec = esec
        self._al_cambio = al_cambio or (lambda: None)
        self.s = Stato(box={p.chiave: GiroBox() for p in imp.persone})
        # Le fotografie sono scene create al volo: dopo un riavvio di Home Assistant non ci sono più
        self.foto_box = False
        self.foto_casa = False
        self._conferma: dict[str, Any] | None = None
        self._coda_box: list[tuple[str, dict[str, Any]]] = []

    # ------------------------------------------------------------------ utilità

    @property
    def persone(self) -> list[Persona]:
        return self.imp.persone

    def persona(self, chiave: str) -> Persona | None:
        return next((p for p in self.imp.persone if p.chiave == chiave), None)

    def persona_da_utente(self, utente: str | None) -> Persona | None:
        if not utente:
            return None
        for p in self.imp.persone:
            if self.amb.attributo(p.persona, "user_id") == utente:
                return p
        return None

    def _altre(self, chiave: str) -> list[Persona]:
        return [p for p in self.imp.persone if p.chiave != chiave]

    def _ora(self) -> str:
        return self.amb.adesso().strftime("%H:%M")

    def _ts(self) -> float:
        return self.amb.adesso().timestamp()

    def _antifurto(self) -> str | None:
        return self.amb.stato(self.imp.antifurto)

    def fase_box(self) -> str:
        """Lo stato del giro Box intero, come input_select.box_fase."""
        if self.s.box_risposta:
            return "risposta"
        if any(g.fase != NESSUNA for g in self.s.box.values()):
            return "in_corso"
        return NESSUNA

    def _cambiato(self) -> None:
        self._al_cambio()

    # Azioni sulla casa

    def _servizio(self, dominio: str, servizio: str, dati: dict[str, Any]) -> None:
        if "entity_id" in dati and not dati["entity_id"]:
            return  # voce facoltativa lasciata vuota nella configurazione
        self.esec.servizio(dominio, servizio, dati)

    def _t(self, chiave: str, **segnaposto: str) -> str:
        """Il testo di una notifica: quello scelto dall'utente o quello predefinito."""
        testo = self.imp.testi.get(chiave) or TESTI[chiave]
        for nome, valore in segnaposto.items():
            testo = testo.replace(f"[{nome}]", valore)
        return testo

    def _notifica(
        self,
        servizio: str,
        messaggio: str,
        titolo: str | None = None,
        dati: dict[str, Any] | None = None,
    ) -> None:
        if not servizio or servizio in ("unknown", "unavailable") or "." not in servizio:
            return
        dominio, nome = servizio.split(".", 1)
        payload: dict[str, Any] = {"message": messaggio}
        if titolo is not None:
            payload["title"] = titolo
        if dati is not None:
            payload["data"] = dati
        self._servizio(dominio, nome, payload)

    def _ritira(self, servizio: str, tag: str) -> None:
        self._notifica(servizio, "clear_notification", dati={"tag": tag})

    def _diario(self, nome: str, messaggio: str) -> None:
        self._servizio(
            "logbook", "log", {"name": nome, "message": messaggio, "entity_id": self.imp.diario}
        )

    def _luce(self, accesa: bool, entita: str | list[str]) -> None:
        self._servizio("light", "turn_on" if accesa else "turn_off", {"entity_id": entita})

    def _script(self, entita: str, variabili: dict[str, Any] | None = None) -> None:
        dati: dict[str, Any] = {"entity_id": entita}
        if variabili is not None:
            dati["variables"] = variabili
        self._servizio("script", "turn_on", dati)

    def _fotografa(self, scena: str, entita: list[str]) -> bool:
        """La fotografia per «Annulla e reimposta»; senza entità da fotografare non c'è."""
        if not entita:
            return False
        self._servizio("scene", "create", {"scene_id": scena, "snapshot_entities": entita})
        return True

    def _chiudi_tapparelle(self, servizio: str) -> None:
        """Esci e chiudi: tapparelle giù, tranne se la casa è già chiusa. Se la loro posizione non si
        conosce non si toccano, e chi ha premuto viene avvisato."""
        stato = self.amb.stato(self.imp.casa_chiusa) if self.imp.casa_chiusa else "off"
        if stato == "off":
            self._script(self.imp.script_tapparelle)
        elif stato in ("unavailable", "unknown", None) and self.imp.script_tapparelle:
            self._notifica(
                servizio,
                self._t("tapparelle_ignote"),
                titolo="Tapparelle non chiuse",
                dati={"tag": "tapparelle_non_chiuse", "push": {"interruption-level": "time-sensitive"}},
            )

    def _apri_cancelletto(self, servizio: str, vicino: bool = True) -> None:
        """Impulso al cancelletto, solo se risponde e se chi preme è vicino."""
        lock = self.imp.cancelletto
        if not lock:
            return
        raggiungibile = self.amb.stato(lock) not in ("unavailable", "unknown", None) and (
            self.amb.attributo(lock, "reachable") is not False
        )
        if raggiungibile and vicino:
            self._servizio("lock", "open", {"entity_id": lock})
            return
        self._notifica(
            servizio,
            self._t("cancelletto_lontano" if raggiungibile else "cancelletto_muto"),
            titolo="Cancelletto",
            dati={"tag": "cancelletto"},
        )

    def _comanda(self, servizio: str) -> None:
        self.s.comando = self._ts()
        self._servizio("alarm_control_panel", servizio, {"entity_id": self.imp.antifurto})

    def _url(self) -> dict[str, Any]:
        return {"_": self.imp.url} if self.imp.url else {}

    def _con_url(self, dati: dict[str, Any]) -> dict[str, Any]:
        if self.imp.url:
            dati["url"] = self._url()
        return dati

    # Scadenze

    def _avvia(self, chiave: str, secondi: float) -> None:
        self.s.scadenze[chiave] = self._ts() + secondi

    def _ferma(self, chiave: str) -> None:
        self.s.scadenze.pop(chiave, None)

    def attiva(self, chiave: str) -> bool:
        return chiave in self.s.scadenze

    def prossima_scadenza(self) -> float | None:
        return min(self.s.scadenze.values()) if self.s.scadenze else None

    def scadute(self, adesso: float) -> list[str]:
        return sorted((k for k, t in self.s.scadenze.items() if t <= adesso), key=self.s.scadenze.get)

    def _fase_box(self, chiave: str, fase: str) -> None:
        g = self.s.box[chiave]
        prima = g.fase
        g.fase = fase
        if prima != fase:
            if fase == "esci_attesa":
                self._avvia(LUCE + chiave, self.imp.luce_lunga)
            elif prima == "esci_attesa":
                self._ferma(LUCE + chiave)

    def _fase_casa(self, fase: str) -> None:
        prima = self.s.casa_fase
        self.s.casa_fase = fase
        if prima != fase:
            if fase == "esci_attesa":
                self._avvia(LUCE_CASA, self.imp.luce_lunga)
            elif prima == "esci_attesa":
                self._ferma(LUCE_CASA)

    # ------------------------------------------------------------- regole comuni

    def in_cammino(self, escludi_box: str = "", escludi_casa: bool = False) -> list[dict[str, str]]:
        """Chi deve ancora passare da box, porta o giardino."""
        altri: list[dict[str, str]] = []
        for p in self.imp.persone:
            f = self.s.box[p.chiave].fase
            if p.chiave != escludi_box and f in FASI_BOX:
                verbo = " sta uscendo in macchina" if f.startswith("esci") else " sta rientrando in macchina"
                altri.append({"tipo": "box", "persona": p.chiave, "nome": p.nome, "testo": p.nome + verbo})
        cf = self.s.casa_fase
        if not escludi_casa and cf in FASI_CASA_IN_CAMMINO:
            cn = self.s.casa_descrizione.split(SEP)[0]
            verbo = " sta uscendo a piedi" if cf.startswith("esci") else " sta rientrando a piedi"
            altri.append({"tipo": "casa", "persona": "", "nome": cn, "testo": cn + verbo})
        return altri

    def _fine_totale(
        self,
        tipo: str,
        nome: str,
        servizio: str,
        cosa: str,
        vuole: bool,
        esito: str,
        domanda: str,
        persona: str = "",
        descrizione: str = "",
    ) -> None:
        """Fine di un giro: domanda sul Totale solo a chi finisce per ultimo."""
        altri = self.in_cammino(escludi_box=persona if tipo == "box" else "", escludi_casa=tipo == "casa")
        chiedi = vuole or self.s.sospeso
        armato = self._antifurto() == TOTALE
        ha_telefono = servizio not in ("", "unknown", "unavailable")
        if tipo == "box":
            for q in self._altre(persona):
                self._ritira(q.servizio, "box_avviso")
        if altri:
            if chiedi and not armato:
                self.s.sospeso = True
                if ha_telefono:
                    self._notifica(
                        servizio,
                        f"{altri[0]['testo']}.",
                        titolo=self._t("titolo_ultimo"),
                        dati={
                            "tag": "box_avviso" if tipo == "box" else "casa",
                            "push": {"interruption-level": "time-sensitive"},
                        },
                    )
                self._diario(nome, f"{cosa} → {esito}, Totale lasciato a {altri[0]['nome']}")
            else:
                if ha_telefono and tipo == "box":
                    self._ritira(servizio, "box_avviso")
                self._diario(nome, f"{cosa} → {esito}")
            if tipo == "casa":
                self._fase_casa(NESSUNA)
                self.s.casa_chiudi = False
                self.s.casa_vuota = False
            return
        if ha_telefono and tipo == "box":
            self._ritira(servizio, "box_avviso")
        if chiedi and not armato:
            self.s.sospeso = False
            if tipo == "box":
                self.s.box_descrizione = descrizione
                self.s.box_notifica = servizio
                self.s.box_risposta = True
                self._avvia(RISPOSTA_BOX, self.imp.risposta)
            else:
                self._fase_casa("risposta")
                self._avvia(CASA, self.imp.risposta)
            if ha_telefono:
                totale, no = ("BOX_TOTALE", "BOX_NO") if tipo == "box" else ("CASA_TOTALE", "CASA_NO")
                self._notifica(
                    servizio,
                    domanda,
                    titolo="Casa",
                    dati=self._con_url(
                        {
                            "tag": tipo,
                            "actions": [
                                {"action": totale, "title": self._t("tasto_inserisci")},
                                {"action": no, "title": self._t("tasto_ignora")},
                            ],
                        }
                    ),
                )
        else:
            self._diario(nome, f"{cosa} → {esito}")
            self.s.sospeso = False
            if tipo == "casa":
                self._fase_casa(NESSUNA)
                self.s.casa_chiudi = False
                self.s.casa_vuota = False

    def _cedi_totale(self, frase: str, nome: str) -> None:
        """Chi parte prende la domanda sul Totale rimasta in attesa."""
        if not self.imp.cedi_domanda:
            return
        # «Anna sta uscendo in macchina» → «poi uscita in macchina», per chi cede a sé stesso
        seguito = frase.replace(f"{nome} sta uscendo", "poi uscita").replace(f"{nome} sta rientrando", "poi rientro")
        if self.s.box_risposta:
            d = self.s.box_descrizione.split(SEP)
            servizio_r = self.s.box_notifica
            cosa_r = f"{d[0]}{SEP}{d[1]} delle {d[2]}" if len(d) == 3 else "Giro box"
            self._ferma(RISPOSTA_BOX)
            if servizio_r not in ("", "unknown", "unavailable"):
                self._ritira(servizio_r, "box")
                if d[0] != nome:
                    self._notifica(
                        servizio_r,
                        self._t("altro_in_giro", chi=frase),
                        titolo="Casa",
                        dati={"tag": "box_avviso"},
                    )
            esito = seguito if d[0] == nome else f"Totale lasciato a {nome}"
            self._diario(d[0], f"{cosa_r} → box richiuso, {esito}")
            self.s.box_risposta = False
            self.s.sospeso = True
        if self.s.casa_fase == "risposta":
            d = self.s.casa_descrizione.split(SEP)
            servizio_r = self.s.casa_notifica
            cosa_r = f"{d[0]}{SEP}{d[1]} delle {d[2]}" if len(d) == 3 else "Giro a piedi"
            self._ferma(CASA)
            if servizio_r not in ("", "unknown", "unavailable"):
                self._ritira(servizio_r, "casa")
                if d[0] != nome:
                    self._notifica(
                        servizio_r,
                        self._t("altro_in_giro", chi=frase),
                        titolo="Casa",
                        dati={"tag": "casa"},
                    )
            esito = seguito if d[0] == nome else f"Totale lasciato a {nome}"
            self._diario(d[0], f"{cosa_r} → {esito}")
            self._fase_casa(NESSUNA)
            self.s.casa_chiudi = False
            self.s.casa_vuota = False
            self.s.casa_era_totale = False
            self.s.sospeso = True

    # --------------------------------------------------------------- tasti Box

    def _sconosciuto(self, tasto: str) -> None:
        nomi = " né ".join(p.nome for p in self.imp.persone)
        self._diario("Box", f"Box · {tasto} premuto da un utente che non è {nomi}: ignorato")

    def box_esci(self, utente: str | None, chiudi_casa: bool = False) -> None:
        p = self.persona_da_utente(utente)
        if p is None:
            self._sconosciuto("Esci")
            self._cambiato()
            return
        nome = p.nome
        self._cedi_totale(f"{nome} sta uscendo in macchina", nome)
        altre = self._altre(p.chiave)
        fasi_altre = {q.chiave: self.s.box[q.chiave].fase for q in altre}
        in_corso_prima = any(g.fase != NESSUNA for g in self.s.box.values())
        g = self.s.box[p.chiave]
        g.cosa = "Uscita in macchina" + (" e casa chiusa" if chiudi_casa else "")
        g.ora = self._ora()
        if chiudi_casa:
            if not in_corso_prima:
                self.foto_box = self._fotografa("foto_box", [*self.imp.tapparelle, *self.imp.luci_box])
            self.s.box_chiudi = True
            self._chiudi_tapparelle(p.servizio)
            self._luce(False, list(self.imp.luci_box))
        elif not in_corso_prima:
            self.s.box_chiudi = False
        if self._antifurto() == TOTALE:
            self._comanda("alarm_arm_home")
            self.s.rimettere_totale = True
        elif not in_corso_prima and not self.s.sospeso:
            self.s.rimettere_totale = False
        self._luce(True, self.imp.luce_garage)
        if not any(f.startswith("entra") for f in fasi_altre.values()):
            self.s.scenario_all_arrivo = False
        for q in altre:
            fa = fasi_altre[q.chiave]
            if fa == NESSUNA:
                continue
            anche = "Anche " if fa.startswith("esci") else ""
            self._notifica(
                q.servizio,
                self._t("altro_in_giro", chi=f"{anche}{nome} sta uscendo in macchina"),
                titolo="Box",
                dati={"tag": "box_avviso"},
            )
            verbo = "sta uscendo" if fa.startswith("esci") else "sta rientrando"
            self._notifica(
                p.servizio,
                self._t("altro_in_giro", chi=f"{q.nome} {verbo} in macchina"),
                titolo="Box",
                dati={"tag": "box_avviso"},
            )
        self._fase_box(p.chiave, "esci_attesa")
        self._avvia(ATTESA + p.chiave, self.imp.attesa)
        self._cambiato()
        self._gia_aperto(p)

    def box_entra(self, utente: str | None) -> None:
        p = self.persona_da_utente(utente)
        if p is None:
            self._sconosciuto("Entra")
            self._cambiato()
            return
        nome = p.nome
        self._cedi_totale(f"{nome} sta rientrando in macchina", nome)
        altre = self._altre(p.chiave)
        fasi_altre = {q.chiave: self.s.box[q.chiave].fase for q in altre}
        in_corso_prima = any(g.fase != NESSUNA for g in self.s.box.values())
        g = self.s.box[p.chiave]
        g.cosa = "Rientro in macchina"
        g.ora = self._ora()
        # Casa vuota? Si guarda adesso: alla pressione si è ancora per strada
        self.s.scenario_all_arrivo = bool(altre) and all(self.amb.stato(q.persona) != "home" for q in altre)
        if self._antifurto() == TOTALE:
            self._comanda("alarm_arm_home")
            self.s.rimettere_totale = True
        elif not in_corso_prima and not self.s.sospeso:
            self.s.rimettere_totale = False
        self.s.box_chiudi = False
        for q in altre:
            fa = fasi_altre[q.chiave]
            if fa == NESSUNA:
                continue
            self._notifica(
                q.servizio,
                self._t("altro_in_giro", chi=f"{nome} sta rientrando in macchina"),
                titolo="Box",
                dati={"tag": "box_avviso"},
            )
            verbo = "sta uscendo" if fa.startswith("esci") else "sta rientrando"
            self._notifica(
                p.servizio,
                self._t("altro_in_giro", chi=f"{q.nome} {verbo} in macchina"),
                titolo="Box",
                dati={"tag": "box_avviso"},
            )
        self._fase_box(p.chiave, "entra_attesa")
        self._avvia(ATTESA + p.chiave, self.imp.attesa)
        self._cambiato()
        self._gia_aperto(p)

    def _gia_aperto(self, p: Persona) -> None:
        """Box già aperto quando si preme (caso del 17/12): il giro parte da «box aperto»,
        come se il box si fosse aperto adesso. Prima restava ad aspettare un'apertura già avvenuta."""
        if p.box and self.amb.stato(p.box) == "on":
            self._evento_box("aperto", entita=p.box)

    def box_annulla(
        self,
        utente: str | None,
        persona: str = "",
        reimposta: bool = False,
        totale_a_mano: bool = False,
        chi: str = "",
    ) -> None:
        p_annulla = self.persona_da_utente(utente)
        chi_annulla = p_annulla.nome if p_annulla else ""
        fasi = {k: g.fase for k, g in self.s.box.items()}
        in_cammino = [p.chiave for p in self.imp.persone if fasi[p.chiave] != NESSUNA]
        if persona in fasi:
            bersagli = [persona] if persona in in_cammino else []
        else:
            bersagli = list(in_cammino)
        chiude_risposta = self.s.box_risposta and persona == ""
        rimasti = [k for k in in_cammino if k not in bersagli]
        prima_di_uscire = any(fasi[k].startswith("esci") for k in bersagli)
        if not bersagli and not chiude_risposta:
            return
        casa_in_cammino = [a for a in self.in_cammino() if a["tipo"] == "casa"]
        restano = [self.persona(k).nome for k in rimasti] + [a["nome"] for a in casa_in_cammino]
        da_rimettere = self.s.rimettere_totale or chiude_risposta
        no_box = self._antifurto() == NO_BOX
        base = reimposta and not totale_a_mano and no_box and da_rimettere
        rimetti_totale = base and not restano
        lascia_totale = base and bool(restano)
        ripristina_casa = (
            reimposta
            and not totale_a_mano
            and prima_di_uscire
            and not rimasti
            and self.s.box_chiudi
            and self.foto_box
        )
        coda = (
            (", casa ripristinata" if ripristina_casa else "")
            + (", Totale reinserito" if rimetti_totale else "")
            + (f", Totale lasciato a {restano[0]}" if lascia_totale else "")
        )

        def esito_mano(nome_giro: str) -> str:
            if chi == "":
                return "dalla centrale"
            return "dall’app" if chi == nome_giro else f"da {chi}"

        for i, k in enumerate(bersagli):
            pk = self.persona(k)
            g = self.s.box[k]
            cosa = f"{pk.nome}{SEP}" + (f"{g.cosa} delle {g.ora}" if g.cosa and g.ora else "Giro box")
            fase = fasi[k]
            altre_fasi = [fasi[q.chiave] for q in self._altre(k)]
            self._ferma(ATTESA + k)
            self._ritira(pk.servizio, "box")
            self._ritira(pk.servizio, "box_avviso")
            if fase == "esci_attesa" and not any(
                f in ("esci_attesa", "esci_aperto", "entra_aperto") for f in altre_fasi
            ):
                self._luce(False, self.imp.luce_garage)
            if totale_a_mano:
                messaggio = f"{cosa} → Totale inserito {esito_mano(pk.nome)}"
            else:
                da = f" da {chi_annulla}" if chi_annulla not in ("", pk.nome) else ""
                ultimo = i == len(bersagli) - 1
                messaggio = f"{cosa} → annullato{da}{coda if ultimo and not chiude_risposta else ''}"
            self._diario(pk.nome, messaggio)
            self._fase_box(k, NESSUNA)
        if chiude_risposta:
            d = self.s.box_descrizione.split(SEP)
            nome_r = d[0] if len(d) == 3 else "Box"
            cosa_r = f"{d[0]}{SEP}{d[1]} delle {d[2]}" if len(d) == 3 else "Giro box"
            servizio_r = self.s.box_notifica
            self._ferma(RISPOSTA_BOX)
            if servizio_r not in ("", "unknown", "unavailable"):
                self._ritira(servizio_r, "box")
            if totale_a_mano:
                messaggio = f"{cosa_r} → Totale inserito {esito_mano(nome_r)}"
            else:
                da = f" da {chi_annulla}" if chi_annulla not in ("", nome_r) else ""
                messaggio = f"{cosa_r} → annullato{da}{coda}"
            self._diario(nome_r, messaggio)
        if rimetti_totale:
            self._comanda("alarm_arm_away")
        if lascia_totale:
            self.s.sospeso = True
        if ripristina_casa:
            self._servizio("scene", "turn_on", {"entity_id": "scene.foto_box"})
        for k in rimasti:
            self._ritira(self.persona(k).servizio, "box_avviso")
        self.s.box_risposta = False
        if not rimasti:
            self.s.scenario_all_arrivo = False
            self.s.box_chiudi = False
            if not lascia_totale:
                self.s.rimettere_totale = False
        self._cambiato()

    # -------------------------------------------------------------- tasti Casa

    def _chi_casa(self, utente: str | None) -> tuple[Persona | None, str, str]:
        p = self.persona_da_utente(utente)
        return p, (p.nome if p else "Qualcuno"), (p.servizio if p else "")

    def _era_totale_da_poco(self) -> bool:
        cambio = self.amb.ultimo_cambio(self.imp.antifurto)
        if cambio is None:
            return False
        return (self.amb.adesso() - cambio).total_seconds() < self.imp.era_totale

    def casa_esci(self, utente: str | None, chiudi_casa: bool = False) -> None:
        if self._antifurto() != DISINSERITO:
            return
        _, nome, servizio = self._chi_casa(utente)
        self._cedi_totale(f"{nome} sta uscendo a piedi", nome)
        self.s.casa_descrizione = (
            f"{nome}{SEP}Uscita a piedi" + (" e casa chiusa" if chiudi_casa else "") + f"{SEP}{self._ora()}"
        )
        self.s.casa_era_totale = self._era_totale_da_poco()
        if chiudi_casa:
            self.foto_casa = self._fotografa("foto_casa", [*self.imp.tapparelle, *self.imp.luci_casa])
            self._chiudi_tapparelle(servizio)
            self._luce(False, list(self.imp.luci_casa))
            self._luce(True, self.imp.luce_tavolo)
            self.s.casa_chiudi = True
        else:
            self.s.casa_chiudi = False
        self.s.casa_notifica = servizio
        self.s.casa_vuota = False
        self._fase_casa("esci_attesa")
        self._avvia(CASA, self.imp.attesa)
        self._cambiato()

    def casa_entra(self, utente: str | None, forza: bool = False) -> None:
        if self._antifurto() != DISINSERITO:
            return
        p, nome, servizio = self._chi_casa(utente)
        gps = p.gps if p else ""
        vicino = forza or (gps != "" and self.amb.stato(gps) == "home")
        self._cedi_totale(f"{nome} sta rientrando a piedi", nome)
        self.s.casa_descrizione = (
            f"{nome}{SEP}Rientro a piedi" + (", cancelletto forzato" if forza else "") + f"{SEP}{self._ora()}"
        )
        # Se Entra viene ripremuto nello stesso giro resta il valore della prima pressione
        if not (self.s.casa_fase == "entra_attesa" and self.attiva(CASA)):
            self.s.casa_era_totale = self._era_totale_da_poco()
        self._apri_cancelletto(servizio, vicino)
        if self.amb.stato(self.imp.sole) == "below_horizon" and self.amb.stato(self.imp.luce_vialetto) == "off":
            self._script(self.imp.script_faretti)
        altre = self._altre(p.chiave) if p else []
        self.s.casa_vuota = bool(altre) and all(self.amb.stato(q.persona) != "home" for q in altre)
        self.s.casa_notifica = servizio
        self.s.casa_chiudi = False
        self._fase_casa("entra_attesa")
        self._avvia(CASA, self.imp.attesa)
        self._cambiato()

    def casa_annulla(
        self,
        utente: str | None,
        reimposta: bool = False,
        totale_a_mano: bool = False,
        chi: str = "",
    ) -> None:
        if self.s.casa_fase == NESSUNA:
            return
        altri = self.in_cammino(escludi_casa=True)
        p_annulla = self.persona_da_utente(utente)
        chi_annulla = p_annulla.nome if p_annulla else ""
        prima_di_uscire = self.s.casa_fase == "esci_attesa"
        d = self.s.casa_descrizione.split(SEP)
        diario_nome = d[0] if len(d) == 3 else "Casa"
        diario_cosa = f"{d[0]}{SEP}{d[1]} delle {d[2]}" if len(d) == 3 else "Giro a piedi"
        servizio = self.s.casa_notifica
        vuole_totale = (
            reimposta and not totale_a_mano and self._antifurto() == DISINSERITO and self.s.casa_era_totale
        )
        rimetti_totale = vuole_totale and not altri
        lascia_totale = vuole_totale and bool(altri)
        ripristina_casa = (
            reimposta and not totale_a_mano and prima_di_uscire and self.s.casa_chiudi and self.foto_casa
        )
        self._ferma(CASA)
        if servizio not in ("", "unknown", "unavailable"):
            self._ritira(servizio, "casa")
        if prima_di_uscire and self.s.casa_chiudi:
            self._luce(False, self.imp.luce_tavolo)
        if rimetti_totale:
            self._comanda("alarm_arm_away")
        if lascia_totale:
            self.s.sospeso = True
        if ripristina_casa:
            self._servizio("scene", "turn_on", {"entity_id": "scene.foto_casa"})
        if totale_a_mano:
            if chi == "":
                da = "dalla centrale"
            else:
                da = "dall’app" if chi == diario_nome else f"da {chi}"
            messaggio = f"{diario_cosa} → Totale inserito {da}"
        else:
            messaggio = (
                f"{diario_cosa} → annullato"
                + (f" da {chi_annulla}" if chi_annulla not in ("", diario_nome) else "")
                + (", casa ripristinata" if ripristina_casa else "")
                + (", Totale reinserito" if rimetti_totale else "")
                + (f", Totale lasciato a {altri[0]['nome']}" if lascia_totale else "")
            )
        self._diario(diario_nome, messaggio)
        self._fase_casa(NESSUNA)
        self.s.casa_chiudi = False
        self.s.casa_vuota = False
        self.s.casa_era_totale = False
        self._cambiato()

    # --------------------------------------------------------------- eventi Box

    def box_cambiato(self, entita: str, nuovo: str | None) -> None:
        if nuovo == "on":
            self._evento_box("aperto", entita=entita)
        elif nuovo == "off":
            self._evento_box("chiuso", entita=entita)

    def _evento_box(self, trigger: str, **kw: Any) -> None:
        # Condizione dell'automazione, valutata quando scatta
        if self.fase_box() == NESSUNA:
            return
        if self._conferma is not None:
            # L'automazione è in coda: aspetta che finisca l'attesa della centrale
            self._coda_box.append((trigger, kw))
            return
        self._esegui_box(trigger, **kw)
        self._cambiato()

    def _esegui_box(self, trigger: str, entita: str = "", chiave: str = "") -> None:
        fasi = {k: g.fase for k, g in self.s.box.items()}
        chi = ""
        if trigger in ("aperto", "chiuso"):
            proprietario = next((p.chiave for p in self.imp.persone if p.box == entita), "")
            cerca = ("esci_attesa", "entra_attesa") if trigger == "aperto" else ("esci_aperto", "entra_aperto")
            ordine = [proprietario] + [p.chiave for p in self.imp.persone if p.chiave != proprietario]
            chi = next((k for k in ordine if k and fasi.get(k) in cerca), "")
        elif trigger in ("attesa_scaduta", "luce_lunga", "riarma", "nobox"):
            chi = chiave
        p = self.persona(chi) if chi else None
        fase = fasi.get(chi, "")
        altre_fasi = [f for k, f in fasi.items() if k != chi] if chi else []
        if p:
            g = self.s.box[chi]
            cosa = f"{p.nome}{SEP}{g.cosa} delle {g.ora}" if g.cosa and g.ora else "Giro box"
        else:
            cosa = "Giro box"
        r = self._dati_conferma()
        nome_r, cosa_r, servizio_r, ha_telefono_r = (
            r["nome_r"], r["cosa_r"], r["servizio_r"], r["ha_telefono_r"],
        )

        if trigger == "aperto" and fase == "esci_attesa":
            self._ferma(ATTESA + chi)
            self._ritira(p.servizio, "box")
            self._fase_box(chi, "esci_aperto")
        elif trigger == "aperto" and fase == "entra_attesa":
            self._ferma(ATTESA + chi)
            self._luce(True, self.imp.luce_garage)
            self._script(
                self.imp.script_arrivo,
                {"casa_vuota": self.s.scenario_all_arrivo, "servizio": p.servizio},
            )
            self.s.scenario_all_arrivo = False
            self._ritira(p.servizio, "box")
            self._fase_box(chi, "entra_aperto")
        elif trigger == "chiuso" and self._tutti_chiusi() and (aperti := self._giri_aperti(entita, fasi)):
            # Un giro finisce solo quando tutti i box sono chiusi; due giri aperti finiscono insieme
            esce = any(fasi[k] == "esci_aperto" for k in aperti)
            entra = any(fasi[k] == "entra_aperto" for k in aperti)
            attesa = any(f == "esci_attesa" for k, f in fasi.items() if k not in aperti)
            if esce and not entra and not attesa:
                self._luce(False, self.imp.luce_garage)
            for k in aperti:
                pk = self.persona(k)
                g = self.s.box[k]
                ha_descr = bool(g.cosa and g.ora)
                self._fase_box(k, NESSUNA)
                self._fine_totale(
                    "box",
                    pk.nome,
                    pk.servizio,
                    f"{pk.nome}{SEP}{g.cosa} delle {g.ora}" if ha_descr else "Giro box",
                    fasi[k] == "esci_aperto" or self._antifurto() == NO_BOX,
                    "box richiuso",
                    self._t("domanda_box"),
                    persona=k,
                    descrizione=f"{pk.nome}{SEP}{g.cosa}{SEP}{g.ora}" if ha_descr else "",
                )
        elif (
            trigger == "attesa_scaduta"
            and fase in ("esci_attesa", "entra_attesa")
            and self._antifurto() == TOTALE
        ):
            # Totale già inserito (caso del 17/12): niente domanda, il giro si chiude
            if fase == "esci_attesa" and not any(f in ("esci_aperto", "entra_aperto") for f in altre_fasi):
                self._luce(False, self.imp.luce_garage)
            self._diario(p.nome, f"{cosa} → box mai aperto, Totale già inserito")
            self._fase_box(chi, NESSUNA)
        elif (
            trigger == "attesa_scaduta"
            and fase in ("esci_attesa", "entra_attesa")
            and self.s.rimettere_totale
        ):
            if self.imp.riprova_in_cammino and self.in_cammino(escludi_box=chi):
                self._avvia(ATTESA + chi, self.imp.attesa)
            else:
                self._notifica(
                    p.servizio,
                    self._t("box_non_aperto"),
                    titolo="Box non aperto",
                    dati=self._con_url(
                        {
                            "tag": "box",
                            "push": {"interruption-level": "time-sensitive"},
                            "actions": [
                                {"action": f"BOX_RIARMA_{chi.upper()}", "title": self._t("tasto_inserisci")},
                                {"action": "BOX_IGNORA", "title": self._t("tasto_ignora")},
                            ],
                        }
                    ),
                )
        elif trigger == "luce_lunga" and fase == "esci_attesa":
            if not any(f in ("esci_aperto", "entra_aperto") for f in altre_fasi):
                self._luce(False, self.imp.luce_garage)
            if not self.s.rimettere_totale:
                self._diario(p.nome, f"{cosa} → box mai aperto")
                self._ferma(ATTESA + chi)
                self._fase_box(chi, NESSUNA)
        elif trigger == "risposta_scaduta" and self.s.box_risposta:
            if ha_telefono_r:
                self._ritira(servizio_r, "box")
            self._diario(nome_r, f"{cosa_r} → nessuna risposta, Totale non inserito")
            self.s.box_risposta = False
            self.s.rimettere_totale = False
            self.s.sospeso = False
        elif trigger == "totale" and self.s.box_risposta:
            altri = self.in_cammino()
            if altri:
                self._ferma(RISPOSTA_BOX)
                if ha_telefono_r:
                    self._notifica(
                        servizio_r,
                        self._t("totale_non_inserito", chi=altri[0]["testo"]),
                        titolo="Casa",
                        dati={"tag": "box"},
                    )
                self._diario(nome_r, f"{cosa_r} → Totale lasciato a {altri[0]['nome']}")
                self.s.sospeso = True
                self.s.box_risposta = False
            else:
                self._ferma(RISPOSTA_BOX)
                self._comanda("alarm_arm_away")
                self._conferma = self._dati_conferma()
                if self._antifurto() == TOTALE:
                    self._fine_conferma()
                else:
                    self._avvia(CONFERMA, self.imp.conferma)
                return  # il ricalcolo lo fa _fine_conferma
        elif trigger == "riarma" and fase in ("esci_attesa", "entra_attesa"):
            altri = self.in_cammino(escludi_box=chi)
            if altri:
                self._notifica(
                    p.servizio,
                    self._t("totale_non_inserito", chi=altri[0]["testo"]),
                    titolo="Casa",
                    dati={"tag": "box"},
                )
            else:
                self._ferma(ATTESA + chi)
                self._comanda("alarm_arm_away")
                if fase == "esci_attesa":
                    self._luce(False, self.imp.luce_garage)
                self._notifica(p.servizio, self._t("totale_inserito"), titolo="Casa", dati={"tag": "box"})
                self._diario(p.nome, f"{cosa} → box mai aperto, Totale reinserito")
                self._fase_box(chi, NESSUNA)
                self.s.rimettere_totale = False
                self.s.scenario_all_arrivo = False
                self.s.sospeso = False
        elif trigger == "no" and self.s.box_risposta:
            self._ferma(RISPOSTA_BOX)
            self._diario(nome_r, f"{cosa_r} → Totale non inserito")
            self.s.box_risposta = False
            self.s.rimettere_totale = False
            self.s.sospeso = False
        elif trigger == "nobox" and fase not in ("", NESSUNA) and self._antifurto() == TOTALE:
            self._comanda("alarm_arm_home")
            self.s.rimettere_totale = True
            self._notifica(p.servizio, self._t("no_box_inserito"), titolo="Casa", dati={"tag": "box"})
        self._ricalcola_box()

    def _tutti_chiusi(self) -> bool:
        return all(self.amb.stato(p.box) != "on" for p in self.imp.persone if p.box)

    def _giri_aperti(self, entita: str, fasi: dict[str, str]) -> list[str]:
        """I giri col box aperto, nell'ordine in cui finiscono: prima le uscite, poi le entrate;
        a pari tipo per ultimo il proprietario del box appena chiuso (riceve la domanda)."""
        proprietario = next((p.chiave for p in self.imp.persone if p.box == entita), "")
        ordine = [p.chiave for p in self.imp.persone if p.chiave != proprietario]
        if proprietario:
            ordine.append(proprietario)
        uscite = [k for k in ordine if fasi.get(k) == "esci_aperto"]
        entrate = [k for k in ordine if fasi.get(k) == "entra_aperto"]
        return uscite + entrate

    def _ricalcola_box(self) -> None:
        if self.fase_box() == NESSUNA:
            self.s.rimettere_totale = False
            self.s.scenario_all_arrivo = False
            self.s.box_chiudi = False

    def _dati_conferma(self) -> dict[str, Any]:
        """Di chi è la domanda sul Totale in corso, dalla sua descrizione."""
        dr = self.s.box_descrizione.split(SEP)
        intera = len(dr) == 3
        return {
            "nome_r": dr[0] if intera else "Box",
            "cosa_r": f"{dr[0]}{SEP}{dr[1]} delle {dr[2]}" if intera else "Giro box",
            "servizio_r": self.s.box_notifica,
            "ha_telefono_r": self.s.box_notifica not in ("", "unknown", "unavailable"),
        }

    def _fine_conferma(self) -> None:
        c = self._conferma
        if c is None:
            return
        self._ferma(CONFERMA)
        inserito = self._antifurto() == TOTALE
        if c["ha_telefono_r"]:
            messaggio = self._t("totale_inserito" if inserito else "totale_rifiutato")
            self._notifica(c["servizio_r"], messaggio, titolo="Casa", dati=self._con_url({"tag": "box"}))
        esito = "Totale inserito" if inserito else "la centrale non ha inserito il Totale"
        self._diario(c["nome_r"], f"{c['cosa_r']} → {esito}")
        self.s.box_risposta = False
        self.s.rimettere_totale = False
        self.s.scenario_all_arrivo = False
        self.s.sospeso = False
        self._ricalcola_box()
        self._conferma = None
        while self._coda_box and self._conferma is None:
            trigger, kw = self._coda_box.pop(0)
            self._esegui_box(trigger, **kw)

    # -------------------------------------------------------------- eventi Casa

    def porta_cambiata(self, nuovo: str | None) -> None:
        if nuovo == "on":
            self._evento_casa("aperta")
        elif nuovo == "off":
            self._evento_casa("chiusa")

    def _evento_casa(self, trigger: str) -> None:
        if self.s.casa_fase == NESSUNA:
            return
        self._esegui_casa(trigger)
        self._cambiato()

    def _esegui_casa(self, trigger: str) -> None:
        fase = self.s.casa_fase
        servizio = self.s.casa_notifica
        ha_telefono = servizio not in ("", "unknown", "unavailable")
        d = self.s.casa_descrizione.split(SEP)
        diario_nome = d[0] if len(d) == 3 else "Casa"
        diario_cosa = f"{d[0]}{SEP}{d[1]} delle {d[2]}" if len(d) == 3 else "Giro a piedi"
        sera = self.amb.stato(self.imp.fascia) in ("sera", "notte")

        if trigger == "aperta" and fase == "esci_attesa":
            self._ferma(CASA)
            if ha_telefono:
                self._ritira(servizio, "casa")
            self._apri_cancelletto(servizio)
            self._fase_casa("esci_porta")
        elif trigger == "chiusa" and fase == "esci_porta":
            if self.s.casa_chiudi:
                self._luce(False, self.imp.luce_tavolo)
            self._fase_casa("esci_uscito")
            self._avvia(CASA, self.imp.dopo_porta)
        elif trigger == "scaduto" and fase == "esci_uscito":
            self._fine_totale(
                "casa", diario_nome, servizio, diario_cosa, True, "uscito", self._t("domanda_casa"),
            )
        elif trigger == "aperta" and fase == "entra_attesa":
            self._ferma(CASA)
            if ha_telefono:
                self._ritira(servizio, "casa")
            if self.amb.stato(self.imp.sole) == "below_horizon":
                self._luce(True, self.imp.led_sala)
            self._script(self.imp.script_arrivo, {"casa_vuota": self.s.casa_vuota, "servizio": servizio})
            self.s.casa_chiudi = False
            self.s.casa_vuota = False
            if sera or self.s.sospeso:
                self._fase_casa("entra_dentro")
            else:
                self._diario(diario_nome, f"{diario_cosa} → entrato")
                self._fase_casa(NESSUNA)
        elif trigger == "chiusa" and fase == "entra_dentro":
            self._fine_totale(
                "casa", diario_nome, servizio, diario_cosa, sera, "entrato", self._t("domanda_casa"),
            )
        elif (
            trigger == "scaduto"
            and fase in ("esci_attesa", "entra_attesa")
            and self._antifurto() == DISINSERITO
        ):
            if self.imp.riprova_in_cammino and self.in_cammino(escludi_casa=True):
                self._avvia(CASA, self.imp.attesa)
            elif ha_telefono:
                self._notifica(
                    servizio,
                    self._t("porta_non_aperta"),
                    titolo="Porta non aperta",
                    dati=self._con_url(
                        {
                            "tag": "casa",
                            "push": {"interruption-level": "time-sensitive"},
                            "actions": [
                                {"action": "CASA_RIARMA", "title": self._t("tasto_inserisci")},
                                {"action": "CASA_NO", "title": self._t("tasto_ignora")},
                            ],
                        }
                    ),
                )
        elif trigger == "luce_lunga" and fase == "esci_attesa" and self.s.casa_chiudi:
            self._luce(False, self.imp.luce_tavolo)
        elif trigger == "scaduto" and fase == "risposta":
            if ha_telefono:
                self._ritira(servizio, "casa")
            self._diario(diario_nome, f"{diario_cosa} → nessuna risposta, Totale non inserito")
            self._fase_casa(NESSUNA)
            self.s.casa_chiudi = False
            self.s.casa_vuota = False
            self.s.sospeso = False
        elif trigger == "totale" and fase == "risposta":
            altri = self.in_cammino(escludi_casa=True)
            self._ferma(CASA)
            if altri:
                if ha_telefono:
                    self._notifica(
                        servizio,
                        self._t("totale_non_inserito", chi=altri[0]["testo"]),
                        titolo="Casa",
                        dati={"tag": "casa"},
                    )
                self._diario(diario_nome, f"{diario_cosa} → Totale lasciato a {altri[0]['nome']}")
                self.s.sospeso = True
            else:
                self._comanda("alarm_arm_away")
                if ha_telefono:
                    self._notifica(servizio, self._t("totale_inserito"), titolo="Casa", dati={"tag": "casa"})
                self._diario(diario_nome, f"{diario_cosa} → Totale inserito")
                self.s.sospeso = False
            self._fase_casa(NESSUNA)
            self.s.casa_chiudi = False
            self.s.casa_vuota = False
        elif trigger == "riarma" and fase in ("esci_attesa", "entra_attesa"):
            altri = self.in_cammino(escludi_casa=True)
            if altri:
                if ha_telefono:
                    self._notifica(
                        servizio,
                        self._t("totale_non_inserito", chi=altri[0]["testo"]),
                        titolo="Casa",
                        dati={"tag": "casa"},
                    )
            else:
                self._ferma(CASA)
                self._comanda("alarm_arm_away")
                if fase == "esci_attesa" and self.s.casa_chiudi:
                    self._luce(False, self.imp.luce_tavolo)
                if ha_telefono:
                    self._notifica(servizio, self._t("totale_inserito"), titolo="Casa", dati={"tag": "casa"})
                self._diario(diario_nome, f"{diario_cosa} → porta mai aperta, Totale reinserito")
                self._fase_casa(NESSUNA)
                self.s.casa_chiudi = False
                self.s.casa_vuota = False
                self.s.sospeso = False
        elif trigger == "no" and fase == "risposta":
            self._ferma(CASA)
            self._diario(diario_nome, f"{diario_cosa} → Totale non inserito")
            self._fase_casa(NESSUNA)
            self.s.casa_chiudi = False
            self.s.casa_vuota = False
            self.s.sospeso = False

    # ---------------------------------------------------- risposte e scadenze

    def risposta(self, azione: str) -> None:
        """Un tasto premuto su una notifica (mobile_app_notification_action)."""
        if azione == "BOX_TOTALE":
            self._evento_box("totale")
        elif azione == "BOX_NO":
            self._evento_box("no")
        elif azione.startswith("BOX_RIARMA_") or azione.startswith("BOX_NOBOX_"):
            tipo = "riarma" if azione.startswith("BOX_RIARMA_") else "nobox"
            resto = azione.split("_", 2)[2]
            chiave = next((p.chiave for p in self.imp.persone if p.chiave.upper() == resto), "")
            if chiave:
                self._evento_box(tipo, chiave=chiave)
        elif azione == "CASA_TOTALE":
            self._evento_casa("totale")
        elif azione == "CASA_RIARMA":
            self._evento_casa("riarma")
        elif azione == "CASA_NO":
            self._evento_casa("no")

    def scaduto(self, chiave: str) -> None:
        if chiave not in self.s.scadenze:
            return
        self._ferma(chiave)
        if chiave.startswith(ATTESA):
            self._evento_box("attesa_scaduta", chiave=chiave[len(ATTESA):])
        elif chiave.startswith(LUCE):
            self._evento_box("luce_lunga", chiave=chiave[len(LUCE):])
        elif chiave == RISPOSTA_BOX:
            self._evento_box("risposta_scaduta")
        elif chiave == CASA:
            self._evento_casa("scaduto")
        elif chiave == LUCE_CASA:
            self._evento_casa("luce_lunga")
        elif chiave == CONFERMA:
            self._fine_conferma()
            self._cambiato()

    # ----------------------------------------------------------------- antifurto

    def antifurto_cambiato(self, nuovo: str | None, vecchio: str | None, utente: str | None) -> None:
        """Diario dell'antifurto, e fine dell'attesa della centrale."""
        if (
            vecchio not in (None, "unavailable", "unknown")
            and nuovo != vecchio
            and nuovo in (TOTALE, NO_BOX, DISINSERITO, ALLARME)
            and (nuovo == ALLARME or self._ts() - max(self.s.comando, self._segno()) > self.imp.finestra)
        ):
            self._diario_antifurto(nuovo, utente)
        if nuovo == TOTALE and self._conferma is not None:
            self._fine_conferma()
        self._cambiato()

    def _segno(self) -> float:
        """L'ora dell'ultimo comando all'antifurto dato da altri script, se c'è il segno."""
        if not self.imp.segno:
            return 0.0
        try:
            return float(self.amb.attributo(self.imp.segno, "timestamp") or 0)
        except (TypeError, ValueError):
            return 0.0

    def _diario_antifurto(self, nuovo: str, utente: str | None) -> None:
        p = self.persona_da_utente(utente)
        nome = p.nome if p else ""
        testi = {
            TOTALE: "Totale inserito",
            NO_BOX: "No Box inserito",
            DISINSERITO: "Antifurto disinserito",
            ALLARME: "ALLARME SCATTATO",
        }
        riga = f"{nome or 'Centrale'}{SEP}{testi[nuovo]}"
        if nuovo == TOTALE and (self.fase_box() != NESSUNA or self.s.casa_fase != NESSUNA):
            chiude_box = self.s.box_risposta
            chiude_casa = self.s.casa_fase == "risposta"
            if chiude_box:
                self.box_annulla(None, totale_a_mano=True, chi=nome)
            if chiude_casa:
                self.casa_annulla(None, totale_a_mano=True, chi=nome)
            altri = self.in_cammino()
            for a in altri:
                if a["tipo"] == "box":
                    q = self.persona(a["persona"])
                    testa = f"Totale inserito da {nome}" if nome and nome != a["nome"] else "Totale inserito"
                    dati: dict[str, Any] = {"tag": "box", "push": {"interruption-level": "time-sensitive"}}
                    if self.imp.passa_a_no_box:
                        dati["actions"] = [
                            {"action": f"BOX_NOBOX_{q.chiave.upper()}", "title": self._t("tasto_no_box")},
                            {"action": "BOX_IGNORA", "title": self._t("tasto_ignora")},
                        ]
                    self._notifica(
                        q.servizio,
                        self._t("box_armato", inserito=testa),
                        titolo="Totale inserito",
                        dati=self._con_url(dati),
                    )
                elif self.s.casa_notifica not in ("", "unknown", "unavailable"):
                    self._notifica(
                        self.s.casa_notifica,
                        self._t("giardino_armato"),
                        titolo="Totale inserito",
                        dati=self._con_url(
                            {"tag": "casa", "push": {"interruption-level": "time-sensitive"}}
                        ),
                    )
            altri_non_io = [a for a in altri if a["nome"] != nome]
            if p and altri_non_io:
                a0 = altri_non_io[0]
                self._notifica(
                    p.servizio,
                    self._t("avviso_box" if a0["tipo"] == "box" else "avviso_giardino", chi=a0["testo"]),
                    titolo="Attenzione",
                    dati={"tag": "totale_avviso"},
                )
            if not chiude_box and not chiude_casa:
                self._diario("Diario", riga)
        else:
            self._diario("Diario", riga)

    # ------------------------------------------------------------------- vari

    def fermo(self) -> bool:
        """Nessun giro in corso e nessuna domanda aperta."""
        return self.fase_box() == NESSUNA and self.s.casa_fase == NESSUNA and self._conferma is None

    def azzera(self) -> None:
        """Riporta tutti i giri a riposo, senza toccare la casa."""
        self.s = Stato(box={p.chiave: GiroBox() for p in self.imp.persone}, comando=self.s.comando)
        self._conferma = None
        self._coda_box.clear()
        self._cambiato()

    def carica(self, dati: dict[str, Any]) -> None:
        self.s = Stato.importa(dati, [p.chiave for p in self.imp.persone])
        # Le scene ci sono ancora se si è ricaricata solo l'integrazione
        self.foto_box = self.amb.stato("scene.foto_box") is not None
        self.foto_casa = self.amb.stato("scene.foto_casa") is not None
        # Si aspettava la conferma della centrale: si riprende da lì
        if self.attiva(CONFERMA) and self.s.box_risposta:
            self._conferma = self._dati_conferma()
        else:
            self._ferma(CONFERMA)

    def descrizione_box(self, chiave: str) -> str:
        g = self.s.box[chiave]
        return f"{g.cosa}{SEP}{g.ora}" if g.cosa and g.ora else ""

    def fotografia(self) -> dict[str, Any]:
        """Tutto lo stato dei giri, per il pannello."""
        s = self.s
        persone = []
        for p in self.imp.persone:
            g = s.box[p.chiave]
            persone.append(
                {
                    "chiave": p.chiave,
                    "nome": p.nome,
                    "fase": g.fase,
                    "cosa": g.cosa,
                    "ora": g.ora,
                    "scade": s.scadenze.get(ATTESA + p.chiave),
                    "luce_scade": s.scadenze.get(LUCE + p.chiave),
                    "a_casa": self.amb.stato(p.persona) == "home",
                }
            )
        d = s.box_descrizione.split(SEP)
        cd = s.casa_descrizione.split(SEP)
        return {
            "persone": persone,
            "box": self.fase_box(),
            "domanda_box": {
                "attiva": s.box_risposta,
                "nome": d[0] if len(d) == 3 else "",
                "cosa": d[1] if len(d) == 3 else "",
                "ora": d[2] if len(d) == 3 else "",
                "scade": s.scadenze.get(RISPOSTA_BOX),
                "in_conferma": self._conferma is not None,
            },
            "casa": {
                "fase": s.casa_fase,
                "nome": cd[0] if len(cd) == 3 else "",
                "cosa": cd[1] if len(cd) == 3 else "",
                "ora": cd[2] if len(cd) == 3 else "",
                "scade": s.scadenze.get(CASA),
            },
            "sospeso": s.sospeso,
            "rimettere_totale": s.rimettere_totale,
            "in_cammino": [a["testo"] for a in self.in_cammino()],
            "antifurto": self._antifurto(),
        }
