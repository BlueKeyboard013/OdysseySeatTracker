import json
import subprocess
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def _is_ntfy(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host == "ntfy.sh" or host.endswith(".ntfy.sh")


class Notifier:
    def __init__(self, macos: bool, webhook_url: str, timeout: int = 15):
        self.macos = macos
        self.webhook_url = webhook_url
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return self.macos or bool(self.webhook_url)

    def send(self, title: str, message: str, url: str = "") -> bool:
        successes = []
        if self.macos:
            script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
            result = subprocess.run(
                ["osascript", "-e", script, title, message],
                check=False,
                capture_output=True,
                text=True,
            )
            successes.append(result.returncode == 0)
            if result.returncode != 0:
                print(f"macOS notification failed: {result.stderr.strip()}")
        if self.webhook_url:
            if _is_ntfy(self.webhook_url):
                # ntfy's push API: plain-text body, metadata via headers. "Click" makes
                # tapping the phone notification open the seat purchase page directly.
                headers = {
                    "Title": title.encode("ascii", "ignore").decode() or "Odyssey seats",
                    "Priority": "high",
                    "Tags": "movie_camera",
                    "User-Agent": "odyssey-seats/1.0",
                }
                if url:
                    headers["Click"] = url
                request = Request(
                    self.webhook_url, data=message.encode(), method="POST", headers=headers
                )
            else:
                body = json.dumps({"title": title, "message": message, "url": url}).encode()
                request = Request(
                    self.webhook_url,
                    data=body,
                    method="POST",
                    headers={"Content-Type": "application/json", "User-Agent": "odyssey-seats/1.0"},
                )
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    successes.append(200 <= response.status < 300)
            except Exception as exc:
                print(f"Webhook notification failed: {exc}")
                successes.append(False)
        print(f"{title}: {message}")
        return any(successes) if successes else True
