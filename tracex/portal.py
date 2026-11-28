"""Launch an official setup portal in a disposable desktop browser profile."""
import os
import shutil
import signal
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


def google_protocol_checks():
    """Compare negotiated HTTPS protocols without using browser cookies or printing headers."""
    curl = shutil.which("curl")
    if not curl:
        print("HTTPS comparison skipped because curl is unavailable.")
        return False
    responses = {}
    for flag in ("--http1.1", "--http2"):
        args = [curl, "-q", flag, "-s", "--proto", "=https", "--connect-timeout", "4", "--max-time", "8",
                "--output", os.devnull, "--write-out", "%{http_code} %{http_version}",
                "https://console.cloud.google.com/apis/library/youtube.googleapis.com"]
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            print(f"Google Console {flag} · diagnostic could not complete", flush=True)
            continue
        responses[flag] = result
        reasons = {2: "curl option unavailable", 5: "proxy DNS failure", 6: "DNS failure", 7: "connection failed",
                   16: "HTTP/2 framing failure", 28: "timeout", 35: "TLS handshake failure",
                   60: "certificate validation failed", 92: "HTTP/2 stream failure"}
        outcome = result.stdout.strip() if result.returncode == 0 else reasons.get(result.returncode, f"curl error {result.returncode}")
        print(f"Google Console {flag} · {outcome}", flush=True)
    http1, http2 = responses.get("--http1.1"), responses.get("--http2")
    works = http1 and http1.returncode == 0 and http1.stdout.startswith(("2", "3"))
    framing_error = bool(works and http2 and http2.returncode in {16, 92})
    if framing_error:
        print("HTTP/1.1 reached Google while HTTP/2 failed at framing. The temporary Firefox profile will use HTTP/1.1.")
    return framing_error


@contextmanager
def clean_browser(choice, url, *, http1_only=False):
    names = {"firefox": ("firefox-esr", "firefox"), "chromium": ("chromium", "chromium-browser", "google-chrome")}
    families = ("firefox", "chromium") if choice == "auto" else (choice,)
    errors = []
    for family in families:
        binary = next((path for n in names[family] if (path := shutil.which(n))), None)
        if not binary:
            errors.append(f"{family} unavailable")
            continue
        with tempfile.TemporaryDirectory(prefix="tracex-portal-") as scratch:
            root = Path(scratch)
            profile = root / "profile"
            profile.mkdir(mode=0o700)
            if family == "firefox" and http1_only:
                (profile / "user.js").write_text(
                    'user_pref("network.http.http2.enabled", false);\n'
                    'user_pref("network.http.http3.enable", false);\n', encoding="utf-8")
            options = (["--no-remote", "--new-instance", "--profile", str(profile)] if family == "firefox"
                       else ["--no-first-run", "--no-default-browser-check", f"--user-data-dir={profile}"])
            desktop_keys = {"HOME", "PATH", "USER", "LOGNAME", "LANG", "LANGUAGE", "TMPDIR", "DISPLAY", "WAYLAND_DISPLAY",
                            "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP",
                            "XDG_SESSION_TYPE", "XDG_DATA_DIRS", "SSL_CERT_FILE", "SSL_CERT_DIR",
                            "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY"}
            env = {k: v for k, v in os.environ.items() if k.upper() in desktop_keys or k.startswith("LC_")}
            env.update(XDG_CONFIG_HOME=str(root / "config"), XDG_CACHE_HOME=str(root / "cache"))
            try:
                proc = subprocess.Popen([binary, *options, url], env=env, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as exc:
                errors.append(f"{family} could not launch (errno {exc.errno})")
                continue
            try:
                try:
                    code = proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    print(f"{family} started with a temporary profile. Complete the grant in its window.", flush=True)
                    yield
                    return
                errors.append(f"{family} exited {code}")
            finally:
                # Only signal the newly created session and remove its temporary profile.
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
    raise ValueError("Could not start a clean browser (" + ", ".join(errors) + "). Run this command in the Kali desktop session.")
