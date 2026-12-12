# 🎯 Gewinnspiel-Radar

Lokales Python-Webprojekt, das **öffentliche** Gewinnspiel-Quellen (RSS-/Atom-Feeds und frei
zugängliche Gewinnspiel-Webseiten/Blogs) einliest, die Teilnahmebedingungen automatisch
analysiert, eine **Gewinnchancen-Bewertung (1–100)** berechnet und dir die Teilnahme mit
**einem Klick** vorbereitet.

> **Wichtig:** Das Tool interagiert **nicht** mit Instagram. Kein Login, kein Like, kein
> Kommentar, kein Scraping geschützter Seiten. Es liest nur öffentliche Feeds/Seiten. Die
> Teilnahme machst **du** manuell: Der Button „Kommentar kopieren & öffnen“ legt den
> Kommentarvorschlag in die Zwischenablage und öffnet den Beitrag in einem neuen Tab. Den
> Kommentar fügst du selbst ein.

---

## Funktionen

| Bereich | Umsetzung |
| --- | --- |
| **Quellen-Manager** | RSS-/Atom-Feeds und Web-Seiten, im UI oder in `config.json` pflegbar; Deduplizierung über URL- und Titel-Hash |
| **Scan** | Button „Jetzt scannen“ im Dashboard; optionaler Hintergrund-Scheduler (`SCHEDULER_ENABLED=true`) |
| **Bedingungs-Parser** | Preis, Wert in €, Deadline, Region, Plattform, Veranstalter-Handle (`host_handle`), Like/Follow/Story/Kommentar, Anzahl zu markierender Freunde, Zusatzbedingungen |
| **Story-Filter** | Story-Pflicht („in deiner Story teilen“, „Story posten“, „in die Story packen“, „Story verlinken“, „Repost in der Story“ …) wird streng erkannt. Solche Gewinnspiele werden beim Scan automatisch auf „Übersprungen“ (Grund: *Story-Pflicht*) gesetzt und **nie** an Telegram gesendet |
| **Markierungs-Filter** | Mehr als 1 Markierung („2 Freunde“, „mehrere Freunde“, „markiere 3 Personen“) ⇒ automatisch „Übersprungen“ mit Grund *Mehr als 1 Markierung*, kein Telegram. „markiere 1 Freund“, „markiere eine Person“, „verlinke jemanden“ zählen als genau 1 |
| **Erstaccount** | `PRIMARY_TAG_HANDLE` (`.env` oder Einstellungen) wird bei genau 1 Markierung immer eingesetzt – ohne Rotation aus der Freundesliste |
| **Telegram-Push** | Neue Top-Gewinnspiele ohne Story-Pflicht und mit max. 1 Markierung ab `TELEGRAM_MIN_SCORE` als HTML-Nachricht mit To-do-Zeile, kopierbarem Kommentar und Inline-Buttons (Im Zweitaccount öffnen, ✅ Erledigt, 🎲 Neuer Kommentar) |
| **KI-Analyse** | OpenAI-kompatible API via `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`; ohne Key automatischer Regex-/Keyword-Fallback |
| **Chancen-Score** | Transparenter Score 1–100 mit Begründung (`score_reason`) |
| **Kommentar-Generator** | Natürliche deutsche Vorschläge, die den erkannten Preis nennen und die nötige Anzahl echter Handles zufällig aus deiner Freundesliste einsetzen (bei zu wenigen Handles Platzhalter `@name1`, `@name2` …) |
| **Dashboard** | Tailwind (CDN) + Vanilla JS: Filter (Status/Plattform/Region, Toggles „Story-Pflicht ausblenden“ und „Max. 1 Markierung“, beide standardmäßig aktiv), Sortierung (Score/Deadline/Neueste), Karten mit Score-Ring, Bedingungs-Tags, 1-Sekunden-Checkliste, editierbarem Kommentar, „Würfeln“, „Kopieren & öffnen“, „Überspringen“; Telegram- und Erstaccount-Felder in den Einstellungen |
| **Demo-Daten** | Beim ersten Start 5 realistische Beispiel-Gewinnspiele, damit sofort etwas zu sehen ist |

---

## Schnellstart

Voraussetzung: **Python 3.11+**.

