"""Print report.html to a PDF with Edge (or Chrome) in headless mode: A4, margins and page numbers from CSS."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge",
    "google-chrome",
    "chromium",
]


def browsers() -> list[str]:
    """The Edge and Chrome installs found on this machine, in the order of BROWSERS."""
    found = [b for b in BROWSERS if Path(b).exists() or shutil.which(b)]
    if not found:
        sys.exit("No Edge or Chrome found")
    return found


def main() -> None:
    """Print report.html to House_Design_Lab_Report.pdf next to it.

    Each browser gets a fresh profile, so a copy of it that is already open cannot take the job over. Edge
    hands the job off and quits when an update is waiting for it to restart, so the next browser is tried
    whenever no PDF appears; the old PDF is removed first, so a failed print cannot leave it looking new."""
    out = HERE / "House_Design_Lab_Report.pdf"
    out.unlink(missing_ok=True)
    for b in browsers():
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:  # a browser helper may linger
            cmd = [b, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={profile}"]
            cmd += [f"--print-to-pdf={out}", (HERE / "report.html").as_uri()]
            subprocess.run(cmd, check=True, capture_output=True, timeout=120)
        if out.exists():
            print(out)
            return
    sys.exit(f"No browser wrote {out}")


if __name__ == "__main__":
    main()
