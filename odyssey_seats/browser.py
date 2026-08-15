from dataclasses import replace
from datetime import date, datetime, timedelta
import re
from typing import Dict, List

from .amc import Availability, Showing, candidates_to_seats, seat_page_url, showtime_id


class BrowserError(RuntimeError):
    pass


DATE_PATTERN = re.compile(
    r"\b(?:(?:Today|Tomorrow|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+)?"
    r"((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+"
    r"\d{1,2},\s+\d{4})\b",
    re.IGNORECASE,
)
TIME_PATTERN = re.compile(r"\b\d{1,2}:\d{2}\s*(?:am|pm)\b", re.IGNORECASE)


def displayed_showtime(body: str, fallback: str) -> str:
    """Read AMC's authoritative local date and time from a seat page."""
    date_match = DATE_PATTERN.search(body)
    time_match = TIME_PATTERN.search(body)
    if not date_match or not time_match:
        return fallback
    stable_date = datetime.strptime(date_match.group(1), "%B %d, %Y").date().isoformat()
    return f"{stable_date} {time_match.group(0).upper()}"


DISCOVER_SCRIPT = r"""
(title) => {
  const wanted = title.trim().toLowerCase();
  const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,[role="heading"]')]
    .filter((node) => (node.textContent || '').trim().toLowerCase().includes(wanted));
  const found = new Map();
  for (const heading of headings) {
    let container = heading;
    for (let depth = 0; depth < 8 && container; depth++, container = container.parentElement) {
      const links = [...container.querySelectorAll('a[href*="/showtimes/"]')];
      if (!links.length) continue;
      for (const link of links) {
        const href = link.href || '';
        const match = href.match(/\/showtimes\/(\d+)/);
        if (!match) continue;
        found.set(match[1], {
          id: match[1],
          href,
          label: (link.innerText || link.getAttribute('aria-label') || '').trim()
        });
      }
      break;
    }
  }
  return [...found.values()];
}
"""


SEATS_SCRIPT = r"""
() => {
  const screenMarkers = [...document.querySelectorAll('h1,h2,h3,h4,div,span')]
    .filter((node) => (node.textContent || '').trim().toLowerCase() === 'screen')
    .map((node) => node.getBoundingClientRect().top + window.scrollY);
  const screenY = screenMarkers.length ? Math.max(...screenMarkers) : 0;
  const nodes = [...document.querySelectorAll(
    'button, input, [role="button"], [data-seat], [data-seat-name], [data-row]'
  )];
  const results = [];
  for (const node of nodes) {
    const rect = node.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) continue;
    if (rect.top + window.scrollY <= screenY) continue;
    const attributes = [
      node.getAttribute('aria-label'), node.getAttribute('title'),
      node.getAttribute('data-seat-name'), node.getAttribute('data-seat'),
      node.id, node.getAttribute('name'), node.className, node.textContent
    ].filter((value) => typeof value === 'string').join(' ');
    const explicitRow = node.getAttribute('data-row') || node.getAttribute('data-row-name');
    const explicitColumn = node.getAttribute('data-column') || node.getAttribute('data-seat-number');
    const match = attributes.match(/(?:seat\s*)?([A-Z]{1,2})\s*[- ]?(\d{1,3})(?!\d)/i);
    const rowLabel = (explicitRow || (match && match[1]) || '').trim();
    const column = Number(explicitColumn || (match && match[2]) || 0);
    if (!rowLabel || !column) continue;
    const status = attributes.toLowerCase();
    const unavailable = node.disabled || node.getAttribute('aria-disabled') === 'true' ||
      /occupied|unavailable|sold|reserved|not available/.test(status);
    const positive = /available|canreserve|can-reserve|seat/.test(status) ||
      node.matches('input:not(:disabled), button:not(:disabled), [role="button"]');
    results.push({
      rowLabel,
      column,
      name: `${rowLabel.toUpperCase()}${column}`,
      available: positive && !unavailable,
      y: Math.round(rect.top + window.scrollY)
    });
  }
  return results;
}
"""


