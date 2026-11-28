"""Human-readable CLI output. Report serializers never use this module."""
import os
import shutil
import textwrap
from itertools import zip_longest

from . import __version__

AIDERS = (
    " █████╗ ██╗██████╗ ███████╗██████╗ ██████╗",
    "██╔══██╗██║██╔══██╗██╔════╝██╔══██╗██╔═══╝",
    "███████║██║██║  ██║█████╗  ██████╔╝██████╗",
    "██╔══██║██║██║  ██║██╔══╝  ██╔══██╗╚═══██║",
    "██║  ██║██║██████╔╝███████╗██║  ██║██████║",
    "╚═╝  ╚═╝╚═╝╚═════╝ ╚══════╝╚═╝  ╚═╝╚═════╝",
)
TECH = (
    "████████╗███████╗ ██████╗██╗  ██╗",
    "╚══██╔══╝██╔════╝██╔════╝██║  ██║",
    "   ██║   █████╗  ██║     ███████║",
    "   ██║   ██╔══╝  ██║     ██╔══██║",
    "   ██║   ███████╗╚██████╗██║  ██║",
    "   ╚═╝   ╚══════╝ ╚═════╝╚═╝  ╚═╝",
)
OUTCOME_COLORS = {
    "FOUND": "32", "NOT_FOUND": "90", "POSSIBLE_MATCH": "33",
    "AUTHENTICATION_REQUIRED": "33", "RATE_LIMITED": "33", "UNSUPPORTED_IDENTIFIER": "33",
    "PROVIDER_UNAVAILABLE": "31", "TIMEOUT": "31", "ERROR": "31",
    "verified": "32", "tested": "36", "catalog_only": "90",
    "COMPLETE": "32", "PARTIAL": "33", "UNAVAILABLE": "31",
}


def printable(value):
    return "".join(char if char.isprintable() else " " for char in str(value))


class Terminal:
    def __init__(self, stream, no_color=False):
        self.stream = stream
        self.steps = 0
        self.color = (stream.isatty() and not no_color and not os.getenv("NO_COLOR")
                      and os.getenv("TERM") != "dumb")

    @property
    def width(self):
        return shutil.get_terminal_size(fallback=(80, 24)).columns

    def paint(self, text, color):
        if self.color and color:
            return f"\x1b[{color}m{text}\x1b[0m"
        return text

    def write_line(self, line):
        encoding = getattr(self.stream, "encoding", None)
        if encoding:
            line = line.encode(encoding, errors="replace").decode(encoding)
        print(line, file=self.stream, flush=True)

    def line(self, value="", color=None):
        self.write_line(self.paint(printable(value), color))

    def banner(self, stats):
        width = self.width
        left_width = max(map(len, AIDERS))
        encoding = getattr(self.stream, "encoding", None) or "utf-8"
        try:
            "██╗".encode(encoding)
            block_letters = os.getenv("TERM") != "dumb"
        except UnicodeEncodeError:
            block_letters = False
        if not block_letters:
            art = ["AIDERS TECH"]
        elif width >= left_width + 2 + max(map(len, TECH)):
            art = [left.ljust(left_width) + "  " + right for left, right in zip(AIDERS, TECH)]
        elif width >= left_width:
            art = [*AIDERS, *TECH]
        else:
            art = textwrap.wrap("AIDERS TECH", width)
        for row in art:
            self.line(row.rstrip(), "1;94")
        identity = (("TraceX | Advanced OSINT Intelligence Engine", "1;36"),
                    (f"TraceX v{__version__}", "36"), ("Developed by Shadrack Musa Nzowa", None),
                    ("Technical Assessment for AidersTech", "38;5;215"),
                    ('"Every digital footprint tells a story."', "35"))
        for label, color in identity:
            for part in textwrap.wrap(label, width):
                self.line(part, color)
        self.line()
        metrics = [f"{label} {stats[key]}" for label, key in (
            ("Cataloged platforms", "cataloged"), ("Implemented providers", "implemented"),
            ("Tested providers", "tested"), ("Live-verified providers", "live_verified"),
        )]
        # Wrap whole label/value pairs together wherever they fit.
        row = ""
        metrics[-1] += " (historical)"
        if "latest_verified" in stats:
            n = stats["latest_verified"]
            metrics.append(f"Latest host check {n} " + ("provider" if n == 1 else "providers"))
        for metric in metrics:
            candidate = f"{row}  |  {metric}" if row else metric
            if row and len(candidate) > width:
                for part in textwrap.wrap(row, width):
                    self.line(part)
                row = metric
            else:
                row = candidate
        for part in textwrap.wrap(row, width):
            self.line(part)
        self.line()

    def table(self, headers, rows):
        available = self.width
        if not rows:
            self.line("No matching records.")
            return
        rows = [[printable(value if value is not None else "—") for value in row] for row in rows]
        widths = [max(len(value) for value in col) for col in zip(headers, *rows)]
        minimum = [min(width, max(10, len(header))) for header, width in zip(headers, widths)]
        gaps = 2 * (len(headers) - 1)
        if sum(minimum) + gaps > available:
            for row in rows:
                for header, cell in zip(headers, row):
                    for part in textwrap.wrap(f"{header}  {cell}", available):
                        self.line(part, OUTCOME_COLORS.get(cell))
                self.line()
            return
        while sum(widths) + gaps > available:
            index = max(range(len(widths)), key=lambda i: widths[i] - minimum[i])
            widths[index] -= 1
        self.line("  ".join(h.ljust(w) for h, w in zip(headers, widths)).rstrip(), "1;36")
        self.line("  ".join("─" * w for w in widths), "36")
        for row in rows:
            cells = [textwrap.wrap(text, width, break_on_hyphens=False) for text, width in zip(row, widths)]
            for parts in zip_longest(*cells, fillvalue=""):
                line = "  ".join(self.paint(part.ljust(w), OUTCOME_COLORS.get(cell))
                                 for part, w, cell in zip(parts, widths, row))
                self.write_line(line.rstrip())

    def step(self, title):
        self.steps += 1
        self.line(f"Step {self.steps} — {title}", "1;36")

    def progress(self, count, total, provider, outcome, reason, source=""):
        self.line(f"[{count}/{total}] {provider}  {outcome}", OUTCOME_COLORS.get(outcome))
        self.line(f"  {reason}")
        if source:
            self.line(f"  {source}")
