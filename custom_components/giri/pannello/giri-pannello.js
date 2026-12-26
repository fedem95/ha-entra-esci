/*
 * Admin Panel: stato dei giri, confronto con lo YAML, diario, impostazioni.
 * Componente senza dipendenze: Home Assistant gli passa `hass`, `narrow` e `panel`.
 */

const TEMPI = [
  ["attesa_minuti", "Attesa del box o della porta", "min"],
  ["risposta_minuti", "Validità della domanda sul Totale", "min"],
  ["luce_lunga_minuti", "Luce spenta se non esci", "min"],
  ["dopo_porta_secondi", "Domanda dopo la porta richiusa", "s"],
  ["conferma_secondi", "Attesa della conferma della centrale", "s"],
  ["era_totale_secondi", "Disinserimento recente, per «Annulla e reimposta»", "s"],
  ["finestra_comando_secondi", "Cambi dell'antifurto dei giri, fuori dal diario", "s"],
];

const OPZIONI = [
  ["cedi_domanda", "Chi parte prende la domanda", "Se una domanda sul Totale aspetta risposta e qualcuno parte, la domanda passa a lui."],
  ["riprova_in_cammino", "Rimanda la domanda dei 10 minuti", "Se il box non si apre ma qualcun altro è per strada, la domanda urgente aspetta altri 10 minuti."],
  ["passa_a_no_box", "Tasto «Passa a No Box»", "Quando il Totale viene inserito con qualcuno per strada, la sua notifica urgente ha il tasto per tornare a No Box."],
];

const ANTIFURTO = {
  armed_away: ["Totale", "rosso"],
  armed_home: ["No Box", "blu"],
  disarmed: ["Disinserito", "grigio"],
  triggered: ["ALLARME", "rosso"],
  arming: ["In inserimento", "arancio"],
  pending: ["In attesa", "arancio"],
};

const ESITI = {
  concorde: ["uguale", "verde"],
  solo_giri: ["solo integrazione", "rosso"],
  solo_yaml: ["solo YAML", "rosso"],
  in_attesa: ["in confronto", "grigio"],
  eseguita: ["eseguita", "verde"],
  fallita: ["non riuscita", "rosso"],
};

const esc = (t) =>
  String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const ora = (ts) =>
  ts ? new Date(ts * 1000).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" }) : "";

const oraSecondi = (ts) =>
  new Date(ts * 1000).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

const giorno = (ts) => {
  const d = new Date(ts * 1000);
  const oggi = new Date();
  if (d.toDateString() === oggi.toDateString()) return "oggi";
  const ieri = new Date(oggi.getTime() - 86400000);
  if (d.toDateString() === ieri.toDateString()) return "ieri";
  return d.toLocaleDateString("it-IT", { day: "numeric", month: "short" });
};

function passiBox(fase) {
  const esci = fase.startsWith("esci");
  const nomi = esci ? ["Tasto premuto", "Box aperto", "Box richiuso"] : ["Tasto premuto", "Box aperto, luce accesa", "Box richiuso"];
  const fatti = { esci_attesa: 1, esci_aperto: 2, entra_attesa: 1, entra_aperto: 2 }[fase] ?? 0;
  return nomi.map((n, i) => [n, i < fatti]);
}

function passiCasa(fase, cosa) {
  const esci = fase.startsWith("esci") || (fase === "risposta" && cosa.startsWith("Uscita"));
  if (esci) {
    const fatti = { esci_attesa: 1, esci_porta: 2, esci_uscito: 3, risposta: 3 }[fase] ?? 0;
    return [["Tasto premuto", true], ["Porta aperta, cancelletto sbloccato", fatti > 1], ["Porta richiusa", fatti > 2], ["Domanda sul Totale", false]].map(
      ([n, f], i) => [n, i < fatti || f]
    );
  }
  const fatti = { entra_attesa: 1, entra_dentro: 2, risposta: 3 }[fase] ?? 0;
  return [["Tasto premuto, cancelletto", true], ["Porta aperta", fatti > 1], ["Porta richiusa", fatti > 2], ["Domanda sul Totale", false]];
}

const FRASI_BOX = {
  esci_attesa: "Aspetto che il box si apra",
  esci_aperto: "Box aperto: aspetto che si richiuda",
  entra_attesa: "Aspetto che il box si apra",
  entra_aperto: "Box aperto: aspetto che si richiuda",
};

const FRASI_CASA = {
  esci_attesa: "Aspetto che la porta si apra",
  esci_porta: "Porta aperta: aspetto che si richiuda",
  esci_uscito: "Porta richiusa: fra poco la domanda sul Totale",
  risposta: "Aspetto la risposta sul Totale",
  entra_attesa: "Aspetto che la porta si apra",
  entra_dentro: "Sei entrato: aspetto che la porta si richiuda",
};

