"""Where things live, both when running from source and from the PyInstaller bundle."""
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    # Folder that contains RemoteAudioTest.exe: config, test_signals and results live here.
    BASE_DIR = Path(sys.executable).resolve().parent
    # Read-only files bundled inside the executable (web/).
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = BASE_DIR

WEB_DIR = BUNDLE_DIR / "web"
RESULTS_DIR = BASE_DIR / "results"
