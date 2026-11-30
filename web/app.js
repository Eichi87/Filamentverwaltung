"use strict";
/* Filamentverwaltung – Oberfläche. Kein Framework, keine externen Dateien. */

// ---------------------------------------------------------------- Brücke zur App
let _bereit = null;
function bruecke() {
  if (_bereit) return _bereit;
  _bereit = new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api) return resolve("pywebview");
    let fertig = false;
    window.addEventListener("pywebviewready", () => { if (!fertig) { fertig = true; resolve("pywebview"); } });
    setTimeout(() => { if (!fertig) { fertig = true; resolve(location.protocol.startsWith("http") ? "http" : "keine"); } }, 1500);
  });
  return _bereit;
}
async function api(name, ...args) {
  const art = await bruecke();
  let r;
  if (art === "pywebview") {
    r = await window.pywebview.api[name](...args);
  } else if (art === "http") {
    const antwort = await fetch("/api/" + name, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) });
    r = await antwort.json();
  } else {
    throw new Error("Keine Verbindung zur App – bitte über die Verknüpfung „Filamentverwaltung“ starten.");
  }
  if (!r || !r.ok) throw new Error((r && r.fehler) || "Unbekannter Fehler");
  return r.daten;
}
async function versuch(fn, erfolg) {
  try {
    const x = await fn();
    if (erfolg) hinweis(erfolg);
    return x;
  } catch (e) {
    hinweis(e.message, true);
    throw e;
  }
}

// ---------------------------------------------------------------- Hilfen
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function zahl(x, stellen = 0) {
  if (x === null || x === undefined || x === "" || isNaN(x)) return "–";
  return Number(x).toLocaleString("de-DE", { minimumFractionDigits: stellen, maximumFractionDigits: stellen });
}
function gramm(g) {
  if (g === null || g === undefined || isNaN(g)) return "–";
  const a = Math.abs(g);
  if (a >= 1000) return zahl(g / 1000, 1) + " kg";
  if (a >= 10) return zahl(g, 0) + " g";
  return zahl(g, 1) + " g";
}
function euro(x) { return x ? Number(x).toLocaleString("de-DE", { style: "currency", currency: "EUR" }) : "–"; }
function datum(s, mitZeit = true) {
  if (!s) return "–";
  const [d, t] = s.split(" ");
  const [y, m, tag] = d.split("-");
  return `${tag}.${m}.${y}` + (mitZeit && t ? " " + t.slice(0, 5) : "");
}
function zuZahl(s) {
  let w = String(s).trim().replace(/\s|g$/gi, "");
  w = /^-?\d{1,3}(\.\d{3})+(,\d+)?$/.test(w) ? w.replace(/\./g, "").replace(",", ".") : w.replace(",", ".");
  return parseFloat(w);
}
function roh(x) { return x === null || x === undefined || x === "" ? "" : String(Math.round(Number(x) * 10) / 10).replace(".", ","); }
function punkt(farbe, gross = false, titel = "") {
  return `<span class="punkt${gross ? " gross" : ""}" style="background:${esc(farbe || "#888")}" title="${esc(titel || farbe || "")}"></span>`;
}
function rgbWerte(hex) {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(hex || "");
  return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [128, 128, 128];
}
function rgbText(hex) { return rgbWerte(hex).join(", "); }
function profilBasis(p) { return (p || "").split(" @")[0].trim(); }
function bereich(a, b, einheit = "") {
  if (a == null && b == null) return "–";
  if (a == null || b == null || a === b) return zahl(a ?? b) + einheit;
  return zahl(a) + "–" + zahl(b) + einheit;
}
function spulenName(s) {
  return [s.hersteller, s.material, s.farbname].filter(Boolean).join(" ") || "Spule";
}
function spulenOption(s, gewaehlt) {
  return `<option value="${s.id}" ${gewaehlt ? "selected" : ""}>#${s.nummer} · ${esc(spulenName(s))} ${s.farbname ? "" : esc(s.farbcode)} · ${gramm(s.rest)}${s.slot ? " · " + s.slot : ""}</option>`;
}
function restBalken(s, schwelle = 150) {
  const max = s.nenngewicht || 1000;
  const p = Math.max(0, Math.min(100, (s.rest / max) * 100));
  return `<div class="balken-zeile"><div class="balken ${s.rest < schwelle ? "warn" : ""}"><span style="width:${p}%"></span></div><span>${gramm(s.rest)}</span></div>`;
}
const KAT_FARBEN = { "Bauteil": "var(--k-bauteil)", "Support": "var(--k-support)", "Prime Tower": "var(--k-tower)", "Purge": "var(--k-purge)", "Sonstiges": "var(--k-sonst)" };
function stapel(auf) {
  if (!auf) return "";
  const summe = Object.values(auf).reduce((a, b) => a + b, 0);
  if (!summe) return "";
  return `<div class="stapel" title="${Object.entries(auf).filter(([, v]) => v > 0).map(([k, v]) => `${k}: ${gramm(v)}`).join(" · ")}">` +
    Object.entries(auf).filter(([, v]) => v > 0).map(([k, v]) => `<span style="width:${(v / summe) * 100}%;background:${KAT_FARBEN[k]}"></span>`).join("") + "</div>";
}
function legende() {
  return `<div class="legende">${Object.entries(KAT_FARBEN).map(([k, f]) => `<span><i style="background:${f}"></i>${k}</span>`).join("")}</div>`;
}
function aufteilungSumme(daten) {
  const s = {};
  for (const f of (daten?.filamente || [])) for (const [k, v] of Object.entries(f.aufteilung || {})) s[k] = (s[k] || 0) + v;
  return Object.keys(s).length ? s : null;
}
function hinweis(text, fehler = false) {
  const el = document.createElement("div");
  el.className = "hinweis" + (fehler ? " fehler" : "");
  el.textContent = text;
  $("#hinweise").appendChild(el);
  setTimeout(() => el.remove(), fehler ? 6000 : 3000);
}
function statusMarke(st) {
  const t = { neu: ["Neu", "akzent"], angebrochen: ["Angebrochen", ""], leer: ["Leer", "warn"],
    offen: ["Offen", "akzent"], gedruckt: ["Gedruckt", "ok"], abgebrochen: ["Abgebrochen", "warn"],
    nicht_gedruckt: ["Nicht gedruckt", ""], ersetzt: ["Ersetzt", ""], manuell: ["Manuell", ""] }[st] || [st, ""];
  return `<span class="marke-status ${t[1]}">${t[0]}</span>`;
}
const QUELLEN = { slicer: "Bambu Studio", import: "Datei-Import" };

// ---------------------------------------------------------------- Dialoge
function dialog(html, { breit = false } = {}) {
  const ebene = $("#dialog-ebene");
  ebene.innerHTML = `<div class="dialog${breit ? " breit" : ""}" role="dialog" aria-modal="true">${html}</div>`;
  ebene.hidden = false;
  const el = $(".dialog", ebene);
  const erstes = $("input, select, button.primaer", el);
  if (erstes) setTimeout(() => erstes.focus(), 30);
  return el;
}
function dialogZu() { const e = $("#dialog-ebene"); e.hidden = true; e.innerHTML = ""; }
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#dialog-ebene").hidden) dialogZu(); });
function frage(text, { ja = "OK", nein = "Abbrechen", gefahr = false } = {}) {
  return new Promise((resolve) => {
    const el = dialog(`<p>${text}</p><div class="dialog-fuss"><button data-x="nein">${esc(nein)}</button><button class="${gefahr ? "gefahr" : "primaer"}" data-x="ja">${esc(ja)}</button></div>`);
    el.addEventListener("click", (e) => {
      const x = e.target.dataset.x;
      if (x) { dialogZu(); resolve(x === "ja"); }
    });
  });
}

// ---------------------------------------------------------------- Navigation
const SEITEN = {};
let aktuelleSeite = null;
async function navigiere() {
  const [seite, param] = (location.hash.slice(1) || "uebersicht").split("/");
  aktuelleSeite = seite;
  $$(".seitenleiste a").forEach((a) => a.classList.toggle("aktiv", a.dataset.seite === seite || (seite === "spule" && a.dataset.seite === "bestand")));
  const fn = SEITEN[seite] || SEITEN.uebersicht;
  try {
    await fn($("#inhalt"), param);
  } catch (e) {
    $("#inhalt").innerHTML = `<div class="meldung fehler">${esc(e.message)}</div>`;
  }
  aktualisiereZaehler();
}
async function neuLaden() { await navigiere(); }
window.addEventListener("hashchange", navigiere);
async function aktualisiereZaehler() {
  try {
    const k = await api("kandidaten");
    const n = k.aktuell.length;
    const el = $("#nav-offen");
    el.hidden = !n; el.textContent = n;
  } catch (e) { /* still */ }
}

// ---------------------------------------------------------------- Übersicht
SEITEN.uebersicht = async (el) => {
  const [u, einst] = await Promise.all([api("uebersicht"), api("einstellungen")]);
  const schwelle = zuZahl(einst.warnschwelle_g);
  const leerspulen = u.leerspulen.reduce((a, t) => a + t.anzahl, 0);
  el.innerHTML = `
    <div class="kopf"><h1>Übersicht</h1><button id="ue-manuell">Verbrauch eintragen</button></div>
    <div class="raster raster-slots">${u.slots.map((s) => slotKachel(s, schwelle)).join("")}</div>
    <h2>Offene Drucke</h2>
    <div class="karte">${u.kandidaten.length ? u.kandidaten.map(kandidatZeile).join("") : `<div class="leer-hinweis">Keine offenen Drucke.</div>`}
      ${u.kandidaten_alt ? `<div class="leise klein abstand">${u.kandidaten_alt} ältere Kandidat(en) unter „Drucke“ → „Vermutlich nicht gedruckt“.</div>` : ""}
    </div>
    <h2>Hinweise</h2>
    <div>${u.warnungen.length ? u.warnungen.map((w) => `<div class="meldung warn"><a href="#spule/${w.spule_id}" style="color:inherit">${esc(w.text)}</a></div>`).join("") : `<div class="meldung ok">Alle Spulen über ${gramm(schwelle)}.</div>`}</div>
    <h2>Bestand</h2>
    <div class="raster raster-kpi">
      <div class="karte kpi"><div class="wert">${u.spulen_anzahl}</div><div class="label">Spulen im Bestand</div></div>
      <div class="karte kpi"><div class="wert">${gramm(u.bestand_g)}</div><div class="label">Filament insgesamt</div></div>
      <div class="karte kpi"><div class="wert">${leerspulen}</div><div class="label">Leerspulen</div></div>
    </div>`;
  $("#ue-manuell").onclick = () => { location.hash = "#drucke/manuell"; };
  bindeSlots(el);
  bindeKandidaten(el);
};

function slotKachel(sl, schwelle) {
  const name = sl.schluessel === "EXT" ? "Externer Halter" : "AMS " + sl.schluessel;
  const s = sl.spule;
  if (!s) {
    return `<div class="karte slot"><div class="slot-kopf"><span>${name}</span></div>
      <div class="slot-leer">leer</div>
      <div class="slot-aktionen"><button class="klein" data-slot-waehlen="${sl.schluessel}">Spule einlegen</button></div></div>`;
  }
  return `<div class="karte slot"><div class="slot-kopf"><span>${name}</span><span>#${s.nummer}</span></div>
    <div class="slot-name">${punkt(s.farbcode, true)}<span><a href="#spule/${s.id}" style="color:inherit;text-decoration:none">${esc(spulenName(s))}</a><br><span class="leise klein">${s.profilname ? "AMS: " + esc(profilBasis(s.profilname)) + "<br>" : ""}RGB ${rgbText(s.farbcode)}</span></span></div>
    ${restBalken(s, schwelle)}
    <div class="slot-aktionen"><button class="klein" data-slot-waehlen="${sl.schluessel}">Wechseln</button><button class="klein" data-slot-leeren="${sl.schluessel}">Herausnehmen</button></div></div>`;
}
function bindeSlots(el) {
  $$("[data-slot-waehlen]", el).forEach((b) => b.onclick = () => slotDialog(b.dataset.slotWaehlen));
  $$("[data-slot-leeren]", el).forEach((b) => b.onclick = async () => {
    await versuch(() => api("slot_setzen", b.dataset.slotLeeren, null), "Slot geleert");
    neuLaden();
  });
}
async function slotDialog(slot, vorauswahl) {
  const sp = await api("spulen");
  const name = slot === "EXT" ? "externen Halter" : "AMS-Slot " + slot;
  const el = dialog(`<h2>Spule in ${name} legen</h2>
    ${sp.length ? `<label class="feld">Spule<select id="sd-spule">${sp.map((s) => spulenOption(s, s.id === vorauswahl)).join("")}</select></label>` : `<div class="meldung info">Noch keine Spulen angelegt – erst unter „Filamente“ Spulen anlegen.</div>`}
    <p class="leise klein">Liegt die Spule schon in einem anderen Slot, wird sie dort herausgenommen.</p>
    <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok" ${sp.length ? "" : "disabled"}>Einlegen</button></div>`);
  $("[data-x=ab]", el).onclick = dialogZu;
  $("[data-x=ok]", el).onclick = async () => {
    await versuch(() => api("slot_setzen", slot, parseInt($("#sd-spule", el).value)), "Spule eingelegt");
    dialogZu(); neuLaden();
  };
}