class AMCWebClient:
    def __init__(self, theatre_url: str, browser_executable: str, headless: bool, timeout_ms: int = 15000):
        self.theatre_url = theatre_url.rstrip("/")
        self.browser_executable = browser_executable
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._playwright = None
        self._browser = None
        self._page = None

    def __enter__(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise BrowserError(
                "Playwright is not installed. Run: python3 -m pip install --user playwright"
            ) from exc
        self._playwright = sync_playwright().start()
        options = {"headless": self.headless}
        if self.browser_executable:
            options["executable_path"] = self.browser_executable
        self._browser = self._playwright.chromium.launch(**options)
        context = self._browser.new_context(
            locale="en-US",
            timezone_id="America/Los_Angeles",
            viewport={"width": 1440, "height": 1000},
        )
        context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in {"image", "media", "font"}
            else route.continue_(),
        )
        self._page = context.new_page()
        self._page.set_default_timeout(self.timeout_ms)
        return self

    def __exit__(self, exc_type, exc, traceback):
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    def _navigate(self, url: str) -> None:
        try:
            self._page.goto(url, wait_until="commit", timeout=self.timeout_ms)
            self._page.wait_for_timeout(1500)
        except Exception as exc:
            raise BrowserError(f"Could not load {url}: {exc}") from exc
        text = self._page.locator("body").inner_text().lower()
        if any(message in text for message in (
            "verify you are human", "access denied", "just a moment", "unusual traffic"
        )):
            raise BrowserError(
                "AMC presented browser verification. Set HEADLESS=false in .env, restart, "
                "and complete the verification in Chrome."
            )

    def discover_showings(self, movie_title: str, days_ahead: int) -> List[Showing]:
        result: Dict[str, Showing] = {}
        today = date.today()
        successful_dates = 0
        for offset in range(days_ahead):
            day = today + timedelta(days=offset)
            print(f"Checking AMC listings for {day.isoformat()}...")
            self._navigate(f"{self.theatre_url}/showtimes?date={day.isoformat()}")
            if movie_title.casefold() not in self._page.locator("body").inner_text().casefold():
                self._page.wait_for_timeout(2000)
            raw_links = self._page.evaluate(DISCOVER_SCRIPT, movie_title)
            body = self._page.locator("body").inner_text().casefold()
            if movie_title.casefold() in body:
                successful_dates += 1
            for item in raw_links:
                identifier = showtime_id(item["href"])
                seats_url = seat_page_url(item["href"])
                if not identifier or not seats_url:
                    continue
                label = item.get("label", "")
                result[identifier] = Showing(
                    id=identifier,
                    movie_name=movie_title,
                    local_time=f"{day.isoformat()} {label}".strip(),
                    auditorium="?",
                    purchase_url=seats_url,
                    seating_url=seats_url,
                )
        if successful_dates and not result:
            raise BrowserError(
                "AMC listed the movie but its showtime links could not be read. "
                "Try HEADLESS=false; AMC may have changed the page controls."
            )
        showings = sorted(result.values(), key=lambda item: item.local_time)
        print(f"Found {len(showings)} matching showtime(s).")
        return showings

    def available_seats(self, showing: Showing, min_row_exclusive: int) -> Availability:
        self._navigate(showing.seating_url)
        body = self._page.locator("body").inner_text()
        if showing.movie_name.casefold() not in body.casefold() or "Seat Map" not in body:
            self._page.wait_for_timeout(2500)
            body = self._page.locator("body").inner_text()
        if showing.movie_name.casefold() not in body.casefold():
            raise BrowserError(f"Showtime {showing.id} is not for {showing.movie_name}")
        if "Seat Map" not in body and "Select Seats" not in body:
            raise BrowserError(f"AMC did not display a seat map for showtime {showing.id}")
        candidates = self._page.evaluate(SEATS_SCRIPT)
        if not candidates:
            raise BrowserError(
                f"No seat controls were readable for showtime {showing.id}; "
                "AMC may have changed its markup."
            )
        verified_showing = replace(
            showing, local_time=displayed_showtime(body, showing.local_time)
        )
        return Availability(
            verified_showing, candidates_to_seats(candidates, min_row_exclusive)
        )

    def scan(self, movie_title: str, days_ahead: int, min_row_exclusive: int):
        availability: Dict[str, Availability] = {}
        errors: Dict[str, str] = {}
        showings = self.discover_showings(movie_title, days_ahead)
        for index, showing in enumerate(showings, start=1):
            print(f"Checking seat map {index}/{len(showings)}: {showing.local_time}")
            try:
                availability[showing.id] = self.available_seats(showing, min_row_exclusive)
            except Exception as exc:
                errors[showing.id] = str(exc)
        return availability, errors
