"""Backend interface for live system-audio capture.

A backend captures stereo float32 audio at 48 kHz and hands blocks of shape (n, 2) to the
`push` callback from any thread.  Backends must import their platform dependencies lazily
(inside `available()` / `start()`), so a missing tool or wheel only disables that backend.
"""


class Backend:
    name = "base"
    label = "Unsupported"
    default_source = ""

    def available(self):
        """-> (ok: bool, reason: str).  Must never raise."""
        return False, "not implemented"

    def list_sources(self):
        """-> list of (id, label, description) for the dropdown.  Must never raise."""
        return []

    def start(self, source, push):
        """Begin capture.  Raise RuntimeError with a readable message on failure."""
        raise NotImplementedError

    def stop(self):
        pass

    def check(self):
        """Called about once a second while live.  Return an error string to abort capture."""
        return None
