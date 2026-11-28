"""Validated network budgets shared by investigations, verification and diagnostics."""
import math
import os
from dataclasses import dataclass, fields


@dataclass(frozen=True)
class NetworkConfig:
    connect_timeout: float = 20.0
    read_timeout: float = 20.0
    request_timeout: float = 25.0
    investigation_timeout: float = 180.0
    concurrency: int = 3
    retries: int = 2

    def __post_init__(self):
        for name in ("connect_timeout", "read_timeout", "request_timeout", "investigation_timeout"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive number of seconds.")
        if not 1 <= self.concurrency <= 32:
            raise ValueError("concurrency must be between 1 and 32.")
        if not 0 <= self.retries <= 3:
            raise ValueError("retries must be between 0 and 3.")

    @classmethod
    def load(cls, args=None):
        values = {}
        for field in fields(cls):
            raw = getattr(args, field.name, None)
            if raw is None:
                raw = os.getenv("TRACEX_" + field.name.upper())
            if raw is not None:
                try:
                    values[field.name] = field.type(raw)
                except (ValueError, TypeError, OverflowError):
                    raise ValueError(f"Invalid numeric setting for {field.name}.") from None
        return cls(**values)


def add_network_options(parser):
    descriptions = {
        "connect_timeout": "Maximum seconds for a connection or TLS handshake.",
        "read_timeout": "Maximum seconds of inactivity during a read.",
        "request_timeout": "Wall-clock budget in seconds per HTTP attempt.",
        "investigation_timeout": "Shared wall-clock budget in seconds for one investigation, including queues and retries.",
        "concurrency": "Maximum concurrent network requests, 1–32. The host verifier also limits concurrent providers.",
        "retries": "Additional attempts per eligible transient GET failure, 0–3.",
    }
    group = parser.add_argument_group("network settings")
    for field in fields(NetworkConfig):
        flag = "--" + field.name.replace("_", "-")
        group.add_argument(flag, type=field.type, help=f"{descriptions[field.name]} Default {field.default:g}.")
