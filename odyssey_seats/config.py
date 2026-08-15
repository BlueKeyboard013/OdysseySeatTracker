from dataclasses import dataclass
from pathlib import Path
import os
import sys


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _positive_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def load_dotenv(path: Path = Path(".env")) -> None:
    """Load a deliberately small, dependency-free subset of .env syntax."""
    if not path.exists():
        return
    for raw_line in path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Config:
    theatre_url: str
    movie_title: str
    min_row_exclusive: int
    days_ahead: int
    poll_seconds: int
    macos_notifications: bool
    webhook_url: str
    notify_on_start: bool
    state_file: Path
    browser_executable: str
    headless: bool

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        title = os.getenv("MOVIE_TITLE", "The Odyssey").strip()
        if not title:
            raise ValueError("MOVIE_TITLE cannot be empty")
        return cls(
            theatre_url=os.getenv(
                "AMC_THEATRE_URL",
                "https://www.amctheatres.com/movie-theatres/san-francisco/amc-metreon-16",
            ).strip().rstrip("/"),
            movie_title=title,
            min_row_exclusive=_positive_int("MIN_ROW_EXCLUSIVE", 9, 0),
            days_ahead=_positive_int("DAYS_AHEAD", 7),
            poll_seconds=_positive_int("POLL_SECONDS", 300, 30),
            macos_notifications=_bool("MACOS_NOTIFICATIONS", sys.platform == "darwin"),
            webhook_url=os.getenv("NOTIFY_WEBHOOK_URL", "").strip(),
            notify_on_start=_bool("NOTIFY_ON_START", False),
            state_file=Path(os.getenv("STATE_FILE", ".data/state.json")),
            browser_executable=os.getenv(
                "BROWSER_EXECUTABLE",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            ).strip(),
            headless=_bool("HEADLESS", True),
        )