// ---------------------------------------------------------------- Kandidaten
function kandidatZeile(k) {
  const d = k.daten;
  const ohne = k.zuordnung.filter((z) => !z.vorschlag).length;
  return `<div class="kandidat" data-kandidat="${k.id}">
    <div class="info">
      <div><strong>${datum(k.aktualisiert)}</strong> · ${gramm(k.gramm_gesamt)} · ${d.layer_gesamt} Layer${k.datei ? ` · <span class="leise">${esc(k.datei)}</span>` : ""}</div>
      <div class="punkte">${d.filamente.map((f) => punkt(f.farbe, false, `${(f.profil || "").split(" @")[0]} ${f.farbe} – ${gramm(f.gramm)}`)).join("")}
        ${ohne ? `<span class="marke-status warn">${ohne} ohne Spule</span>` : ""}</div>
    </div>
    <div class="aktionen">
      <button class="primaer" data-k-gedruckt="${k.id}" ${ohne ? 'data-pruefen="1"' : ""}>Gedruckt</button>
      <button data-k-abbruch="${k.id}">Abgebrochen…</button>
      <button data-k-nicht="${k.id}">Nicht gedruckt</button>
      <button class="klein" data-k-details="${k.id}">Details</button>
    </div></div>`;
}
function bindeKandidaten(el, nachher = neuLaden) {
  $$("[data-k-gedruckt]", el).forEach((b) => b.onclick = async () => {
    const id = parseInt(b.dataset.kGedruckt);
    if (b.dataset.pruefen) return bestaetigenDialog(id, "gedruckt", nachher);
    await versuch(() => api("druck_bestaetigen", id, "gedruckt", {}, null), "Verbrauch gebucht");
    nachher();
  });
  $$("[data-k-abbruch]", el).forEach((b) => b.onclick = () => bestaetigenDialog(parseInt(b.dataset.kAbbruch), "abgebrochen", nachher));
  $$("[data-k-details]", el).forEach((b) => b.onclick = () => bestaetigenDialog(parseInt(b.dataset.kDetails), "gedruckt", nachher));
  $$("[data-k-nicht]", el).forEach((b) => b.onclick = async () => {
    await versuch(() => api("druck_bestaetigen", parseInt(b.dataset.kNicht), "nicht_gedruckt", {}, null), "Als nicht gedruckt markiert");
    nachher();
  });
}

async function bestaetigenDialog(id, ergebnis, nachher = neuLaden) {
  const [k, sp] = await Promise.all([api("kandidaten"), api("spulen")]);
  const kand = [...k.aktuell, ...k.alt].find((x) => x.id === id);
  if (!kand) { hinweis("Druck nicht mehr offen", true); return nachher(); }
  const d = kand.daten;
  const zu = Object.fromEntries(kand.zuordnung.map((z) => [z.index, z]));
  const zeilen = d.filamente.map((f) => {
    const z = zu[f.index];
    const passende = sp.filter((s) => z.passende_ids.includes(s.id));
    const andere = sp.filter((s) => !z.passende_ids.includes(s.id));
    return `<div class="zuordnung">
      ${punkt(f.farbe)}
      <div><strong>${esc((f.profil || f.typ).split(" @")[0])}</strong><br><span class="leise klein">${esc(f.hersteller)} · ${esc(f.filament_id)} · ${esc(f.farbe)}</span></div>
      <div class="zahl" data-g-index="${f.index}">${gramm(f.gramm)}</div>
      <select data-zuordnung="${f.index}">
        ${passende.length ? `<optgroup label="Passend">${passende.map((s) => spulenOption(s, s.id === z.vorschlag)).join("")}</optgroup>` : ""}
        ${andere.length ? `<optgroup label="Andere Spulen">${andere.map((s) => spulenOption(s, s.id === z.vorschlag)).join("")}</optgroup>` : ""}
        <option value="" ${z.vorschlag ? "" : "selected"}>– nicht buchen –</option>
      </select>
      <div>${z.bekannt ? "" : `<button class="klein" data-neu-filament="${f.index}" title="Legt das Filament mit den Werten aus Bambu Studio an und dazu eine volle Spule (1 kg)">Filament + Spule anlegen</button>`}</div>
    </div>`;
  }).join("");
  const el = dialog(`<h2>Druck vom ${datum(kand.aktualisiert)}</h2>
    <div class="leise">${esc(kand.datei || "")} · ${d.layer_gesamt} Layer · ${gramm(d.gramm_gesamt)} · ${euro(d.kosten_gesamt)}</div>
    ${(d.ams_abgleich || []).length ? `<div class="leise klein abstand">AMS-Abgleich beim Slicen:</div>` : ""}${(d.ams_abgleich || []).map((m) => `<div class="meldung ${m.art === "ok" ? "ok" : "warn"} klein">${esc(m.text)}</div>`).join("")}
    <h3 class="abstand">Ergebnis</h3>
    <div class="zeile">
      <label><input type="radio" name="erg" value="gedruckt" ${ergebnis === "gedruckt" ? "checked" : ""}> Gedruckt</label>
      <label><input type="radio" name="erg" value="abgebrochen" ${ergebnis === "abgebrochen" ? "checked" : ""}> Abgebrochen bei Layer</label>
      <input id="bd-layer" class="zahl" type="number" min="0" max="${d.layer_gesamt}" placeholder="Layer"> <span class="leise">von ${d.layer_gesamt}</span>
      <label><input type="radio" name="erg" value="nicht_gedruckt"> Nicht gedruckt</label>
    </div>
    <h3 class="abstand">Spulen</h3>
    ${zeilen}
    <h3 class="abstand">Aufteilung</h3>${stapel(aufteilungSumme(d))}${legende()}
    <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Buchen</button></div>`, { breit: true });
  const layerFeld = $("#bd-layer", el);
  const aktualisiere = () => {
    const erg = $("input[name=erg]:checked", el).value;
    const L = parseInt(layerFeld.value);
    for (const f of d.filamente) {
      let g = f.gramm;
      if (erg === "abgebrochen") g = isNaN(L) ? NaN : f.gramm * f.layeranteile[Math.max(0, Math.min(L, f.layeranteile.length - 1))];
      if (erg === "nicht_gedruckt") g = 0;
      $(`[data-g-index="${f.index}"]`, el).textContent = gramm(g);
    }
    $("[data-x=ok]", el).textContent = erg === "nicht_gedruckt" ? "Als nicht gedruckt markieren" : "Buchen";
  };
  $$("input[name=erg]", el).forEach((r) => r.onchange = () => { if (r.value === "abgebrochen") layerFeld.focus(); aktualisiere(); });
  layerFeld.oninput = () => { $("input[value=abgebrochen]", el).checked = true; aktualisiere(); };
  aktualisiere();
  if (ergebnis === "abgebrochen") setTimeout(() => layerFeld.focus(), 50);
  $$("[data-neu-filament]", el).forEach((b) => b.onclick = async () => {
    const fid = await versuch(() => api("filament_aus_druck", id, parseInt(b.dataset.neuFilament)));
    await versuch(() => api("spule_anlegen", fid, 1, "Spule", "", "", 0, null, null), "Filament und Spule angelegt");
    bestaetigenDialog(id, $("input[name=erg]:checked", el).value, nachher);
  });
  $("[data-x=ab]", el).onclick = dialogZu;
  $("[data-x=ok]", el).onclick = async () => {
    const erg = $("input[name=erg]:checked", el).value;
    const zuordnung = {};
    $$("[data-zuordnung]", el).forEach((s) => { zuordnung[s.dataset.zuordnung] = s.value ? parseInt(s.value) : null; });
    const layer = erg === "abgebrochen" ? layerFeld.value : null;
    await versuch(() => api("druck_bestaetigen", id, erg, zuordnung, layer), erg === "nicht_gedruckt" ? "Als nicht gedruckt markiert" : "Verbrauch gebucht");
    dialogZu(); nachher();
  };
}

async function startDialog() {
  let k;
  try { k = await api("kandidaten"); } catch (e) { return; }
  if (!k.aktuell.length) return;
  const el = dialog(`<h2>${k.aktuell.length === 1 ? "1 offener Druck" : k.aktuell.length + " offene Drucke"}</h2>
    <p class="leise">Seit dem letzten Öffnen wurde geslicet. Was ist daraus geworden?</p>
    <div id="sd-liste">${k.aktuell.map(kandidatZeile).join("")}</div>
    <div class="dialog-fuss"><button data-x="spaeter" class="links">Später</button><button class="primaer gross" data-x="alle">Alle als gedruckt</button></div>`, { breit: true });
  const nachher = async () => {
    const k2 = await api("kandidaten");
    if (!k2.aktuell.length) { dialogZu(); return neuLaden(); }
    if ($("#dialog-ebene").hidden) return startDialog();
    $("#sd-liste").innerHTML = k2.aktuell.map(kandidatZeile).join("");
    bindeKandidaten(el, nachher);
  };
  bindeKandidaten(el, nachher);
  $("[data-x=spaeter]", el).onclick = () => { dialogZu(); neuLaden(); };
  $("[data-x=alle]", el).onclick = async () => {
    const k2 = await api("kandidaten");
    const pruefen = k2.aktuell.filter((x) => x.zuordnung.some((z) => !z.vorschlag));
    if (pruefen.length && !(await frage(`${pruefen.length} Druck(e) enthalten Filamente ohne passende Spule. Diese Filamente werden nicht gebucht. Trotzdem fortfahren?`, { ja: "Fortfahren" }))) return startDialog();
    await versuch(() => api("alle_gedruckt", k2.aktuell.map((x) => x.id)), "Alle Drucke gebucht");
    dialogZu(); neuLaden();
  };
}

// ---------------------------------------------------------------- Drucke
let druckReiter = "offen";
SEITEN.drucke = async (el, param) => {
  if (param) druckReiter = param;
  const reiter = [["offen", "Offen"], ["alt", "Vermutlich nicht gedruckt"], ["import", "Datei importieren"], ["manuell", "Verbrauch eintragen"], ["historie", "Historie"]];
  el.innerHTML = `<div class="kopf"><h1>Drucke</h1></div>
    <div class="reiter">${reiter.map(([k, t]) => `<button data-reiter="${k}" class="${k === druckReiter ? "aktiv" : ""}">${t}</button>`).join("")}</div>
    <div id="dr-inhalt"></div>`;
  $$("[data-reiter]", el).forEach((b) => b.onclick = () => { location.hash = "#drucke/" + b.dataset.reiter; });
  const c = $("#dr-inhalt", el);
  if (druckReiter === "offen" || druckReiter === "alt") {
    const k = await api("kandidaten");
    const liste = druckReiter === "offen" ? k.aktuell : k.alt;
    c.innerHTML = `<div class="karte">${liste.length ? liste.map(kandidatZeile).join("") : `<div class="leer-hinweis">${druckReiter === "offen" ? "Keine offenen Drucke." : "Keine alten Kandidaten."}</div>`}</div>
      ${druckReiter === "alt" ? `<p class="leise klein">Kandidaten, die länger als die eingestellte Zeit offen sind. Sie werden nicht automatisch gelöscht.</p>` : ""}`;
    bindeKandidaten(c);
  } else if (druckReiter === "import") {
    await importAnsicht(c);
  } else if (druckReiter === "manuell") {
    await manuellAnsicht(c);
  } else {
    await historieAnsicht(c);
  }
};

