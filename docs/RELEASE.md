# Multi-Source Intelligence Dashboard paketieren und veröffentlichen

PowerFactory-Integration und Dashboard bilden ein Produktpaket. Die Dateiauswahl ist eine Positivliste in `scripts/release_policy.py`; Dateien werden nicht aus einem vollständigen Repository-Archiv übernommen.

## Aktionen in Visual Studio Code

Ein gemeinsamer Release-Starter steht für macOS/Linux und Windows bereit. Zuerst den fertigen Produktcode
einschließlich der Release-Skripte committen und auf `main` wechseln. Ohne `--publish` wird nur der Ablauf
angezeigt; es werden keine Dateien oder Git-Daten verändert:

```sh
sh scripts/release.sh patch
sh scripts/release.sh patch --publish
```

Unter Windows dieselben Befehle mit `scripts\release.cmd patch` bzw. `scripts\release.cmd patch --publish`
verwenden. `minor` und `major` sind ebenfalls möglich. Der Starter verwendet die Backend-Umgebung, prüft
den sauberen Arbeitsstand, Git-Identität und freie lokale/Remote-Tags und führt die bestehenden vollständigen
Qualitätsprüfungen aus. Anschließend erhöht er alle Produktversionen gemeinsam, committet ausschließlich die
vier Versionsdateien, erstellt einen annotierten Tag und pusht Branch und Tag atomar nach `origin`. GitHub Actions
baut den getaggten Stand erneut und veröffentlicht nach bestandenen Prüfungen das ZIP. Es werden keine Tags
überschrieben und keine Force-Pushes verwendet.

Wenn nur der abschließende Push fehlschlägt, bleiben Commit und Tag lokal bestehen. Die ausgegebene Push-Zeile
nach Prüfung der Ursache erneut ausführen; den Versions-Bump nicht wiederholen. Die manuelle Variante folgt unten.

Vor einem stabilen Release wird die Produktversion ausdrücklich erhöht. Entwicklungsversionen auf `main`
verwenden dagegen die bestehende Produktversion und erhalten pro Push ein eigenes GitHub-Pre-Release:

```sh
backend/.venv/bin/python scripts/release_version.py patch
backend/.venv/bin/python scripts/release_version.py --check
```

`minor` und `major` erhöhen entsprechend die Funktions- oder Hauptversion. `--set 2.0.0` setzt eine ausdrücklich
gewählte höhere Version. Der Befehl aktualisiert `backend/pyproject.toml`, den Produkteintrag in `backend/uv.lock`,
`frontend/package.json` und beide Produktversionsfelder in `frontend/package-lock.json`. Abhängigkeiten bleiben
unverändert. Inkonsistente Eingaben werden vor dem Schreiben abgelehnt. Die Tasks **Release: Bump Patch/Minor/Major**
und **Release: Check Versions** führen dieselben Aktionen aus. Es werden weder Commits noch Tags automatisch angelegt.

Danach Änderungen prüfen und committen, den Commit taggen und beides pushen, beispielsweise für Version 1.0.2:

```sh
git tag v1.0.2
git push origin main
git push origin v1.0.2
```

Der Tag muss auf den fertigen Release-Commit zeigen. Das Dashboard zeigt Produktversion und kurzen Commit-Hash;
nicht getaggte oder lokal geänderte Builds tragen die Kennzeichnung `dev`. Diese Informationen werden beim
Frontend-Build eingebettet und bleiben im ausgelieferten ZIP erhalten. Die Hash-Kennung identifiziert den
zugrunde liegenden Commit; bei lokalen Änderungen wird zusätzlich auf den abweichenden Stand hingewiesen.

`Tasks: Run Task` bietet:

| Aktion | Wirkung |
|---|---|
| Release: Inventory | Produktversion und Git-Hygiene prüfen; ausgewählte Dateien anzeigen. |
| Release: Bump Patch / Minor / Major | Die Produktversion vor dem Release synchron erhöhen. |
| Release: Check Versions | Alle Produktversionsfelder einschließlich Python-Lockfile vergleichen. |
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
| Anwenderstart | `INSTALL.txt` beschreibt Voraussetzungen und den ersten Start auf einem fremden Windows-PC. |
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

Nach bestandenem Windows-Job werden das Anwendungs-ZIP, der IEEE-39-Bus-Testdatensatz und deren Prüfsummen
sowie das Anwendungsmanifest als `gridlens-release`-Artefakt bereitgestellt. Der Testdatensatz wird für jeden Lauf
frisch aus dem eingecheckten Generator `backend/tests/ieee39.py` erstellt und bleibt ein separater Download; er
wird nicht in die installierte Anwendung eingebettet.

Jeder Push nach `main` veröffentlicht zusätzlich ein GitHub-Pre-Release mit dem Tag `dev-<Commit-SHA>` und
diesen geprüften Dateien. Ein `vX.Y.Z`-Tag veröffentlicht weiterhin ein stabiles GitHub Release, wenn Tag und
Produktversion übereinstimmen. Manuelle Branch-Läufe prüfen und paketieren, veröffentlichen aber kein Release.
Schreibrechte erhält ausschließlich der jeweilige Veröffentlichungsjob. Es wird kein persönlicher Token benötigt;
die Jobs verwenden `github.token`.

Der lokale Kandidat wird nicht automatisch veröffentlicht. Eine öffentliche Release-Datei stammt immer aus dem getesteten Commit. GitHub bietet zusätzlich seine eigenen Quellcodearchive an; diese entsprechen dem Repository und sind nicht das bereinigte Anwender-ZIP.
