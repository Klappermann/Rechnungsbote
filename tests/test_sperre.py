"""Sperre gegen gleichzeitigen Start auf demselben Tresor (z. B. gemeinsamer Datenordner)."""
import pytest

from zugferd2pain import __main__ as hauptprogramm
from zugferd2pain import datenordner
from zugferd2pain.sperre import Gesperrt, Sperre


def test_zweites_programm_wird_abgewiesen(tmp_path):
    tresor = tmp_path / "rechnungsbote.tresor"
    with Sperre(tresor) as erste:
        assert erste.pfad.read_text("utf-8").startswith("Rechner ")
        with pytest.raises(Gesperrt) as fehler:
            Sperre(tresor).erwerben()
        assert "läuft bereits" in str(fehler.value) and "Rechner " in str(fehler.value)
    assert not erste.pfad.exists()
    with Sperre(tresor):  # nach dem Beenden wieder frei
        pass


def test_liegengebliebene_sperrdatei_sperrt_nicht(tmp_path):
    """Nach einem Absturz bleibt die Datei liegen, die Sperre des Betriebssystems aber nicht."""
    tresor = tmp_path / "rechnungsbote.tresor"
    (tmp_path / "rechnungsbote.tresor.sperre").write_text("Rechner ALT, abgestürzt", "utf-8")
    with Sperre(tresor) as s:
        assert "ALT" not in s.pfad.read_text("utf-8")


def test_verschiedene_tresore_unabhaengig(tmp_path):
    with Sperre(tmp_path / "a" / "rechnungsbote.tresor"), Sperre(tmp_path / "b" / "rechnungsbote.tresor"):
        pass


def test_start_bricht_ab_wenn_gesperrt(capsys, monkeypatch):
    gestartet = []
    monkeypatch.setattr("zugferd2pain.web.starten", lambda **k: gestartet.append(k))
    with Sperre(datenordner.tresor_pfad()):
        assert hauptprogramm.main(["web", "--kein-browser"]) == 3
    assert not gestartet and "läuft bereits" in capsys.readouterr().err
    assert hauptprogramm.main(["web", "--kein-browser"]) == 0 and gestartet
    assert not datenordner.tresor_pfad().with_name("rechnungsbote.tresor.sperre").exists()