async function importAnsicht(c) {
  const art = await bruecke();
  c.innerHTML = `<div class="karte">
    <p>Für Drucke, die nicht über das Post-Processing-Skript erfasst wurden – zum Beispiel eine MakerWorld-Datei, die du vom Handy gedruckt hast. Unterstützt werden <strong>.gcode</strong> und geslicte <strong>.gcode.3mf</strong>.</p>
    <div class="zeile">
      ${art === "pywebview" ? `<button class="primaer" id="im-waehlen">Datei auswählen…</button>` : ""}
      <input id="im-pfad" placeholder="oder Pfad zur Datei einfügen" style="flex:1;min-width:280px">
      <button id="im-los">Importieren</button>
    </div>
    <div id="im-ergebnis" class="abstand"></div></div>`;
  const importiere = async (pfad, platte = null) => {
    if (!pfad) return;
    const r = await versuch(() => api("datei_importieren", pfad, platte));
    const erg = $("#im-ergebnis", c);
    if (r.platten) {
      erg.innerHTML = `<div class="zeile"><span>Die Datei enthält mehrere Platten:</span><select id="im-platte">${r.platten.map((p) => `<option>${esc(p)}</option>`).join("")}</select><button class="primaer" id="im-platte-los">Diese Platte importieren</button></div>`;
      $("#im-platte-los", c).onclick = () => importiere(pfad, $("#im-platte", c).value);
      return;
    }
    hinweis(r.kandidat.neu ? "Druck importiert" : "Diesen Druck gab es schon – aktualisiert");
    erg.innerHTML = `<div class="meldung ok">Importiert: ${gramm(r.daten.gramm_gesamt)}, ${r.daten.layer_gesamt} Layer.${r.kandidat.ersetzt.length ? " Älterer gleicher Kandidat wurde ersetzt." : ""}</div>`;
    bestaetigenDialog(r.kandidat.id, "gedruckt", () => { location.hash = "#drucke/historie"; neuLaden(); });
  };
  if ($("#im-waehlen", c)) $("#im-waehlen", c).onclick = async () => {
    const pfad = await versuch(() => api("datei_waehlen", "gcode"));
    if (pfad) { $("#im-pfad", c).value = pfad; importiere(pfad); }
  };
  $("#im-los", c).onclick = () => importiere($("#im-pfad", c).value.trim().replace(/^"|"$/g, ""));
}

async function manuellAnsicht(c) {
  const sp = await api("spulen");
  if (!sp.length) { c.innerHTML = `<div class="karte leer-hinweis">Noch keine Spulen angelegt.</div>`; return; }
  const heute = new Date().toISOString().slice(0, 10);
  c.innerHTML = `<div class="karte">
    <p class="leise">Für Drucke aus anderer Quelle (Bambu Handy, SD-Karte, anderer Slicer). Meter werden über Dichte und Durchmesser des Filaments in Gramm umgerechnet.</p>
    <div id="mv-posten"></div>
    <button class="klein" id="mv-plus">+ weitere Spule</button>
    <div class="formular abstand">
      <label class="feld">Quelle<select id="mv-quelle"><option>Bambu Handy</option><option>SD-Karte</option><option>Anderer Slicer</option><option>Sonstiges</option></select></label>
      <label class="feld">Datum<input id="mv-datum" type="date" value="${heute}"></label>
      <label class="feld" style="grid-column: span 2">Notiz<input id="mv-notiz" placeholder="optional"></label>
    </div>
    <div class="zeile ende abstand"><span class="leise" id="mv-summe"></span><button class="primaer" id="mv-speichern">Verbrauch buchen</button></div></div>`;
  const slotSpulen = sp.filter((s) => s.slot);
  const vorgabe = (slotSpulen[0] || sp[0]).id;
  const neuerPosten = () => {
    const div = document.createElement("div");
    div.className = "posten";
    div.innerHTML = `<select data-p="spule">${sp.map((s) => spulenOption(s, s.id === vorgabe)).join("")}</select>
      <input data-p="menge" class="zahl" inputmode="decimal" placeholder="Menge">
      <select data-p="einheit"><option value="g">g</option><option value="m">m</option></select>
      <span class="vorschau" data-p="vorschau"></span>
      <button class="klein" data-p="weg" title="Entfernen">✕</button>`;
    $("#mv-posten", c).appendChild(div);
    const vorschau = async () => {
      const m = zuZahl($("[data-p=menge]", div).value);
      const v = $("[data-p=vorschau]", div);
      if (isNaN(m) || m <= 0) { v.textContent = ""; div.dataset.g = ""; return summe(); }
      if ($("[data-p=einheit]", div).value === "g") { v.textContent = ""; div.dataset.g = m; return summe(); }
      try {
        const g = await api("meter_vorschau", parseInt($("[data-p=spule]", div).value), m);
        v.textContent = "≈ " + gramm(g); div.dataset.g = g;
      } catch (e) { v.textContent = e.message; }
      summe();
    };
    $$("[data-p=menge], [data-p=einheit], [data-p=spule]", div).forEach((x) => x.oninput = vorschau);
    $("[data-p=weg]", div).onclick = () => { if ($$(".posten", c).length > 1) { div.remove(); summe(); } };
  };
  const summe = () => {
    const s = $$(".posten", c).reduce((a, p) => a + (parseFloat(p.dataset.g) || 0), 0);
    $("#mv-summe", c).textContent = s ? "Summe " + gramm(s) : "";
  };
  neuerPosten();
  $("#mv-plus", c).onclick = neuerPosten;
  $("#mv-speichern", c).onclick = async () => {
    const posten = $$(".posten", c).map((p) => ({ spule_id: parseInt($("[data-p=spule]", p).value), menge: $("[data-p=menge]", p).value, einheit: $("[data-p=einheit]", p).value }));
    const r = await versuch(() => api("verbrauch_manuell", posten, $("#mv-quelle", c).value, $("#mv-datum", c).value, $("#mv-notiz", c).value));
    hinweis(`${gramm(r.gesamt)} gebucht`);
    location.hash = "#drucke/historie";
  };
}