const STILE = `
  :host { display: block; min-height: 100%; background: var(--primary-background-color, #f5f5f5);
    color: var(--primary-text-color, #1c1c1c); font-family: var(--paper-font-body1_-_font-family, inherit);
    -webkit-font-smoothing: antialiased; }
  * { box-sizing: border-box; }
  .barra { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 8px;
    height: var(--header-height, 56px); padding: 0 12px; padding-top: env(safe-area-inset-top, 0px);
    background: var(--app-header-background-color, var(--primary-background-color));
    color: var(--app-header-text-color, var(--primary-text-color));
    border-bottom: var(--app-header-border-bottom, 1px solid var(--divider-color, rgba(0,0,0,.12))); }
  .barra .titolo { font-size: 20px; font-weight: 400; flex: 1; }
  .chip { font-size: 12px; font-weight: 600; letter-spacing: .02em; padding: 4px 10px; border-radius: 999px; white-space: nowrap; }
  .chip.oss { background: rgba(255, 152, 0, .16); color: var(--warning-color, #c77700); }
  .chip.att { background: rgba(67, 160, 71, .16); color: var(--success-color, #2e7d32); }
  main { max-width: 1100px; margin: 0 auto; padding: 16px; padding-bottom: calc(32px + env(safe-area-inset-bottom, 0px)); display: grid; gap: 12px; }
  h2 { font-size: 13px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
    color: var(--secondary-text-color, #6b6b6b); margin: 14px 4px 2px; }
  .griglia { display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr)); align-items: start; }
  .carta { background: var(--ha-card-background, var(--card-background-color, #fff)); border-radius: var(--ha-card-border-radius, 16px);
    box-shadow: var(--ha-card-box-shadow, none); border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, rgba(0,0,0,.08)));
    padding: 16px; min-width: 0; }
  .nota-oss { display: flex; gap: 12px; align-items: flex-start; background: rgba(255, 152, 0, .10);
    border-radius: var(--ha-card-border-radius, 16px); padding: 12px 14px; font-size: 14px; line-height: 1.45; }
  .nota-oss ha-icon { color: var(--warning-color, #c77700); flex: none; --mdc-icon-size: 22px; }
  .testa { display: flex; align-items: center; gap: 12px; }
  .avatar { width: 40px; height: 40px; border-radius: 50%; flex: none; display: grid; place-items: center;
    background: var(--secondary-background-color, rgba(0,0,0,.06)); color: var(--secondary-text-color); --mdc-icon-size: 22px; font-weight: 600; }
  .attivo .avatar { background: rgba(33, 150, 243, .16); color: var(--info-color, #1976d2); }
  .nome { font-size: 16px; font-weight: 600; }
  .sotto { font-size: 13px; color: var(--secondary-text-color); margin-top: 1px; }
  .testa .stato { margin-left: auto; font-size: 12px; font-weight: 600; padding: 3px 9px; border-radius: 999px;
    background: var(--secondary-background-color, rgba(0,0,0,.06)); color: var(--secondary-text-color); white-space: nowrap; }
  .attivo .testa .stato { background: rgba(33, 150, 243, .16); color: var(--info-color, #1976d2); }
  .riposo { margin-top: 12px; font-size: 14px; color: var(--secondary-text-color); }
  .cosa { margin-top: 14px; font-size: 15px; font-weight: 500; }
  .frase { font-size: 13px; color: var(--secondary-text-color); margin-top: 2px; }
  .passi { margin: 14px 0 2px; display: grid; gap: 9px; }
  .passo { display: flex; align-items: center; gap: 10px; font-size: 14px; }
  .passo .pallino { width: 20px; height: 20px; border-radius: 50%; flex: none; display: grid; place-items: center;
    font-size: 12px; font-weight: 700; border: 2px solid var(--divider-color, rgba(0,0,0,.2)); color: transparent; }
  .passo.fatto .pallino { background: var(--success-color, #43a047); border-color: var(--success-color, #43a047); color: #fff; }
  .passo.ora { font-weight: 600; }
  .passo.ora .pallino { border-color: var(--info-color, #2196f3); animation: pulsa 1.4s ease-in-out infinite; }
  .passo.poi { color: var(--secondary-text-color); }
  @keyframes pulsa { 0%, 100% { box-shadow: 0 0 0 0 rgba(33,150,243,.45); } 50% { box-shadow: 0 0 0 5px rgba(33,150,243,0); } }
  .attesa { margin-top: 12px; font-size: 13px; color: var(--secondary-text-color); display: flex; gap: 6px; align-items: center; }
  .attesa ha-icon { --mdc-icon-size: 16px; }
  .conto { font-variant-numeric: tabular-nums; font-weight: 600; color: var(--primary-text-color); }
  .azioni { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
  button { font: inherit; font-size: 14px; font-weight: 500; border: none; cursor: pointer; border-radius: 10px;
    padding: 9px 14px; background: var(--secondary-background-color, rgba(0,0,0,.06)); color: var(--primary-text-color); }
  button.primario { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  button.pericolo { background: rgba(219, 68, 55, .14); color: var(--error-color, #db4437); }
  button:disabled { opacity: .45; cursor: default; }
  .righe { display: grid; gap: 0; }
  .riga { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color, rgba(0,0,0,.08)); font-size: 14px; }
  .riga:first-child { border-top: none; padding-top: 2px; }
  .riga .etichetta { flex: 1; min-width: 0; }
  .riga .valore { font-weight: 600; text-align: right; }
  .punto { width: 9px; height: 9px; border-radius: 50%; flex: none; display: inline-block; }
  .verde { background: var(--success-color, #43a047); } .rosso { background: var(--error-color, #db4437); }
  .blu { background: var(--info-color, #2196f3); } .grigio { background: var(--disabled-text-color, #9e9e9e); }
  .arancio { background: var(--warning-color, #ff9800); }
  .numeri { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .numero { background: var(--secondary-background-color, rgba(0,0,0,.04)); border-radius: 12px; padding: 12px; }
  .numero .n { font-size: 30px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.1; }
  .numero .l { font-size: 13px; color: var(--secondary-text-color); margin-top: 2px; }
  .numero.male .n { color: var(--error-color, #db4437); } .numero.bene .n { color: var(--success-color, #2e7d32); }
  .piccolo { font-size: 13px; color: var(--secondary-text-color); margin-top: 10px; line-height: 1.45; }
  .elenco { display: grid; margin-top: 8px; }
  .voce { display: grid; grid-template-columns: auto 1fr; gap: 3px 10px; padding: 9px 0; border-top: 1px solid var(--divider-color, rgba(0,0,0,.08)); font-size: 13px; }
  .voce:first-child { border-top: none; }
  .voce .quando { color: var(--secondary-text-color); font-variant-numeric: tabular-nums; white-space: nowrap; }
  .voce .testo { min-width: 0; overflow-wrap: anywhere; line-height: 1.4; }
  .voce.in-corso .testo { color: var(--secondary-text-color); font-style: italic; }
  .voce .esito { grid-column: 2; display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color); font-size: 12px; }
  .filtri { display: flex; gap: 6px; margin-top: 12px; flex-wrap: wrap; }
  .filtri button { padding: 6px 12px; font-size: 13px; border-radius: 999px; }
  .filtri button.scelto { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .campo { display: flex; align-items: center; gap: 12px; padding: 10px 0; border-top: 1px solid var(--divider-color, rgba(0,0,0,.08)); }
  .campo:first-of-type { border-top: none; }
  .campo .etichetta { flex: 1; min-width: 0; font-size: 14px; }
  .campo .spiega { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; line-height: 1.4; }
  .campo input[type=number] { width: 72px; font: inherit; font-size: 15px; text-align: right; padding: 6px 8px; border-radius: 8px;
    border: 1px solid var(--divider-color, rgba(0,0,0,.2)); background: var(--card-background-color, #fff); color: var(--primary-text-color);
    font-variant-numeric: tabular-nums; }
  .campo input[type=number]:disabled { background: transparent; border-color: transparent; color: var(--secondary-text-color); opacity: 1; }
  .campo .unita { width: 26px; font-size: 13px; color: var(--secondary-text-color); }
  .interruttore { position: relative; width: 42px; height: 24px; flex: none; }
  .interruttore input { opacity: 0; width: 0; height: 0; position: absolute; }
  .interruttore span { position: absolute; inset: 0; border-radius: 999px; background: var(--disabled-text-color, #bdbdbd); transition: background .15s; }
  .interruttore span::after { content: ""; position: absolute; top: 3px; left: 3px; width: 18px; height: 18px; border-radius: 50%; background: #fff; transition: transform .15s; }
  .interruttore input:checked + span { background: var(--primary-color, #03a9f4); }
  .interruttore input:checked + span::after { transform: translateX(18px); }
  .interruttore input:disabled + span { opacity: .5; }
  .sottotitolo { font-size: 14px; font-weight: 600; margin: 16px 0 4px; }
  .sottotitolo:first-child { margin-top: 0; }
  .blocco { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; color: var(--secondary-text-color);
    background: var(--secondary-background-color, rgba(0,0,0,.04)); border-radius: 10px; padding: 10px 12px; margin-bottom: 8px; line-height: 1.45; }
  .blocco ha-icon { --mdc-icon-size: 18px; flex: none; }
  .avviso { margin-top: 10px; font-size: 13px; color: var(--error-color, #db4437); }
  .spunta { display: flex; gap: 8px; align-items: center; font-size: 14px; margin-top: 10px; }
  .vuoto { font-size: 14px; color: var(--secondary-text-color); padding: 4px 0; }
  .caricamento { padding: 48px 16px; text-align: center; color: var(--secondary-text-color); }
`;

