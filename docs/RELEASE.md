# GridLens paketieren und veröffentlichen

PowerFactory-Integration und Dashboard bilden ein Produktpaket. Die Dateiauswahl ist eine Positivliste in `scripts/release_policy.py`; Dateien werden nicht aus einem vollständigen Repository-Archiv übernommen.

## Aktionen in Visual Studio Code

`Tasks: Run Task` bietet:

| Aktion | Wirkung |
|---|---|
| Release: Inventory | Produktversion und Git-Hygiene prüfen; ausgewählte Dateien anzeigen. |
| Release: Validate | Git-Hygiene, Versionen und Qualitätsprüfungen ausführen. |
| Release: Candidate ZIP | Einen ausdrücklich ungeprüften lokalen Kandidaten zur Inhaltskontrolle erzeugen. Keine Veröffentlichung. |
| Release: Build ZIP | Qualitätsprüfungen, Produktionsbuild, Archivprüfung und isolierten Import-/HTTP-Test ausführen. |
| Release: Publish to GitHub | Ausschließlich geprüfte Artefakte des aktuellen sauberen Commits veröffentlichen. |
| Release: Build & Publish | Den vollständigen Ablauf aus einem sauberen Commit ausführen. |

Voraussetzung sind `backend/.venv` mit den Backend-Entwicklungsabhängigkeiten (`uv sync --frozen --extra dev`) und installierte Frontend-Entwicklungsabhängigkeiten. `scripts/setup.ps1 -Package` bereitet die Backend-Testwerkzeuge im lokalen Environment zusätzlich vor. Die Tasks verwenden die Backend-Umgebung; auf Windows deren `Scripts/python.exe`.

Die gleichen Aktionen stehen über `backend/.venv/bin/python scripts/package_release.py --inventory`, `--validate`, `--candidate`, `--build`, `--publish` und `--build-publish` zur Verfügung. Auf Windows ist der Interpreterpfad `backend\.venv\Scripts\python.exe`.

## Inhalt des ZIP

| Enthalten | Begrenzung |
|---|---|
| Backend | `backend/app/**/*.py`, SQL-Migrationen, `pyproject.toml`, `uv.lock`, bereinigte `.env.example`. |
| Frontend | Ausschließlich gebaute Browserdateien in `frontend/dist`; keine Source Maps und kein `node_modules`. |
| PowerFactory | `start_assessment.py`, `gridlens_runtime.py`, `gridlens_dashboard.py`, `first_run.py`. |
| Installation und Start | Die ausdrücklich gelisteten Setup-, Bootstrap-, Launcher-, Stop- und Deinstallationsskripte. |
| Konfiguration | Ausschließlich `outage-assessment.config.example.json` und `backend/.env.example`. |
| Dokumentation | Nicht enthalten: kein `docs/`, keine README, Release Notes, Markdown- oder Datenvertragsdokumentation. Release Notes können separat im GitHub Release erscheinen. |
| Nachweise | `release-info.json`, Lizenzhinweise und Frontend-Drittanbietertexte. Das externe Manifest inventarisiert jede ZIP-Datei mit Größe und SHA-256. |
| Optional | Explizit angefordertes Windows-/Python-Wheelhouse; keine lokale virtuelle Umgebung. |

Ausgeschlossen sind Anweisungsdateien, Prompts, Skills, Agentenkonfigurationen, Gesprächsnotizen, interne TODO-/Fehlerlisten, Entwicklungsdokumentation, Tests, Test- und Beispieldaten, Benchmarks, lokale Datenbanken, Zugangsdaten, lokale Konfigurationen, Git-/Editor-Verzeichnisse, Caches und alte Release-Dateien. `powerfactory/SOURCE.md`, die Wurzeldateien `RELEASE.md` und `custom-charts.md` sowie `docs/superpowers/` gehören ausdrücklich nicht zum Paket.

Die Positivliste beschränkt rekursive Produktbäume auf passende Dateitypen. Symlinks werden als Release-Eingabe abgelehnt. Die nachträgliche ZIP-Prüfung lehnt zusätzliche, doppelte oder unzulässige Pfade ab und vergleicht Dateiinventar und Hashes mit dem tatsächlichen ZIP.

## Artefakte und parallele Änderungen

Geprüfte lokale Builds liegen in `release/`:

