# Giri Entra/Esci

Integrazione per Home Assistant che gestisce i «giri» di casa: uscire e rientrare in macchina dal
box, uscire e rientrare a piedi dalla porta, con l'antifurto in mezzo.

- **Box per persona.** Ognuno ha il suo giro: se due persone escono o rientrano insieme, il secondo
  tasto non cancella il primo. Un box che si apre va al giro del suo proprietario se è in attesa,
  altrimenti a quello dell'altra persona (uscire in due con una macchina sola funziona).
- **Il Totale lo propone chi finisce per ultimo.** Chi finisce prima riceve un avviso («Bruno sta
  rientrando in macchina: non rimettere il Totale, la domanda arriverà a Bruno»); se intanto parte un
  altro giro, la domanda passa a lui.
- **Il Totale lo inserisce sempre una persona**, rispondendo alla notifica: l'integrazione chiede e
  basta. Alla risposta aspetta la conferma della centrale prima di dire «Totale inserito».
- **Diario** di ogni giro, una riga con l'esito, sull'entità che scegli.

I testi delle notifiche sono in italiano.

## Modalità

- **Osservazione** (predefinita): l'integrazione non comanda niente. Ascolta gli stessi tasti,
  sensori e risposte di un sistema di giri già esistente (script e automazioni YAML), registra
  quello che *avrebbe* fatto e lo confronta con quello che lo YAML ha fatto davvero. Il sensore
  **Differenze** conta le azioni rimaste spaiate; il servizio `giri.registro` restituisce il
  registro completo. Serve a far girare l'integrazione accanto al vecchio sistema finché i due non
  coincidono.
- **Attiva**: l'integrazione comanda la casa. I tasti della dashboard chiamano `giri.tasto`.

## Installazione

HACS → Integrazioni → menu → *Repository personalizzati* → questo repository, categoria
*Integrazione*. Poi Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Giri Entra/Esci**.

La configurazione chiede, in tre passi:

1. **La casa:** antifurto, porta, cancelletto, luci, script esterni (tapparelle, arrivo, vialetto),
   le entità da fotografare per «Annulla e reimposta», l'entità del diario, la modalità.
2. **Le persone**, una alla volta: persona (con utente collegato), servizio di notifica del telefono,
   sensore del box, GPS del telefono.
3. **Osservazione:** gli script e le automazioni YAML che oggi fanno i giri, se ci sono.

Tempi (10 minuti di attesa, 30 di validità della domanda, ecc.) e modalità si cambiano dalle opzioni.

## Entità

| Entità | Stato | Attributi |
|---|---|---|
| `sensor.giri_box_<persona>` | fase del giro Box di quella persona | `descrizione`, `scade` |
| `sensor.giri_box` | `nessuna` / `in_corso` / `risposta` | `domanda`, `scade`, `totale_in_sospeso`, `in_cammino` |
| `sensor.giri_casa` | fase del giro a piedi | `descrizione`, `scade` |
| `sensor.giri_differenze` | azioni spaiate in osservazione | contatori, ultime differenze |

## Servizi

- `giri.tasto` (solo attiva): `tasto` = `box_esci`, `box_entra`, `box_annulla`, `casa_esci`,
  `casa_entra`, `casa_annulla`, più `chiudi_casa`, `forza`, `reimposta`, `persona`.
- `giri.registro`: il registro del confronto delle ultime `ore`, eventualmente `solo_differenze`.
- `giri.azzera`: riporta i giri a riposo (e, se chiesto, svuota il registro).

## Notifiche e risposte

Le domande usano le azioni `BOX_TOTALE` / `BOX_NO`, `BOX_RIARMA_<PERSONA>`, `BOX_NOBOX_<PERSONA>`,
`CASA_TOTALE` / `CASA_RIARMA` / `CASA_NO` dell'app Companion.

## Test

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python "pytest-homeassistant-custom-component==0.13.367"
.venv/bin/python -m pytest
```