class GiriPannello extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._dati = null;
    this._diario = null;
    this._registro = null;
    this._offset = 0;
    this._v = { registro: false, soloDiff: false, azzera: false, azzeraRegistro: false, passa: false, specchio: null, bozze: null, errore: "", messaggio: "" };
    this._firme = {};
    this.shadowRoot.innerHTML = `<style>${STILE}</style>
      <div class="barra"><span id="menu"></span><div class="titolo">Admin Panel</div><span id="chip"></span></div>
      <main>
        <div id="nota"></div>
        <h2>Adesso</h2><div id="adesso" class="griglia"><div class="caricamento">Carico lo stato dei giri…</div></div>
        <h2 id="titolo-confronto">Confronto con lo YAML</h2><div id="confronto"></div>
        <h2>Diario</h2><div id="diario"></div>
        <h2>Impostazioni</h2><div id="impostazioni"></div>
        <h2>Modalità e configurazione</h2><div id="modalita"></div>
        <h2>Manutenzione</h2><div id="manutenzione"></div>
      </main>`;
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("input", (e) => this._input(e));
    this.shadowRoot.addEventListener("change", (e) => this._input(e));
  }

  set hass(hass) {
    const primo = !this._hass;
    this._hass = hass;
    if (this._menu) this._menu.hass = hass;
    if (primo) this._collega();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    if (this._menu) this._menu.narrow = narrow;
  }

  set panel(_panel) {}

  connectedCallback() {
    if (!this._menu && customElements.get("ha-menu-button")) {
      this._menu = document.createElement("ha-menu-button");
      this._menu.hass = this._hass;
      this._menu.narrow = this._narrow;
      this.shadowRoot.getElementById("menu").appendChild(this._menu);
    }
    this._orologio = setInterval(() => this._ticchetta(), 1000);
    this._visibile = () => {
      if (document.visibilityState === "visible") this._caricaDiario();
    };
    document.addEventListener("visibilitychange", this._visibile);
    if (this._hass && !this._iscrizione) this._collega();
  }

  disconnectedCallback() {
    clearInterval(this._orologio);
    clearInterval(this._ricaricaDiario);
    document.removeEventListener("visibilitychange", this._visibile);
    if (this._iscrizione) {
      this._iscrizione.then((annulla) => annulla()).catch(() => {});
      this._iscrizione = null;
    }
  }

  _collega() {
    if (!this.isConnected || this._iscrizione) return;
    this._iscrizione = this._hass.connection.subscribeMessage((d) => this._ricevi(d), { type: "giri/iscriviti" });
    this._iscrizione.catch((err) => {
      this._iscrizione = null;
      this.shadowRoot.getElementById("adesso").innerHTML = `<div class="carta vuoto">Non riesco a leggere i giri: ${esc(err.message || err.code || err)}</div>`;
    });
    clearInterval(this._ricaricaDiario);
    this._ricaricaDiario = setInterval(() => this._caricaDiario(), 60000);
  }

  _ricevi(d) {
    this._offset = d.adesso * 1000 - Date.now();
    this._dati = d;
    this._disegna();
    this._caricaDiario();
    if (this._v.registro) this._caricaRegistro();
  }

  _adesso() {
    return (Date.now() + this._offset) / 1000;
  }

  // ---------------------------------------------------------------- dati

  async _caricaDiario() {
    if (!this._dati?.diario || this._diarioInCorso) return;
    this._diarioInCorso = true;
    try {
      const inizio = new Date(Date.now() - 2 * 86400000).toISOString();
      const righe = await this._hass.callWS({ type: "logbook/get_events", start_time: inizio, entity_ids: [this._dati.diario] });
      this._diario = righe.filter((r) => r.message).slice(-40).reverse();
    } catch (err) {
      this._diario = { errore: err.message || String(err) };
    } finally {
      this._diarioInCorso = false;
    }
    this._sezione("diario", this._htmlDiario());
  }

  async _caricaRegistro() {
    try {
      const r = await this._hass.callWS({ type: "giri/registro", ore: 24 });
      this._registro = r.righe.slice().reverse();
    } catch (err) {
      this._registro = { errore: err.message || String(err) };
    }
    this._sezione("confronto", this._htmlConfronto());
  }

  /** Esito dell'ultimo comando, solo nella sezione da cui è partito. */
  _esito(dove) {
    const v = this._v;
    if ((v.dove || "impostazioni") !== dove) return "";
    if (v.errore) return `<div class="avviso">${esc(v.errore)}</div>`;
    return v.messaggio ? `<div class="piccolo">${esc(v.messaggio)}</div>` : "";
  }

  async _ws(msg, ok, dove = "impostazioni") {
    this._v.dove = dove;
    this._v.errore = "";
    this._v.messaggio = "";
    try {
      await this._hass.callWS(msg);
      this._v.messaggio = ok || "";
    } catch (err) {
      this._v.errore = err.message || String(err);
    }
    this._firme = {};
    this._disegna();
  }

  // ------------------------------------------------------------- disegno

  _sezione(id, html) {
    if (this._firme[id] === html) return;
    this._firme[id] = html;
    this.shadowRoot.getElementById(id).innerHTML = html;
  }

  _disegna() {
    const d = this._dati;
    if (!d) return;
    const chip = this.shadowRoot.getElementById("chip");
    chip.className = `chip ${d.osservazione ? "oss" : "att"}`;
    chip.textContent = d.osservazione ? "Osservazione" : "Attiva";
    this._sezione(
      "nota",
      d.osservazione
        ? `<div class="nota-oss"><ha-icon icon="mdi:eye-outline"></ha-icon><div><b>In osservazione.</b> I giri li fanno ancora gli script YAML: qui vedi cosa farebbe l'integrazione e se coincide con loro. I tasti e le impostazioni sono bloccati.</div></div>`
        : d.yaml_accese?.length
          ? `<div class="avviso"><b>I vecchi giri YAML sono accesi:</b> ${d.yaml_accese.map(esc).join(", ")}. Ogni azione potrebbe farsi due volte: spegnili.</div>`
          : ""
    );
    this.shadowRoot.getElementById("titolo-confronto").textContent = d.osservazione ? "Confronto con lo YAML" : "Azioni sulla casa";
    this._sezione("adesso", this._htmlAdesso());
    this._sezione("confronto", this._htmlConfronto());
    if (!this._modifica()) this._sezione("impostazioni", this._htmlImpostazioni());
    this._sezione("modalita", this._htmlModalita());
    this._sezione("manutenzione", this._htmlManutenzione());
    if (this._diario !== null || !d.diario) this._sezione("diario", this._htmlDiario());
    this._ticchetta();
  }

  _modifica() {
    const attivo = this.shadowRoot.activeElement;
    return attivo && this.shadowRoot.getElementById("impostazioni").contains(attivo);
  }

  _conto(ts, prefisso = "") {
    return ts ? `${prefisso}<span class="conto" data-scade="${ts}">--:--</span>` : "";
  }

  _ticchetta() {
    const adesso = this._adesso();
    this.shadowRoot.querySelectorAll("[data-scade]").forEach((el) => {
      const resto = Math.max(0, Math.round(Number(el.dataset.scade) - adesso));
      const m = Math.floor(resto / 60);
      const s = String(resto % 60).padStart(2, "0");
      el.textContent = `${m}:${s}`;
    });
  }

  _passi(passi) {
    let corrente = false;
    return `<div class="passi">${passi
      .map(([nome, fatto]) => {
        const classe = fatto ? "fatto" : corrente ? "poi" : "ora";
        if (!fatto) corrente = true;
        return `<div class="passo ${classe}"><span class="pallino">${fatto ? "✓" : ""}</span>${esc(nome)}</div>`;
      })
      .join("")}</div>`;
  }

  _htmlAdesso() {
    const d = this._dati;
    const attiva = !d.osservazione;
    const carte = d.persone.map((p) => {
      const inGiro = p.fase !== "nessuna";
      const iniziale = esc(p.nome.slice(0, 1).toUpperCase());
      const stato = !inGiro ? "a riposo" : p.fase.startsWith("esci") ? "esce in macchina" : "rientra in macchina";
      let corpo = `<div class="riposo">Nessun giro in macchina.</div>`;
      if (inGiro) {
        const attesa = p.fase.endsWith("attesa") && p.scade
          ? `<div class="attesa"><ha-icon icon="mdi:timer-outline"></ha-icon><span>${
              d.rimettere_totale ? "Se il box non si apre, fra " : "Attesa del box: "
            }${this._conto(p.scade)}${d.rimettere_totale ? " ti chiedo se rimettere il Totale" : ""}</span></div>`
          : "";
        corpo = `<div class="cosa">${esc(p.cosa)}${p.ora ? ` · ${esc(p.ora)}` : ""}</div>
          <div class="frase">${esc(FRASI_BOX[p.fase] || p.fase)}</div>
          ${this._passi(passiBox(p.fase))}${attesa}
          ${attiva ? `<div class="azioni">
            <button data-azione="annulla" data-tipo="box" data-persona="${esc(p.chiave)}">Annulla</button>
            <button data-azione="annulla" data-tipo="box" data-persona="${esc(p.chiave)}" data-reimposta="1">Annulla e reimposta</button></div>` : ""}`;
      }
      return `<div class="carta giro ${inGiro ? "attivo" : ""}">
        <div class="testa"><div class="avatar">${iniziale}</div>
          <div><div class="nome">${esc(p.nome)}</div><div class="sotto">${p.a_casa ? "a casa" : "fuori casa"}</div></div>
          <div class="stato">${stato}</div></div>${corpo}</div>`;
    });

    const c = d.casa;
    const casaAttiva = c.fase !== "nessuna";
    let corpoCasa = `<div class="riposo">Nessun giro a piedi.</div>`;
    if (casaAttiva) {
      const scade =
        c.fase === "risposta"
          ? `<div class="attesa"><ha-icon icon="mdi:timer-outline"></ha-icon><span>La domanda scade fra ${this._conto(c.scade)}</span></div>`
          : c.fase.endsWith("attesa") && c.scade
            ? `<div class="attesa"><ha-icon icon="mdi:timer-outline"></ha-icon><span>Attesa della porta: ${this._conto(c.scade)}</span></div>`
            : "";
      corpoCasa = `<div class="cosa">${esc(c.cosa)}${c.ora ? ` · ${esc(c.ora)}` : ""}</div>
        <div class="frase">${esc(FRASI_CASA[c.fase] || c.fase)}</div>
        ${this._passi(passiCasa(c.fase, c.cosa))}${scade}
        ${attiva ? `<div class="azioni"><button data-azione="annulla" data-tipo="casa">Annulla</button>
          <button data-azione="annulla" data-tipo="casa" data-reimposta="1">Annulla e reimposta</button></div>` : ""}`;
    }
    carte.push(`<div class="carta giro ${casaAttiva ? "attivo" : ""}">
      <div class="testa"><div class="avatar"><ha-icon icon="mdi:walk"></ha-icon></div>
        <div><div class="nome">A piedi</div><div class="sotto">${casaAttiva && c.nome ? esc(c.nome) : "porta e cancelletto"}</div></div>
        <div class="stato">${casaAttiva ? (c.fase.startsWith("entra") ? "rientra" : c.fase === "risposta" ? "domanda" : "esce") : "a riposo"}</div></div>
      ${corpoCasa}</div>`);

    const [antifurto, colore] = ANTIFURTO[d.antifurto] || [d.antifurto || "sconosciuto", "grigio"];
    const db = d.domanda_box;
    const domanda = db.attiva
      ? `${esc(db.nome)} · ${esc(db.cosa)} delle ${esc(db.ora)}${db.in_conferma ? " · aspetto la conferma della centrale" : `<br><span class="piccolo">scade fra ${this._conto(db.scade)}</span>`}`
      : c.fase === "risposta"
        ? `${esc(c.nome)} · ${esc(c.cosa)} delle ${esc(c.ora)}`
        : "nessuna";
    carte.push(`<div class="carta">
      <div class="testa"><div class="avatar"><ha-icon icon="mdi:shield-home-outline"></ha-icon></div>
        <div><div class="nome">Antifurto e Totale</div><div class="sotto">la domanda va a chi finisce per ultimo</div></div></div>
      <div class="righe" style="margin-top:12px">
        <div class="riga"><span class="etichetta">Antifurto</span><span class="valore"><span class="punto ${colore}"></span> ${esc(antifurto)}</span></div>
        <div class="riga"><span class="etichetta">Domanda sul Totale</span><span class="valore">${domanda}</span></div>
        <div class="riga"><span class="etichetta">Totale in sospeso</span><span class="valore">${d.sospeso ? "sì" : "no"}</span></div>
        <div class="riga"><span class="etichetta">Box da rimettere in Totale</span><span class="valore">${d.rimettere_totale ? "sì" : "no"}</span></div>
        <div class="riga"><span class="etichetta">Per strada</span><span class="valore">${d.in_cammino.length ? d.in_cammino.map(esc).join("<br>") : "nessuno"}</span></div>
      </div></div>`);
    return carte.join("");
  }

  _htmlConfronto() {
    const d = this._dati;
    if (!d) return "";
    const k = d.confronto;
    const differenze = k.solo_giri + k.solo_yaml;
    const ultime = k.ultime.length
      ? `<div class="sottotitolo">Ultime differenze</div><div class="elenco">${k.ultime
          .slice()
          .reverse()
          .map((v) => this._htmlVoce(v.t, v.testo, v.esito))
          .join("")}</div>`
      : "";
    let registro = "";
    if (this._v.registro) {
      const r = this._registro;
      let righe = "";
      if (r === null) righe = `<div class="vuoto">Carico…</div>`;
      else if (r.errore) righe = `<div class="avviso">${esc(r.errore)}</div>`;
      else {
        const scelte = this._v.soloDiff && d.osservazione ? r.filter((v) => v.esito === "solo_giri" || v.esito === "solo_yaml") : r;
        righe = scelte.length
          ? scelte.map((v) => this._htmlVoce(v.t, v.testo, v.esito)).join("")
          : `<div class="vuoto">${this._v.soloDiff ? "Nessuna differenza nelle ultime 24 ore." : "Nessuna azione nelle ultime 24 ore."}</div>`;
      }
      registro = `${d.osservazione ? `<div class="filtri">
          <button data-azione="filtro" data-solo="0" class="${this._v.soloDiff ? "" : "scelto"}">Tutto</button>
          <button data-azione="filtro" data-solo="1" class="${this._v.soloDiff ? "scelto" : ""}">Solo differenze</button></div>` : ""}
        <div class="elenco">${righe}</div>`;
    }
    if (!d.osservazione) {
      return `<div class="carta"><div class="piccolo" style="margin-top:0">Tutto quello che l'integrazione ha comandato: notifiche, diario, antifurto, luci,
        cancelletto. Se un comando non riesce lo trovi segnato in rosso.${
          k.dal && d.vecchi_giri ? `<br>Confronto con i vecchi giri fermo a ${k.concordi} azioni uguali e ${differenze} differenze.` : ""
        }</div>
        <div class="azioni"><button data-azione="registro">${this._v.registro ? "Chiudi il registro" : "Registro delle ultime 24 ore"}</button></div>
        ${registro}</div>`;
    }
    return `<div class="carta">
      <div class="numeri">
        <div class="numero bene"><div class="n">${k.concordi}</div><div class="l">azioni uguali</div></div>
        <div class="numero ${differenze ? "male" : "bene"}"><div class="n">${differenze}</div><div class="l">differenze</div></div>
      </div>
      <div class="piccolo">${k.dal ? `Dal ${giorno(k.dal)} alle ${ora(k.dal)}.` : "Nessuna azione ancora."} Ogni azione sulla casa
        (notifiche, diario, antifurto, luci, cancelletto) viene confrontata con quella dello YAML: uguale entro 30 secondi, altrimenti è una differenza.
        ${k.solo_giri ? `<br>${k.solo_giri} solo dell'integrazione, ${k.solo_yaml} solo dello YAML.` : k.solo_yaml ? `<br>${k.solo_yaml} solo dello YAML.` : ""}</div>
      ${ultime}
      <div class="azioni"><button data-azione="registro">${this._v.registro ? "Chiudi il registro" : "Registro delle ultime 24 ore"}</button></div>
      ${registro}</div>`;
  }

  _htmlVoce(t, testo, esito) {
    const [nome, colore] = ESITI[esito] || [esito, "grigio"];
    return `<div class="voce"><span class="quando">${giorno(t) === "oggi" ? "" : `${giorno(t)} `}${oraSecondi(t)}</span>
      <span class="testo">${esc(testo)}</span>
      <span class="esito"><span class="punto ${colore}"></span>${esc(nome)}</span></div>`;
  }

  // I giri non ancora finiti: la loro riga nel diario arriva solo alla fine.
  _giriInCorso() {
    const d = this._dati;
    if (!d) return [];
    const voci = d.persone
      .filter((p) => p.fase !== "nessuna")
      .map((p) => [p.ora, `${p.nome} · ${p.cosa} delle ${p.ora} → in corso`]);
    const db = d.domanda_box;
    if (db.attiva) voci.push([db.ora, `${db.nome} · ${db.cosa} delle ${db.ora} → box richiuso, aspetta la risposta sul Totale`]);
    const c = d.casa;
    if (c.fase !== "nessuna")
      voci.push([c.ora, `${c.nome} · ${c.cosa} delle ${c.ora} → ${c.fase === "risposta" ? "aspetta la risposta sul Totale" : "in corso"}`]);
    return voci.sort((a, b) => String(b[0]).localeCompare(String(a[0])));
  }

  _htmlDiario() {
    const r = this._dati && !this._dati.diario ? [] : this._diario;
    if (r === null) return `<div class="carta vuoto">Carico…</div>`;
    if (r.errore) return `<div class="carta"><div class="avviso">${esc(r.errore)}</div></div>`;
    const inCorso = this._giriInCorso().map(
      ([quando, testo]) => `<div class="voce in-corso"><span class="quando">${esc(quando)}</span>
          <span class="testo">${esc(testo)}</span></div>`
    );
    if (!r.length && !inCorso.length) return `<div class="carta vuoto">${
        this._dati?.diario ? "Nessuna riga negli ultimi due giorni." : "Nessun diario: scegli un aiutante di testo in Configura → Casa."
      }</div>`;
    return `<div class="carta"><div class="elenco">${inCorso.join("")}${r
      .map(
        (v) => `<div class="voce"><span class="quando">${giorno(v.when) === "oggi" ? "" : `${giorno(v.when)} `}${ora(v.when)}</span>
          <span class="testo">${esc(v.message)}</span></div>`
      )
      .join("")}</div></div>`;
  }

  _htmlImpostazioni() {
    const d = this._dati;
    const bloccato = d.osservazione;
    const salvati = JSON.stringify([d.tempi, d.opzioni]);
    if (this._v.salvati !== salvati) this._v.bozze = null;
    this._v.salvati = salvati;
    const b = this._v.bozze || { tempi: { ...d.tempi }, opzioni: { ...d.opzioni } };
    this._v.bozze = b;
    const cambiate =
      TEMPI.some(([k]) => Number(b.tempi[k]) !== d.tempi[k]) || OPZIONI.some(([k]) => Boolean(b.opzioni[k]) !== d.opzioni[k]);
    const dis = bloccato ? "disabled" : "";
    return `<div class="carta">
      ${bloccato ? `<div class="blocco"><ha-icon icon="mdi:lock-outline"></ha-icon><div>In osservazione tempi e funzioni restano uguali a quelli dello YAML, altrimenti il confronto segnerebbe differenze che non sono errori. Si sbloccano in modalità attiva.</div></div>` : ""}
      <div class="sottotitolo">Tempi</div>
      ${TEMPI.map(
        ([k, nome, unita]) => `<div class="campo"><div class="etichetta">${esc(nome)}</div>
          <input type="number" min="1" max="3600" step="1" inputmode="numeric" data-tempo="${k}" value="${esc(b.tempi[k])}" ${dis}>
          <span class="unita">${unita}</span></div>`
      ).join("")}
      <div class="sottotitolo">Funzioni</div>
      ${OPZIONI.map(
        ([k, nome, spiega]) => `<div class="campo"><div class="etichetta">${esc(nome)}<div class="spiega">${esc(spiega)}</div></div>
          <label class="interruttore"><input type="checkbox" data-opzione="${k}" ${b.opzioni[k] ? "checked" : ""} ${dis}><span></span></label></div>`
      ).join("")}
      ${bloccato ? "" : `<div class="azioni"><button class="primario" data-azione="salva" ${cambiate ? "" : "disabled"}>Salva</button>
        <button data-azione="ripristina" ${cambiate ? "" : "disabled"}>Annulla le modifiche</button></div>
        <div class="piccolo">Salvando, l'integrazione riparte in un attimo: i giri in corso continuano.</div>`}
      ${this._esito("impostazioni")}</div>`;
  }

  _htmlModalita() {
    const d = this._dati;
    const v = this._v;
    const specchio = v.specchio ?? (d.osservazione ? true : d.specchio);
    const fermo = d.box === "nessuna" && d.casa.fase === "nessuna";
    let modo;
    if (v.passa) {
      modo = d.osservazione
        ? `<div class="piccolo">Da adesso i giri li comanda l'integrazione. Le automazioni dei vecchi giri si spengono da sole; si torna indietro da qui, con un tocco.</div>
          ${d.vecchi_giri ? `<label class="spunta"><input type="checkbox" data-azione="specchio" ${specchio ? "checked" : ""}> Tieni aggiornati gli aiutanti dei vecchi giri (le card continuano a funzionare)</label>` : ""}`
        : `<div class="piccolo">I giri tornano agli script YAML, le loro automazioni si riaccendono e l'integrazione guarda soltanto.</div>`;
      modo += `<div class="azioni"><button class="primario" data-azione="passa-conferma">${d.osservazione ? "Sì, attiva" : "Sì, torna in osservazione"}</button>
        <button data-azione="passa-annulla">No</button></div>`;
    } else if (d.osservazione || d.vecchi_giri) {
      modo = `<div class="azioni"><button data-azione="passa" ${fermo ? "" : "disabled"}>${d.osservazione ? "Passa alla modalità attiva…" : "Torna in osservazione…"}</button></div>
        ${fermo ? "" : `<div class="piccolo">C'è un giro in corso: la modalità si cambia quando tutti hanno finito.</div>`}`;
    } else modo = "";
    return `<div class="carta">
      <div class="campo"><div class="etichetta">${d.osservazione ? "Osservazione" : "Attiva"}
        <div class="spiega">${d.osservazione ? "L'integrazione guarda e confronta, senza comandare niente." : "L'integrazione comanda la casa quando premi i tasti."}</div></div></div>
      ${modo}${this._esito("modalita")}
      <div class="campo" style="margin-top:14px"><div class="etichetta">Casa, persone, testi delle notifiche
        <div class="spiega">Si cambiano dalla pagina dell'integrazione, con l'ingranaggio.</div></div>
        <button data-azione="configura">Configura</button></div></div>`;
  }

  _htmlManutenzione() {
    const v = this._v;
    return `<div class="carta">
      <div class="campo"><div class="etichetta">Azzera i giri dell'integrazione
        <div class="spiega">Riporta a riposo i giri che l'integrazione ricorda, senza toccare la casa. Serve se un giro resta appeso${
          this._dati?.osservazione ? " o se l'integrazione si è disallineata dallo YAML" : ""
        }.</div></div></div>
      ${v.azzera
        ? `<label class="spunta"><input type="checkbox" data-azione="azzera-registro" ${v.azzeraRegistro ? "checked" : ""}> Svuota anche il registro del confronto</label>
          <div class="azioni"><button class="pericolo" data-azione="azzera-conferma">Sì, azzera</button><button data-azione="azzera-annulla">No</button></div>`
        : `<div class="azioni"><button class="pericolo" data-azione="azzera">Azzera…</button></div>`}
      ${this._esito("manutenzione")}</div>`;
  }

  // -------------------------------------------------------------- eventi

  _click(e) {
    const el = e.target.closest("[data-azione]");
    if (!el || el.disabled) return;
    const azione = el.dataset.azione;
    if (azione === "registro") {
      this._v.registro = !this._v.registro;
      if (this._v.registro) {
        this._registro = null;
        this._caricaRegistro();
      }
      this._sezione("confronto", this._htmlConfronto());
    } else if (azione === "filtro") {
      this._v.soloDiff = el.dataset.solo === "1";
      this._sezione("confronto", this._htmlConfronto());
    } else if (azione === "annulla") {
      this._ws({ type: "giri/annulla", tipo: el.dataset.tipo, persona: el.dataset.persona || "", reimposta: !!el.dataset.reimposta });
    } else if (azione === "salva") {
      const b = this._v.bozze;
      const tempi = Object.fromEntries(TEMPI.map(([k]) => [k, Math.max(1, Math.round(Number(b.tempi[k]) || 1))]));
      this._v.bozze = null;
      this._ws({ type: "giri/imposta", tempi, opzioni: { ...b.opzioni } }, "Salvato.");
    } else if (azione === "ripristina") {
      this._v.bozze = null;
      this._firme.impostazioni = null;
      this._sezione("impostazioni", this._htmlImpostazioni());
    } else if (azione === "passa" || azione === "passa-annulla") {
      this._v.passa = azione === "passa";
      this._v.specchio = null;
      this._sezione("modalita", this._htmlModalita());
    } else if (azione === "passa-conferma") {
      const d = this._dati;
      const specchio = this._v.specchio ?? (d.osservazione ? d.vecchi_giri : d.specchio);
      this._v.passa = false;
      this._ws({ type: "giri/modalita", modalita: d.osservazione ? "attiva" : "osservazione", specchio }, "Modalità cambiata.", "modalita");
    } else if (azione === "configura") {
      history.pushState(null, "", "/config/integrations/integration/giri");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    } else if (azione === "azzera") {
      this._v.azzera = true;
      this._sezione("manutenzione", this._htmlManutenzione());
    } else if (azione === "azzera-annulla") {
      this._v.azzera = false;
      this._sezione("manutenzione", this._htmlManutenzione());
    } else if (azione === "azzera-conferma") {
      const registro = this._v.azzeraRegistro;
      this._v.azzera = false;
      this._v.azzeraRegistro = false;
      this._ws({ type: "giri/azzera", registro }, "Giri azzerati.", "manutenzione");
    }
  }

  _input(e) {
    const el = e.target;
    if (el.dataset.azione === "azzera-registro") {
      this._v.azzeraRegistro = el.checked;
      return;
    }
    if (el.dataset.azione === "specchio") {
      this._v.specchio = el.checked;
      return;
    }
    const b = this._v.bozze;
    if (!b) return;
    if (el.dataset.tempo) b.tempi[el.dataset.tempo] = el.value;
    else if (el.dataset.opzione) b.opzioni[el.dataset.opzione] = el.checked;
    else return;
    if (e.type === "change") {
      this._firme.impostazioni = null;
      const fuoco = el.dataset.tempo;
      this._sezione("impostazioni", this._htmlImpostazioni());
      if (fuoco) this.shadowRoot.querySelector(`[data-tempo="${fuoco}"]`)?.blur();
    } else {
      const d = this._dati;
      const cambiate =
        TEMPI.some(([k]) => Number(b.tempi[k]) !== d.tempi[k]) || OPZIONI.some(([k]) => Boolean(b.opzioni[k]) !== d.opzioni[k]);
      this.shadowRoot.querySelectorAll('[data-azione="salva"], [data-azione="ripristina"]').forEach((x) => (x.disabled = !cambiate));
    }
  }
}

customElements.define("giri-pannello", GiriPannello);