- `gridlens-vX.Y.Z.zip`
- `gridlens-vX.Y.Z.sha256`
- `gridlens-vX.Y.Z.manifest.json`

Kandidaten tragen zusätzlich `-candidate` im Namen. Das Manifest kennzeichnet sie als `local-candidate` und behauptet keine bestandenen Qualitätsprüfungen. Sie sind zur Inhaltskontrolle bestimmt und werden vom Publisher abgelehnt.

Bestehende Artefakte werden ohne `--force` nicht überschrieben. `--out-dir` erlaubt einen eigenen lokalen Ausgabeordner. Die Paketierung kopiert zunächst einen Inhalts-Snapshot und prüft anschließend erneut die Eingabedateien. Bei parallelen Änderungen entsteht kein als fertig ausgegebenes Paket. Keine Produktdatei wird für einen Release automatisch committed oder geändert.

Die Standardinstallation benötigt Internet für fehlende Python-/GUI-Pakete; Node ist beim vorgebauten Release nicht erforderlich. `--wheelhouse` lädt explizit Binärpakete für Windows x64 / Python 3.12 und nimmt sie ins ZIP auf. Dafür werden Netzwerk und ausreichender Speicher benötigt; eine andere PowerFactory-Python-Version braucht ein passendes Wheelhouse. Ein frischer Windows-/PowerFactory-Start ist ein eigener Abnahmenachweis und wird durch einen Importtest auf macOS nicht behauptet.

## Git-Hygiene

`.gitignore` hält lokale Anweisungs- und Notizdateien vom normalen Hinzufügen fern. `python scripts/check_repository_policy.py` kontrolliert zusätzlich den tatsächlichen Git-Index. Eine erzwungen hinzugefügte verbotene Datei lässt diese Prüfung fehlschlagen. Sie läuft vor jeder Release-Qualitätsprüfung, vor der Veröffentlichung und in CI.

Der mitgelieferte Commit-Hook lässt sich einmal lokal aktivieren:

```sh
git config core.hooksPath .githooks
```

Lokale Anweisungen werden dabei weder gelöscht noch kopiert. Bereits getrackte problematische Dateien müssen ausdrücklich aus dem Index entfernt werden; eine Ignore-Regel allein entfernt sie nicht.

## Veröffentlichung

Eine Veröffentlichung setzt einen sauberen Commit, dazu passende geprüfte Artefakte, übereinstimmende Prüfsummen, vollständige Inventare, eine Produktversion und passende Versions-Tags voraus. Kandidaten, veränderte Snapshots und Artefakte eines anderen Commits werden vor Netzwerkaktionen abgelehnt. Bestehende GitHub Releases werden nicht überschrieben.

Lizenzhinweise werden als Text mitgeliefert. Eine vorhandene Projektlizenz aus `LICENSE.md` wird als `LICENSE` aufgenommen. Die Paketierung vergibt keine neue Projektlizenz. Eine erfolgreiche technische Paketprüfung ist keine fachliche Freigabe einer PowerFactory-Studie.


## GitHub Actions

`.github/workflows/release.yml` prüft Pushes nach `main`, Pull Requests und Versions-Tags. Der Workflow kann zusätzlich manuell gestartet werden. Linux führt die Qualitätsprüfungen aus und übergibt das gebaute Frontend, Lizenztexte und eine an Commit und Workflow-Lauf gebundene Prüfinformation. Windows prüft diese Übergabe, erstellt das ZIP und installiert es in einem frischen Ordner.

Nach bestandenem Windows-Job werden ZIP, SHA-256 und Manifest als `gridlens-release`-Artefakt bereitgestellt. Ein `vX.Y.Z`-Tag veröffentlicht diese Dateien automatisch als GitHub Release, wenn Tag und Produktversion übereinstimmen. Schreibrechte erhält ausschließlich der Veröffentlichungsjob. Vorhandene Releases werden nicht überschrieben. Es wird kein persönlicher Token benötigt; der Job verwendet `github.token`.

Der lokale Kandidat wird nicht automatisch veröffentlicht. Eine öffentliche Release-Datei stammt immer aus dem getesteten Commit. GitHub bietet zusätzlich seine eigenen Quellcodearchive an; diese entsprechen dem Repository und sind nicht das bereinigte Anwender-ZIP.