async function historieAnsicht(c) {
  const h = await api("historie");
  if (!h.length) { c.innerHTML = `<div class="karte leer-hinweis">Noch keine erledigten Drucke.</div>`; return; }
  c.innerHTML = `${legende()}<div class="karte tabelle-karte"><table>
    <thead><tr><th>Datum</th><th>Quelle</th><th>Status</th><th>Filamente</th><th class="zahl">Gramm</th><th>Aufteilung</th><th class="zahl">Kosten</th></tr></thead>
    <tbody>${h.map((d) => {
      const gebucht = d.buchungen.length
        ? d.buchungen.map((b) => `<span title="Spule #${b.nummer}">${punkt(b.farbcode)} ${gramm(-b.gramm)}</span>`).join(" &nbsp;")
        : (d.daten?.filamente || []).map((f) => `${punkt(f.farbe)} ${gramm(f.gramm)}`).join(" &nbsp;");
      const summeG = d.buchungen.length ? -d.buchungen.reduce((a, b) => a + b.gramm, 0) : (d.status === "nicht_gedruckt" || d.status === "ersetzt" ? 0 : d.gramm_gesamt);
      const kosten = d.buchungen.length && d.gramm_gesamt ? d.kosten_gesamt * (summeG / d.gramm_gesamt) : (d.status === "manuell" ? d.kosten_gesamt : 0);
      return `<tr><td>${datum(d.bestaetigt || d.aktualisiert)}</td><td>${esc(QUELLEN[d.quelle] || d.quelle)}${d.datei ? `<br><span class="leise klein">${esc(d.datei)}</span>` : ""}${d.notiz ? `<br><span class="leise klein">${esc(d.notiz)}</span>` : ""}</td>
        <td>${statusMarke(d.status)}${d.abbruch_layer !== null && d.abbruch_layer !== undefined ? `<br><span class="leise klein">bei Layer ${d.abbruch_layer}/${d.layer_gesamt}</span>` : ""}</td>
        <td>${gebucht}</td><td class="zahl">${gramm(summeG)}</td><td>${d.status === "gedruckt" || d.status === "abgebrochen" ? stapel(aufteilungSumme(d.daten)) : ""}</td><td class="zahl">${euro(kosten)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}

// ---------------------------------------------------------------- Bestand
const bestandFilter = { suche: "", material: "", hersteller: "", lagerort: "", status: "", leer: false, archiv: false, sort: "nummer", ab: false };
SEITEN.bestand = async (el) => {
  const [sp, einst] = await Promise.all([api("spulen", bestandFilter.leer, bestandFilter.archiv), api("einstellungen")]);
  const schwelle = zuZahl(einst.warnschwelle_g);
  const werte = (k) => [...new Set(sp.map((s) => s[k]).filter(Boolean))].sort((a, b) => a.localeCompare(b, "de"));
  const auswahl = (k, label) => `<select data-f="${k}"><option value="">${label}: alle</option>${werte(k).map((v) => `<option ${bestandFilter[k] === v ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
  el.innerHTML = `<div class="kopf"><h1>Bestand</h1><div class="zeile"><button id="be-import">Tabelle importieren</button><button class="primaer" id="be-neu">Spulen anlegen</button></div></div>
    <div class="filter">
      <input data-f="suche" placeholder="Suchen (Nr., Name, Farbe, Ort)" value="${esc(bestandFilter.suche)}" style="min-width:240px">
      ${auswahl("material", "Material")}${auswahl("hersteller", "Hersteller")}${auswahl("lagerort", "Lagerort")}
      <select data-f="status"><option value="">Status: alle</option>${["neu", "angebrochen", "leer"].map((s) => `<option value="${s}" ${bestandFilter.status === s ? "selected" : ""}>${s[0].toUpperCase() + s.slice(1)}</option>`).join("")}</select>
      <label class="zeile klein"><input type="checkbox" data-f="leer" ${bestandFilter.leer ? "checked" : ""}> leere anzeigen</label>
      <label class="zeile klein"><input type="checkbox" data-f="archiv" ${bestandFilter.archiv ? "checked" : ""}> archivierte</label>
    </div>
    <div class="karte tabelle-karte"><table><thead><tr>
      ${[["nummer", "Nr."], ["farbcode", ""], ["hersteller", "Hersteller"], ["material", "Material"], ["farbname", "Farbe"], ["art", "Art"], ["status", "Status"], ["lagerort", "Lagerort"], ["slot", "Slot"], ["rest", "Rest"]]
        .map(([k, t]) => `<th class="sortierbar" data-sort="${k}">${t}${bestandFilter.sort === k ? (bestandFilter.ab ? " ↓" : " ↑") : ""}</th>`).join("")}
    </tr></thead><tbody id="be-zeilen"></tbody></table></div>
    <p class="leise klein" id="be-anzahl"></p>`;
  const zeichne = () => {
    const q = bestandFilter.suche.toLowerCase();
    let liste = sp.filter((s) =>
      (!bestandFilter.material || s.material === bestandFilter.material) &&
      (!bestandFilter.hersteller || s.hersteller === bestandFilter.hersteller) &&
      (!bestandFilter.lagerort || s.lagerort === bestandFilter.lagerort) &&
      (!bestandFilter.status || s.status === bestandFilter.status) &&
      (!q || [s.nummer, s.hersteller, s.material, s.farbname, s.farbcode, s.lagerort, s.profilname].join(" ").toLowerCase().includes(q)));
    const k = bestandFilter.sort;
    liste.sort((a, b) => {
      const x = a[k] ?? "", y = b[k] ?? "";
      const r = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "de", { numeric: true });
      return bestandFilter.ab ? -r : r;
    });
    $("#be-zeilen", el).innerHTML = liste.length ? liste.map((s) => `<tr class="klickbar" data-spule="${s.id}">
      <td>#${s.nummer}</td><td>${punkt(s.farbcode, false, s.farbcode)}</td><td>${esc(s.hersteller)}</td><td>${esc(s.material)}</td><td>${esc(s.farbname || s.farbcode)}</td>
      <td>${esc(s.art)}${s.leerspulentyp_name ? `<br><span class="leise klein">${s.art === "Refill" ? "auf " : ""}${esc(s.leerspulentyp_name)}</span>` : ""}</td><td>${statusMarke(s.status)}${s.archiviert ? ' <span class="marke-status">archiviert</span>' : ""}</td>
      <td>${esc(s.lagerort)}</td><td>${s.slot || ""}</td><td style="min-width:150px">${restBalken(s, schwelle)}</td></tr>`).join("")
      : `<tr><td colspan="10" class="leer-hinweis">${sp.length ? "Keine Spule passt zum Filter." : "Noch keine Spulen. Lege zuerst unter „Filamente“ ein Filament an."}</td></tr>`;
    $("#be-anzahl", el).textContent = `${liste.length} von ${sp.length} Spulen · zusammen ${gramm(liste.reduce((a, s) => a + Math.max(0, s.rest), 0))}`;
    $$("[data-spule]", el).forEach((tr) => tr.onclick = () => { location.hash = "#spule/" + tr.dataset.spule; });
  };
  $$("[data-f]", el).forEach((x) => {
    x.oninput = x.onchange = () => {
      const k = x.dataset.f;
      bestandFilter[k] = x.type === "checkbox" ? x.checked : x.value;
      if (k === "leer" || k === "archiv") return neuLaden();
      zeichne();
    };
  });
  $$("[data-sort]", el).forEach((th) => th.onclick = () => {
    if (bestandFilter.sort === th.dataset.sort) bestandFilter.ab = !bestandFilter.ab; else { bestandFilter.sort = th.dataset.sort; bestandFilter.ab = false; }
    neuLaden();
  });
  $("#be-neu", el).onclick = () => spulenAnlegenDialog();
  $("#be-import", el).onclick = () => importDialog();
  zeichne();
};

// ---------------------------------------------------------------- Spule (Detail)
SEITEN.spule = async (el, id) => {
  const [s, typen, einst] = await Promise.all([api("spule", parseInt(id)), api("leerspulentypen"), api("einstellungen")]);
  const schwelle = zuZahl(einst.warnschwelle_g);
  const BTYP = { start: "Startbestand", druck: "Druck", manuell: "Manueller Verbrauch", wiegen: "Wiegen", korrektur: "Korrektur" };
  el.innerHTML = `<a class="zurueck" href="#bestand">← Bestand</a>
    <div class="detail-kopf abstand">${punkt(s.farbcode, true)}<div><div class="titel">#${s.nummer} · ${esc(spulenName(s))}</div>
      <div class="leise">${esc(s.farbcode)} · RGB ${rgbText(s.farbcode)} · AMS-Profil: ${esc(profilBasis(s.profilname) || "nicht hinterlegt")} ${statusMarke(s.status)} ${s.archiviert ? '<span class="marke-status">archiviert</span>' : ""}</div></div></div>
    <div class="raster raster-kpi">
      <div class="karte kpi"><div class="wert">${gramm(s.rest)}</div><div class="label">Restgewicht (berechnet)</div><div class="abstand">${restBalken(s, schwelle)}</div></div>
      <div class="karte kpi klickbar" id="sp-tara-karte" title="Gewichte dieser Rolle eintragen"><div class="wert">${s.tara_quelle === "unbekannt" ? "?" : (s.tara_geschaetzt ? "≈ " : "") + zahl(s.tara) + " g"}</div>
        <div class="label">Leergewicht${s.leerspulentyp_name ? " (" + esc(s.leerspulentyp_name) + ")" : s.art === "Refill" ? " (Refill ohne Spule)" : ""}</div>
        <div class="klein leise">${esc(s.tara_quelle)}</div></div>
      <div class="karte kpi"><div class="wert">${s.slot ? (s.slot === "EXT" ? "Extern" : s.slot) : "–"}</div><div class="label">AMS-Slot</div></div>
      <div class="karte kpi"><div class="wert">${esc(s.lagerort || "–")}</div><div class="label">Lagerort</div></div>
    </div>
    <div class="karte abstand"><h3>Druckparameter</h3>
      <div class="raster raster-kpi">
        <div><div class="leise klein">Düse</div><strong>${bereich(s.duese_min, s.duese_max, " °C")}</strong></div>
        <div><div class="leise klein">Bett</div><strong>${bereich(s.bett_min, s.bett_max, " °C")}</strong></div>
        <div><div class="leise klein">Trocknen</div><strong>${s.trocknen_temp ? zahl(s.trocknen_temp) + " °C" + (s.trocknen_h ? ", " + zahl(s.trocknen_h) + " h" : "") : "–"}</strong></div>
        <div><div class="leise klein">AMS-Slot einstellen</div><strong>${esc(profilBasis(s.profilname) || "–")}</strong><div class="klein">RGB ${rgbText(s.farbcode)}</div></div>
      </div>${s.druck_hinweis ? `<p class="klein" style="margin-bottom:0">${esc(s.druck_hinweis)}</p>` : ""}</div>
    <div class="aktionsleiste">
      ${s.status !== "leer" ? `<button class="primaer" id="sp-wiegen">Wiegen</button>` : ""}
      <button id="sp-tara" title="Vollgewicht beim Auspacken, Gewicht leer, Papprolle – alles optional">Gewichte</button>
      ${s.status !== "leer" && !s.archiviert ? `<button id="sp-slot">${s.slot ? "Anderen Slot" : "In AMS-Slot legen"}</button>` : ""}
      ${s.slot ? `<button id="sp-raus">Herausnehmen</button>` : ""}
      ${s.art === "Refill" && !s.leerspulentyp_id && s.status !== "leer" ? `<button id="sp-refill">Auf Leerspule setzen</button>` : ""}
      ${s.art === "Refill" && s.leerspulentyp_id ? `<button id="sp-abnehmen">Von Leerspule abnehmen</button>` : ""}
      <button id="sp-korrektur">Korrektur</button>
      <button id="sp-bearbeiten">Bearbeiten</button>
      ${s.status !== "leer" ? `<button id="sp-leer">Als leer markieren</button>` : ""}
      <button class="gefahr" id="sp-entfernen">Entfernen</button>
    </div>
    <h2>Buchungen</h2>
    <div class="karte tabelle-karte"><table><thead><tr><th>Datum</th><th>Art</th><th class="zahl">Menge</th><th>Details</th><th></th></tr></thead><tbody>
      ${s.buchungen.map((b) => `<tr${b.storniert ? ' class="storniert"' : ""}><td>${datum(b.datum)}</td><td>${BTYP[b.typ] || b.typ}${b.storniert ? ' <span class="marke-status">storniert</span>' : ""}</td>
        <td class="zahl">${b.storniert ? "–" : (b.wirkung > 0 ? "+" : "") + gramm(b.wirkung)}</td>
        <td class="leise">${b.typ === "wiegen" && b.brutto != null ? `Brutto ${zahl(b.brutto)} g − Leergewicht ${zahl(b.tara_jetzt ?? 0)} g = ${zahl(b.netto ?? b.brutto)} g, berechnet war ${gramm(b.berechnet)}` : esc(b.notiz)}${b.quelle && b.typ !== "druck" ? " · " + esc(b.quelle) : ""}</td>
        <td>${(b.typ === "wiegen" || b.typ === "korrektur") && b.notiz !== "Als leer markiert" && s.status !== "leer"
          ? `<button class="klein" data-storno="${b.id}" data-zurueck="${b.storniert ? 1 : 0}">${b.storniert ? "Wiederherstellen" : "Stornieren"}</button>` : ""}</td></tr>`).join("")}
    </tbody></table></div>
    <p class="leise klein">Wiegungen rechnen immer mit dem aktuellen Leergewicht. Wird das Leergewicht genauer, stimmen auch alte Wiegungen automatisch.</p>`;
  const neu = () => SEITEN.spule(el, id);
  const k = (sel, fn) => { const b = $(sel, el); if (b) b.onclick = fn; };
  k("#sp-wiegen", () => {
    const d = dialog(`<h2>Spule #${s.nummer} wiegen</h2>
      <p class="leise">Rolle mit Filament wiegen. Abgezogen wird das Leergewicht von ${zahl(s.tara)} g (${esc(s.tara_quelle)}).${s.tara_geschaetzt ? " Ist es nur geschätzt, macht das nichts: Wird es später genauer, rechnet die App diese Wiegung automatisch neu." : ""}</p>
      <div class="zeile"><label class="feld">Bruttogewicht (g)<input id="wg-brutto" class="zahl" inputmode="decimal" style="width:140px"></label><span id="wg-vorschau" class="leise"></span></div>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Übernehmen</button></div>`);
    const v = () => {
      const b = zuZahl($("#wg-brutto", d).value);
      $("#wg-vorschau", d).textContent = isNaN(b) ? "" : `→ netto ${gramm(b - s.tara)}, Abweichung ${gramm(b - s.tara - s.rest)}`;
    };
    $("#wg-brutto", d).oninput = v;
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const r = await versuch(() => api("wiegen", s.id, $("#wg-brutto", d).value));
      dialogZu();
      hinweis(`Netto ${gramm(r.netto)} – Abweichung zur Rechnung ${r.abweichung > 0 ? "+" : ""}${gramm(r.abweichung)}`);
      neu();
    };
    $("#wg-brutto", d).onkeydown = (e) => { if (e.key === "Enter") $("[data-x=ok]", d).click(); };
  });
  const gewichteDialog = () => {
    const refill = s.art === "Refill";
    const einweg = s.art === "Spule" && !s.leerspulentyp_id;
    const v = roh;
    const mitSpule = (name, wert) => refill ? `<label class="zeile klein" style="gap:6px"><input type="checkbox" id="${name}" ${wert ? "checked" : ""}> auf der Spule gewogen</label>` : "";
    const d = dialog(`<h2>Gewichte von Rolle #${s.nummer}</h2>
      <p class="leise">Alles optional. Leere Felder heißen „weiß ich nicht“ – die App schätzt dann aus anderen Rollen. Werte lassen sich jederzeit ändern oder löschen.</p>
      <div class="formular">
        <label class="feld">Vollgewicht beim Auspacken (g)<input id="gw-voll" class="zahl" inputmode="decimal" value="${v(s.vollgewicht)}" placeholder="z. B. 1188">
          <span class="klein leise">Rolle komplett, ohne Verpackung. Leergewicht = Vollgewicht − ${zahl(s.nenngewicht)} g</span></label>
        <div class="feld">${mitSpule("gw-voll-sp", s.vollgewicht != null ? s.voll_mit_spule : s.leerspulentyp_id)}</div>
        <label class="feld">Leer gewogen (g)<input id="gw-leer" class="zahl" inputmode="decimal" value="${v(s.leer_brutto)}">
          <span class="klein leise">${einweg ? "Leere Einwegspule" : "Leere Rolle so, wie sie ist (mit Papprolle)"}</span></label>
        <div class="feld">${mitSpule("gw-leer-sp", s.leer_brutto != null ? s.leer_mit_spule : s.leerspulentyp_id)}</div>
        ${einweg ? "" : `<label class="feld">Papprolle allein (g)<input id="gw-kern" class="zahl" inputmode="decimal" value="${v(s.kern_g)}">
          <span class="klein leise">0 = keine Papprolle</span></label>`}
      </div>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Speichern</button></div>`, { breit: true });
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const w = { vollgewicht: $("#gw-voll", d).value, leer_brutto: $("#gw-leer", d).value };
      if ($("#gw-kern", d)) w.kern_g = $("#gw-kern", d).value;
      if ($("#gw-voll-sp", d)) w.voll_mit_spule = $("#gw-voll-sp", d).checked ? 1 : 0;
      if ($("#gw-leer-sp", d)) w.leer_mit_spule = $("#gw-leer-sp", d).checked ? 1 : 0;
      const r = await versuch(() => api("spule_gewichte", s.id, w));
      dialogZu(); hinweis(`Leergewicht jetzt ${zahl(r.wert)} g (${r.quelle})`); neu();
    };
  };
  k("#sp-tara", gewichteDialog);
  k("#sp-tara-karte", gewichteDialog);
  $$("[data-storno]", el).forEach((b) => b.onclick = async () => {
    await versuch(() => api("buchung_stornieren", parseInt(b.dataset.storno), b.dataset.zurueck === "1"),
      b.dataset.zurueck === "1" ? "Wiederhergestellt" : "Storniert");
    neu();
  });
  k("#sp-slot", async () => {
    const d = dialog(`<h2>Spule #${s.nummer} einlegen</h2>
      <label class="feld">Slot<select id="sl-wahl">${["A1", "A2", "A3", "A4", "EXT"].map((x) => `<option value="${x}">${x === "EXT" ? "Externer Halter" : "AMS " + x}</option>`).join("")}</select></label>
      <p class="leise klein">Eine Spule, die dort schon liegt, wird herausgenommen.</p>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Einlegen</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => { await versuch(() => api("slot_setzen", $("#sl-wahl", d).value, s.id), "Eingelegt"); dialogZu(); neu(); };
  });
  k("#sp-raus", async () => { await versuch(() => api("slot_setzen", s.slot, null), "Herausgenommen"); neu(); });
  k("#sp-refill", () => {
    const d = dialog(`<h2>Refill auf Leerspule setzen</h2>
      ${typen.length ? `<label class="feld">Leerspule<select id="rf-typ">${typen.map((t) => `<option value="${t.id}" ${t.anzahl ? "" : "disabled"}>${esc(t.name)} (${t.anzahl} vorhanden)</option>`).join("")}</select></label>` : `<div class="meldung info">Noch keine Leerspulentypen angelegt („Leerspulen & Refills“).</div>`}
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok" ${typen.some((t) => t.anzahl) ? "" : "disabled"}>Aufsetzen</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => { await versuch(() => api("refill_aufsetzen", s.id, parseInt($("#rf-typ", d).value)), "Refill aufgesetzt"); dialogZu(); neu(); };
  });
  k("#sp-abnehmen", async () => { await versuch(() => api("refill_abnehmen", s.id), "Abgenommen, Leerspule zurück im Bestand"); neu(); });
  k("#sp-korrektur", () => {
    const d = dialog(`<h2>Korrektur für Spule #${s.nummer}</h2>
      <div class="formular"><label class="feld">Menge in g (negativ = weniger)<input id="ko-g" class="zahl" inputmode="decimal" style="width:100%"></label>
      <label class="feld">Notiz<input id="ko-n"></label></div>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Buchen</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => { await versuch(() => api("korrektur", s.id, $("#ko-g", d).value, $("#ko-n", d).value), "Korrektur gebucht"); dialogZu(); neu(); };
  });
  k("#sp-bearbeiten", async () => {
    const fil = await api("filamente");
    const d = dialog(`<h2>Spule #${s.nummer} bearbeiten</h2><div class="formular">
      <label class="feld" style="grid-column: span 2">Filament<select id="be-f">${fil.map((f) => `<option value="${f.id}" ${f.id === s.filament_id ? "selected" : ""}>${esc([f.hersteller, f.material, f.farbname || f.farbcode].join(" "))}</option>`).join("")}</select></label>
      <label class="feld">Art<select id="be-art"><option ${s.art === "Spule" ? "selected" : ""}>Spule</option><option ${s.art === "Refill" ? "selected" : ""}>Refill</option></select></label>
      <label class="feld">Lagerort<input id="be-ort" value="${esc(s.lagerort)}"></label>
      <label class="feld">Kaufdatum<input id="be-kauf" type="date" value="${esc(s.kaufdatum)}"></label>
      <label class="feld">Preis (€)<input id="be-preis" inputmode="decimal" value="${s.preis ? zahl(s.preis, 2) : ""}"></label>
      ${s.art === "Spule" ? `<label class="feld" style="grid-column: span 2" title="Wiederverwendbare Spule: Ihr Leergewicht wird beim Wiegen abgezogen, und wenn die Rolle leer ist, kommt sie in den Leerspulen-Bestand.">Spulentyp<select id="be-typ"><option value="">Einwegspule / unbekannt</option>${typen.map((t) => `<option value="${t.id}" ${t.id === s.leerspulentyp_id ? "selected" : ""}>${esc(t.name)} (wiederverwendbar, leer ${gramm(t.leergewicht)})</option>`).join("")}</select></label>` : ""}</div>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Speichern</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const werte = { filament_id: parseInt($("#be-f", d).value), art: $("#be-art", d).value, lagerort: $("#be-ort", d).value, kaufdatum: $("#be-kauf", d).value, preis: zuZahl($("#be-preis", d).value) || 0 };
      if ($("#be-typ", d)) werte.leerspulentyp_id = $("#be-typ", d).value ? parseInt($("#be-typ", d).value) : null;
      await versuch(() => api("spule_aendern", s.id, werte), "Gespeichert");
      dialogZu(); neu();
    };
  });
  k("#sp-leer", () => {
    const zurueck = s.leerspulentyp_id;
    const d = dialog(`<h2>Spule #${s.nummer} als leer markieren?</h2>
      <p>${s.rest > 0.5 ? `Der Restbestand von ${gramm(s.rest)} wird ausgebucht. ` : ""}Die Spule wird aus dem AMS genommen.</p>
      ${zurueck ? `<div class="meldung info">Die Leerspule „${esc(s.leerspulentyp_name)}“ kommt zurück in den Bestand.</div>`
        : typen.length ? `<label class="feld">Leere Spule behalten?<select id="le-typ"><option value="">Nein, entsorgen</option>${typen.map((t) => `<option value="${t.id}">Ja, als „${esc(t.name)}“ in den Leerspulen-Bestand</option>`).join("")}</select></label>` : ""}
      <details class="abstand"><summary class="klein">Optional: leere Rolle wiegen</summary>
        <div class="formular abstand"><label class="feld">Leer, so wie sie ist (g)<input id="le-brutto" class="zahl" inputmode="decimal"></label>
        ${s.art === "Spule" && !s.leerspulentyp_id ? "" : `<label class="feld">Papprolle allein (g)<input id="le-kern" class="zahl" inputmode="decimal" placeholder="0 = keine"></label>`}</div>
        <p class="klein leise">Daraus lernt die App das Gewicht von Spule und Papprolle für künftige Rollen.</p></details>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Als leer markieren</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const typ = $("#le-typ", d) ? $("#le-typ", d).value : null;
      const kern = $("#le-kern", d) ? $("#le-kern", d).value : null;
      await versuch(() => api("als_leer", s.id, typ ? parseInt(typ) : null, $("#le-brutto", d).value || null, kern || null), "Als leer markiert");
      dialogZu(); neu();
    };
  });
  k("#sp-entfernen", async () => {
    if (!(await frage(`Spule #${s.nummer} entfernen? Hat sie schon Verbrauchsbuchungen, wird sie archiviert statt gelöscht.`, { ja: "Entfernen", gefahr: true }))) return;
    const r = await versuch(() => api("spule_entfernen", s.id));
    hinweis(r === "geloescht" ? "Spule gelöscht" : "Spule archiviert");
    location.hash = "#bestand";
  });
};

// ---------------------------------------------------------------- Filamente
SEITEN.filamente = async (el) => {
  const fil = await api("filamente");
  el.innerHTML = `<div class="kopf"><h1>Filamente</h1><div class="zeile"><button id="fi-dp">Druckparameter importieren</button><button id="fi-import">Tabelle importieren</button><button id="fi-neu">Filament anlegen</button><button class="primaer" id="fi-spulen">Spulen anlegen</button></div></div>
    <p class="leise">Ein Filament ist das Produkt (Hersteller, Material, Farbe). Die Zuordnung zu Bambu Studio läuft über <strong>Filament-ID + Farbe</strong>, ersatzweise über das AMS-Profil. Stell im AMS-Slot das angegebene <strong>AMS-Profil</strong> ein und übernimm die <strong>RGB-Werte</strong> in den Farbdialog – dann passt die Erkennung exakt.</p>
    <div class="karte tabelle-karte"><table><thead><tr><th></th><th>Hersteller</th><th>Material</th><th>Farbe</th><th>RGB</th><th>AMS-Profil</th><th>Düse</th><th>Bett</th><th>Trocknen</th><th class="zahl">Spulen</th><th class="zahl">Bestand</th><th></th></tr></thead><tbody>
    ${fil.length ? fil.map((f) => `<tr><td>${punkt(f.farbcode)}</td><td>${esc(f.hersteller)}</td><td>${esc(f.material)}</td><td>${esc(f.farbname || "")}<br><span class="leise klein">${esc(f.farbcode)}${f.filament_id ? " · " + esc(f.filament_id) : ""}</span></td>
      <td class="klein" style="white-space:nowrap">${rgbText(f.farbcode)}</td><td class="klein">${esc(profilBasis(f.profilname)) || '<span class="leise">–</span>'}</td>
      <td class="klein" style="white-space:nowrap">${bereich(f.duese_min, f.duese_max, " °C")}</td><td class="klein" style="white-space:nowrap">${bereich(f.bett_min, f.bett_max, " °C")}</td>
      <td class="klein" style="white-space:nowrap">${f.trocknen_temp ? zahl(f.trocknen_temp) + " °C" + (f.trocknen_h ? ", " + zahl(f.trocknen_h) + " h" : "") : "–"}</td>
      <td class="zahl">${f.spulen_aktiv}</td><td class="zahl">${gramm(f.bestand_g)}</td>
      <td><div class="zeile" style="flex-wrap:nowrap"><button class="klein" data-fi-spule="${f.id}">+ Spule</button><button class="klein" data-fi-edit="${f.id}">Bearbeiten</button><button class="klein gefahr" data-fi-weg="${f.id}">Entfernen</button></div></td></tr>`).join("")
      : `<tr><td colspan="12" class="leer-hinweis">Noch keine Filamente. Tipp: Nach dem ersten Slicen kannst du unbekannte Filamente direkt aus dem Druck anlegen.</td></tr>`}
    </tbody></table></div>`;
  $("#fi-neu", el).onclick = () => filamentDialog();
  $("#fi-import", el).onclick = () => importDialog();
  $("#fi-dp", el).onclick = () => druckparameterDialog();
  $("#fi-spulen", el).onclick = () => spulenAnlegenDialog();
  $$("[data-fi-spule]", el).forEach((b) => b.onclick = () => spulenAnlegenDialog(parseInt(b.dataset.fiSpule)));
  $$("[data-fi-edit]", el).forEach((b) => b.onclick = () => filamentDialog(fil.find((f) => f.id === parseInt(b.dataset.fiEdit))));
  $$("[data-fi-weg]", el).forEach((b) => b.onclick = async () => {
    if (!(await frage("Filament entfernen? Gibt es dazu schon Spulen, wird es nur archiviert.", { ja: "Entfernen", gefahr: true }))) return;
    const r = await versuch(() => api("filament_entfernen", parseInt(b.dataset.fiWeg)));
    hinweis(r === "geloescht" ? "Filament gelöscht" : "Filament archiviert");
    neuLaden();
  });
};

function filamentDialog(f = null) {
  const w = f || { hersteller: "", material: "PLA", farbname: "", farbcode: "#808080", filament_id: "", profilname: "", dichte: 1.24, durchmesser: 1.75, preis_kg: "", nenngewicht: 1000, leergewicht: "" };
  const feld = (k, label, attr = "") => `<label class="feld">${label}<input data-w="${k}" value="${esc(w[k] ?? "")}" ${attr}></label>`;
  const [r0, g0, b0] = rgbWerte(w.farbcode || "#808080");
  const d = dialog(`<h2>${f ? "Filament bearbeiten" : "Filament anlegen"}</h2><div class="formular">
    ${feld("hersteller", "Hersteller *")}${feld("material", "Material *", 'list="materialien"')}${feld("farbname", "Farbname")}
    <label class="feld">Farbe<div class="zeile" style="flex-wrap:nowrap"><input type="color" data-farbe value="${esc((w.farbcode || "#808080").slice(0, 7))}"><input data-w="farbcode" value="${esc(w.farbcode)}" style="width:96px" title="Hex-Code"></div></label>
    <label class="feld" style="grid-column: span 2">RGB (wie im Farbdialog von Bambu Studio)<div class="zeile" style="flex-wrap:nowrap">
      R <input data-rgb="0" class="zahl" type="number" min="0" max="255" value="${r0}" style="width:70px">
      G <input data-rgb="1" class="zahl" type="number" min="0" max="255" value="${g0}" style="width:70px">
      B <input data-rgb="2" class="zahl" type="number" min="0" max="255" value="${b0}" style="width:70px"></div></label>
    ${feld("filament_id", "Filament-ID (Bambu)", 'placeholder="z. B. GFA01"')}
    <label class="feld" style="grid-column: span 2">AMS-Profil (Filament-Profil in Bambu Studio)<input data-w="profilname" value="${esc(w.profilname)}" placeholder="z. B. Bambu PLA Matte oder Generic PLA" list="profile"></label>
    ${feld("duese_min", "Düse min (°C)", 'inputmode="decimal"')}${feld("duese_max", "Düse max (°C)", 'inputmode="decimal"')}
    ${feld("bett_min", "Bett min (°C)", 'inputmode="decimal"')}${feld("bett_max", "Bett max (°C)", 'inputmode="decimal"')}
    ${feld("trocknen_temp", "Trocknen (°C)", 'inputmode="decimal"')}${feld("trocknen_h", "Trocknen (h)", 'inputmode="decimal"')}
    <label class="feld" style="grid-column: 1 / -1">Druckhinweis<textarea data-w="druck_hinweis" rows="2">${esc(w.druck_hinweis || "")}</textarea></label>
    ${feld("dichte", "Dichte (g/cm³)", 'inputmode="decimal"')}${feld("durchmesser", "Durchmesser (mm)", 'inputmode="decimal"')}
    ${feld("preis_kg", "Preis pro kg (€)", 'inputmode="decimal"')}${feld("nenngewicht", "Nenngewicht (g)", 'inputmode="decimal"')}
    ${feld("leergewicht", "Leergewicht Einwegspule (g)", 'inputmode="decimal" title="Nur für Spulen ohne Spulentyp; bei wiederverwendbaren Spulen gilt das Leergewicht des Spulentyps"')}</div>
    <datalist id="materialien">${["PLA", "PLA+", "PETG", "ABS", "ASA", "TPU", "PA", "PC", "PVA", "PLA-CF", "PETG-CF"].map((m) => `<option>${m}</option>`).join("")}</datalist>
    <datalist id="profile">${["Bambu PLA Basic", "Bambu PLA Matte", "Bambu PLA Silk+", "Bambu PLA Pure", "Bambu PETG Basic", "Bambu PETG HF", "Bambu PETG Matte", "Bambu PETG Translucent", "Bambu Support For PLA", "Generic PLA", "Generic PLA Silk", "Generic PETG", "Generic PETG-CF", "Generic ABS", "Generic ASA", "eSUN PLA+", "SUNLU PLA Matte", "SUNLU PLA Marble", "SUNLU PLA+", "SUNLU PLA+ 2.0", "SUNLU Silk PLA+", "SUNLU Wood PLA", "SUNLU PETG"].map((m) => `<option>${m}</option>`).join("")}</datalist>
    <p class="leise klein">Die RGB-Werte gibst du in Bambu Studio im Farbdialog des AMS-Slots ein (Farbe → Benutzerdefiniert). Gleiche Werte hier und dort = exakte Erkennung.</p>
    <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Speichern</button></div>`, { breit: true });
  const setzeFarbe = (hex, quelle) => {
    if (!/^#[0-9a-f]{6}$/i.test(hex)) return;
    if (quelle !== "hex") $("[data-w=farbcode]", d).value = hex.toUpperCase();
    if (quelle !== "picker") $("[data-farbe]", d).value = hex.toLowerCase();
    if (quelle !== "rgb") rgbWerte(hex).forEach((v, i) => { $(`[data-rgb="${i}"]`, d).value = v; });
  };
  $("[data-farbe]", d).oninput = (e) => setzeFarbe(e.target.value, "picker");
  $("[data-w=farbcode]", d).oninput = (e) => setzeFarbe(e.target.value, "hex");
  $$("[data-rgb]", d).forEach((x) => x.oninput = () => {
    const v = $$("[data-rgb]", d).map((y) => Math.max(0, Math.min(255, parseInt(y.value) || 0)));
    setzeFarbe("#" + v.map((n) => n.toString(16).padStart(2, "0")).join(""), "rgb");
  });
  $("[data-x=ab]", d).onclick = dialogZu;
  $("[data-x=ok]", d).onclick = async () => {
    const werte = {};
    $$("[data-w]", d).forEach((x) => { werte[x.dataset.w] = x.value; });
    await versuch(() => api("filament_speichern", werte, f ? f.id : null), "Gespeichert");
    dialogZu(); neuLaden();
  };
}

async function druckparameterDialog() {
  const art = await bruecke();
  const el = dialog(`<h2>Druckparameter importieren</h2>
    <p>Setzt AMS-Profil, Düsen-, Bett- und Trockentemperaturen und Hinweise für <strong>alle Filamente</strong> mit gleichem Hersteller und Material. Bestand und Farben bleiben unverändert; leere Zellen ändern nichts.</p>
    <div class="zeile">${art === "pywebview" ? `<button class="primaer" id="dp-waehlen">Datei auswählen…</button>` : ""}
      <input id="dp-pfad" placeholder="oder Pfad zur CSV einfügen" style="flex:1;min-width:260px"><button id="dp-pruefen">Prüfen</button></div>
    <div id="dp-vorschau" class="abstand"></div>
    <div class="dialog-fuss"><button data-x="ab">Schließen</button><button class="primaer" data-x="ok" disabled>Übernehmen</button></div>`, { breit: true });
  const pfad = () => $("#dp-pfad", el).value.trim().replace(/^"|"$/g, "");
  const pruefe = async () => {
    if (!pfad()) return;
    const v = await versuch(() => api("druckparameter_pruefen", pfad()));
    const z = v.zusammenfassung;
    $("#dp-vorschau", el).innerHTML = `<div class="meldung ${z.fehler ? "fehler" : "ok"}">${z.zeilen} Zeilen · betrifft ${z.filamente} Filamente${z.ohne_treffer ? ` · ${z.ohne_treffer} Zeile(n) ohne passendes Filament` : ""}${z.fehler ? ` · <strong>${z.fehler} Fehler</strong>` : ""}</div>
      <div class="karte tabelle-karte" style="max-height:46vh"><table><thead><tr><th>Zeile</th><th>Hersteller / Material</th><th>AMS-Profil</th><th>Düse</th><th>Bett</th><th>Trocknen</th><th class="zahl">Filamente</th><th>Hinweis</th></tr></thead><tbody>
      ${v.zeilen.map((r) => `<tr${r.fehler.length ? ' style="background:var(--fehler-hell)"' : ""}><td>${r.zeile}</td><td>${esc(r.hersteller)} ${esc(r.material)}<br>${r.farben.map((c) => punkt(c)).join(" ")}</td>
        <td class="klein">${esc(r.werte.profilname || "")}</td><td class="klein">${bereich(r.werte.duese_min, r.werte.duese_max, " °C")}</td><td class="klein">${bereich(r.werte.bett_min, r.werte.bett_max, " °C")}</td>
        <td class="klein">${r.werte.trocknen_temp ? zahl(r.werte.trocknen_temp) + " °C" + (r.werte.trocknen_h ? ", " + zahl(r.werte.trocknen_h) + " h" : "") : "–"}</td>
        <td class="zahl">${r.treffer || '<span class="marke-status warn">0</span>'}</td>
        <td class="klein">${r.fehler.length ? `<span style="color:var(--fehler)">${r.fehler.map(esc).join("<br>")}</span>` : esc(r.werte.druck_hinweis || "")}</td></tr>`).join("")}
      </tbody></table></div>`;
    $("#dp-pruefen", el).textContent = "Erneut prüfen";
    $("[data-x=ok]", el).disabled = !!z.fehler || !z.filamente;
  };
  if ($("#dp-waehlen", el)) $("#dp-waehlen", el).onclick = async () => {
    const p = await versuch(() => api("datei_waehlen", "csv"));
    if (p) { $("#dp-pfad", el).value = p; pruefe(); }
  };
  $("#dp-pruefen", el).onclick = pruefe;
  $("#dp-pfad", el).onkeydown = (e) => { if (e.key === "Enter") pruefe(); };
  $("[data-x=ab]", el).onclick = () => { dialogZu(); neuLaden(); };
  $("[data-x=ok]", el).onclick = async () => {
    const r = await versuch(() => api("druckparameter_ausfuehren", pfad()));
    dialogZu(); hinweis(`Druckparameter für ${r.filamente} Filamente übernommen`); neuLaden();
  };
}

async function spulenAnlegenDialog(filamentId = null) {
  const [fil, typen] = await Promise.all([api("filamente"), api("leerspulentypen")]);
  if (!fil.length) { hinweis("Bitte zuerst ein Filament anlegen", true); return filamentDialog(); }
  const d = dialog(`<h2>Spulen anlegen</h2><div class="formular">
    <label class="feld" style="grid-column: span 2">Filament<select id="sa-f">${fil.map((f) => `<option value="${f.id}" ${f.id === filamentId ? "selected" : ""}>${esc([f.hersteller, f.material, f.farbname || f.farbcode].join(" "))}</option>`).join("")}</select></label>
    <label class="feld">Anzahl<input id="sa-n" type="number" min="1" max="100" value="1"></label>
    <label class="feld">Art<select id="sa-art"><option>Spule</option><option>Refill</option></select></label>
    <label class="feld">Startgewicht (g)<input id="sa-start" inputmode="decimal" placeholder="Nenngewicht"></label>
    <label class="feld">Lagerort<input id="sa-ort" list="orte"></label>
    <label class="feld">Kaufdatum<input id="sa-kauf" type="date"></label>
    <label class="feld">Preis je Stück (€)<input id="sa-preis" inputmode="decimal"></label>
    <label class="feld" id="sa-typ-feld" style="grid-column: span 2"><span id="sa-typ-label">Spulentyp (wiederverwendbare Spule)</span><select id="sa-typ"><option value="" id="sa-typ-nein">Einwegspule / unbekannt</option>${typen.map((t) => `<option value="${t.id}" data-anzahl="${t.anzahl}">${esc(t.name)} (leer ${gramm(t.leergewicht)})</option>`).join("")}</select></label>
    </div><datalist id="orte"></datalist>
    <p class="leise klein">Die Spulennummern werden fortlaufend vergeben. Startgewicht leer lassen = Nenngewicht des Filaments.</p>
    <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Anlegen</button></div>`);
  api("spulen", true, true).then((sp) => { $("#orte", d).innerHTML = [...new Set(sp.map((s) => s.lagerort).filter(Boolean))].map((o) => `<option>${esc(o)}</option>`).join(""); }).catch(() => {});
  const artWechsel = () => {
    const refill = $("#sa-art", d).value === "Refill";
    $("#sa-typ-label", d).textContent = refill ? "Direkt auf Leerspule setzen (wird aus dem Bestand genommen)" : "Spulentyp (wiederverwendbare Spule)";
    $("#sa-typ-nein", d).textContent = refill ? "Nein, Refill bleibt ohne Spule" : "Einwegspule / unbekannt";
    $$("#sa-typ option[data-anzahl]", d).forEach((o) => {
      const n = parseInt(o.dataset.anzahl);
      o.disabled = refill && n < 1;
      o.textContent = o.textContent.replace(/ – \d+ im Bestand$/, "") + (refill ? ` – ${n} im Bestand` : "");
    });
    if ($("#sa-typ", d).selectedOptions[0]?.disabled) $("#sa-typ", d).value = "";
  };
  $("#sa-art", d).onchange = artWechsel;
  artWechsel();
  $("[data-x=ab]", d).onclick = dialogZu;
  $("[data-x=ok]", d).onclick = async () => {
    const ids = await versuch(() => api("spule_anlegen", parseInt($("#sa-f", d).value), parseInt($("#sa-n", d).value), $("#sa-art", d).value,
      $("#sa-ort", d).value, $("#sa-kauf", d).value, $("#sa-preis", d).value || 0, $("#sa-start", d).value || null,
      $("#sa-typ", d).value ? parseInt($("#sa-typ", d).value) : null));
    hinweis(ids.length === 1 ? "1 Spule angelegt" : `${ids.length} Spulen angelegt`);
    dialogZu(); neuLaden();
  };
}

// ---------------------------------------------------------------- Bestand aus Tabelle
async function importDialog(pfadVorher = "") {
  const art = await bruecke();
  const el = dialog(`<h2>Bestand aus Tabelle importieren</h2>
    <p>Eine Zeile = ein Filament mit der Anzahl Rollen. Gleiche Filamente werden nicht doppelt angelegt. Angebrochene Rollen mit <strong>Restgewicht</strong> (netto) oder <strong>Brutto</strong> (gewogen mit Spule). Art <em>Leerspule</em> legt einen Spulentyp an und füllt den Leerspulen-Bestand; in der Spalte <em>Leerspule</em> steht bei Spulen der Typ der wiederverwendbaren Spule, bei Refills die Leerspule, auf der sie stecken.</p>
    <p class="leise klein">Format: CSV mit Semikolon, wie Excel es speichert. Die Vorlage enthält alle Spalten und Beispielzeilen.</p>
    <div class="zeile"><button id="ip-vorlage">Vorlage öffnen</button>
      ${art === "pywebview" ? `<button class="primaer" id="ip-waehlen">Datei auswählen…</button>` : ""}
      <input id="ip-pfad" placeholder="oder Pfad zur CSV einfügen" value="${esc(pfadVorher)}" style="flex:1;min-width:260px"><button id="ip-pruefen">Prüfen</button></div>
    <div id="ip-vorschau" class="abstand"></div>
    <div class="dialog-fuss"><button data-x="ab">Schließen</button><button class="primaer" data-x="ok" disabled>Importieren</button></div>`, { breit: true });
  const pfadFeld = $("#ip-pfad", el);
  const pruefe = async () => {
    const pfad = pfadFeld.value.trim().replace(/^"|"$/g, "");
    if (!pfad) return;
    const v = await versuch(() => api("bestand_import_pruefen", pfad));
    const z = v.zusammenfassung;
    $("#ip-vorschau", el).innerHTML = `
      <div class="meldung ${z.fehler ? "fehler" : "ok"}">${z.zeilen} Zeilen · ${z.filamente_neu} neue Filamente · ${z.spulen} Rollen (${gramm(z.gramm)})${z.leerspulen ? ` · ${z.leerspulen} Leerspulen` : ""}${z.fehler ? ` · <strong>${z.fehler} Fehler</strong> – bitte in der Datei korrigieren, speichern und „Erneut prüfen“` : " · bereit zum Import"}</div>
      <div class="karte tabelle-karte" style="max-height:46vh"><table><thead><tr><th>Zeile</th><th>Art</th><th></th><th>Filament</th><th class="zahl">Anzahl</th><th class="zahl">Je Rolle</th><th>Lagerort</th><th>Hinweis</th></tr></thead><tbody>
      ${v.zeilen.map((r) => `<tr${r.fehler.length ? ' style="background:var(--fehler-hell)"' : ""}><td>${r.zeile}</td><td>${esc(r.art)}</td>
        <td>${r.filament ? punkt(r.filament.farbcode) : ""}</td>
        <td>${r.filament ? `${esc(r.filament.hersteller)} ${esc(r.filament.material)} ${esc(r.filament.farbname)}<br><span class="leise klein">${esc(r.filament.farbcode)}${r.filament.filament_id ? " · " + esc(r.filament.filament_id) : ""}</span>` : esc(r.leerspule)}</td>
        <td class="zahl">${r.anzahl ?? "–"}</td><td class="zahl">${r.filament ? gramm(r.startgewicht) + (r.gewogen ? " ⚖" : "") : (r.leergewicht ? "leer " + gramm(r.leergewicht) : "")}</td>
        <td>${esc(r.lagerort || "")}</td>
        <td>${r.fehler.length ? `<span style="color:var(--fehler)">${r.fehler.map(esc).join("<br>")}</span>` : `<span class="leise klein">${esc(r.aktion)}${r.leerspule && r.filament ? " · auf " + esc(r.leerspule) : ""}</span>`}</td></tr>`).join("")}
      </tbody></table></div><p class="leise klein">⚖ = gewogen bzw. Restgewicht angegeben, sonst Nenngewicht.</p>`;
    $("#ip-pruefen", el).textContent = "Erneut prüfen";
    $("[data-x=ok]", el).disabled = !!z.fehler || !(z.spulen || z.leerspulen);
  };
  $("#ip-vorlage", el).onclick = async () => {
    const p = await versuch(() => api("bestand_vorlage", true));
    hinweis("Vorlage: " + p);
  };
  if ($("#ip-waehlen", el)) $("#ip-waehlen", el).onclick = async () => {
    const p = await versuch(() => api("datei_waehlen", "csv"));
    if (p) { pfadFeld.value = p; pruefe(); }
  };
  $("#ip-pruefen", el).onclick = pruefe;
  pfadFeld.onkeydown = (e) => { if (e.key === "Enter") pruefe(); };
  $("[data-x=ab]", el).onclick = () => { dialogZu(); neuLaden(); };
  $("[data-x=ok]", el).onclick = async () => {
    const r = await versuch(() => api("bestand_import_ausfuehren", pfadFeld.value.trim().replace(/^"|"$/g, "")));
    dialogZu();
    hinweis(`${r.spulen} Rollen importiert${r.nummern.length ? ` (Nr. ${r.nummern[0]}–${r.nummern[1]})` : ""}, ${r.filamente_neu} neue Filamente`);
    location.hash = "#bestand"; neuLaden();
  };
  if (pfadVorher) pruefe();
}

// ---------------------------------------------------------------- Leerspulen & Refills
SEITEN.leerspulen = async (el) => {
  const [typen, sp] = await Promise.all([api("leerspulentypen"), api("spulen")]);
  const refills = sp.filter((s) => s.art === "Refill");
  const lose = refills.filter((s) => !s.leerspulentyp_id);
  const montiert = refills.filter((s) => s.leerspulentyp_id);
  el.innerHTML = `<div class="kopf"><h1>Leerspulen &amp; Refills</h1><button class="primaer" id="ls-neu">Leerspulentyp anlegen</button></div>
    <div class="raster raster-2" style="grid-template-columns: minmax(0, 3fr) minmax(0, 2fr)">
      <div class="karte"><h3>Leerspulen im Bestand</h3>
        ${typen.length ? `<div style="overflow-x:auto"><table><thead><tr><th>Typ</th><th class="zahl" title="Leere Kunststoffspule ohne Papprolle">Spule allein</th><th class="zahl" title="Ø Leergewicht der Rollen auf diesem Spulentyp, die du gewogen hast (inkl. Papprolle) – das wird für gleichartige Rollen verwendet">Rolle leer (Ø)</th><th class="zahl" title="Leere Spulen im Bestand">Leer</th><th></th></tr></thead><tbody>
        ${typen.map((t) => `<tr><td><a href="#" data-ls-edit="${t.id}" style="color:inherit" title="Bearbeiten">${esc(t.name)}</a><div class="klein leise">${t.in_benutzung} im Einsatz</div></td><td class="zahl">${t.leergewicht ? (t.messungen ? "" : "≈ ") + zahl(t.leergewicht) + " g" + `<div class="klein leise">${t.messungen ? `${t.messungen}× gewogen${t.streuung != null ? ` · ± ${zahl(t.streuung)} g` : ""}` : "Schätzung"}</div>` : '<span class="leise" title="Wird gelernt, wenn du eine leere Spule wiegst – nicht nötig">–</span>'}</td>
          <td class="zahl">${t.rollen_n ? `${zahl(t.rollen_mittel)} g<div class="klein leise">${t.rollen_n} Rolle${t.rollen_n === 1 ? "" : "n"}${t.rollen_streuung != null ? ` · ± ${zahl(t.rollen_streuung)} g` : ""}</div>` : '<span class="leise">–</span>'}
            ${t.messungen || t.rollen_n ? `<div class="klein"><a href="#" data-ls-mess="${t.id}" style="color:inherit">Messungen</a></div>` : ""}</td><td class="zahl"><strong>${t.anzahl}</strong></td>
          <td><div class="zeile ende" style="flex-wrap:nowrap;gap:4px"><button class="klein" data-ls-d="${t.id}" data-delta="-1" ${t.anzahl ? "" : "disabled"} title="Leere Spule weniger">−</button><button class="klein" data-ls-d="${t.id}" data-delta="1" title="Leere Spule mehr">+</button><button class="klein" data-ls-wiegen="${t.id}" title="Eine leere Spule wiegen – fließt in den Mittelwert ein">Wiegen</button></div></td></tr>`).join("")}
        </tbody></table></div>` : `<div class="leer-hinweis">Noch keine Leerspulentypen – z. B. „Bambu Mehrwegspule“.</div>`}</div>
      <div class="karte"><h3>Refills ohne Spule (${lose.length})</h3>
        ${lose.length ? lose.map((s) => `<div class="zeile" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--linie)">
          <span>${punkt(s.farbcode)} <a href="#spule/${s.id}" style="color:inherit">#${s.nummer} ${esc(spulenName(s))}</a> · ${gramm(s.rest)}</span>
          ${typen.some((t) => t.anzahl) ? `<span class="zeile"><select data-ls-typ="${s.id}">${typen.filter((t) => t.anzahl).map((t) => `<option value="${t.id}">${esc(t.name)} (${t.anzahl} frei)</option>`).join("")}</select>
          <button class="klein primaer" data-ls-auf="${s.id}">Aufsetzen</button></span>` : `<span class="klein leise">keine leere Spule frei</span>`}</div>`).join("")
        : `<div class="leer-hinweis">Keine losen Refills.</div>`}
        <h3 class="abstand">Refills auf Leerspule (${montiert.length})</h3>
        ${montiert.length ? montiert.map((s) => `<div class="zeile" style="justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--linie)">
          <span>${punkt(s.farbcode)} <a href="#spule/${s.id}" style="color:inherit">#${s.nummer} ${esc(spulenName(s))}</a> · ${gramm(s.rest)} · auf ${esc(s.leerspulentyp_name)}${s.slot ? " · " + s.slot : ""}</span>
          <button class="klein" data-ls-ab="${s.id}">Abnehmen</button></div>`).join("") : `<div class="leer-hinweis">Keine.</div>`}
      </div></div>
    <div class="karte abstand"><div class="zeile" style="justify-content:space-between"><h3 style="margin:0">Papprollen</h3><button class="klein" id="pp-wiegen">Papprolle wiegen</button></div>
      <div id="pp-inhalt" class="abstand leise">…</div></div>
    <p class="leise klein abstand">Spulengewicht mitteln: Alles optional. Beim Auspacken unter Bestand → Rolle → „Gewichte“ das Komplettgewicht eintragen – andere Rollen gleicher Art übernehmen dann den Mittelwert. Wer mag, wiegt leere Spulen oder Papprollen; daraus lernt die App die Einzelteile.</p>
    <p class="leise klein">Rollen mit Spulentyp (mitgekauft oder Refill aufgesetzt): Ist die Rolle leer, kommt die Spule automatisch in den Bestand, und beim Wiegen wird ihr Leergewicht abgezogen. Den Spulentyp einer Rolle stellst du unter Bestand → Rolle → Bearbeiten ein.</p>`;
  const typDialog = (t = null) => {
    const d = dialog(`<h2>${t ? "Leerspulentyp bearbeiten" : "Leerspulentyp anlegen"}</h2><div class="formular">
      <label class="feld" style="grid-column: span 2">Name<input id="lt-name" value="${esc(t?.name || "")}" placeholder="z. B. Bambu Mehrwegspule"></label>
      <label class="feld">Anzahl<input id="lt-n" type="number" min="0" value="${t?.anzahl ?? 0}"></label>
      <label class="feld">Schätzung leere Spule (g)<input id="lt-g" inputmode="decimal" value="${t && t.schaetzung ? roh(t.schaetzung) : ""}" placeholder="optional"></label></div>
      <p class="leise klein">Die Schätzung gilt nur, solange keine Spule dieses Typs gewogen wurde.</p>
      <div class="dialog-fuss">${t ? `<button class="gefahr links" data-x="weg">Löschen</button>` : ""}<button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Speichern</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    if (t) $("[data-x=weg]", d).onclick = async () => { await versuch(() => api("leerspulentyp_entfernen", t.id), "Gelöscht"); dialogZu(); neuLaden(); };
    $("[data-x=ok]", d).onclick = async () => {
      await versuch(() => api("leerspulentyp_speichern", $("#lt-name", d).value, $("#lt-n", d).value || 0, $("#lt-g", d).value || 0, t ? t.id : null), "Gespeichert");
      dialogZu(); neuLaden();
    };
  };
  $("#ls-neu", el).onclick = () => typDialog();
  const pp = await api("papprollen");
  $("#pp-inhalt", el).innerHTML = pp.hersteller.length || pp.messungen.length ? `<table><thead><tr><th>Hersteller</th><th class="zahl">Papprolle</th><th>Quelle</th></tr></thead><tbody>
    ${pp.hersteller.map((h) => `<tr><td>${esc(h.hersteller)}</td><td class="zahl">${h.wert != null ? zahl(h.wert) + " g" : "–"}</td><td class="klein leise">${esc(h.quelle || "noch nichts bekannt")}</td></tr>`).join("")}</tbody></table>
    ${pp.messungen.length ? `<details class="abstand"><summary class="klein">Einzeln gewogene Papprollen (${pp.messungen.length})</summary><table><tbody>
      ${pp.messungen.map((m) => `<tr><td>${datum(m.datum)}</td><td>${esc(m.hersteller)}</td><td class="zahl">${zahl(m.gewicht)} g</td><td><button class="klein gefahr" data-pp-weg="${m.id}">Löschen</button></td></tr>`).join("")}</tbody></table></details>` : ""}`
    : "Noch nichts gewogen – nicht nötig, aber möglich.";
  $$("[data-pp-weg]", el).forEach((b) => b.onclick = async () => { await versuch(() => api("kern_messung_loeschen", parseInt(b.dataset.ppWeg)), "Gelöscht"); neuLaden(); });
  $("#pp-wiegen", el).onclick = () => {
    const d = dialog(`<h2>Papprolle wiegen</h2><p class="leise">Eine einzelne Papprolle, ohne Spule und Filament.</p>
      <div class="formular"><label class="feld">Hersteller<input id="pp-h" list="pp-liste"></label><label class="feld">Gewicht (g)<input id="pp-g" class="zahl" inputmode="decimal"></label></div>
      <datalist id="pp-liste">${pp.alle_hersteller.map((h) => `<option>${esc(h)}</option>`).join("")}</datalist>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Speichern</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const h = $("#pp-h", d).value;
      const r = await versuch(() => api("kern_messen", h, $("#pp-g", d).value));
      dialogZu(); hinweis(`Papprolle ${h}: ${zahl(r.wert)} g (${r.quelle})`); neuLaden();
    };
    $("#pp-g", d).onkeydown = (e) => { if (e.key === "Enter") $("[data-x=ok]", d).click(); };
  };
  $$("[data-ls-wiegen]", el).forEach((b) => b.onclick = () => {
    const t = typen.find((x) => x.id === parseInt(b.dataset.lsWiegen));
    const d = dialog(`<h2>Leere Spule wiegen – ${esc(t.name)}</h2>
      <p class="leise">Eine leere Spule dieses Typs wiegen, ohne Papprolle. Die Messung fließt in den Mittelwert ein; die Anzahl leerer Spulen im Bestand ändert sich nicht.</p>
      <label class="feld">Gewicht (g)<input id="lw-g" class="zahl" inputmode="decimal" style="width:140px"></label>
      <div class="dialog-fuss"><button data-x="ab">Abbrechen</button><button class="primaer" data-x="ok">Messung speichern</button></div>`);
    $("[data-x=ab]", d).onclick = dialogZu;
    $("[data-x=ok]", d).onclick = async () => {
      const r = await versuch(() => api("tara_messen", $("#lw-g", d).value, t.id));
      dialogZu(); hinweis(`${t.name}: ${zahl(r.wert)} g (${r.quelle})`); neuLaden();
    };
    $("#lw-g", d).onkeydown = (e) => { if (e.key === "Enter") $("[data-x=ok]", d).click(); };
  });
  $$("[data-ls-mess]", el).forEach((a) => a.onclick = async (e) => {
    e.preventDefault();
    const t = typen.find((x) => x.id === parseInt(a.dataset.lsMess));
    const zeige = async () => {
      const m = await api("tara_messungen", t.id);
      const d = dialog(`<h2>Messungen – ${esc(t.name)}</h2>
        <p class="leise klein">„Spule allein“ kommt aus gewogenen leeren Spulen (bzw. leere Rolle minus Papprolle). „Rolle komplett“ aus Vollgewichten – die enthalten Spule, Papprolle und Überfüllung und werden für gleichartige Rollen verwendet. Ändern lassen sich Rollenwerte bei der jeweiligen Rolle unter „Gewichte“.</p>
        <div class="karte tabelle-karte" style="max-height:50vh"><table><thead><tr><th>Datum</th><th>Quelle</th><th class="zahl">Gewogen</th><th class="zahl">Leergewicht</th><th>zählt für</th><th></th></tr></thead><tbody>
        ${m.length ? m.map((x) => `<tr><td>${x.datum ? datum(x.datum) : ""}</td><td>${x.spule_id ? `<a href="#spule/${x.spule_id}" style="color:inherit">${esc(x.quelle)}</a>` : esc(x.quelle)}</td>
          <td class="zahl">${zahl(x.brutto)} g</td><td class="zahl"><strong>${zahl(x.tara)} g</strong></td><td class="klein">${x.rolle_komplett ? "Rolle komplett" : "Spule allein"}</td><td>${x.loeschbar ? `<button class="klein gefahr" data-tm-weg="${x.id}">Löschen</button>` : '<span class="klein leise">bei der Rolle ändern</span>'}</td></tr>`).join("")
          : `<tr><td colspan="6" class="leer-hinweis">Keine Messungen.</td></tr>`}</tbody></table></div>
        <div class="dialog-fuss"><button data-x="ab">Schließen</button></div>`, { breit: true });
      $("[data-x=ab]", d).onclick = () => { dialogZu(); neuLaden(); };
      $$("[data-tm-weg]", d).forEach((b) => b.onclick = async () => {
        await versuch(() => api("tara_messung_loeschen", parseInt(b.dataset.tmWeg)), "Messung gelöscht");
        dialogZu(); zeige();
      });
    };
    zeige();
  });
  $$("[data-ls-edit]", el).forEach((b) => b.onclick = (e) => { e.preventDefault(); typDialog(typen.find((t) => t.id === parseInt(b.dataset.lsEdit))); });
  $$("[data-ls-d]", el).forEach((b) => b.onclick = async () => { await versuch(() => api("leerspulen_aendern", parseInt(b.dataset.lsD), parseInt(b.dataset.delta))); neuLaden(); });
  $$("[data-ls-auf]", el).forEach((b) => b.onclick = async () => {
    await versuch(() => api("refill_aufsetzen", parseInt(b.dataset.lsAuf), parseInt($(`[data-ls-typ="${b.dataset.lsAuf}"]`, el).value)), "Refill aufgesetzt");
    neuLaden();
  });
  $$("[data-ls-ab]", el).forEach((b) => b.onclick = async () => { await versuch(() => api("refill_abnehmen", parseInt(b.dataset.lsAb)), "Abgenommen"); neuLaden(); });
};

// ---------------------------------------------------------------- Auswertung
function balkenDiagramm(monate, reihen, farben, format) {
  if (!monate.length) return `<div class="leer-hinweis">Noch keine Daten.</div>`;
  const B = 56, H = 200, L = 54, O = 14, U = 28;
  const summen = monate.map((m) => reihen.reduce((a, r) => a + (r.werte[m] || 0), 0));
  const max = Math.max(...summen, 1);
  const stufe = Math.pow(10, Math.floor(Math.log10(max)));
  const top = Math.ceil(max / stufe) * stufe;
  const breite = L + monate.length * B + 10;
  let svg = `<svg width="${breite}" height="${H + O + U}" viewBox="0 0 ${breite} ${H + O + U}">`;
  for (let i = 0; i <= 4; i++) {
    const y = O + H - (H * i) / 4;
    svg += `<line class="gitter" x1="${L}" x2="${breite}" y1="${y}" y2="${y}"/><text x="${L - 6}" y="${y + 4}" text-anchor="end">${format((top * i) / 4)}</text>`;
  }
  monate.forEach((m, i) => {
    let y = O + H;
    const x = L + i * B + 10;
    reihen.forEach((r, j) => {
      const v = r.werte[m] || 0;
      if (!v) return;
      const h = (v / top) * H;
      y -= h;
      svg += `<rect x="${x}" y="${y}" width="${B - 20}" height="${h}" rx="2" fill="${farben[j % farben.length]}"><title>${esc(r.name)}: ${format(v)}</title></rect>`;
    });
    const [jj, mm] = m.split("-");
    svg += `<text x="${x + (B - 20) / 2}" y="${O + H + 18}" text-anchor="middle">${mm}/${jj.slice(2)}</text>`;
  });
  return `<div class="diagramm">${svg}</svg></div>`;
}
const REIHEN_FARBEN = ["var(--k-bauteil)", "var(--k-tower)", "var(--k-purge)", "var(--k-support)", "#6a7fb5", "#a06ab5", "var(--k-sonst)"];

SEITEN.auswertung = async (el) => {
  const [a, einst] = await Promise.all([api("auswertung"), api("einstellungen")]);
  const monate = [...new Set(a.verbrauch.map((v) => v.monat))].sort();
  const materialien = [...new Set(a.verbrauch.map((v) => v.material))].sort();
  const reihen = materialien.map((m) => ({ name: m, werte: Object.fromEntries(a.verbrauch.filter((v) => v.material === m).map((v) => [v.monat, v.gramm])) }));
  const kostenReihen = [{ name: "Kosten", werte: Object.fromEntries(monate.map((m) => [m, a.verbrauch.filter((v) => v.monat === m).reduce((s, v) => s + v.kosten, 0)])) }];
  el.innerHTML = `<div class="kopf"><h1>Auswertung</h1></div>
    <div class="raster raster-2">
      <div class="karte"><h3>Verbrauch pro Monat</h3>
        <div class="legende">${materialien.map((m, i) => `<span><i style="background:${REIHEN_FARBEN[i % REIHEN_FARBEN.length]}"></i>${esc(m)}</span>`).join("")}</div>
        ${balkenDiagramm(monate, reihen, REIHEN_FARBEN, (x) => (x === 0 ? "0" : gramm(x)))}</div>
      <div class="karte"><h3>Kosten pro Monat</h3><div class="legende"><span>laut €/kg der Filamente</span></div>${balkenDiagramm(monate, kostenReihen, ["var(--k-tower)"], (x) => zahl(x, x > 0 && x < 10 && x % 1 ? 1 : 0) + " €")}</div>
    </div>
    <h2>Abfall: Purge und Prime Tower</h2>
    <div class="karte">
      ${a.abfall.length ? `<p>Im Schnitt landen <strong>${zahl(a.abfall_schnitt * 100, 0)} %</strong> des Filaments nicht im Bauteil, sondern in Purge und Prime Tower (ausgewertet: ${a.abfall.length} ${a.abfall.length === 1 ? "Druck" : "Drucke"}).</p>${legende()}
      <table><thead><tr><th>Datum</th><th class="zahl">Gramm</th><th>Aufteilung</th><th class="zahl">Abfall</th></tr></thead><tbody>
      ${a.abfall.slice().reverse().slice(0, 30).map((x) => `<tr><td>${datum(x.datum)}</td><td class="zahl">${gramm(x.gramm)}</td><td style="width:45%">${stapel(x.aufteilung)}</td><td class="zahl">${zahl(x.abfall_anteil * 100, 0)} %</td></tr>`).join("")}</tbody></table>`
      : `<div class="leer-hinweis">Noch keine Drucke mit Aufteilung.</div>`}</div>
    <h2>Wiegen: Stimmen die Schätzwerte?</h2>
    <div class="karte">
      ${a.schaetzfehler !== null ? `<p>Über ${a.schaetzfehler_n} Wiegung(en) war der tatsächliche Verbrauch im Schnitt <strong>${zahl(Math.abs(a.schaetzfehler) * 100, 1)} % ${a.schaetzfehler >= 0 ? "höher" : "niedriger"}</strong> als von Bambu Studio geschätzt.</p>`
        : `<p class="leise">Sobald du eine Spule nach mindestens 20 g Verbrauch wiegst, steht hier, wie genau die Schätzung von Bambu Studio ist.</p>`}
      ${a.wiegungen.length ? `<table><thead><tr><th>Datum</th><th>Spule</th><th class="zahl">Brutto</th><th class="zahl">Netto</th><th class="zahl">Berechnet</th><th class="zahl">Abweichung</th></tr></thead><tbody>
        ${a.wiegungen.map((w) => `<tr><td>${datum(w.datum)}</td><td>${punkt(w.farbcode)} #${w.nummer} ${esc(w.hersteller)} ${esc(w.material)}</td><td class="zahl">${gramm(w.brutto)}</td><td class="zahl">${gramm(w.netto)}</td><td class="zahl">${gramm(w.berechnet)}</td><td class="zahl">${w.abweichung > 0 ? "+" : ""}${gramm(w.abweichung)}</td></tr>`).join("")}</tbody></table>` : ""}
    </div>
    <h2>Einstellungen</h2>
    <div class="karte"><div class="formular">
      <label class="feld">Warnung unter (g)<input data-e="warnschwelle_g" class="zahl" value="${esc(einst.warnschwelle_g)}" style="width:100%"></label>
      <label class="feld">Gleichen Kandidaten ersetzen innerhalb (Stunden)<input data-e="ersetzen_stunden" class="zahl" value="${esc(einst.ersetzen_stunden)}" style="width:100%"></label>
      <label class="feld">„Vermutlich nicht gedruckt“ nach (Tagen)<input data-e="alt_tage" class="zahl" value="${esc(einst.alt_tage)}" style="width:100%"></label>
      <label class="feld" title="Bei gleicher Filament-ID gilt die ähnlichste Farbe als passend, solange der Abstand unter diesem Wert liegt. 0 = nur exakter Farbcode. Schwarz zu Anthrazit (#1A1A1A) ≈ 80, Rot zu Orange ≈ 165.">Farbtoleranz bei der Zuordnung (0 = exakt)<input data-e="farbtoleranz" class="zahl" value="${esc(einst.farbtoleranz)}" style="width:100%"></label>
    </div></div>`;
  $$("[data-e]", el).forEach((x) => x.onchange = () => versuch(() => api("einstellung_setzen", x.dataset.e, x.value), "Gespeichert"));
};

// ---------------------------------------------------------------- Start
(async () => {
  await bruecke();
  await navigiere();
  startDialog();
})();