```bash
# 1) Virtuelle Umgebung anlegen und aktivieren
python -m venv .venv
.venv\Scripts\activate          # Windows (Git Bash: source .venv/Scripts/activate)
# source .venv/bin/activate     # macOS/Linux

# 2) Abhängigkeiten installieren
pip install -r requirements.txt

# 3) (optional) LLM konfigurieren – ohne Key läuft der Regel-Fallback
cp .env.example .env

# 4) Server starten
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Dann öffnen: **http://127.0.0.1:8000** · API-Doku: **http://127.0.0.1:8000/docs**

Die SQLite-Datei `gewinnspiel_radar.db` wird beim ersten Start automatisch angelegt.

---

## Eigene Feeds eintragen

**Variante A – im UI:** Zahnrad „⚙︎ Einstellungen“ → Bereich *Quellen* → Name, URL, Typ
(`auto`, `RSS / Atom`, `Web-Seite`) → **Hinzufügen**. Mit *Pause* deaktivierst du eine Quelle.

**Variante B – in `config.json`:** Der Block `sources` wird beim Start in die Datenbank
übernommen, sofern die URL noch nicht existiert.

```json
{
  "sources": [
    { "name": "Mein Lieblingsblog", "url": "https://example.com/feed", "type": "rss", "enabled": true },
    { "name": "Gewinnspiel-Blog", "url": "https://example.com/gewinnspiele/", "type": "web", "enabled": true }
  ],
  "scheduler": { "enabled": false, "interval_minutes": 60 }
}
```

* `type: "auto"` erkennt Feed oder Web-Seite selbst.
* Web-Seiten werden über Überschriften und Links mit Gewinnspiel-Keywords ausgewertet.

Alle Quellen aus der Web-UI werden automatisch nach `data/sources.json` gespiegelt.
Diese Datei ist für GitHub Actions gedacht (siehe unten) und darf ins Repository.
Die Datenbank bleibt lokal (`.gitignore`).

## Freundesliste eintragen

Zahnrad → *Freundesliste* → echte Handles eingeben, z. B. `@freund1, @freund2, @freund3`
(Komma, Leerzeichen oder Zeilenumbruch als Trenner). Der Generator setzt bei jedem Würfeln
genau `tags_needed` zufällige Handles ein. Reichen die Handles nicht, erscheinen Platzhalter
`@name1`, `@name2` und ein Hinweis.

## Telegram-Benachrichtigung einrichten

Damit bekommst du neue Top-Gewinnspiele **ohne Story-Pflicht** direkt aufs Handy.

1. **Bot anlegen:** In Telegram `@BotFather` öffnen → `/newbot` → Token kopieren (Format `123456:ABC…`).
2. **Chat-ID holen:** Dem neuen Bot `/start` schreiben, dann `@userinfobot` anschreiben und die ID kopieren.
3. **Eintragen:** In der App unter **⚙︎ Einstellungen → Telegram** Token, Chat-ID und Mindest-Score
   eintragen → **Speichern**. Alternativ in `.env`:

```env
TELEGRAM_BOT_TOKEN=<dein-bot-token>
TELEGRAM_CHAT_ID=<deine-chat-id>
TELEGRAM_MIN_SCORE=70
```

4. **Prüfen:** Button **„📨 Test-Nachricht an Telegram senden“**.

Priorität der Werte: Umgebungsvariable (`.env`) > Einstellungen in der Web-UI > Standard (70).
Ein Bot-Token ist **nicht** nötig, um die App zu starten. Ohne Token bleibt der Push einfach aus.

### Was passiert beim Fund?

Der Scan (Button *oder* Scheduler) sendet jedes neue Gewinnspiel mit `story_share_required = false`
und `score >= TELEGRAM_MIN_SCORE`. Das Feld `telegram_sent` in der Datenbank verhindert Doppelversand.
Story-Gewinnspiele werden nie gesendet.

```text
🎯 E-Bike-Gutschein im Wert von 1200 Euro · Score 79
💰 E-Bike-Gutschein im Wert von 1200 Euro
📅 bis 30.12.2026 · noch 18 Tage · 🌍 AT · Web

To-do: ❤️ Liken · ➕ @bikestore_wien · 💬 1 Tag (@mein_erstaccount)

