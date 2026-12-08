"""Shared headless-browser export shutdown retry helper."""
from __future__ import annotations

import warnings

BROWSER_SHUTDOWN_TIMEOUT = "Couldn't close or kill browser subprocess"


def retry_browser_shutdown(call, attempts: int = 3):
    """Run ``call``, retrying only on headless-browser shutdown timeout."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except RuntimeError as err:
            if BROWSER_SHUTDOWN_TIMEOUT not in str(err) or attempt == attempts:
                raise
            warnings.warn(
                f"browser shutdown timed out; attempt {attempt + 1} of {attempts}",
                RuntimeWarning,
                stacklevel=2,
            )
