# GitHub Actions einrichten

Der Scan läuft alle 30 Minuten in der Cloud. Der PC darf ausgeschaltet sein.

## 1. Dateien ins Repository pushen

Diese Dateien müssen im Repository liegen:

- `scripts/run_github_scan.py`
- `data/sources.json` (deine Quellen)
- `data/sent_history.json` (Sendeverlauf, wird vom Workflow aktualisiert)
- `.github/workflows/scan.yml`
- `requirements.txt`

`.env` und `*.db` bleiben lokal (sind in `.gitignore`).

## 2. GitHub Secrets eintragen

Im Repository: **Settings → Secrets and variables → Actions → New repository secret**

| Secret | Pflicht | Beispiel | Bedeutung |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ja | `<dein-bot-token>` | Bot-Token von @BotFather |
| `TELEGRAM_CHAT_ID` | ja | `<deine-chat-id>` | Chat-ID deines Empfangs-Chats |
| `TELEGRAM_MIN_SCORE` | nein | `70` | Mindest-Score (Standard 70) |
| `PRIMARY_TAG_HANDLE` | ja bei 1 Markierung | `@mein_erstaccount` | Erstaccount für Markierungen |
| `LLM_API_KEY` | nein | `sk-...` | LLM-Analyse; ohne Key läuft der Regex-Parser |
| `LLM_BASE_URL` | nein | `https://api.openai.com/v1` | Endpunkt des LLM |
| `LLM_MODEL` | nein | `gpt-4o-mini` | Modellname |

Wichtig: Der Bot muss dir schreiben dürfen. Schreibe ihm einmal `/start`.

## 3. Workflow testen

**Actions → Gewinnspiel-Scan → Run workflow**.

Der Lauf zeigt am Ende eine Zusammenfassung:

```
Quellen: 3 · Meldungen: 42 · Duplikate: 0
Übersprungen: 7 Story-Pflicht · 3 mehrere Markierungen
Gesendet: 2
```

## 4. Wie der Doppel-Versand verhindert wird

`data/sent_history.json` speichert die Hashes jeder geprüften URL. Der Workflow
committet die Datei nach jedem Lauf mit `[skip ci]`. Alte Einträge (älter als
60 Tage) werden beim Start automatisch gelöscht.

## 5. Quellen verwalten

Quellen legst du bequem in der lokalen Web-UI an. Beim nächsten lokalen Scan
oder Start schreibt die App sie nach `data/sources.json`. Danach committen und
pushen:

```bash
git add data/sources.json
git commit -m "Quellen aktualisieren"
git push
```

Alternativ bearbeitest du `data/sources.json` direkt:

```json
{
  "sources": [
    {"name": "Mein Feed", "url": "https://example.com/feed.xml", "type": "rss", "enabled": true}
  ]
}
```

## 6. Grenzen in GitHub Actions

- Kein Webserver und keine SQLite-DB: Der Scan arbeitet nur mit den Dateien.
- Telegram-Buttons „✅ Erledigt“ und „🎲 Neuer Kommentar“ brauchen den lokalen
  Server (Callback-Listener). In der Cloud gibt es nur den Button
  „📲 Im Zweitaccount öffnen“.
- `schedule` startet oft mit einigen Minuten Verzögerung. GitHub garantiert
  keine exakte Minute.
- Nach 60 Tagen Inaktivität pausiert GitHub geplante Workflows. Dann im
  Actions-Tab einmal „Enable workflow“ klicken.

## 7. Lokal testen

```bash
# Trockenlauf ohne Telegram
python scripts/run_github_scan.py --dry-run
```

Unter Windows den Projekt-Interpreter nutzen:

```bash
.venv/Scripts/python.exe scripts/run_github_scan.py --dry-run
```
