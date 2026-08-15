# Odyssey seat alerts

This project opens AMC's public booking pages in Chrome, finds every upcoming
showing whose title contains **The Odyssey** at **AMC Metreon 16**, and notifies
you when a seat newly appears after the 9th physical row. It does not require an
AMC API key and never reserves or purchases anything.

Rows are ordered by their visual position below the screen, so skipped letter
labels such as `I` do not make the row threshold inaccurate.

## Setup on macOS

From this project directory, run:

```bash
python3 -m pip install --user 'playwright>=1.40,<2'
cp .env.example .env
python3 -m odyssey_seats.cli --once
```

The monitor uses the copy of Google Chrome already installed in `/Applications`;
you do not need to run `playwright install` or download another browser.

The first successful scan saves a baseline and intentionally sends no alerts.
Then keep the watcher running:

```bash
caffeinate -i python3 -m odyssey_seats.cli
```

Leave that Terminal window open. Press `Control-C` to stop it. On macOS, alerts
appear in Notification Center through `osascript`.

## If AMC asks you to verify the browser

Change this line in `.env`:

```text
HEADLESS=false
```

Restart the monitor and complete AMC's verification in the visible Chrome
window. Public-page monitoring is inherently more sensitive to AMC site changes
than an official API; failures are printed and never overwrite the last known
seat state.

## Configuration

| Variable | Default | Meaning |
|---|---:|---|
| `AMC_THEATRE_URL` | Metreon 16 | AMC theatre listing page |
| `MOVIE_TITLE` | `The Odyssey` | Case-insensitive title substring |
| `MIN_ROW_EXCLUSIVE` | `9` | Only physical rows after this position qualify |
| `DAYS_AHEAD` | `7` | Dates scanned, including today |
| `POLL_SECONDS` | `300` | Delay between scans; minimum 30 seconds |
| `BROWSER_EXECUTABLE` | Installed Google Chrome | Browser used for public pages |
| `HEADLESS` | `true` | Run Chrome without visible windows |
| `MACOS_NOTIFICATIONS` | `true` on macOS | Native desktop notification |
| `NOTIFY_WEBHOOK_URL` | empty | Optional JSON webhook (`title`, `message`, `url`) |
| `NOTIFY_ON_START` | `false` | Alert for existing seats on the first scan |

Delete `.data/state.json` to reset the baseline.

## Tests

```bash
python3 -m unittest discover -v
```
