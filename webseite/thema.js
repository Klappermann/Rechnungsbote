/* Farbschema der Projektseite: System, Hell oder Dunkel.
   Die Wahl bleibt nur in diesem Browser (localStorage) und wird nirgendwohin übertragen. */
(function () {
  "use strict";
  var wurzel = document.documentElement;
  var SCHLUESSEL = "rechnungsbote-thema";

  function lesen() {
    try {
      var w = localStorage.getItem(SCHLUESSEL);
      return w === "hell" || w === "dunkel" ? w : "system";
    } catch (e) {
      return "system";
    }
  }

  function speichern(w) {
    try {
      if (w === "system") localStorage.removeItem(SCHLUESSEL);
      else localStorage.setItem(SCHLUESSEL, w);
    } catch (e) { /* ohne Speicher gilt die Wahl nur bis zum Neuladen */ }
  }

  function anwenden(w) {
    if (w === "system") wurzel.removeAttribute("data-thema");
    else wurzel.setAttribute("data-thema", w);
    // Bilder mit heller und dunkler Fassung folgen der Wahl
    var quellen = document.querySelectorAll("source[data-dunkel]");
    for (var i = 0; i < quellen.length; i++) {
      quellen[i].media = w === "dunkel" ? "all" : w === "hell" ? "not all" : "(prefers-color-scheme: dark)";
    }
    var knoepfe = document.querySelectorAll(".thema button");
    for (var j = 0; j < knoepfe.length; j++) {
      knoepfe[j].setAttribute("aria-pressed", String(knoepfe[j].getAttribute("data-wahl") === w));
    }
  }

  wurzel.classList.add("js");
  anwenden(lesen()); // schon im <head>, damit die Seite nicht kurz im falschen Schema aufblitzt

  document.addEventListener("DOMContentLoaded", function () {
    anwenden(lesen());
    var knoepfe = document.querySelectorAll(".thema button");
    for (var i = 0; i < knoepfe.length; i++) {
      knoepfe[i].addEventListener("click", function () {
        var w = this.getAttribute("data-wahl");
        speichern(w);
        anwenden(w);
      });
    }
  });
})();
