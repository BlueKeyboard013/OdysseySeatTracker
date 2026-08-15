import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from odyssey_seats.amc import (
    Availability,
    Seat,
    Showing,
    candidates_to_seats,
    seat_page_url,
    showtime_id,
)
from odyssey_seats.config import Config
from odyssey_seats.browser import displayed_showtime
from odyssey_seats.monitor import run_once


class SeatParsingTests(unittest.TestCase):
    def test_displayed_showtime_comes_from_seat_page(self):
        body = "The Odyssey\nAMC Metreon 16\nTomorrow, August 16, 2026\n10:00 am\n2 HR 52 MIN"
        self.assertEqual(
            displayed_showtime(body, "wrong"),
            "2026-08-16 10:00 AM",
        )

    def test_showtime_urls(self):
        url = "https://www.amctheatres.com/showtimes/144251475/something"
        self.assertEqual(showtime_id(url), "144251475")
        self.assertEqual(
            seat_page_url(url),
            "https://www.amctheatres.com/showtimes/144251475/seats",
        )

    def test_only_available_seats_after_ninth_visual_row(self):
        candidates = [{
            "rowLabel": "on", "column": 200, "name": "ON200",
            "available": True, "y": 10,
        }]
        for index, label in enumerate("ABCDEFGHJKL", start=1):
            candidates.append({
                "rowLabel": label,
                "column": 2,
                "name": f"{label}2",
                "available": label in {"J", "K", "L"},
                "y": index * 50,
            })
        seats = candidates_to_seats(candidates, 9)
        self.assertEqual([seat.label for seat in seats], ["K2", "L2"])
        self.assertEqual([seat.row for seat in seats], [10, 11])


class MonitorTests(unittest.TestCase):
    def config(self, state_file):
        return Config(
            theatre_url="https://www.amctheatres.com/movie-theatres/test",
            movie_title="The Odyssey",
            min_row_exclusive=9,
            days_ahead=7,
            poll_seconds=300,
            macos_notifications=False,
            webhook_url="",
            notify_on_start=False,
            state_file=state_file,
            browser_executable="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            headless=True,
        )

    def availability(self, seats):
        showing = Showing("42", "The Odyssey", "2026-08-16 8:00 PM", "1", "https://buy", "seats")
        return {"42": Availability(showing, tuple(seats))}

    @patch("odyssey_seats.monitor.Notifier.send")
    @patch("odyssey_seats.monitor.AMCWebClient")
    def test_first_run_baselines_then_only_new_seats_alert(self, web_client, send):
        scan = web_client.return_value.__enter__.return_value.scan
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            scan.return_value = (self.availability([Seat(10, 2, "K2")]), {})
            self.assertEqual(run_once(self.config(state)), 0)
            send.assert_not_called()

            scan.return_value = (self.availability([Seat(10, 2, "K2"), Seat(11, 3, "L3")]), {})
            send.return_value = True
            self.assertEqual(run_once(self.config(state)), 0)
            send.assert_called_once()
            self.assertIn("L3", send.call_args.args[1])
            self.assertNotIn("K2", send.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
