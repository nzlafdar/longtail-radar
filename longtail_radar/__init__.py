"""LongTail Radar — Solana long-tail token risk agent with CoinGecko context."""
import os

__version__ = "1.0.0"


def _load_dotenv():
    """Minimal .env loader (stdlib only). Real environment wins."""
    for path in (".env", os.path.join(os.path.dirname(__file__), "..", ".env")):
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        os.environ.setdefault(k.strip(), v.strip().strip('"\''))
            break
        except OSError:
            continue


_load_dotenv()
