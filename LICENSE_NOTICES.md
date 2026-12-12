# Lizenz- und Abhängigkeitshinweise

Für den Projektcode des Multi-Source Intelligence Dashboard ist in diesem Repository derzeit keine ausdrückliche Projektlizenz hinterlegt. Diese Datei vergibt keine neue Lizenz. Vor einer öffentlichen Auslieferung sind die Nutzungs- und Weitergabebedingungen des Projektcodes festzulegen.

Das gebaute Frontend enthält Software Dritter. Das Release-ZIP enthält dafür `THIRD_PARTY_NOTICES.txt` mit Paketversionen, Lizenzmetadaten und den im installierten Paket vorhandenen Lizenz- und Hinweistexten. Fehlende separate Lizenztexte werden dort ausdrücklich benannt.

Die Backend- und GUI-Abhängigkeiten werden bei der Standardinstallation heruntergeladen. Ihre Lizenzinformationen gehören zu den jeweils installierten Paketen. Die erforderlichen Backend-Abhängigkeiten stehen in `backend/pyproject.toml`; `backend/uv.lock` dokumentiert den eingefrorenen Entwicklungsstand. Das bestehende Setup installiert weiterhin anhand der Versionsbereiche und ist damit noch keine vollständig gesperrte Offline-Installation.

Ein optionales Wheelhouse verteilt zusätzliche Binärpakete. Vor dessen Auslieferung sind Vollständigkeit, Zielplattform und die zugehörigen Lizenztexte gesondert zu prüfen. PowerFactory wird nicht mitgeliefert; dessen Installation und Nutzungsberechtigung sind Voraussetzung.

Die Schrift Manrope (frontend/src/assets/fonts/manrope-latin.woff2) steht unter der SIL Open Font License 1.1; der Lizenztext liegt als `frontend/src/assets/fonts/Manrope-LICENSE.txt` daneben und wird mit dem Frontend ausgeliefert.