<code>Da mache ich gerne mit! Über E-Bike-Gutschein … @mein_erstaccount kommt mit.</code>
```

Unter der Nachricht sitzen drei Buttons:

| Button | Wirkung |
| --- | --- |
| 📲 Im Zweitaccount öffnen | öffnet `target_url` (normalisiert, ohne Tracking-Parameter) |
| ✅ Erledigt | setzt das Gewinnspiel in der DB auf „Teilgenommen“ und ergänzt die Nachricht mit einem Häkchen |
| 🎲 Neuer Kommentar | erzeugt einen neuen Kommentar mit anderen Freunden und aktualisiert den `<code>`-Block live |

Die Klicks verarbeitet ein leichter Hintergrund-Worker per **Long-Polling** (`getUpdates`).
Er startet nur, wenn ein Bot-Token gesetzt ist. Es braucht **keine** öffentliche Domain und **keine**
Portfreigabe. Der Kommentar lässt sich in Telegram mit einem Tipp auf den `<code>`-Block kopieren.

### Link direkt im Zweitaccount öffnen

Der Button öffnet die normalisierte Adresse `https://www.instagram.com/…` – ohne `?igsh=…` und
andere Tracking-Parameter. So nimmt jede App den Link sauber an.

* **Android:** Instagram klonen (Hersteller-Dual-App, „Island“ oder „Parallel Space“) und dort den
  Zweitaccount anmelden. Der Link landet dann in der geklonten App.
* **iOS:** Instagram im Zweit-Browser öffnen (z. B. Firefox) und dort den Zweitaccount anmelden.
  Safari bleibt für den Erstaccount.
* **Telegram:** Einstellungen → Links → „Im In-App-Browser öffnen“ **ausschalten**. Sonst öffnet
  Telegram die Seite intern, ohne deinen Zweitaccount.
* Wenn der Link trotzdem im falschen Browser landet: In Android den Standard-Browser für
  `instagram.com`-Links auf den Zweit-Browser stellen.

## Automatischer Scan in der Cloud (GitHub Actions)

Der Scan kann alle 30 Minuten in der Cloud laufen – auch wenn der PC aus ist.
Die vollständige Anleitung steht in **[GITHUB_ACTIONS_SETUP.md](GITHUB_ACTIONS_SETUP.md)**.

```bash
python scripts/run_github_scan.py            # normaler Lauf (sendet an Telegram)
python scripts/run_github_scan.py --dry-run  # nur anzeigen, nichts senden
```

* **Quellen:** `data/sources.json` – wird aus der Web-UI automatisch mitgeschrieben.
* **Kein Doppel-Versand:** `data/sent_history.json` merkt sich jede geprüfte URL samt
  Zeitstempel. Einträge älter als 60 Tage werden beim Start gelöscht.
* **Filter gelten weiter:** Story-Pflicht und mehr als 1 Markierung werden übersprungen,
  der Kommentar nutzt `PRIMARY_TAG_HANDLE`.
* **Buttons in der Cloud:** nur „📲 Im Zweitaccount öffnen“. „✅ Erledigt“ und
  „🎲 Neuer Kommentar“ brauchen den lokalen Server.

## LLM aktivieren (optional)

