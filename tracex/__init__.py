"""TraceX public-source investigation toolkit."""
from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tracex-osint")
except PackageNotFoundError:
    __version__ = "0.4.0"  # Source checkout before installation.
