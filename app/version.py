"""Which version of the program is running, recorded with the results.

It comes from git (e.g. "v1.0.0", or "v1.0.0-3-g1a2b3c4" three commits later; "-dirty" means
uncommitted changes), so there is no number to update by hand. build.ps1 stores it in
version.txt inside the package; from source, git is asked directly.
"""
import subprocess

from . import paths

UNKNOWN = "desconhecida"


def get_version():
    try:
        if paths.FROZEN:
            version = (paths.BUNDLE_DIR / "version.txt").read_text(encoding="ascii")
        elif (paths.BASE_DIR / ".git").exists():
            version = subprocess.run(["git", "describe", "--tags", "--always", "--dirty"], cwd=paths.BASE_DIR,
                                     capture_output=True, text=True, timeout=10, check=True).stdout
        else:
            version = ""
    except (OSError, ValueError, subprocess.SubprocessError):
        version = ""
    return version.strip() or UNKNOWN
