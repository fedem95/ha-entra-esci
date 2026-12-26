# Guida ad Admin Panel

Come installarlo, configurarlo, adattarlo alla propria casa e passarci da un sistema di script già
esistente. Le persone degli esempi, Anna e Bruno, sono inventate.

1. [Che cosa fa](#1-che-cosa-fa)
2. [Che cosa serve](#2-che-cosa-serve)
3. [Installazione e primo avvio](#3-installazione-e-primo-avvio)
4. [I tasti sulla dashboard](#4-i-tasti-sulla-dashboard)
5. [Come si svolge un giro](#5-come-si-svolge-un-giro)
6. [Cambiare le cose dopo](#6-cambiare-le-cose-dopo)
7. [Il pannello](#7-il-pannello)
8. [Passare da giri fatti in YAML](#8-passare-da-giri-fatti-in-yaml)
9. [Entità e servizi](#9-entità-e-servizi)
10. [Se qualcosa non va](#10-se-qualcosa-non-va)

---

## 1. Che cosa fa

Un «giro» comincia quando premi **Esci** o **Entra** e finisce quando il box o la porta si richiude.
L'integrazione si occupa di quello che c'è in mezzo: toglie l'antifurto dalla zona da cui passi,
accende la luce giusta, apre il cancelletto e alla fine ti chiede se rimettere il Totale.

Tre regole valgono sempre:

- **Il Totale lo decide una persona.** L'integrazione chiede con una notifica. Lo rimette senza
  chiedere solo se premi «Annulla e reimposta», e solo se l'aveva tolto quel giro.
- **La domanda arriva a chi finisce per ultimo.** Se Anna esce mentre Bruno sta rientrando, chi
  finisce prima riceve «Non rimettere il Totale» e la domanda va all'altro.
- **Ognuno ha il suo giro in macchina.** Due persone possono uscire o rientrare insieme senza che un
  tasto cancelli l'altro. Il giro a piedi invece è uno solo per tutta la casa.

Nelle notifiche «Totale» è l'antifurto inserito fuori casa (`armed_away`), «No Box» quello inserito
in casa con il box libero (`armed_home`).

## 2. Che cosa serve

| Cosa | Obbligatoria | A che serve |
|---|---|---|
| Antifurto (`alarm_control_panel`) con `armed_away` e `armed_home` | sì | tutto il resto gli gira intorno |
| Sensore della porta d'ingresso | sì | giri a piedi |
| Almeno una persona **con un utente collegato** | sì | sapere chi preme i tasti |
| App Companion sul telefono di ognuno | sì | domande e risposte |
| Sensore del box di ognuno | per i giri in macchina | sapere quando si apre e si richiude |
| Posizione del telefono | per il cancelletto | al rientro si apre solo se sei vicino |
| Luci, cancelletto, tapparelle, script | no | quello che lasci vuoto non viene usato |

L'antifurto deve accettare i comandi da Home Assistant **senza codice**.

Per collegare un utente a una persona: Impostazioni → Persone → la persona → *Consenti l'accesso*.

## 3. Installazione e primo avvio

1. HACS → menu ⋮ → *Repository personalizzati* → questo repository, categoria *Integrazione*.
2. Scarica **Admin Panel** e riavvia Home Assistant.
3. Impostazioni → Dispositivi e servizi → *Aggiungi integrazione* → **Admin Panel**.

La configurazione è breve:

1. **La casa.** Antifurto e porta; se vuoi, la luce del garage, il diario e la pagina da aprire
   toccando le notifiche.
2. **Una persona.** Persona, notifiche del telefono, sensore del box, posizione.
3. **Quasi fatto.** Un menu da cui aggiungere altre persone e le cose facoltative. Poi scegli come
   cominciare:
   - **Comincia subito**, se non hai già un sistema di giri;
   - **Ho già dei giri YAML: prima confronta**, se ce l'hai: vedi il [capitolo 8](#8-passare-da-giri-fatti-in-yaml).

**Il diario** è un aiutante di testo che resta vuoto: Impostazioni → Dispositivi e servizi →
Aiutanti → *Crea* → *Testo*. Nel suo registro finisce una riga per ogni giro.

## 4. I tasti sulla dashboard

Un tasto è una qualsiasi card che chiama il servizio `giri.tasto`. L'integrazione riconosce chi preme
dall'utente con cui ha fatto l'accesso, quindi gli stessi tasti vanno bene per tutti.

```yaml
type: button
name: Esci in macchina
icon: mdi:car-arrow-right
tap_action:
  action: perform-action
  perform_action: giri.tasto
  data:
    tasto: box_esci
```

| Tasto | Che cosa fa | Dati facoltativi |
|---|---|---|
| `box_esci` | esci in macchina | `chiudi_casa: true` = «Esci e chiudi» |
| `box_entra` | rientri in macchina | |
| `box_annulla` | annulla il giro in macchina | `reimposta: true` = «Annulla e reimposta»; `persona: anna` = solo il suo giro |
| `casa_esci` | esci a piedi | `chiudi_casa: true` |
| `casa_entra` | rientri a piedi | `forza: true` = apri il cancelletto anche se il telefono non risulta a casa |
| `casa_annulla` | annulla il giro a piedi | `reimposta: true` |

In `persona` va il nome che segue `person.` nell'entità: per `person.anna` è `anna`.

I tasti a piedi funzionano **solo ad antifurto disinserito**: con l'antifurto inserito non fanno
niente. Prima si disinserisce, poi si esce o si entra.

## 5. Come si svolge un giro

### In macchina

| Momento | Uscita | Rientro |
|---|---|---|
| Premi il tasto | se c'è il Totale passa a No Box; luce del garage accesa | se c'è il Totale passa a No Box |
| Il box si apre | il giro va avanti | luce del garage accesa; parte lo script del rientro |
| Il box si richiude | luce del garage spenta; domanda sul Totale | domanda sul Totale, se l'antifurto è in No Box |
| Il box non si apre entro 10 minuti | domanda «Il box non si è aperto. Rimetto il Totale?» | la stessa |

- Il giro finisce quando **tutti** i box sono chiusi. Se il box era già aperto quando premi, si parte
  da lì.
- Se si apre il box di un altro, il giro è comunque il tuo: uscire in due con una macchina sola
  funziona.
- Con **«Esci e chiudi»** si abbassano le tapparelle e si spengono le luci scelte. Se la posizione
  delle tapparelle non si conosce non vengono toccate, e ricevi un avviso.
- Dopo un «Inserisci Totale» l'integrazione aspetta la conferma della centrale: «Totale inserito»
  arriva solo se è vero.

### A piedi

| Momento | Uscita | Rientro |
|---|---|---|
| Premi il tasto | il giro comincia | il cancelletto si apre, se sei vicino; faretti accesi se è buio |
| La porta si apre | il cancelletto si apre | luce di benvenuto se è buio; parte lo script del rientro |
| La porta si richiude | dopo 15 secondi, domanda sul Totale | domanda sul Totale, solo di sera e di notte |

### Risposte e casi particolari

- **Nessuna risposta** entro 30 minuti: la domanda sparisce e il Totale **non** viene inserito.
- **Totale inserito a mano** mentre qualcuno è per strada: chi è in giro riceve un avviso, con il tasto
  «Passa a No Box» se è in macchina.
- **Annulla** chiude il giro e basta. **Annulla e reimposta** rimette anche il Totale, se l'aveva
  tolto quel giro. Se non eri ancora uscito riporta anche tapparelle e luci com'erano prima di «Esci e
  chiudi».
- **Riavvio di Home Assistant** a metà giro: il giro riprende da dov'era.

## 6. Cambiare le cose dopo

Impostazioni → Dispositivi e servizi → Admin Panel → ingranaggio. Si apre un menu; ogni pagina si salva
da sola e non tocca le altre. Salvando, l'integrazione si ricarica in un attimo e i giri in corso
continuano.

| Pagina | Che cosa ci trovi |
|---|---|
| **Casa** | antifurto, porta, luce del garage, diario, pagina delle notifiche |
| **Cancelletto, tapparelle e altre luci** | tutto il facoltativo |
| **Persone** | aggiungi, modifica, togli |
| **Tempi e funzioni** | i minuti, i secondi e tre comportamenti da accendere o spegnere |
| **Testi delle notifiche** | tutte le frasi e i nomi dei tasti |
| **Vecchi giri YAML** | gli script e le automazioni da osservare |
| **Modalità** | osservazione o attiva |

**Per non usare più una cosa, svuota il suo campo.**

### Le cose facoltative

| Campo | Note |
|---|---|
| Serratura del cancelletto | si usa il comando «apri» |
| Luce del vialetto, script dei faretti | lo script parte al rientro a piedi, se è buio e la luce è spenta: servono tutti e due |
| Luce di benvenuto | al rientro a piedi, se è buio |
| Luce che resta accesa finché esci | con «Esci e chiudi» a piedi; si spegne alla porta richiusa |
| Sensore «casa chiusa» | acceso = tapparelle già giù. Senza sensore, con «Esci e chiudi» lo script parte sempre |
| Script che chiude le tapparelle | parte con «Esci e chiudi» |
| Script del rientro | riceve `casa_vuota` (nessun altro in casa) e `servizio` (il telefono di chi rientra) |
| Tapparelle da ricordare, luci da spegnere | anche quello che «Annulla e reimposta» rimette a posto |
| Sensore della fascia oraria | se vale `sera` o `notte`, al rientro a piedi arriva la domanda |
| Segno dei comandi di altri script | vedi qui sotto |

**Il segno dei comandi.** Se altri tuoi script comandano l'antifurto, il diario segnerebbe quei cambi
come fatti a mano. Crea un aiutante *Data e/o ora* con data e ora, fallo aggiornare ai tuoi script
subito prima del comando e sceglilo qui: quei cambi non finiscono nel diario.

### I tempi

| Tempo | Valore iniziale | Se lo cambi |
|---|---|---|
| Attesa del box o della porta | 10 minuti | più lungo: la domanda «non si è aperto» arriva più tardi |
| Validità della domanda sul Totale | 30 minuti | dopo, la domanda sparisce senza inserire niente |
| Luce spenta se non esci | 30 minuti | luce rimasta accesa per un giro mai cominciato |
| Domanda dopo la porta richiusa | 15 secondi | tempo per allontanarsi dalla porta |
| Attesa della conferma della centrale | 20 secondi | alzalo se la tua centrale è lenta a inserirsi |
| Disinserimento recente | 180 secondi | entro quanto un disinserimento «fa parte» del giro a piedi |
| Cambi dell'antifurto fuori dal diario | 60 secondi | evita righe doppie dopo un comando dei giri |

### Le funzioni

- **Chi parte prende la domanda rimasta in attesa.** Se Anna non ha ancora risposto e Bruno parte, la
  domanda passa a Bruno.
- **Rimanda la domanda se qualcun altro è per strada.** Il box non si è aperto, ma un altro è in giro:
  la domanda aspetta un altro turno.
- **Tasto «Passa a No Box».** Compare quando il Totale viene inserito con qualcuno in macchina.

### I testi

Ogni campo contiene la frase attuale. Riscrivila come vuoi, oppure svuotala per tornare
all'originale.

In alcune frasi c'è una parola fra parentesi quadre, che viene sostituita quando la notifica parte:

| Parola | Diventa | Dove si può usare |
|---|---|---|
| `[chi]` | «Anna sta uscendo in macchina» | Parte anche un'altra persona; Totale chiesto con qualcuno in giro; Inserisci il Totale e un altro è in macchina, o a piedi |
| `[inserito]` | «Totale inserito da Anna» | Totale inserito mentre sei per strada |

Se usi una parola dove non è prevista, la pagina te lo dice e non salva. I titoli delle notifiche
(«Casa», «Box», «Attenzione»…) sono fissi, tranne quello di chi finisce per primo.

### Le persone

- **Modifica** cambia nome, telefono, box e posizione. Il nome è quello che compare nelle notifiche e
  nel diario.
- **Togli** elimina anche il sensore di quella persona. Non si può fare a giro aperto e l'ultima
  persona non si può togliere.

## 7. Il pannello

**Admin Panel** compare nel menu laterale, solo per gli amministratori. Dall'alto:

- **Adesso**: i giri in corso, le domande aperte, quanto manca; da qui si può annullare un giro.
- **Azioni sulla casa** (in osservazione, **Confronto con lo YAML**): il registro di quello che
  l'integrazione ha comandato. Un comando non riuscito è segnato in rosso.
- **Diario** degli ultimi due giorni.
- **Impostazioni**: tempi e funzioni, gli stessi della pagina di configurazione.
- **Modalità e configurazione**: il cambio di modalità e il collegamento alla pagina Configura.
- **Manutenzione**: «Azzera» riporta i giri a riposo senza toccare la casa.

## 8. Passare da giri fatti in YAML

Se i giri li fanno già script e automazioni, si può provare l'integrazione accanto a loro e passare
solo quando i risultati coincidono. Il ritorno è un tocco.

### Fase 1: osservazione

Al primo avvio scegli **Ho già dei giri YAML** e indica i sei script dei tasti e le automazioni che
portano avanti i giri. L'integrazione ascolta gli stessi tasti, sensori e risposte, e registra quello
che *avrebbe* fatto. Non comanda niente.

Ogni sua azione viene cercata fra quelle dello YAML entro 30 secondi: se non c'è, è una **differenza**.
Nel pannello le vedi una per una. In questa fase:

- tieni tempi e testi uguali a quelli dello YAML, altrimenti le differenze non sono errori veri;
- lascia passare almeno un paio di settimane, con giri di tutti i tipi e di tutte le persone.

### Fase 2: preparare i sei script

Aggiungi questo **primo passo** a ognuno dei sei script. In osservazione non fa niente; in modalità
attiva passa il tasto all'integrazione e ferma lo script. Così i tasti della dashboard restano quelli
di prima.

```yaml
- alias: "Admin Panel attivo: il tasto passa all'integrazione"
  if:
    - condition: state
      entity_id: sensor.giri_differenze
      attribute: modalita
      state: attiva
  then:
    - action: giri.tasto
      data:
        tasto: box_esci
        chiudi_casa: "{{ chiudi_casa | default(false) }}"
    - stop: Gestito da Admin Panel
```

Cambiano solo il tasto e i suoi dati:

| Script | `tasto` | Altri dati |
|---|---|---|
| Esci in macchina | `box_esci` | `chiudi_casa` |
| Entra in macchina | `box_entra` | nessuno |
| Annulla in macchina | `box_annulla` | `persona` (con `default('')`), `reimposta` |
| Esci a piedi | `casa_esci` | `chiudi_casa` |
| Entra a piedi | `casa_entra` | `forza` |
| Annulla a piedi | `casa_annulla` | `reimposta` |

Se un'automazione chiama gli script Annulla per dire «Totale inserito a mano», passa anche
`totale_a_mano`: l'integrazione lo riconosce e non annulla il giro.

### Fase 3: lo specchio, se le card leggono gli aiutanti

In modalità attiva gli script non scrivono più i loro aiutanti, e le card che li leggono resterebbero
ferme. **Tieni aggiornati gli aiutanti dei vecchi giri** li fa scrivere all'integrazione, così le card
non vanno toccate.

I nomi sono fissi; al posto di `anna` va il nome dopo `person.`. Quelli che non hai vengono saltati.

| Aiutante | Contenuto |
|---|---|
| `input_select.box_fase_anna` | `nessuna`, `esci_attesa`, `esci_aperto`, `entra_attesa`, `entra_aperto` |
| `input_text.box_descrizione_anna` | «Uscita in macchina · 08:31» |
| `timer.box_anna` | attesa dell'apertura |
| `input_select.box_fase` | `nessuna`, `in_corso`, `risposta` |
| `input_text.box_descrizione` | «Anna · Uscita in macchina · 08:31» |
| `timer.box` | validità della domanda |
| `input_select.casa_fase` | `nessuna`, `esci_attesa`, `esci_porta`, `esci_uscito`, `risposta`, `entra_attesa`, `entra_dentro` |
| `input_text.casa_descrizione` | «Anna · Uscita a piedi · 10:53» |
| `timer.casa` | attesa della porta o validità della domanda |
| `input_boolean.box_rimettere_totale`, `box_chiudi`, `casa_chiudi`, `casa_era_totale`, `totale_in_sospeso` | gli appunti del giro |

### Fase 4: il passaggio

1. Fai un backup di Home Assistant.
2. Nel pannello, **Passa alla modalità attiva…**, lascia la spunta sugli aiutanti e conferma. Le
   automazioni dei vecchi giri si spengono da sole.
3. Fai un'uscita e un rientro veri, guardando il pannello.

Il passaggio viene rifiutato se c'è un giro in corso o una domanda aperta. Se le automazioni non si
spengono, la modalità non cambia.

**Per tornare indietro:** stesso punto del pannello, **Torna in osservazione…**. Le automazioni si
riaccendono e gli script riprendono a lavorare come prima.

### Fase 5: fare pulizia

Dopo qualche settimana tranquilla si può semplificare, un pezzo alla volta:

1. sposta le card sui sensori dell'integrazione ([capitolo 9](#9-entità-e-servizi));
2. fai chiamare `giri.tasto` direttamente ai tasti;
3. svuota la pagina **Vecchi giri YAML**;
4. spegni lo specchio e cancella script, automazioni e aiutanti vecchi.

Dopo il punto 3 l'integrazione non può più riaccendere le vecchie automazioni: fallo quando sei sicuro
di non voler tornare indietro.

## 9. Entità e servizi

| Entità | Stato | Attributi |
|---|---|---|
| `sensor.giri_box_<persona>` | fase del giro in macchina di quella persona | `descrizione`, `scade` |
| `sensor.giri_box` | `nessuna`, `in_corso`, `risposta` | `domanda`, `scade`, `totale_in_sospeso`, `in_cammino` |
| `sensor.giri_casa` | fase del giro a piedi | `descrizione`, `scade` |
| `sensor.giri_differenze` | differenze trovate in osservazione | `modalita`, contatori, ultime differenze |

| Servizio | Che cosa fa |
|---|---|
| `giri.tasto` | preme un tasto ([capitolo 4](#4-i-tasti-sulla-dashboard)); solo in modalità attiva |
| `giri.registro` | restituisce le azioni delle ultime `ore`, volendo `solo_differenze` |
| `giri.azzera` | riporta i giri a riposo; con `registro: true` svuota anche il registro |

Esempio: un'automazione che non chiude le tapparelle se qualcuno è per strada.

```yaml
conditions:
  - condition: state
    entity_id: sensor.giri_box
    state: nessuna
  - condition: state
    entity_id: sensor.giri_casa
    state: nessuna
```

## 10. Se qualcosa non va

| Che cosa succede | Perché | Che cosa fare |
|---|---|---|
| Premo un tasto a piedi e non succede niente | l'antifurto è inserito | disinserisci, poi premi |
| «Giri è in osservazione» | la modalità attiva non è accesa | [capitolo 8](#8-passare-da-giri-fatti-in-yaml), fase 4 |
| Nel diario: «premuto da un utente che non è…» | chi ha premuto non è fra le persone configurate, o la persona non ha un utente | collega l'utente, o aggiungi la persona |
| «Questa persona non ha un utente collegato» | come sopra | Impostazioni → Persone → *Consenti l'accesso* |
| «Cancelletto non aperto» | il telefono non risulta ancora a casa, o manca la sua posizione | riprova davanti al cancelletto, usa `forza` o scegli la posizione nella pagina Persone |
| «La centrale non ha inserito il Totale» | un box o una porta è aperto, o la centrale è lenta | controlla gli ingressi; se era solo lenta, alza l'attesa della conferma |
| Avviso «I vecchi giri YAML sono accesi» | sei in modalità attiva ma una vecchia automazione è accesa | spegnila, o torna in osservazione |
| Una riga «non riuscita» nel registro | quel comando ha dato errore; gli altri sono stati eseguiti | il motivo è in Impostazioni → Sistema → Registri |
| Le card restano ferme in modalità attiva | lo specchio è spento, o gli aiutanti hanno altri nomi | Configura → Modalità; confronta i nomi con la fase 3 |
| Un giro resta appeso | un sensore non ha segnalato la chiusura | nel pannello, Annulla oppure Azzera |

**Se l'integrazione non si avvia** mentre sei in modalità attiva, gli script preparati nella fase 2
tornano da soli alla vecchia strada, ma le automazioni che portano avanti il giro sono spente: puoi
uscire e rientrare, ma nessuno ti chiederà del Totale. Rimettilo a mano, oppure riaccendi le
automazioni.

**Per segnalare un problema** allega la diagnostica (Dispositivi e servizi → Admin Panel → ⋮ → *Scarica
diagnostica*). Contiene i nomi delle persone e gli orari dei giri: toglili prima di pubblicarla.
