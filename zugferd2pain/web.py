"""Lokale Web-Oberfläche (nur auf diesem Rechner erreichbar)."""
from __future__ import annotations

import csv
import datetime as dt
import functools
import hmac
import io
import json
import re
import secrets
import threading
import time
import webbrowser
from decimal import InvalidOperation
from urllib.parse import urlparse

from flask import Flask, Response, abort, g, redirect, render_template_string, request, session, url_for

from . import datei_lesen, duplikate_markieren
from . import datenordner
from . import konfiguration as kfg
from .anzeige import betrag_de, betrag_lesen, datum_de, zeit_de
from .historie import Historie
from .tresor import Tresor, TresorFehler, TresorGesperrt
from . import tresor as tr
from .dk_regeln import MAX_VORLAUF_TAGE
from .pain001 import ausfuehrungsdatum, erzeugen

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
app.secret_key = secrets.token_bytes(32)  # neu bei jedem Programmstart: Neustart meldet alle ab
app.config.update(SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_NAME="z2p_sitzung")

TRESOR = Tresor()
SITZUNGEN: dict[str, dict] = {}   # Sitzungs-Token -> {"name", "admin", "zuletzt"}
LEERLAUF_MINUTEN = 30             # automatische Abmeldung nach so vielen Minuten ohne Aktivität
ERLAUBTE_HOSTS = {"127.0.0.1", "localhost"}
OFFENE_SEITEN = {"anmelden", "einrichten", "wiederherstellen", "static"}
_LETZTE_BEREINIGUNG: dict[str, dt.date] = {}
STAPEL: dict[str, list] = {}  # Token -> Liste von Zahlungen (nur im Arbeitsspeicher)
BEKANNT_BIS: dict[str, int] = {}  # Token -> letzte protokollierte Zahlung bei der Prüfung auf Doppelzahlungen


def _zahl_de(wert) -> str:
    """Menge oder Prozentsatz ohne überflüssige Nullen: 1.5 -> "1,5", 19.00 -> "19"."""
    if wert is None:
        return ""
    text = format(wert.normalize() if hasattr(wert, "normalize") else wert, "f")
    return text.replace(".", ",")


app.jinja_env.filters.update(betrag=betrag_de, datum=datum_de, zeit=zeit_de, zahl=_zahl_de)

HELL = """--hg:#f4f5f7; --flaeche:#fff; --flaeche2:#f8f9fb; --text:#1c1f23; --text2:#5b636e; --text3:#4a5560;
   --rand:#d0d4da; --linie:#eceef1; --blau:#1f5fbf; --knopf:#1f5fbf; --blau-hg:#eaf1fc; --gruen:#1a7f37; --rot:#c62828;
   --gelb:#8a6100; --gelb-hg:#fff8e1; --aus:#a9b4c2; --sort:#a0a7b0; --schatten:rgba(0,0,0,.22); --seite:#fbfbfc; color-scheme:light;"""
DUNKEL = """--hg:#14171c; --flaeche:#1c2026; --flaeche2:#22272e; --text:#e3e6ea; --text2:#9aa3ae; --text3:#b0b8c2;
   --rand:#363d47; --linie:#2a3038; --blau:#82adff; --knopf:#2f6bd0; --blau-hg:#1d2a40; --gruen:#5cc88a; --rot:#ff7b72;
   --gelb:#e3b341; --gelb-hg:#352c12; --aus:#454d58; --sort:#5f6874; --schatten:rgba(0,0,0,.6); --seite:#181b21; color-scheme:dark;"""

