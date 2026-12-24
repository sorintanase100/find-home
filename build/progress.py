"""Progress on one line, and downloads that continue where they stopped."""
from contextlib import contextmanager
import json, socket, sys, threading, time, urllib.error, urllib.parse, urllib.request

AGENT = "find-home (open source map)"


class Bar:
    """bar = Bar("Reading"); bar.at(done, total). Without a total it shows the time. In a log it prints a few lines."""

    def __init__(self, label, unit=""):
        self.label, self.unit, self.start, self.last, self.step = label, unit, time.time(), 0.0, -1
        self.live, self.now, self.over = sys.stdout.isatty(), (0, None, ""), threading.Event()
        threading.Thread(target=self._tick, daemon=True).start()

    def _tick(self):
        """Keep the clock running while a long step has nothing to report."""
        while not self.over.wait(1):
            if time.time() - self.last > 1:
                self.at(*self.now)

    def at(self, done, total=None, note=""):
        now, self.now = time.time(), (done, total, note)
        if self.over.is_set():
            return
        if self.live:
            if now - self.last < .2:
                return
            self.last = now
            self._show(self._text(done, total, note))
        else:
            step = int(10 * done / total) if total else int((now - self.start) // 20)
            if step > self.step:
                self.step = step
                print("  " + self._text(done, total, note), flush=True)

    def _text(self, done, total, note):
        spent = time.time() - self.start
        if not total:
            count = f": {done:,.0f}{self.unit} {note}" if done else " ..."
            return f"{self.label}{count} ({spent:.0f} s)"
        share = min(1, done / total)
        left = f", about {spent / share * (1 - share):.0f} s left" if share > .03 and share < 1 else ""
        return f"{self.label}: [{'#' * int(24 * share):<24}] {100 * share:.0f}%  {done:,.0f} of {total:,.0f}{self.unit}{left}{note}"

    def _show(self, text):
        sys.stdout.write("\r  " + text[:110].ljust(110))
        sys.stdout.flush()

    def stop(self):
        self.over.set()

    def done(self, text):
        self.stop()
        spent = time.time() - self.start
        if self.live:
            self._show(f"{text} ({spent:.0f} s)")
            print()
        else:
            print(f"  {text} ({spent:.0f} s)", flush=True)


@contextmanager
def working(label):
    """A running clock for a step that cannot say how far it is."""
    bar = Bar(label)
    bar.at(0)
    try:
        yield
        bar.done(label)
    finally:
        bar.stop()


def why(e, url):
    """The real reason of a failed connection. Python only reports the last address it tried, which is often an unused IPv6 one."""
    if not isinstance(getattr(e, "reason", None), OSError):
        return str(e)
    host = urllib.parse.urlsplit(url).hostname
    try:
        socket.create_connection((host, 443), timeout=20).close()
        return f"{e} (a second try did connect)"
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET) as s:
            s.settimeout(20)
            s.connect((host, 443))
    except OSError as real:
        return f"{host} did not answer: {real}"
    return str(e)


def download(url, path, label, tries=6):
    """Save url to path. An interrupted download continues, also the next time this runs."""
    part, info = path.with_suffix(path.suffix + ".part"), path.with_suffix(path.suffix + ".part.json")
    bar = Bar(label, " MB")
    for attempt in range(tries):
        have = part.stat().st_size if part.exists() else 0
        tag = json.loads(info.read_text())["tag"] if have and info.exists() else ""
        head = {"User-Agent": AGENT, **({"Range": f"bytes={have}-", "If-Range": tag} if tag else {})}      # only if the file is still the same one
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60) as r:
                more = r.status == 206
                have = have if more else 0
                total = have + int(r.headers.get("Content-Length") or 0)
                info.write_text(json.dumps({"tag": r.headers.get("ETag") or r.headers.get("Last-Modified") or ""}))
                with open(part, "ab" if more else "wb") as f:
                    while block := r.read(1 << 18):
                        f.write(block)
                        have += len(block)
                        bar.at(have / 1e6, total / 1e6 if total else None)
            if total and have < total:
                raise ConnectionError("the connection was cut")
            part.replace(path)
            info.unlink()
            return bar.done(f"{label}: {have / 1e6:.0f} MB")
        except (OSError, urllib.error.URLError) as e:
            bar.stop()
            code = getattr(e, "code", None)
            if attempt == tries - 1 or code in (400, 401, 403, 404, 410):      # waiting will not change these
                raise
            wait = min(120, 10 * 2 ** attempt)
            print(f"\n  {why(e, url)}. Trying again in {wait} seconds, what is already there is kept.", flush=True)
            time.sleep(wait)
            bar = Bar(label, " MB")
