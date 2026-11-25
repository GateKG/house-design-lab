"""Print report.html to a PDF with Edge (or Chrome) in headless mode: A4, margins and page numbers from CSS."""

import shutil
import subprocess
import sys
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


def browser() -> str:
    """The first Edge or Chrome found on this machine."""
    for b in BROWSERS:
        if Path(b).exists() or shutil.which(b):
            return b
    sys.exit("No Edge or Chrome found")


def main() -> None:
    """Print report.html to House_Design_Lab_Report.pdf next to it."""
    out = HERE / "House_Design_Lab_Report.pdf"
    cmd = [browser(), "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={out}"]
    subprocess.run(cmd + [(HERE / "report.html").as_uri()], check=True, capture_output=True, timeout=120)
    print(out)


if __name__ == "__main__":
    main()