```env
LLM_API_KEY=sk-...
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

Jeder OpenAI-kompatible Endpoint mit `/chat/completions` funktioniert. Ist der Key leer oder
schlägt der Aufruf fehl, analysiert die App regelbasiert weiter (kein Fehler im Scan).

---

## Erstaccount für Markierungen (`PRIMARY_TAG_HANDLE`)

```env
PRIMARY_TAG_HANDLE=@mein_erstaccount
```

Oder in der App: **⚙︎ Einstellungen → Markierung (Erstaccount)** → Handle eintragen → **Speichern**.
Priorität: `.env` > Web-UI.

* `tags_needed == 1` ⇒ der Kommentar markiert **immer** `PRIMARY_TAG_HANDLE`. Kein Zufall, keine
  Rotation aus der Freundesliste. Der Button „🎲 Neuer Kommentar“ ändert nur den Satzbau.
* `tags_needed == 0` ⇒ kurzer Kommentar ohne Markierung.
* `tags_needed > 1` ⇒ das Gewinnspiel wird übersprungen (siehe Filter unten).

## Filter: Story-Pflicht und Markierungen

Beim Scan wird jedes neue Gewinnspiel geprüft:

| Fall | Status | Grund | Telegram |
| --- | --- | --- | --- |
| `story_share_required = true` | Übersprungen | Story-Pflicht | nein |
| `tags_needed > 1` | Übersprungen | Mehr als 1 Markierung | nein |
| sonst | Neu | – | ja, wenn `score >= TELEGRAM_MIN_SCORE` |

In der Filterleiste des Dashboards blenden die Toggles **„Story-Pflicht ausblenden“** und
**„Max. 1 Markierung“** unpassende Einträge zusätzlich aus. Beide sind standardmäßig aktiv.

## Chancen-Score (transparent)

Startwert 38, danach:

* **Region:** AT +20 · DACH +16 · DE +14 · CH +12 · International +2 · Unbekannt +4
  (regional begrenzt = weniger Konkurrenz)
* **Deadline:** heute +24 · ≤3 Tage +22 · ≤7 Tage +17 · ≤14 Tage +11 · ≤30 Tage +5 · kein Datum −5 · abgelaufen −40
* **Preiswert:** ≥1000 € +15 · ≥500 € +12 · ≥250 € +9 · ≥100 € +5 · ≥40 € +2 · unbekannt −3
* **Aufwand:** Like −2 · Follow −3 · Kommentar −2 · Story teilen −8 · je markiertem Freund −2 (max. −6)
* **Unklarheiten:** fehlende Preisbeschreibung −5

Ergebnis wird auf 1–100 begrenzt. Die Begründung steht auf jeder Karte unter „Warum dieser Score?“.

---

## API-Überblick

| Methode | Pfad | Zweck |
| --- | --- | --- |
| GET | `/api/giveaways` | Liste mit `status`, `platform`, `region`, `sort`, `q`, `include_skipped`, `hide_story`, `max_tags` |
| PATCH | `/api/giveaways/{id}` | Status/Kommentar/Tags/Deadline ändern (Score wird neu berechnet) |
| POST | `/api/giveaways/{id}/comment` | Neuen Kommentar würfeln |
| POST | `/api/giveaways/{id}/take` \| `/skip` \| `/reset` | Status setzen |
| POST | `/api/giveaways/recalculate` | Alle Scores neu berechnen |
| GET/POST | `/api/sources` | Quellen lesen/anlegen |
| PATCH/DELETE | `/api/sources/{id}` | Quelle pausieren/ändern/löschen |
| GET/POST | `/api/friends` · POST `/api/friends/bulk` · DELETE `/api/friends/{id}` | Freundesliste |
| POST | `/api/scan` | Scan jetzt starten (`{"source_ids": [1,2]}` optional) |
| GET/PUT | `/api/settings` | `PRIMARY_TAG_HANDLE` lesen / speichern |
| GET/PUT | `/api/telegram/settings` | Telegram-Werte lesen (Token nur als Flag) / speichern |
| POST | `/api/telegram/test` | Test-Nachricht an Telegram senden |
| GET | `/api/meta` | Filterwerte, Zähler, LLM-/Scheduler-Status |
| GET | `/api/health` | Health-Check |

---

## Projektstruktur

```
app/
  main.py            FastAPI-App, Lifespan (DB-Init, Seed, Scheduler)
  config.py          .env / config.json / Settings
  database.py        SQLite + SQLAlchemy
  models.py          Giveaway, Source, Friend, AppSetting
  schemas.py         Pydantic-Schemas
  telegram_notifier.py  Telegram-Push, Inline-Buttons, Long-Polling-Listener
  routers/           giveaways.py, sources.py, friends.py, scan.py, telegram.py, settings.py
  services/
    fetcher.py       httpx + feedparser + BeautifulSoup
    extractor.py     LLM-Analyse mit Regex-Fallback
    scoring.py       Chancen-Score
    commenter.py     Kommentar-Generator
    scanner.py       Scan-Ablauf inkl. Dedupe
    seed.py          Demo-Gewinnspiele + Startquellen
    scheduler.py     optionaler Hintergrund-Scan
static/
  index.html         Dashboard (Tailwind CDN)
  app.js             Vanilla-JS-Logik
config.json          Quellenliste + Scheduler
requirements.txt
```

## Hinweise & Grenzen

* Der Story-Filter ist absichtlich streng: Nennt ein Text „Story“, gilt die Story-Pflicht. Im Zweifel
  wird ein Gewinnspiel übersprungen statt gesendet.
* Web-Seiten werden nur oberflächlich ausgewertet (Überschriften/Links mit Keywords). Für
  tiefe Artikeltexte trage den Artikel-Link als eigene Quelle ein.
* Deadlines ohne Jahr werden als nächstes passendes Datum interpretiert.
* Geschätzte Preise sind Heuristiken aus dem Text – bitte vor der Teilnahme prüfen.
* Der Score ist eine Orientierung, keine Garantie.
* `config.json` wird beim Start nur ergänzend gelesen; Löschen einer Quelle erfolgt im UI.