BASIS = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rechnungsbote</title>
<script>/* Farbschema vor dem ersten Zeichnen setzen, damit nichts aufblitzt */
try { document.documentElement.dataset.schema = localStorage.getItem('rechnungsbote-schema') || 'system'; } catch (e) {}</script>
<style>
 :root { """ + HELL + """ }
 @media (prefers-color-scheme: dark) { :root:not([data-schema=hell]) { """ + DUNKEL + """ } }
 :root[data-schema=dunkel] { """ + DUNKEL + """ }
 body { font-family: system-ui, Segoe UI, sans-serif; margin:0; background:var(--hg); color:var(--text); }
 a { color:var(--blau); }
 .rahmen { display:flex; min-height:100vh; }
 nav.seite { flex:0 0 240px; box-sizing:border-box; background:var(--seite); border-right:1px solid var(--rand); padding:20px 14px;
             display:flex; flex-direction:column; gap:20px; position:sticky; top:0; height:100vh; overflow-y:auto; }
 nav.seite .marke { padding:0 10px; }
 nav.seite .marke b { display:block; font-size:19px; }
 nav.seite .marke span { display:block; margin-top:3px; white-space:nowrap; }
 nav.seite ul { list-style:none; margin:0; padding:0; display:flex; flex-direction:column; gap:2px; }
 nav.seite ul a { display:flex; align-items:center; gap:10px; padding:8px 10px; border-radius:6px; color:var(--text); text-decoration:none; font-size:14px; }
 nav.seite ul a:hover { background:var(--blau-hg); }
 nav.seite ul a[aria-current=page] { background:var(--blau-hg); color:var(--blau); font-weight:600; }
 nav.seite svg { width:18px; height:18px; flex:none; fill:none; stroke:currentColor; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; }
 nav.seite .unten { margin-top:auto; display:flex; flex-direction:column; gap:12px; }
 nav.seite .wer { display:flex; align-items:center; justify-content:space-between; gap:8px; padding:0 4px 0 10px; font-size:14px; }
 .schema { display:flex; background:var(--flaeche2); border:1px solid var(--rand); border-radius:8px; padding:3px; gap:2px; }
 .schema button { flex:1; display:flex; flex-direction:column; align-items:center; gap:2px; background:none; color:var(--text2);
                  border-radius:6px; padding:5px 4px; font-size:11px; }
 .schema button:hover { color:var(--text); }
 .schema button[aria-pressed=true] { background:var(--flaeche); color:var(--text); box-shadow:0 1px 2px var(--schatten); }
 .schema svg { width:16px; height:16px; }
 main { flex:1; min-width:0; max-width:1440px; margin:24px auto; padding:0 24px; box-sizing:border-box; }
 @media (max-width: 760px) {
  .rahmen { display:block; }
  nav.seite { position:static; height:auto; flex-direction:row; flex-wrap:wrap; align-items:center; gap:10px 16px;
              border-right:0; border-bottom:1px solid var(--rand); padding:12px 16px; }
  nav.seite .marke { padding:0; } nav.seite .marke span { display:none; }
  nav.seite ul { flex-direction:row; flex-wrap:wrap; }
  nav.seite .unten { margin-top:0; flex-direction:row; flex-wrap:wrap; align-items:center; }
  main { padding:0 16px; }
 }
 .karte { background:var(--flaeche); border:1px solid var(--rand); border-radius:8px; padding:16px 20px; margin-bottom:16px; }
 table { border-collapse: collapse; width:100%; font-size:14px; }
 th, td { text-align:left; padding:8px; border-bottom:1px solid var(--linie); vertical-align:top; }
 th { background:var(--flaeche2); }
 .fehler { color:var(--rot); } .hinweis { color:var(--text3); } .warnung { color:var(--gelb); font-weight:600; } .ok { color:var(--gruen); }
 input.iban { width:210px; }
 .klein { font-size:12px; color:var(--text2); }
 input[type=text], input[type=date], input[type=password], input[type=search], input[type=number], select {
   padding:6px 8px; border:1px solid var(--rand); border-radius:4px; font-size:14px; background:var(--flaeche); color:var(--text); }
 input.betrag { width:100px; text-align:right; } input.vz { width:220px; }
 .scroll { overflow-x:auto; }
 button { background:var(--knopf); color:#fff; border:0; border-radius:6px; padding:9px 16px; font-size:14px; cursor:pointer; font-family:inherit; }
 button.leise { background:var(--flaeche); color:var(--blau); border:1px solid var(--rand); padding:5px 10px; }
 button.leise:hover { border-color:var(--blau); }
 button.gefahr { background:var(--rot); color:#fff; }
 button:disabled { background:var(--aus); cursor:default; }
 .schmal { max-width:460px; margin:40px auto; }
 .wkey { font-family:ui-monospace, Consolas, monospace; font-size:20px; letter-spacing:1px; background:var(--gelb-hg); padding:12px; border-radius:6px; }
 .rechts { text-align:right; } .nw { white-space:nowrap; }
 th.sortierkopf { cursor:pointer; user-select:none; white-space:nowrap; }
 th.sortierkopf::after { content:' ⇅'; color:var(--sort); font-weight:normal; }
 th.sortierkopf[data-richtung=auf]::after { content:' ▲'; color:var(--blau); }
 th.sortierkopf[data-richtung=ab]::after { content:' ▼'; color:var(--blau); }
 tr.gruppe td { background:var(--blau-hg); font-weight:600; cursor:pointer; }
 label.feld { display:block; margin:10px 0 4px; font-weight:600; }
 .zeile { display:flex; gap:16px; flex-wrap:wrap; }
 .knopfleiste { display:flex; gap:12px; flex-wrap:wrap; align-items:center; }
 .ablage { display:block; position:relative; border:2px dashed var(--rand); border-radius:8px; padding:28px 16px; text-align:center;
          color:var(--text3); background:var(--flaeche2); cursor:pointer; transition: background .15s, border-color .15s; }
 .ablage:hover, .ablage:focus-within { border-color:var(--blau); }
 .ablage.ueber { border-color:var(--blau); background:var(--blau-hg); }
 .ablage.gefuellt, .ablage.gefuellt:hover, .ablage.gefuellt:focus-within { border-style:solid; border-color:var(--gruen); }
 .ablage input[type=file] { position:absolute; inset:0; width:100%; height:100%; opacity:0; pointer-events:none; }
 .ablage-text b { color:var(--blau); font-size:16px; }
 .ablage-liste { margin-top:12px; border:1px solid var(--rand); border-radius:8px; padding:10px 14px; background:var(--flaeche2); }
 .ablage-liste b { font-size:14px; }
 .ablage-liste .klein { margin-left:8px; }
 .ablage-liste ol { margin:8px 0 0; padding-left:2.6em; max-height:260px; overflow-y:auto; font-size:13px; line-height:1.6; }
 .ablage-liste li { word-break:break-word; }
 dialog.details { width:min(900px, calc(100vw - 32px)); max-height:calc(100vh - 48px); padding:0; border:1px solid var(--rand);
                  border-radius:8px; box-shadow:0 12px 40px var(--schatten); background:var(--flaeche); color:var(--text); }
 dialog.details::backdrop { background:rgba(10,12,16,.5); }
 dialog.details .kopf { position:sticky; top:0; display:flex; align-items:center; gap:12px; background:var(--flaeche);
                        border-bottom:1px solid var(--rand); padding:12px 20px; }
 dialog.details .kopf h2 { margin:0; font-size:17px; margin-right:auto; }
 dialog.details .kopf button.zu { background:none; color:var(--text2); font-size:22px; line-height:1; padding:2px 8px; }
 dialog.details .inhalt { padding:8px 20px 20px; }
 .rechnung h3 { font-size:14px; margin:18px 0 6px; color:var(--text3); text-transform:uppercase; letter-spacing:.04em; }
 .rechnung dl { display:grid; grid-template-columns:max-content 1fr; gap:4px 20px; margin:0; font-size:14px; }
 .rechnung dt { color:var(--text2); min-width:170px; } .rechnung dd { margin:0; word-break:break-word; }
 .rechnung table td, .rechnung table th { padding:5px 8px; }
 .rechnung .summe { font-weight:600; }
 a.details-link { display:inline-block; margin:6px 0 2px; padding:3px 10px; font-size:13px; color:var(--blau); background:var(--flaeche);
                  border:1px solid var(--rand); border-radius:6px; text-decoration:none; white-space:nowrap; }
 a.details-link:hover { border-color:var(--blau); background:var(--blau-hg); }
 .druck-titel { display:none; }
 @media print {
  :root, :root[data-schema] { """ + HELL + """ }
  body { background:#fff; font-size:12px; }
  .rahmen { display:block; }
  nav.seite, .nicht-drucken, button, a.details-link, .wahl, form[method=get] { display:none !important; }
  main { margin:0; padding:0; max-width:none; }
  .karte { border:0; padding:0; margin:0 0 12px; }
  .scroll { overflow:visible; }
  a { color:inherit; text-decoration:none; }
  th { background:none; border-bottom:1.5px solid #000; }
  th.sortierkopf::after { content:none !important; }
  tr { break-inside:avoid; }
  .druck-titel { display:block; font-size:11px; color:#555; margin-bottom:10px; }
  /* Rechnungsdetails aus dem Overlay drucken: nur der Dialog */
  body.druck-dialog > :not(dialog) { display:none !important; }
  body.druck-dialog dialog.details { position:static; display:block; width:auto; max-height:none; overflow:visible; border:0; box-shadow:none; margin:0; }
  body.druck-dialog dialog.details::backdrop { display:none; }
  dialog.details .kopf { position:static; padding:0 0 8px; }
  dialog.details .inhalt { padding:0; }
  /* Ausgewählte Zeilen einer Tabelle drucken */
  body.druck-auswahl main > :not(.druck-ziel) { display:none !important; }
  body.druck-auswahl .druck-ziel > :not(h2):not(.druck-titel):not(.scroll) { display:none !important; }
  body.druck-auswahl tr.druck-aus, body.druck-auswahl tr.gruppe { display:none !important; }
  body.druck-auswahl tr.daten[hidden]:not(.druck-aus) { display:table-row !important; }
 }
</style></head><body>
<div class="rahmen">
<nav class="seite" aria-label="Hauptmenü">
 <div class="marke"><b>Rechnungsbote</b><span class="klein">E-Rechnung → SEPA-Überweisung</span></div>
 {% if g.benutzer %}<ul>
  <li><a href="{{ url_for('start') }}" {% if request.endpoint in ('start', 'pruefen') %}aria-current="page"{% endif %}>
   <svg viewBox="0 0 24 24"><path d="M12 15V4M7 9l5-5 5 5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/></svg>Rechnungen hochladen</a></li>
  <li><a href="{{ url_for('historie') }}" {% if request.endpoint == 'historie' %}aria-current="page"{% endif %}>
   <svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h10"/></svg>Lieferanten &amp; Historie</a></li>
  {# Zahnrad-Symbol "settings" aus Lucide (https://lucide.dev)
     SPDX-SnippetBegin
     SPDX-License-Identifier: ISC
     SPDX-SnippetCopyrightText: 2026 Lucide Icons and Contributors
  #}
  {% if g.benutzer.admin %}<li><a href="{{ url_for('einstellungen') }}" {% if request.endpoint == 'einstellungen' %}aria-current="page"{% endif %}>
   <svg viewBox="0 0 24 24"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg>Einstellungen</a></li>{% endif %}
  {# SPDX-SnippetEnd #}
  <li><a href="{{ url_for('konto') }}" {% if request.endpoint == 'konto' %}aria-current="page"{% endif %}>
   <svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0M16 4.5a3.5 3.5 0 0 1 0 7M18 14a6 6 0 0 1 3.5 6"/></svg>Benutzer</a></li>
 </ul>{% endif %}
 <div class="unten">
  <div class="schema" role="group" aria-label="Farbschema">
   <button type="button" data-schema="system" title="Wie das Betriebssystem"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M8 20h8M12 16v4"/></svg>System</button>
   <button type="button" data-schema="hell" title="Helles Farbschema"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>Hell</button>
   <button type="button" data-schema="dunkel" title="Dunkles Farbschema"><svg viewBox="0 0 24 24"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/></svg>Dunkel</button>
  </div>
  {% if g.benutzer %}<form method="post" action="{{ url_for('abmelden') }}" class="wer" style="margin:0"><span>{{ g.benutzer.name }}</span> <button type="submit" class="leise">Abmelden</button></form>{% endif %}
 </div>
</nav>
<main>{% block inhalt %}{% endblock %}</main>
</div>
<script>
(function () {
  const knoepfe = document.querySelectorAll('.schema button');
  function setzen(wert) {
    document.documentElement.dataset.schema = wert;
    knoepfe.forEach(b => b.setAttribute('aria-pressed', b.dataset.schema === wert));
  }
  knoepfe.forEach(b => b.addEventListener('click', () => {
    setzen(b.dataset.schema);
    try { localStorage.setItem('rechnungsbote-schema', b.dataset.schema); } catch (e) {}
  }));
  setzen(document.documentElement.dataset.schema || 'system');
})();
/* Ausgewählte Zeilen einer Tabelle drucken (Historie) */
function auswahlDrucken(tabelleId) {
  const tabelle = document.getElementById(tabelleId), karte = tabelle.closest('.karte');
  const zeilen = Array.from(tabelle.querySelectorAll('tbody tr.daten'));
  const gewaehlt = zeilen.filter(z => { const cb = z.querySelector('input[name=auswahl]'); return cb && cb.checked; });
  if (!gewaehlt.length) { alert('Bitte zuerst Zeilen auswählen (Haken links, oben in der Kopfzeile: alle).'); return; }
  zeilen.forEach(z => z.classList.toggle('druck-aus', !gewaehlt.includes(z)));
  let titel = 'Rechnungsbote · ' + gewaehlt.length + (gewaehlt.length === 1 ? ' Eintrag' : ' Einträge');
  if (gewaehlt[0].dataset.betrag !== undefined) {
    const summe = gewaehlt.reduce((s, z) => s + (parseFloat(z.dataset.betrag) || 0), 0);
    titel += ' · Summe ' + summe.toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' EUR';
  }
  karte.querySelector('.druck-titel').textContent = titel + ' · gedruckt am '
    + new Date().toLocaleString('de-DE', { dateStyle: 'medium', timeStyle: 'short' });
  karte.classList.add('druck-ziel'); document.body.classList.add('druck-auswahl');
  window.addEventListener('afterprint', function aufraeumen() {
    document.body.classList.remove('druck-auswahl'); karte.classList.remove('druck-ziel');
    zeilen.forEach(z => z.classList.remove('druck-aus'));
    window.removeEventListener('afterprint', aufraeumen);
  });
  window.print();
}
</script>
</body></html>"""


_POST_FORMULAR = re.compile(r'(<form\b[^>]*\bmethod="post"[^>]*>)')
CSRF_FELD = "_csrf"


def csrf_token() -> str:
    """Zufälliges Token je Browser-Sitzung; jedes POST-Formular muss es mitsenden."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


def _seite(inhalt: str, **kw):
    vorlage = BASIS.replace("{% block inhalt %}{% endblock %}", inhalt)
    # In jedes POST-Formular automatisch das CSRF-Token einsetzen
    vorlage = _POST_FORMULAR.sub(r'\1<input type="hidden" name="%s" value="{{ csrf_token() }}">' % CSRF_FELD, vorlage)
    return render_template_string(vorlage, **kw)


def _herkunft_erlaubt() -> bool:
    """Origin (ersatzweise Referer) muss genau diese Seite sein, inklusive Port."""
    herkunft = request.headers.get("Origin") or request.headers.get("Referer")
    if not herkunft:
        return True  # kein Browser-Formular einer fremden Seite; das CSRF-Token schützt trotzdem
    teile = urlparse(herkunft)
    return teile.scheme == "http" and teile.netloc == request.host


# ---------------------------------------------------------------------- Anmeldung und Schutz
def _sitzung_beenden(token: str | None) -> None:
    SITZUNGEN.pop(token or "", None)
    if not SITZUNGEN:  # niemand mehr angemeldet: Tresor sperren, Daten aus dem Arbeitsspeicher entfernen
        TRESOR.sperren()
        STAPEL.clear()
        BEKANNT_BIS.clear()


def _sitzung_starten(benutzer: dict) -> None:
    token = secrets.token_urlsafe(24)
    SITZUNGEN[token] = {"name": benutzer["name"], "admin": benutzer["admin"], "zuletzt": time.monotonic()}
    session.clear()
    session["t"] = token
    session["csrf"] = secrets.token_urlsafe(32)  # neues Token nach der Anmeldung
    _automatisch_loeschen()


def _abgelaufene_entfernen() -> None:
    grenze = time.monotonic() - LEERLAUF_MINUTEN * 60
    for token, s in list(SITZUNGEN.items()):
        if s["zuletzt"] < grenze:
            _sitzung_beenden(token)


@app.before_request
def _schutz():
    # Nur lokal: schützt vor DNS-Rebinding und vor Formularen fremder Webseiten.
    if (request.host or "").rsplit(":", 1)[0].strip("[]") not in ERLAUBTE_HOSTS:
        abort(403)
    if request.method == "POST":
        # Schutz vor Formularen anderer Seiten, auch von anderen Ports auf 127.0.0.1 (CSRF)
        if not _herkunft_erlaubt():
            abort(403)
        gesendet = request.form.get(CSRF_FELD, "")
        erwartet = session.get("csrf", "")
        if not erwartet or not hmac.compare_digest(gesendet, erwartet):
            abort(403)
    g.benutzer = None
    _abgelaufene_entfernen()
    s = SITZUNGEN.get(session.get("t", ""))
    if s and TRESOR.offen:
        s["zuletzt"] = time.monotonic()
        g.benutzer = s
        _automatisch_loeschen()
    if request.endpoint in OFFENE_SEITEN:
        return None
    if not TRESOR.existiert():
        return redirect(url_for("einrichten"))
    if g.benutzer is None:
        return redirect(url_for("anmelden", weiter=request.full_path if request.method == "GET" else None))
    return None


@app.after_request
def _kopfzeilen(antwort):
    antwort.headers.setdefault("X-Frame-Options", "DENY")
    antwort.headers.setdefault("X-Content-Type-Options", "nosniff")
    antwort.headers.setdefault("Referrer-Policy", "same-origin")
    antwort.headers.setdefault("Cache-Control", "no-store")
    return antwort


@app.errorhandler(TresorGesperrt)
def _gesperrt(_):
    return redirect(url_for("anmelden"))


def nur_admin(f):
    @functools.wraps(f)
    def huelle(*a, **kw):
        if not (g.benutzer and g.benutzer["admin"]):
            abort(403)
        return f(*a, **kw)
    return huelle


def _automatisch_loeschen() -> None:
    """Löschfristen anwenden: nach der Anmeldung und danach einmal am Tag."""
    heute = dt.date.today()
    if not TRESOR.offen or _LETZTE_BEREINIGUNG.get("tag") == heute:
        return
    o = kfg.laden().optionen
    Historie(TRESOR).aufraeumen(o.loeschen_lieferanten_jahre, o.loeschen_ueberweisungen_jahre)
    _LETZTE_BEREINIGUNG["tag"] = heute


def _sicheres_ziel(ziel: str | None) -> str:
    """Nur Pfade dieser Seite als Ziel nach der Anmeldung zulassen (kein offener Redirect).

    Browser lesen "\\" wie "/" und überspringen Tabulatoren und Zeilenumbrüche, aus "/\\x.de"
    oder "/\t/x.de" würde also "//x.de" (eine fremde Seite). Deshalb werden diese Zeichen zuerst
    entfernt und danach geprüft, dass weder Schema noch Host übrig bleiben (Muster aus der
    CodeQL-Dokumentation zu py/url-redirection).
    """
    ziel = re.sub(r"[\x00-\x1f\x7f]", "", ziel or "")
    ziel = ziel.replace("\\", "").rstrip("?")
    if ziel.startswith("/") and not urlparse(ziel).netloc and not urlparse(ziel).scheme:
        return ziel
    return url_for("start")


@app.route("/einrichten", methods=["GET", "POST"])
def einrichten():
    if TRESOR.existiert():
        return redirect(url_for("anmelden"))
    meldung = None
    if request.method == "POST":
        f = request.form
        if f.get("passwort") != f.get("passwort2"):
            meldung = "Die beiden Passwörter stimmen nicht überein."
        else:
            try:
                wkey = TRESOR.einrichten(f.get("name", ""), f.get("passwort", ""))
            except TresorFehler as e:
                meldung = str(e)
            else:
                benutzer = TRESOR.benutzer()[0]
                Historie(TRESOR)
                _sitzung_starten(benutzer)
                g.benutzer = SITZUNGEN[session["t"]]
                return _wkey_seite(wkey)
    return _seite(
        """
<div class="karte schmal">
 <h2>Erstmalig einrichten</h2>
 <p>Lieferantenstamm und Historie enthalten personenbezogene Daten und werden deshalb verschlüsselt gespeichert.
  Lege jetzt den ersten Benutzer an. Er ist Administrator und kann weitere Benutzer anlegen.</p>
 {% if meldung %}<p class="fehler">{{ meldung }}</p>{% endif %}
 <form method="post">
  <label class="feld">Benutzername</label><input type="text" name="name" required autofocus value="{{ request.form.get('name', '') }}">
  <label class="feld">Passwort (mindestens {{ min }} Zeichen)</label><input type="password" name="passwort" required minlength="{{ min }}" autocomplete="new-password">
  <label class="feld">Passwort wiederholen</label><input type="password" name="passwort2" required minlength="{{ min }}" autocomplete="new-password">
  <p><button type="submit">Einrichten</button></p>
 </form>
</div>""",
        meldung=meldung, min=tr.MIN_PASSWORT,
    )


def _wkey_seite(wkey: str, hinweis: str = ""):
    return _seite(
        """
<div class="karte schmal">
 <h2>Wiederherstellungsschlüssel</h2>
 {% if hinweis %}<p class="ok">{{ hinweis }}</p>{% endif %}
 <p>Mit diesem Schlüssel lässt sich ein neues Passwort setzen, falls alle Passwörter vergessen sind.
  <b>Er wird nur dieses eine Mal angezeigt.</b> Bitte ausdrucken oder abschreiben und getrennt vom Rechner sicher aufbewahren
  (z. B. im Tresor oder Passwortmanager). Ohne Passwort und ohne diesen Schlüssel sind die Daten verloren.</p>
 <p class="wkey">{{ wkey }}</p>
 <p><a href="{{ url_for('start') }}"><button type="button">Ich habe den Schlüssel notiert, weiter</button></a></p>
</div>""",
        wkey=wkey, hinweis=hinweis,
    )


@app.route("/anmelden", methods=["GET", "POST"])
def anmelden():
    if not TRESOR.existiert():
        return redirect(url_for("einrichten"))
    meldung = None
    if request.method == "POST":
        try:
            benutzer = TRESOR.anmelden(request.form.get("name", ""), request.form.get("passwort", ""))
        except TresorFehler as e:
            time.sleep(1)  # bremst das Durchprobieren von Passwörtern
            meldung = str(e)
        else:
            _sitzung_starten(benutzer)
            return redirect(_sicheres_ziel(request.args.get("weiter")))
    return _seite(
        """
<div class="karte schmal">
 <h2>Anmelden</h2>
 {% if meldung %}<p class="fehler">{{ meldung }}</p>{% endif %}
 <form method="post">
  <label class="feld">Benutzername</label><input type="text" name="name" required autofocus autocomplete="username" value="{{ request.form.get('name', '') }}">
  <label class="feld">Passwort</label><input type="password" name="passwort" required autocomplete="current-password">
  <p><button type="submit">Anmelden</button></p>
 </form>
 <p class="klein">Nach {{ leerlauf }} Minuten ohne Aktivität wird automatisch abgemeldet.
  <a href="{{ url_for('wiederherstellen') }}">Passwort vergessen?</a></p>
</div>""",
        meldung=meldung, leerlauf=LEERLAUF_MINUTEN,
    )


@app.post("/abmelden")
def abmelden():
    _sitzung_beenden(session.get("t"))
    session.clear()
    return redirect(url_for("anmelden"))


@app.route("/wiederherstellen", methods=["GET", "POST"])
def wiederherstellen():
    if not TRESOR.existiert():
        return redirect(url_for("einrichten"))
    meldung = None
    if request.method == "POST":
        f = request.form
        if f.get("passwort") != f.get("passwort2"):
            meldung = "Die beiden Passwörter stimmen nicht überein."
        else:
            try:
                benutzer = TRESOR.wiederherstellen(f.get("name", ""), f.get("wkey", ""), f.get("passwort", ""))
            except TresorFehler as e:
                time.sleep(1)
                meldung = str(e)
            else:
                _sitzung_starten(benutzer)
                return redirect(url_for("start"))
    return _seite(
        """
<div class="karte schmal">
 <h2>Neues Passwort mit Wiederherstellungsschlüssel</h2>
 <p class="klein">Hat ein anderer Administrator noch Zugang, kann er das Passwort auch unter „Benutzer“ neu setzen.</p>
 {% if meldung %}<p class="fehler">{{ meldung }}</p>{% endif %}
 <form method="post">
  <label class="feld">Benutzername</label><input type="text" name="name" required value="{{ request.form.get('name', '') }}">
  <label class="feld">Wiederherstellungsschlüssel</label><input type="text" name="wkey" required size="45" autocomplete="off">
  <label class="feld">Neues Passwort (mindestens {{ min }} Zeichen)</label><input type="password" name="passwort" required minlength="{{ min }}" autocomplete="new-password">
  <label class="feld">Neues Passwort wiederholen</label><input type="password" name="passwort2" required minlength="{{ min }}" autocomplete="new-password">
  <p><button type="submit">Passwort setzen und anmelden</button></p>
 </form>
</div>""",
        meldung=meldung, min=tr.MIN_PASSWORT,
    )


@app.route("/benutzer", methods=["GET", "POST"])
def konto():
    meldung = ok = None
    ich = g.benutzer
    if request.method == "POST":
        f = request.form
        aktion = f.get("aktion")
        try:
            if aktion == "eigenes_passwort":
                TRESOR.anmelden(ich["name"], f.get("alt", ""))  # altes Passwort bestätigen
                if f.get("passwort") != f.get("passwort2"):
                    raise TresorFehler("Die beiden neuen Passwörter stimmen nicht überein.")
                TRESOR.passwort_setzen(ich["name"], f.get("passwort", ""))
                ok = "Dein Passwort wurde geändert."
            elif not ich["admin"]:
                abort(403)
            elif aktion == "anlegen":
                TRESOR.benutzer_anlegen(f.get("name", ""), f.get("passwort", ""), admin=f.get("admin") == "1")
                ok = f"Benutzer {f.get('name', '').strip()} wurde angelegt."
            elif aktion == "passwort":
                TRESOR.passwort_setzen(f.get("name", ""), f.get("passwort", ""))
                ok = f"Passwort für {f.get('name')} wurde neu gesetzt."
            elif aktion == "loeschen":
                if f.get("name", "").casefold() == ich["name"].casefold():
                    raise TresorFehler("Du kannst dich nicht selbst löschen.")
                TRESOR.benutzer_loeschen(f.get("name", ""))
                for token, s in list(SITZUNGEN.items()):
                    if s["name"].casefold() == f.get("name", "").casefold():
                        SITZUNGEN.pop(token, None)
                ok = f"Benutzer {f.get('name')} wurde gelöscht."
            elif aktion == "wkey":
                return _wkey_seite(TRESOR.neuer_wiederherstellungsschluessel(),
                                   "Der bisherige Wiederherstellungsschlüssel ist ab sofort ungültig.")
        except TresorFehler as e:
            meldung = str(e)
    return _seite(
        """
{% if meldung %}<div class="karte fehler">{{ meldung }}</div>{% endif %}
{% if ok %}<div class="karte ok">{{ ok }}</div>{% endif %}
<div class="karte">
 <h2>Eigenes Passwort ändern</h2>
 <form method="post" class="zeile"><input type="hidden" name="aktion" value="eigenes_passwort">
  <div><label class="feld">Bisheriges Passwort</label><input type="password" name="alt" required autocomplete="current-password"></div>
  <div><label class="feld">Neues Passwort</label><input type="password" name="passwort" required minlength="{{ min }}" autocomplete="new-password"></div>
  <div><label class="feld">Wiederholen</label><input type="password" name="passwort2" required minlength="{{ min }}" autocomplete="new-password"></div>
  <div style="align-self:end"><button type="submit">Ändern</button></div>
 </form>
</div>
{% if g.benutzer.admin %}
<div class="karte">
 <h2>Benutzer</h2>
 <p class="klein">Nur angemeldete Benutzer sehen Lieferantenstamm und Historie. Administratoren dürfen zusätzlich Einstellungen ändern,
  Daten löschen und Benutzer verwalten.</p>
 <table>
  <thead><tr><th>Name</th><th>Rolle</th><th>Neues Passwort setzen</th><th></th></tr></thead>
  <tbody>
  {% for b in benutzer %}<tr><td>{{ b.name }}</td><td>{{ 'Administrator' if b.admin else 'Benutzer' }}</td>
   <td><form method="post" class="zeile" style="gap:8px"><input type="hidden" name="aktion" value="passwort"><input type="hidden" name="name" value="{{ b.name }}">
     <input type="password" name="passwort" required minlength="{{ min }}" autocomplete="new-password" placeholder="neues Passwort"><button type="submit" class="leise">Setzen</button></form></td>
   <td>{% if b.name|lower != g.benutzer.name|lower %}<form method="post" data-name="{{ b.name }}" onsubmit="return confirm('Benutzer ' + this.dataset.name + ' wirklich löschen?')">
     <input type="hidden" name="aktion" value="loeschen"><input type="hidden" name="name" value="{{ b.name }}"><button type="submit" class="leise">Löschen</button></form>{% endif %}</td></tr>{% endfor %}
  </tbody>
 </table>
 <h3>Neuen Benutzer anlegen</h3>
 <form method="post" class="zeile"><input type="hidden" name="aktion" value="anlegen">
  <div><label class="feld">Benutzername</label><input type="text" name="name" required></div>
  <div><label class="feld">Passwort (mind. {{ min }} Zeichen)</label><input type="password" name="passwort" required minlength="{{ min }}" autocomplete="new-password"></div>
  <div style="align-self:end"><label><input type="checkbox" name="admin" value="1"> Administrator</label></div>
  <div style="align-self:end"><button type="submit">Anlegen</button></div>
 </form>
</div>
<div class="karte">
 <h2>Wiederherstellungsschlüssel</h2>
 <p class="klein">Erzeugt einen neuen Schlüssel und macht den bisherigen ungültig, z. B. wenn der alte verloren ging oder bekannt wurde.</p>
 <form method="post" onsubmit="return confirm('Neuen Wiederherstellungsschlüssel erzeugen? Der alte wird ungültig.')">
  <input type="hidden" name="aktion" value="wkey"><button type="submit" class="leise">Neuen Schlüssel erzeugen</button></form>
</div>
{% endif %}""",
        meldung=meldung, ok=ok, min=tr.MIN_PASSWORT, benutzer=TRESOR.benutzer(),
    )



@app.get("/")
def start():
    k = kfg.laden()
    return _seite(
        """
{% if fehlend %}<div class="karte fehler"><b>Auftraggeber noch nicht eingerichtet:</b> {{ fehlend|join(' ') }}
 {% if g.benutzer.admin %}<a href="{{ url_for('einstellungen') }}">Jetzt einrichten</a>{% else %}Diese Daten müssen von einem Administrator eingerichtet werden.{% endif %}</div>{% endif %}
<div class="karte">
 <h2>Rechnungen hochladen</h2>
 <p>ZUGFeRD-/Factur-X-PDFs oder XRechnung-XML-Dateien hierher ziehen oder auswählen. Mehrere Dateien gleichzeitig sind möglich.</p>
 <form method="post" action="{{ url_for('hochladen') }}" enctype="multipart/form-data" id="upload">
  <label class="ablage" id="ablage">
   <input type="file" name="dateien" id="dateien" multiple accept=".pdf,.xml" required>
   <span class="ablage-text"><b>Dateien hier ablegen</b><br>oder klicken, um Dateien auszuwählen</span>
  </label>
  <div class="ablage-liste" id="ablage-liste" hidden></div>
  <p><button type="submit" id="einlesen" disabled>Einlesen</button></p>
 </form>
</div>
<script>
(function () {
  const ablage = document.getElementById('ablage'), feld = document.getElementById('dateien');
  const liste = document.getElementById('ablage-liste'), knopf = document.getElementById('einlesen');
  const passt = f => /\\.(pdf|xml)$/i.test(f.name);
  function anzeigen(abgelehnt) {
    const n = feld.files.length;
    knopf.disabled = n === 0;
    liste.replaceChildren();
    liste.hidden = n === 0 && !abgelehnt;
    const kopf = document.createElement('b');
    kopf.textContent = n === 1 ? '1 Datei' : n + ' Dateien';
    liste.append(kopf);
    if (abgelehnt) {
      const hinweis = document.createElement('span');
      hinweis.className = 'klein warnung';
      hinweis.textContent = abgelehnt + (abgelehnt === 1 ? ' Datei' : ' Dateien') + ' übersprungen (nur PDF oder XML)';
      liste.append(hinweis);
    }
    if (n) {
      const ol = document.createElement('ol');
      Array.from(feld.files, f => f.name).forEach(name => { const li = document.createElement('li'); li.textContent = name; ol.append(li); });
      liste.append(ol);
    }
    ablage.classList.toggle('gefuellt', n > 0);
  }
  feld.addEventListener('change', () => anzeigen(0));
  // Daneben fallen gelassene Dateien sollen nicht vom Browser geöffnet werden
  window.addEventListener('dragover', e => e.preventDefault());
  window.addEventListener('drop', e => e.preventDefault());
  let tiefe = 0;
  ablage.addEventListener('dragenter', e => { e.preventDefault(); tiefe++; ablage.classList.add('ueber'); });
  ablage.addEventListener('dragleave', () => { if (--tiefe <= 0) { tiefe = 0; ablage.classList.remove('ueber'); } });
  ablage.addEventListener('dragover', e => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; });
  ablage.addEventListener('drop', e => {
    e.preventDefault(); tiefe = 0; ablage.classList.remove('ueber');
    const alle = Array.from(e.dataTransfer.files), dt = new DataTransfer();
    alle.filter(passt).forEach(f => dt.items.add(f));
    feld.files = dt.files;
    anzeigen(alle.length - dt.files.length);
  });
  anzeigen(0);  // z. B. nach "Zurück" im Browser
})();
</script>""",
        fehlend=k.fehlende_angaben(),
    )


@app.post("/hochladen")
def hochladen():
    zahlungen = []
    for f in request.files.getlist("dateien"):
        if f.filename:
            zahlungen.append(datei_lesen(f.filename, f.read()))
    duplikate_markieren(zahlungen)
    token = secrets.token_urlsafe(12)
    h = Historie(TRESOR)
    BEKANNT_BIS[token] = h.letzte_nummer()
    h.pruefen(zahlungen)
    STAPEL[token] = zahlungen
    return redirect(url_for("pruefen", token=token))


def _tage(z, k, heute):
    """Ausführungstag mit und ohne Skonto (für die Anzeige)."""
    if not (z.ok or z.nur_iban_fehlt):
        return None, None
    vorher = z.skonto_anwenden
    z.skonto_anwenden = bool(z.skonto)
    mit = ausfuehrungsdatum(z, k, heute)
    z.skonto_anwenden = False
    ohne = ausfuehrungsdatum(z, k, heute)
    z.skonto_anwenden = vorher
    return mit, ohne


@app.get("/pruefen/<token>")
def pruefen(token):
    zahlungen = STAPEL.get(token)
    if zahlungen is None:
        return redirect(url_for("start"))
    k = kfg.laden()
    heute = dt.date.today()
    zeilen = [(i, z, *_tage(z, k, heute)) for i, z in enumerate(zahlungen)]
    return _seite(
        """
{% if fehlend %}<div class="karte fehler"><b>Auftraggeber unvollständig:</b> {{ fehlend|join(' ') }}
 {% if g.benutzer.admin %}<a href="{{ url_for('einstellungen') }}">Einstellungen</a>{% else %}Diese Daten müssen von einem Administrator eingerichtet werden.{% endif %}</div>{% endif %}
{% if meldung %}<div class="karte fehler">{{ meldung }}</div>{% endif %}
<form method="post" action="{{ url_for('erzeugen_route', token=token) }}">
<div class="karte">
 <h2>Erkannte Rechnungen prüfen</h2>
 <p class="klein">{{ anzahl_ok }} von {{ zeilen|length }} Dateien können überwiesen werden.
  Rechnungen mit einer <span class="warnung">Warnung</span> sind nicht vorausgewählt; setze den Haken nur, wenn du sie geprüft hast.
  Betrag und Verwendungszweck lassen sich vor dem Erzeugen ändern.</p>
 <div class="scroll"><table>
  <tr><th></th><th>Datei / Rechnung</th><th>Empfänger</th><th>IBAN / BIC</th><th>Betrag (EUR)</th><th>Verwendungszweck</th><th>Ausführung</th></tr>
  {% for i, z, tag_mit, tag_ohne in zeilen %}
  {% set waehlbar = z.ok or z.nur_iban_fehlt %}
  <tr>
   <td>{% if waehlbar %}<input type="checkbox" name="auswahl" value="{{ i }}" {% if z.ok and not z.bestaetigen %}checked{% endif %}>{% endif %}</td>
   <td>{{ z.quelle }}<div class="klein">{{ z.format }}{% if z.rechnungsnummer %}<br>Nr. {{ z.rechnungsnummer }}{% endif %}{% if z.rechnungsdatum %} vom {{ z.rechnungsdatum.strftime('%d.%m.%Y') }}{% endif %}{% if z.faellig %}<br>fällig {{ z.faellig.strftime('%d.%m.%Y') }}{% endif %}</div>
     {% if z.details %}<a class="details-link" href="{{ url_for('details', token=token, i=i) }}" target="_blank" data-titel="{{ z.quelle }}">Details anzeigen</a>{% endif %}
     {% for w in z.bestaetigen %}<div class="warnung">⚠ {{ w }}</div>{% endfor %}
     {% for f in z.fehler %}{% if z.nur_iban_fehlt %}<div class="warnung">⚠ {{ f }} Bitte IBAN eintragen und Haken setzen.</div>{% else %}<div class="fehler">✖ {{ f }}</div>{% endif %}{% endfor %}
     {% for h in z.hinweise %}<div class="hinweis">ℹ {{ h }}</div>{% endfor %}
     {% if z.zahlungsbedingungen %}<div class="klein">Zahlungsbedingungen: {{ z.zahlungsbedingungen[:300] }}</div>{% endif %}</td>
   <td>{{ z.empfaenger }}{% if z.verkaeufer and z.verkaeufer != z.empfaenger %}<div class="klein">Rechnung von {{ z.verkaeufer }}</div>{% endif %}</td>
   <td>{% if z.nur_iban_fehlt %}<input type="text" class="iban" name="iban_{{ i }}" placeholder="IBAN eintragen" value="{{ z.iban_vorschlag }}">
        {% if z.iban_vorschlag %}<div class="klein">aus dem Lieferantenstamm</div>{% endif %}
       {% elif z.auswahl_konten|length > 1 %}<select class="iban" name="konto_{{ i }}">
          {% for k in z.auswahl_konten %}<option value="{{ k.iban }}" {% if k.iban == z.iban %}selected{% endif %}>{{ k.iban }}{% if k.iban in z.bekannte_ibans %} (bekannt){% elif z.bekannte_ibans %} (neu){% endif %}</option>{% endfor %}
        </select>
        {% for k in z.auswahl_konten %}{% if k.name or k.bic %}<div class="klein">{{ k.iban[-4:] }}: {{ k.bic }}{% if k.name %} {{ k.name }}{% endif %}</div>{% endif %}{% endfor %}
       {% else %}{{ z.iban }}<div class="klein">{{ z.bic }}</div>{% endif %}</td>
   <td>{% if waehlbar %}<input class="betrag" type="text" name="betrag_{{ i }}" value="{{ z.betrag|betrag }}"
          data-voll="{{ z.betrag_voll|betrag }}" data-skonto="{{ (z.betrag_voll - z.skonto_abzug)|betrag }}">
        {% if z.skonto %}<label class="klein" style="display:block;margin-top:4px">
          <input type="checkbox" class="skonto" name="skonto_{{ i }}" value="1" {% if z.skonto_anwenden %}checked{% endif %}>
          {{ z.skonto.beschreibung() }} ({{ z.skonto_abzug|betrag }})</label>{% endif %}
       {% else %}{{ z.betrag|betrag }}{% endif %}</td>
   <td>{% if waehlbar %}<input class="vz" type="text" maxlength="140" name="vz_{{ i }}" value="{{ z.verwendungszweck }}">
        {% if z.rf_referenz %}<div class="klein">wird als strukturierte Referenz (RF) übertragen</div>{% endif %}{% endif %}</td>
   <td>{% if tag_ohne %}<span class="tag" data-mit="{{ tag_mit.strftime('%d.%m.%Y') }}" data-ohne="{{ tag_ohne.strftime('%d.%m.%Y') }}">{{ (tag_mit if z.skonto_anwenden else tag_ohne).strftime('%d.%m.%Y') }}</span>
        {% if ((tag_mit if z.skonto_anwenden else tag_ohne) - heute).days > max_vorlauf %}<div class="warnung klein">⚠ mehr als {{ max_vorlauf }} Tage im Voraus: Banken müssen solche Aufträge nicht annehmen. Ggf. die Datei später erzeugen.</div>{% endif %}{% endif %}</td>
  </tr>
  {% endfor %}
 </table></div>
</div>
<div class="karte zeile">
 <div><label class="feld">Ausführungsdatum für alle (optional)</label><input type="date" name="datum" min="{{ heute.isoformat() }}">
  <div class="klein">Leer lassen: {{ 'je Fälligkeit der Rechnung, bei Skonto zum Ende der Skontofrist, frühestens heute' if konfig.optionen.ausfuehrung == 'faelligkeit' else 'heute' }}.</div></div>
 <div style="align-self:end"><button type="submit" {% if anzahl_ok == 0 %}disabled{% endif %}>pain.001-Datei erzeugen</button></div>
</div>
</form>
<dialog class="details" id="details" aria-labelledby="details-titel">
 <div class="kopf"><h2 id="details-titel">Rechnung</h2><button type="button" class="leise" id="details-drucken">Drucken</button><button type="button" class="zu" id="details-zu" title="Schließen (Esc)" aria-label="Schließen">×</button></div>
 <div class="inhalt" id="details-inhalt"></div>
</dialog>
<script>
(function () {
  const dlg = document.getElementById('details'), inhalt = document.getElementById('details-inhalt');
  document.body.appendChild(dlg);  // direkt unter <body>, damit beim Drucken nur der Dialog bleibt
  document.getElementById('details-drucken').addEventListener('click', () => {
    document.body.classList.add('druck-dialog');
    window.addEventListener('afterprint', () => document.body.classList.remove('druck-dialog'), { once: true });
    window.print();
  });
  document.getElementById('details-zu').addEventListener('click', () => dlg.close());
  // Klick auf den abgedunkelten Hintergrund schließt
  dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });
  document.querySelectorAll('a.details-link').forEach(a => a.addEventListener('click', async e => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1) return;  // bewusst neuer Tab
    e.preventDefault();
    document.getElementById('details-titel').textContent = a.dataset.titel;
    inhalt.textContent = 'Wird geladen …';
    dlg.showModal();
    try {
      const r = await fetch(a.href, { headers: { 'X-Teilansicht': '1' }, credentials: 'same-origin' });
      if (!r.ok || r.redirected) throw new Error();
      inhalt.innerHTML = await r.text();
    } catch (_) { inhalt.textContent = 'Details konnten nicht geladen werden. Bitte Seite neu laden.'; }
  }));
})();
document.querySelectorAll('input.skonto').forEach(function (cb) {
  cb.addEventListener('change', function () {
    var zeile = cb.closest('tr');
    var feld = zeile.querySelector('input.betrag');
    feld.value = cb.checked ? feld.dataset.skonto : feld.dataset.voll;
    var tag = zeile.querySelector('span.tag');
    if (tag) tag.textContent = cb.checked ? tag.dataset.mit : tag.dataset.ohne;
  });
});
</script>""",
        token=token,
        zeilen=zeilen,
        anzahl_ok=sum(1 for z in zahlungen if z.ok or z.nur_iban_fehlt),
        fehlend=k.fehlende_angaben(),
        konfig=k,
        heute=heute,
        max_vorlauf=MAX_VORLAUF_TAGE,
        meldung=request.args.get("meldung"),
    )


DETAILS_VORLAGE = """
{% set d = z.details %}{% set w = d.waehrung or 'EUR' %}
<div class="rechnung">
<dl>
 <dt>Art</dt><dd>{{ d.art or '–' }}</dd>
 <dt>Rechnungsnummer</dt><dd>{{ d.nummer or '–' }}</dd>
 <dt>Rechnungsdatum</dt><dd>{{ d.datum|datum or '–' }}</dd>
 {% if d.zeitraum_von or d.zeitraum_bis %}<dt>Leistungszeitraum</dt><dd>{{ d.zeitraum_von|datum }} bis {{ d.zeitraum_bis|datum }}</dd>{% endif %}
 {% if d.lieferdatum %}<dt>Lieferdatum</dt><dd>{{ d.lieferdatum|datum }}</dd>{% endif %}
 <dt>Rechnungssteller</dt><dd>{{ d.verkaeufer or '–' }}{% if d.verkaeufer_adresse %}<div class="klein">{{ d.verkaeufer_adresse }}</div>{% endif %}
   {% if d.verkaeufer_steuer %}<div class="klein">USt-IdNr./Steuernr.: {{ d.verkaeufer_steuer }}</div>{% endif %}</dd>
 <dt>Rechnungsempfänger</dt><dd>{{ d.kaeufer or '–' }}{% if d.kaeufer_adresse %}<div class="klein">{{ d.kaeufer_adresse }}</div>{% endif %}</dd>
 {% if d.kaeufer_referenz %}<dt>Käuferreferenz</dt><dd>{{ d.kaeufer_referenz }}</dd>{% endif %}
 {% if d.bestellung %}<dt>Bestellnummer</dt><dd>{{ d.bestellung }}</dd>{% endif %}
 <dt>Format</dt><dd>{{ z.format }}{% if d.profil %}<div class="klein">{{ d.profil }}</div>{% endif %}</dd>
 <dt>Datei</dt><dd>{{ z.quelle }}</dd>
</dl>

<h3>Positionen</h3>
{% if d.positionen %}<div class="scroll"><table>
 <tr><th>Nr.</th><th>Bezeichnung</th><th class="rechts">Menge</th><th>Einheit</th><th class="rechts">Einzelpreis</th><th class="rechts">USt</th><th class="rechts">Netto ({{ w }})</th></tr>
 {% for p in d.positionen %}<tr><td class="klein">{{ p.nr }}</td><td>{{ p.name }}{% if p.artikel %}<div class="klein">Art.-Nr. {{ p.artikel }}</div>{% endif %}</td>
  <td class="rechts nw">{{ p.menge|zahl }}</td><td>{{ p.einheit }}</td><td class="rechts nw">{{ p.preis|betrag }}</td>
  <td class="rechts nw">{% if p.steuersatz is not none %}{{ p.steuersatz|zahl }} %{% endif %}</td><td class="rechts nw">{{ p.netto|betrag }}</td></tr>{% endfor %}
</table></div>{% else %}<p class="klein">Die Rechnung enthält keine Positionen (z. B. Profil MINIMUM oder BASIC WL).</p>{% endif %}

<h3>Beträge ({{ w }})</h3>
<dl>
 {% if d.summe_positionen is not none %}<dt>Summe Positionen</dt><dd>{{ d.summe_positionen|betrag }}</dd>{% endif %}
 {% if d.zuschlaege %}<dt>Zuschläge</dt><dd>{{ d.zuschlaege|betrag }}</dd>{% endif %}
 {% if d.abschlaege %}<dt>Abschläge</dt><dd>− {{ d.abschlaege|betrag }}</dd>{% endif %}
 {% for s in d.steuern %}<dt>Steuer {{ s.art }}{% if s.satz is not none %} {{ s.satz|zahl }} %{% endif %}</dt>
   <dd>{{ s.betrag|betrag }} auf {{ s.basis|betrag }}{% if s.grund %}<div class="klein">{{ s.grund }}</div>{% endif %}</dd>{% endfor %}
 {% if d.steuerbasis is not none %}<dt>Steuerbasis</dt><dd>{{ d.steuerbasis|betrag }}</dd>{% endif %}
 {% if d.steuer_gesamt is not none %}<dt>Steuer gesamt</dt><dd>{{ d.steuer_gesamt|betrag }}</dd>{% endif %}
 {% if d.brutto is not none %}<dt>Bruttobetrag</dt><dd>{{ d.brutto|betrag }}</dd>{% endif %}
 {% if d.bezahlt %}<dt>Bereits bezahlt</dt><dd>{{ d.bezahlt|betrag }}</dd>{% endif %}
 <dt class="summe">Fällig</dt><dd class="summe">{{ d.faellig_betrag|betrag or '–' }}</dd>
</dl>

<h3>Zahlung</h3>
<dl>
 <dt>Zahlart</dt><dd>{{ d.zahlart or '–' }}</dd>
 {% for k in d.konten %}<dt>IBAN{% if d.konten|length > 1 %} {{ loop.index }}{% endif %}</dt><dd>{{ k.iban }}{% if k.bic %} · BIC {{ k.bic }}{% endif %}{% if k.name %}<div class="klein">{{ k.name }}</div>{% endif %}</dd>{% endfor %}
 {% if d.verwendungszweck %}<dt>Verwendungszweck</dt><dd>{{ d.verwendungszweck }}</dd>{% endif %}
 {% if d.faellig %}<dt>Fälligkeit</dt><dd>{{ d.faellig|datum }}</dd>{% endif %}
 {% if d.zahlungsbedingungen %}<dt>Zahlungsbedingungen</dt><dd>{{ d.zahlungsbedingungen }}</dd>{% endif %}
</dl>
{% if d.notizen %}<h3>Bemerkungen</h3>{% for n in d.notizen %}<p class="klein">{{ n }}</p>{% endfor %}{% endif %}
</div>"""


@app.get("/details/<token>/<int:i>")
def details(token, i):
    zahlungen = STAPEL.get(token)
    if zahlungen is None or not 0 <= i < len(zahlungen) or not zahlungen[i].details:
        abort(404)
    z = zahlungen[i]
    if request.headers.get("X-Teilansicht"):
        return render_template_string(DETAILS_VORLAGE, z=z)
    # Ohne JavaScript bzw. mit Strg+Klick: eigene Seite im neuen Tab
    return _seite('<div class="karte"><div class="knopfleiste" style="justify-content:space-between"><h2>{{ z.quelle }}</h2>'
                  '<button type="button" class="leise" onclick="window.print()">Drucken</button></div>' + DETAILS_VORLAGE + "</div>", z=z)


@app.post("/erzeugen/<token>")
def erzeugen_route(token):
    zahlungen = STAPEL.get(token)
    if zahlungen is None:
        return redirect(url_for("start"))
    try:
        auswahl = []
        for wert in request.form.getlist("auswahl"):
            z = zahlungen[int(wert)]
            if z.nur_iban_fehlt:
                eingabe = request.form.get(f"iban_{wert}", "").strip()
                quelle = "aus dem Lieferantenstamm übernommen" if eingabe and eingabe == z.iban_vorschlag else "von Hand eingetragen"
                if not z.iban_von_hand(eingabe, quelle):
                    raise ValueError(f"Bei {z.quelle} fehlt eine gültige IBAN aus dem SEPA-Raum.")
            konto = request.form.get(f"konto_{wert}")
            if konto and not z.waehle_konto(konto):
                raise ValueError(f"Bankverbindung {konto} gehört nicht zu {z.quelle}.")
            if not z.ok:
                continue
            if z.skonto:
                z.skonto_setzen(request.form.get(f"skonto_{wert}") == "1")
            roh = request.form.get(f"betrag_{wert}", "").strip()
            try:
                betrag = betrag_lesen(roh)
            except InvalidOperation:
                raise ValueError(f"Betrag '{roh}' bei {z.quelle} ist keine Zahl.")
            if betrag <= 0:
                raise ValueError(f"Betrag bei {z.quelle} muss größer als 0 sein.")
            z.betrag = betrag
            z.verwendungszweck = request.form.get(f"vz_{wert}", z.verwendungszweck)
            auswahl.append(z)
        datum = request.form.get("datum") or None
        fest = dt.date.fromisoformat(datum) if datum else None
        xml, msg_id = erzeugen(auswahl, kfg.laden(), festes_datum=fest)
    except ValueError as e:
        return redirect(url_for("pruefen", token=token, meldung=str(e)))
    h = Historie(TRESOR)
    inzwischen = h.speichern(auswahl, msg_id, bekannt_bis=BEKANNT_BIS.get(token), alle=zahlungen)
    if inzwischen:
        # In einem anderen Fenster (oder per Doppelklick) schon erzeugt: nichts ausgeben, Warnung zeigen.
        # Wer die Rechnung bewusst noch einmal auswählt, kann danach erzeugen.
        for z, warnung in inzwischen:
            if warnung not in z.bestaetigen:
                z.bestaetigen.append(warnung)
        BEKANNT_BIS[token] = h.stand
        return redirect(url_for("pruefen", token=token, meldung="Keine Datei erzeugt: Mindestens eine Rechnung wurde inzwischen "
                                "schon in eine Datei geschrieben. Bitte die gelb markierten Rechnungen prüfen."))
    return Response(
        xml,
        mimetype="application/xml",
        headers={"Content-Disposition": f'attachment; filename="pain001_{msg_id}.xml"'},
    )


SORTIEREN_JS = """
<script>
(function () {
  function wert(td, typ) {
    var v = td.dataset.wert !== undefined ? td.dataset.wert : td.textContent.trim();
    if (typ === 'zahl') { var n = parseFloat(v); return isNaN(n) ? -Infinity : n; }
    return v.toLocaleLowerCase('de');
  }
  function euro(n) { return n.toLocaleString('de-DE', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
  function merken(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function holen(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }

  document.querySelectorAll('table.sortierbar').forEach(function (t) {
    var kopf = t.tHead.rows[0].cells, tbody = t.tBodies[0];
    var spalten = kopf.length, zustand = {spalte: null, auf: true}, zu = {};
    var schalter = t.dataset.gruppenschalter ? document.getElementById(t.dataset.gruppenschalter) : null;
    [].forEach.call(tbody.querySelectorAll('tr.daten'), function (r, i) { r.dataset.pos = i; });

    function darstellen() {
      var zeilen = [].slice.call(tbody.querySelectorAll('tr.daten'));
      tbody.querySelectorAll('tr.gruppe').forEach(function (r) { r.remove(); });
      if (zustand.spalte !== null) {
        var typ = kopf[zustand.spalte].dataset.typ || 'text', s = zustand.spalte;
        zeilen.sort(function (a, b) {
          var x = wert(a.cells[s], typ), y = wert(b.cells[s], typ);
          var c = x < y ? -1 : x > y ? 1 : (a.dataset.pos - b.dataset.pos);
          return zustand.auf ? c : -c;
        });
      } else {
        zeilen.sort(function (a, b) { return a.dataset.pos - b.dataset.pos; });
      }
      var gruppiert = schalter && schalter.checked;
      if (!gruppiert) {
        zeilen.forEach(function (r) { r.hidden = false; tbody.appendChild(r); });
        return;
      }
      var reihenfolge = [], gruppen = {};
      zeilen.forEach(function (r) {
        var g = r.dataset.gruppe;
        if (!gruppen[g]) { gruppen[g] = []; reihenfolge.push(g); }
        gruppen[g].push(r);
      });
      reihenfolge.forEach(function (g) {
        var rows = gruppen[g], summe = 0;
        rows.forEach(function (r) { summe += parseFloat(r.dataset.betrag || '0'); });
        var kopfzeile = document.createElement('tr');
        kopfzeile.className = 'gruppe';
        var td = document.createElement('td');
        td.colSpan = spalten;
        td.textContent = (zu[g] ? '▸ ' : '▾ ') + 'Datei ' + g + ' · erzeugt ' + (rows[0].dataset.erzeugt || '') +
          ' · ' + rows.length + (rows.length === 1 ? ' Überweisung' : ' Überweisungen') + ' · Summe ' + euro(summe) + ' EUR';
        var boxen = rows.map(function (r) { return r.querySelector('input[name=auswahl]'); }).filter(Boolean);
        if (boxen.length) {
          var gcb = document.createElement('input');
          gcb.type = 'checkbox'; gcb.title = 'Ganze Datei auswählen';
          gcb.checked = boxen.every(function (b) { return b.checked; });
          gcb.addEventListener('click', function (e) { e.stopPropagation(); boxen.forEach(function (b) { b.checked = gcb.checked; }); });
          td.prepend(gcb, ' ');
        }
        kopfzeile.appendChild(td);
        kopfzeile.addEventListener('click', function () { zu[g] = !zu[g]; darstellen(); });
        tbody.appendChild(kopfzeile);
        rows.forEach(function (r) { r.hidden = !!zu[g]; tbody.appendChild(r); });
      });
    }

    [].forEach.call(kopf, function (th, i) {
      if (th.dataset.typ === undefined) return;
      th.classList.add('sortierkopf');
      th.title = 'Nach dieser Spalte sortieren';
      th.addEventListener('click', function () {
        if (zustand.spalte === i) zustand.auf = !zustand.auf; else { zustand.spalte = i; zustand.auf = true; }
        [].forEach.call(kopf, function (h) { h.removeAttribute('data-richtung'); });
        th.setAttribute('data-richtung', zustand.auf ? 'auf' : 'ab');
        darstellen();
      });
    });
    if (schalter) {
      var gemerkt = holen('gruppieren-' + t.id);
      if (gemerkt !== null) schalter.checked = gemerkt === '1';
      schalter.addEventListener('change', function () { merken('gruppieren-' + t.id, schalter.checked ? '1' : '0'); darstellen(); });
    }
    darstellen();
  });
})();
</script>"""


@app.get("/historie")
def historie():
    h = Historie(TRESOR)
    q = request.args.get("q", "").strip()
    o = kfg.laden().optionen
    return _seite(
        """
{% if request.args.get('meldung') %}<div class="karte ok">{{ request.args.get('meldung') }}</div>{% endif %}
<div class="karte">
 <form method="get" class="zeile" style="align-items:end">
  <div><label class="feld">Suche in Lieferantenstamm und Überweisungen (Auskunft nach Art. 15 DSGVO)</label>
   <input type="search" name="q" value="{{ q }}" size="40" placeholder="Name, USt-IdNr., IBAN, Rechnungsnr., MsgId" autofocus></div>
  <div><button type="submit">Suchen</button></div>
  {% if q %}<div><a href="{{ url_for('historie') }}">Suche aufheben</a></div>
   <div><a href="{{ url_for('auskunft', q=q) }}">Treffer als Auskunft herunterladen (CSV)</a></div>{% endif %}
 </form>
 <p class="klein">{% if q %}{{ lieferanten|length }} Bankverbindungen und {{ zahlungen|length }} Überweisungen gefunden.
  {% else %}Insgesamt {{ gesamt[0] }} Bankverbindungen und {{ gesamt[1] }} Überweisungen{% if gesamt[1] > zahlungen|length %}, angezeigt die letzten {{ zahlungen|length }}{% endif %}.{% endif %}
  Automatische Löschung: Lieferanten ohne neue Rechnung nach {{ fristen[0] or 'nie' }}{% if fristen[0] %} Jahren{% endif %},
  Überweisungen nach {{ fristen[1] or 'nie' }}{% if fristen[1] %} Jahren{% endif %}{% if g.benutzer.admin %} (<a href="{{ url_for('einstellungen') }}#loeschfristen">ändern</a>){% endif %}.</p>
</div>
<form method="post" action="{{ url_for('loeschen') }}" class="karte" onsubmit="return loeschenBestaetigen(this)">
 <input type="hidden" name="art" value="lieferanten"><input type="hidden" name="q" value="{{ q }}">
 <h2>Lieferantenstamm</h2><div class="druck-titel"></div>
 <p class="klein">Bankverbindungen, an die schon einmal überwiesen wurde. Eine Rechnung mit einer anderen IBAN wird als Warnung markiert.
  Ein Klick auf eine Spaltenüberschrift sortiert, ein zweiter Klick dreht die Reihenfolge um.</p>
 <div class="scroll"><table class="sortierbar" id="lieferanten">
  <thead><tr><th class="wahl"><input type="checkbox" class="alle" title="Alle auswählen"></th><th data-typ="text">Lieferant</th><th data-typ="text">Schlüssel (USt-IdNr./Steuernr.)</th><th data-typ="text">IBAN</th>
   <th data-typ="text">erstmals</th><th data-typ="text">zuletzt</th></tr></thead>
  <tbody>
  {% for r in lieferanten %}<tr class="daten"><td class="wahl"><input type="checkbox" name="auswahl" value="{{ [r.lieferant, r.iban]|tojson|forceescape }}"></td><td>{{ r.name }}</td><td class="klein">{{ r.lieferant }}</td><td>{{ r.iban }}</td>
   <td data-wert="{{ r.erstmals }}">{{ r.erstmals|datum }}</td><td data-wert="{{ r.zuletzt }}">{{ r.zuletzt|datum }}</td></tr>{% endfor %}
  {% if not lieferanten %}<tr><td colspan="6" class="klein">{{ 'Keine Treffer.' if q else 'Noch keine Einträge.' }}</td></tr>{% endif %}
  </tbody>
 </table></div>
 {% if lieferanten %}<p class="knopfleiste">
  <button type="button" class="leise" onclick="auswahlDrucken('lieferanten')">Ausgewählte Bankverbindungen drucken</button>
  {% if g.benutzer.admin %}<button type="submit" class="gefahr">Ausgewählte Bankverbindungen löschen</button>
  <label><input type="checkbox" name="mit_zahlungen" value="1"> auch alle Überweisungen an diese Lieferanten löschen</label>{% endif %}</p>{% endif %}
</form>
<form method="post" action="{{ url_for('loeschen') }}" class="karte" onsubmit="return loeschenBestaetigen(this)">
 <input type="hidden" name="art" value="zahlungen"><input type="hidden" name="q" value="{{ q }}">
 <h2>Erzeugte Überweisungen</h2><div class="druck-titel"></div>
 <p class="klein"><label><input type="checkbox" id="gruppieren"> Nach Datei (MsgId) gruppieren</label></p>
 <div class="scroll"><table class="sortierbar" id="zahlungen" data-gruppenschalter="gruppieren">
  <thead><tr><th class="wahl"><input type="checkbox" class="alle" title="Alle auswählen"></th><th data-typ="text">erzeugt</th><th data-typ="text">Empfänger</th><th data-typ="text">Rechnung</th><th data-typ="text">IBAN</th>
   <th data-typ="zahl" class="rechts">Betrag (EUR)</th><th data-typ="zahl" class="rechts">Skonto</th><th data-typ="text">Ausführung</th><th data-typ="text">Datei (MsgId)</th></tr></thead>
  <tbody>
  {% for r in zahlungen %}<tr class="daten" data-gruppe="{{ r.msg_id }}" data-erzeugt="{{ r.erzeugt_am|zeit }}" data-betrag="{{ r.betrag }}">
   <td class="wahl"><input type="checkbox" name="auswahl" value="{{ r.id }}"></td>
   <td class="nw" data-wert="{{ r.erzeugt_am }}">{{ r.erzeugt_am|zeit }}</td><td>{{ r.name }}</td><td>{{ r.rechnungsnummer }}</td><td>{{ r.iban }}</td>
   <td class="rechts" data-wert="{{ r.betrag }}">{{ r.betrag|betrag }}</td>
   <td class="rechts" data-wert="{{ r.skonto }}">{{ r.skonto|betrag if r.skonto not in ('0', '0.00') else '' }}</td>
   <td data-wert="{{ r.ausfuehrung or '' }}">{{ r.ausfuehrung|datum }}</td><td class="klein nw">{{ r.msg_id }}</td></tr>{% endfor %}
  {% if not zahlungen %}<tr><td colspan="9" class="klein">{{ 'Keine Treffer.' if q else 'Noch keine Einträge.' }}</td></tr>{% endif %}
  </tbody>
 </table></div>
 {% if zahlungen %}<p class="knopfleiste">
  <button type="button" class="leise" onclick="auswahlDrucken('zahlungen')">Ausgewählte Überweisungen drucken</button>
  {% if g.benutzer.admin %}<button type="submit" class="gefahr">Ausgewählte Überweisungen löschen</button>{% endif %}</p>{% endif %}
</form>
{% if g.benutzer.admin and protokoll %}
<div class="karte">
 <h2>Löschprotokoll</h2>
 <p class="klein">Nachweis, dass gelöscht wurde. Es enthält nur Anzahlen, keine Namen oder Bankdaten.</p>
 <table><thead><tr><th>Zeitpunkt</th><th>durch</th><th class="rechts">Bankverbindungen</th><th class="rechts">Überweisungen</th></tr></thead><tbody>
 {% for r in protokoll %}<tr><td>{{ r.zeitpunkt|zeit }}</td><td>{{ 'automatische Löschfrist' if r.anlass == 'automatisch' else r.benutzer }}</td>
  <td class="rechts">{{ r.lieferanten }}</td><td class="rechts">{{ r.zahlungen }}</td></tr>{% endfor %}
 </tbody></table>
</div>{% endif %}
<script>
function loeschenBestaetigen(form) {
  var n = form.querySelectorAll('input[name=auswahl]:checked').length;
  if (!n) { alert('Bitte zuerst Einträge auswählen.'); return false; }
  return confirm(n + ' Einträge endgültig löschen? Das lässt sich nicht rückgängig machen.');
}
document.querySelectorAll('input.alle').forEach(function (cb) {
  cb.addEventListener('change', function () {
    cb.closest('table').querySelectorAll('tr.daten:not([hidden]) input[name=auswahl]').forEach(function (x) { x.checked = cb.checked; });
  });
});
</script>""" + SORTIEREN_JS,
        q=q,
        lieferanten=h.lieferanten(q),
        zahlungen=h.letzte_zahlungen(None if q else 500, q),
        gesamt=h.anzahl(),
        fristen=(o.loeschen_lieferanten_jahre, o.loeschen_ueberweisungen_jahre),
        protokoll=h.loeschprotokoll(20) if g.benutzer["admin"] else [],
    )


@app.post("/loeschen")
@nur_admin
def loeschen():
    h = Historie(TRESOR)
    auswahl = request.form.getlist("auswahl")
    if request.form.get("art") == "lieferanten":
        eintraege = [tuple(json.loads(w)) for w in auswahl]
        n_l, n_z = h.lieferanten_loeschen(eintraege, g.benutzer["name"], request.form.get("mit_zahlungen") == "1")
        meldung = f"{n_l} Bankverbindungen" + (f" und {n_z} Überweisungen" if n_z else "") + " gelöscht."
    else:
        n = h.zahlungen_loeschen([int(w) for w in auswahl], g.benutzer["name"])
        meldung = f"{n} Überweisungen gelöscht."
    return redirect(url_for("historie", q=request.form.get("q") or None, meldung=meldung))


@app.get("/auskunft.csv")
def auskunft():
    """Alle gespeicherten Daten zu einem Suchbegriff (z. B. für eine Auskunft nach Art. 15 DSGVO)."""
    q = request.args.get("q", "").strip()
    if not q:
        return redirect(url_for("historie"))
    h = Historie(TRESOR)
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";")
    w.writerow([f"Auskunft zu gespeicherten Daten, Suchbegriff: {q}", f"erstellt {dt.datetime.now():%d.%m.%Y %H:%M}"])
    w.writerow([])
    w.writerow(["Lieferantenstamm"])
    w.writerow(["Name", "Schlüssel (USt-IdNr./Steuernr.)", "IBAN", "erstmals", "zuletzt"])
    for r in h.lieferanten(q):
        w.writerow([r["name"], r["lieferant"], r["iban"], datum_de(r["erstmals"]), datum_de(r["zuletzt"])])
    w.writerow([])
    w.writerow(["Erzeugte Überweisungen"])
    w.writerow(["erzeugt", "Empfänger", "Schlüssel", "Rechnung", "IBAN", "Betrag EUR", "Skonto EUR", "Ausführung", "MsgId", "Datei"])
    for r in h.letzte_zahlungen(None, q):
        w.writerow([zeit_de(r["erzeugt_am"]), r["name"], r["lieferant"], r["rechnungsnummer"], r["iban"], betrag_de(r["betrag"]),
                    betrag_de(r["skonto"]), datum_de(r["ausfuehrung"]), r["msg_id"], r["quelle"] or ""])
    daten = "\ufeff" + puffer.getvalue()  # BOM, damit Excel Umlaute richtig zeigt
    return Response(daten.encode("utf-8"), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="auskunft_{dt.date.today():%Y%m%d}.csv"'})


@app.route("/einstellungen", methods=["GET", "POST"])
@nur_admin
def einstellungen():
    k = kfg.laden()
    gespeichert = veraltet = False
    if request.method == "POST" and request.form.get("stand") != kfg.stand():
        # Ein anderes Fenster hat die Einstellungen inzwischen gespeichert: nicht überschreiben
        veraltet = True
    elif request.method == "POST":
        f = request.form
        a = k.auftraggeber
        a.name, a.iban, a.bic = f.get("name", "").strip(), f.get("iban", "").replace(" ", "").upper(), f.get("bic", "").replace(" ", "").upper()
        a.strasse, a.plz, a.ort, a.land = f.get("strasse", "").strip(), f.get("plz", "").strip(), f.get("ort", "").strip(), f.get("land", "DE").strip().upper()
        o = k.optionen
        o.ausfuehrung = f.get("ausfuehrung", "faelligkeit")
        o.zeichensatz = f.get("zeichensatz", "epc")
        o.sammelbuchung = "sammelbuchung" in f
        o.empfaengeradresse = "empfaengeradresse" in f
        o.auftraggeberadresse = "auftraggeberadresse" in f
        for feld in ("loeschen_lieferanten_jahre", "loeschen_ueberweisungen_jahre"):
            try:
                setattr(o, feld, max(0, min(30, int(f.get(feld, "0") or 0))))
            except ValueError:
                pass
        kfg.speichern(k)
        gespeichert = True
        _LETZTE_BEREINIGUNG.clear()  # neue Fristen gleich anwenden
        _automatisch_loeschen()
    return _seite(
        """
<form method="post"><div class="karte">
 <h2>Auftraggeber (Ihr Konto)</h2>
 <input type="hidden" name="stand" value="{{ stand }}">
 {% if gespeichert %}<p class="ok">Gespeichert.</p>{% endif %}
 {% if veraltet %}<p class="fehler">Nicht gespeichert: Die Einstellungen wurden inzwischen in einem anderen Fenster geändert.
  Unten stehen jetzt die aktuellen Werte. Bitte Ihre Änderungen noch einmal eintragen und speichern.</p>{% endif %}
 {% for f in fehlend %}<p class="fehler">{{ f }}</p>{% endfor %}
 <label class="feld">Name des Kontoinhabers</label><input type="text" name="name" size="50" maxlength="70" value="{{ k.auftraggeber.name }}">
 <div class="zeile">
  <div><label class="feld">IBAN</label><input type="text" name="iban" size="30" value="{{ k.auftraggeber.iban }}"></div>
  <div><label class="feld">BIC (empfohlen für Profi cash)</label><input type="text" name="bic" size="14" value="{{ k.auftraggeber.bic }}"></div>
 </div>
 <div class="zeile">
  <div><label class="feld">Straße und Hausnummer</label><input type="text" name="strasse" size="35" value="{{ k.auftraggeber.strasse }}"></div>
  <div><label class="feld">PLZ</label><input type="text" name="plz" size="7" value="{{ k.auftraggeber.plz }}"></div>
  <div><label class="feld">Ort</label><input type="text" name="ort" size="20" value="{{ k.auftraggeber.ort }}"></div>
  <div><label class="feld">Land</label><input type="text" name="land" size="3" maxlength="2" value="{{ k.auftraggeber.land }}"></div>
 </div>
 <p><label><input type="checkbox" name="auftraggeberadresse" {% if k.optionen.auftraggeberadresse %}checked{% endif %}> Eigene Adresse in die Datei schreiben (nur wenn Ort und Land eingetragen sind)</label></p>
</div>
<div class="karte">
 <h2>Optionen</h2>
 <label class="feld">Ausführungsdatum</label>
 <select name="ausfuehrung">
  <option value="faelligkeit" {% if k.optionen.ausfuehrung == 'faelligkeit' %}selected{% endif %}>Zum Fälligkeitsdatum der Rechnung (frühestens heute)</option>
  <option value="sofort" {% if k.optionen.ausfuehrung == 'sofort' %}selected{% endif %}>Sofort (heute)</option>
 </select>
 <label class="feld">Zeichensatz</label>
 <select name="zeichensatz">
  <option value="epc" {% if k.optionen.zeichensatz == 'epc' %}selected{% endif %}>SEPA-Basis (Umlaute werden umschrieben, am sichersten)</option>
  <option value="dk" {% if k.optionen.zeichensatz == 'dk' %}selected{% endif %}>Deutsche Kreditwirtschaft (Umlaute erlaubt, passend für Profi cash)</option>
 </select>
 <p><label><input type="checkbox" name="sammelbuchung" {% if k.optionen.sammelbuchung %}checked{% endif %}> Sammelbuchung (eine Belastung pro Ausführungstag statt einer Buchung je Rechnung)</label></p>
 <p><label><input type="checkbox" name="empfaengeradresse" {% if k.optionen.empfaengeradresse %}checked{% endif %}> Adresse des Empfängers aus der Rechnung übernehmen</label></p>
</div>
<div class="karte" id="loeschfristen">
 <h2>Löschfristen (Datensparsamkeit)</h2>
 <p class="klein">Wird nach jeder Anmeldung und danach einmal täglich angewendet. 0 bedeutet: nie automatisch löschen.</p>
 <div class="zeile">
  <div><label class="feld">Lieferanten ohne neue Rechnung löschen nach</label><input type="number" name="loeschen_lieferanten_jahre" min="0" max="30" style="width:70px" value="{{ k.optionen.loeschen_lieferanten_jahre }}"> Jahren
   <div class="klein">Löscht alle Bankverbindungen eines Lieferanten, an den so lange nichts überwiesen wurde.</div></div>
  <div><label class="feld">Erzeugte Überweisungen löschen nach</label><input type="number" name="loeschen_ueberweisungen_jahre" min="0" max="30" style="width:70px" value="{{ k.optionen.loeschen_ueberweisungen_jahre }}"> Jahren
   <div class="klein">Gerechnet ab dem Tag, an dem die Datei erzeugt wurde. Ältere Einträge fallen auch aus der Doppelzahlungsprüfung.</div></div>
 </div>
 <p><button type="submit">Speichern</button></p>
</div></form>
<div class="karte">
 <h2>Datenordner</h2>
 <p class="klein">Tresor (Lieferantenstamm und Historie) und Einstellungen liegen hier. Für eine Datensicherung diesen Ordner
  oder die Datei <code>{{ tresor_pfad.name }}</code> kopieren.</p>
 <p><code>{{ tresor_pfad.parent }}</code></p>
 {% if konfig_pfad.parent != tresor_pfad.parent %}<p class="klein">Einstellungen: <code>{{ konfig_pfad }}</code></p>{% endif %}
</div>""",
        tresor_pfad=TRESOR.pfad, konfig_pfad=datenordner.konfig_pfad(),
        k=k,
        fehlend=k.fehlende_angaben(),
        gespeichert=gespeichert, veraltet=veraltet, stand=kfg.stand(),
    )


def _port_belegt(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return True
    return False


def starten(port: int = 8765, browser: bool = True) -> None:
    adresse = f"http://127.0.0.1:{port}/"
    if _port_belegt(port):
        print(f"Port {port} ist schon belegt. Läuft der {datenordner.NAME} bereits? Dann einfach {adresse} öffnen.\n"
              f"Sonst mit --port eine andere Nummer wählen, z. B. rbote web --port 8766.")
        if browser:
            webbrowser.open(adresse)
        return
    if browser:
        threading.Timer(1.0, lambda: webbrowser.open(adresse)).start()
    print(f"{datenordner.NAME} läuft unter {adresse}\nDatenordner: {TRESOR.pfad.parent}\n"
          "Zum Beenden dieses Fenster schließen (oder Strg+C).", flush=True)
    # Nur lokal erreichbar: 127.0.0.1
    try:
        from waitress import serve
    except ImportError:  # Entwicklungsserver als Ersatz
        app.run(host="127.0.0.1", port=port, debug=False)
    else:
        serve(app, host="127.0.0.1", port=port, threads=8, ident=datenordner.NAME)
