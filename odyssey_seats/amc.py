"""Shared models and parsing helpers for AMC's public seat pages."""

from dataclasses import dataclass
import re
from typing import Iterable, Tuple


@dataclass(frozen=True)
class Seat:
    row: int
    column: int
    name: str

    @property
    def key(self) -> str:
        return self.name.upper() if self.name else f"{self.row}:{self.column}"

    @property
    def label(self) -> str:
        return self.name or f"row {self.row}, seat {self.column}"


@dataclass(frozen=True)
class Showing:
    id: str
    movie_name: str
    local_time: str
    auditorium: str
    purchase_url: str
    seating_url: str


@dataclass(frozen=True)
class Availability:
    showing: Showing
    seats: Tuple[Seat, ...]


def showtime_id(url: str) -> str:
    match = re.search(r"/showtimes/(\d+)", url)
    return match.group(1) if match else ""


def seat_page_url(url: str) -> str:
    identifier = showtime_id(url)
    return f"https://www.amctheatres.com/showtimes/{identifier}/seats" if identifier else ""


def candidates_to_seats(candidates: Iterable[dict], min_row_exclusive: int) -> Tuple[Seat, ...]:
    """Convert browser-extracted candidates, using visual Y position as row order."""
    candidates = list(candidates)
    row_y = {}
    for item in candidates:
        raw_label = str(item.get("rowLabel", ""))
        label = raw_label.upper()
        if re.fullmatch(r"[A-Z]{1,2}", raw_label):
            row_y[label] = min(float(item.get("y", 0)), row_y.get(label, float("inf")))
    ordered_rows = sorted(row_y, key=lambda label: row_y[label])
    row_number = {label: index + 1 for index, label in enumerate(ordered_rows)}

    seats = []
    for item in candidates:
        raw_label = str(item.get("rowLabel", ""))
        if not re.fullmatch(r"[A-Z]{1,2}", raw_label):
            continue
        label = raw_label.upper()
        visual_row = row_number.get(label, 0)
        if not item.get("available") or visual_row <= min_row_exclusive:
            continue
        column = int(item.get("column") or 0)
        name = str(item.get("name") or f"{label}{column}").upper()
        seats.append(Seat(visual_row, column, name))
    return tuple(sorted(set(seats), key=lambda seat: (seat.row, seat.column, seat.name)))
