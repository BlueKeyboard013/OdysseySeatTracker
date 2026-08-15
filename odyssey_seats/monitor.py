from datetime import datetime
import json
from pathlib import Path
from typing import Dict

from .amc import Availability, Seat, Showing
from .browser import AMCWebClient
from .config import Config
from .notify import Notifier


def _load_state(path: Path) -> dict:
    if not path.exists():
        return {"initialized": False, "showtimes": {}}
    try:
        value = json.loads(path.read_text())
        if not isinstance(value.get("showtimes"), dict):
            raise ValueError("showtimes is not an object")
        return value
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        raise RuntimeError(f"State file {path} is invalid: {exc}") from exc


def _save_state(path: Path, availability: Dict[str, Availability]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "initialized": True,
        "updatedAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "showtimes": {
            showtime_id: {
                "movieName": item.showing.movie_name,
                "localTime": item.showing.local_time,
                "purchaseUrl": item.showing.purchase_url,
                "available": [seat.key for seat in item.seats],
            }
            for showtime_id, item in availability.items()
        },
    }
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def _format_time(raw: str) -> str:
    try:
        return datetime.fromisoformat(raw).strftime("%a %b %-d at %-I:%M %p")
    except (ValueError, TypeError):
        return raw or "unknown time"


def run_once(config: Config) -> int:
    state = _load_state(config.state_file)
    notifier = Notifier(config.macos_notifications, config.webhook_url)
    with AMCWebClient(
        config.theatre_url, config.browser_executable, config.headless
    ) as client:
        availability, errors = client.scan(
            config.movie_title, config.days_ahead, config.min_row_exclusive
        )

    previous = state.get("showtimes", {})
    changes = []
    if state.get("initialized") or config.notify_on_start:
        for showtime_id, item in sorted(
            availability.items(), key=lambda pair: pair[1].showing.local_time
        ):
            old = set(previous.get(showtime_id, {}).get("available", []))
            new_seats = [seat for seat in item.seats if seat.key not in old]
            if new_seats:
                changes.append((item, new_seats))

    delivered = True
    for item, seats in changes:
        labels = ", ".join(seat.label for seat in seats[:12])
        if len(seats) > 12:
            labels += f", +{len(seats) - 12} more"
        message = (
            f"{len(seats)} new seat{'s' if len(seats) != 1 else ''} past row "
            f"{config.min_row_exclusive} for {_format_time(item.showing.local_time)}: {labels}"
        )
        delivered = notifier.send("Odyssey seats opened", message, item.showing.purchase_url) and delivered

    # Preserve the old snapshot for a showtime whose seat map temporarily failed.
    for showtime_id in errors:
        if showtime_id in previous and showtime_id not in availability:
            old = previous[showtime_id]
            availability[showtime_id] = Availability(
                showing=Showing(
                    id=showtime_id,
                    movie_name=old.get("movieName", config.movie_title),
                    local_time=old.get("localTime", ""),
                    auditorium="?",
                    purchase_url=old.get("purchaseUrl", ""),
                    seating_url="",
                ),
                seats=tuple(
                    Seat(int(key.split(":")[0]), int(key.split(":")[1]), "")
                    for key in old.get("available", [])
                ),
            )

    if delivered:
        _save_state(config.state_file, availability)
    if errors:
        print(f"Warning: {len(errors)} seat map(s) failed; their previous state was preserved.")
        for showtime_id, error in errors.items():
            print(f"  {showtime_id}: {error}")
    if not state.get("initialized") and not config.notify_on_start:
        print(f"Baseline saved for {len(availability)} matching showing(s); no first-run alerts sent.")
    elif not changes:
        print(f"No newly opened seats past row {config.min_row_exclusive}.")
    return 0 if delivered else 2
