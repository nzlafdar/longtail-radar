"""LongTail Radar — Solana long-tail token risk agent with CoinGecko context."""
import os

__version__ = "1.0.0"


def clean_text(value):
    """API text safe to print/write: lone surrogates -> '?', non-str -> None.

    A malformed API JSON escape like "\ud83dMOON" becomes a lone surrogate
    that crashes utf-8 print/write even on a UTF-8 terminal.
    """
    if not isinstance(value, str):
        return None
    return value[:200].encode("utf-8", "replace").decode("utf-8")


def retry_after_wait(headers, cap=20.0, default=5.0):
    """Retry-After seconds clamped 0-cap; bad/non-finite -> default.

    Negative/NaN values used to crash time.sleep inside the 429 handler,
    masking the real rate-limit error with a ValueError.
    """
    import math as _math
    try:
        wait = float((headers or {}).get("Retry-After", default) or default)
    except (TypeError, ValueError, AttributeError):
        return default
    if not _math.isfinite(wait):
        return default
    return max(0.0, min(wait, cap))


MAX_RESPONSE_BYTES = 2_000_000


def read_json_capped(resp, max_bytes=MAX_RESPONSE_BYTES):
    """Parse a JSON response body, refusing bodies over the cap.

    read(max+1) bounds memory before decode/parse: a hostile or broken
    upstream (base URLs are env-configurable) cannot OOM the process
    with a giant or slow-drip body. Raises ValueError when over cap,
    so existing fail-closed/sample-degrade handlers take over.
    """
    import json as _json
    body = resp.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError(f"response body exceeds {max_bytes} bytes")
    return _json.loads(body.decode("utf-8"))


_DOTENV_ALLOWLIST = frozenset({
    "COINGECKO_API_KEY", "COINGECKO_API_KEY_HEADER", "COINGECKO_BASE_URL",
    "SOLANA_RPC_URL", "LONGTAIL_SAMPLE", "PORT",
})


def _load_dotenv():
    """Minimal .env loader (stdlib only). Real environment wins.

    Only the repo-root .env is read — never one in the current working
    directory, so running from an untrusted folder cannot redirect the
    API key — and only allowlisted keys are accepted.
    """
    path = os.path.join(os.path.dirname(__file__), "..", ".env")
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    if k in _DOTENV_ALLOWLIST:
                        os.environ.setdefault(k, v.strip().strip('"\''))
    except (OSError, UnicodeDecodeError):  # missing, or UTF-16/cp1252
        pass

_load_dotenv()
