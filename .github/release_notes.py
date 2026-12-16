"""Prints the CHANGELOG.md section that describes a tag, used as the text of the GitHub release.

    python .github/release_notes.py v1.0.0 [output file]

A final version needs its own section ("## v1.0.0 (date)"). A pre-release such as
v1.1.0-rc.1 uses "## Não lançado", where the changes wait for the final version.
"""
import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"
UNRELEASED = "Não lançado"


def section(text, title):
    """Body of the "## title" section, or None if there is no such section."""
    match = re.search(rf"^## {re.escape(title)}(?: [^\n]*)?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return match and match.group(1).strip()


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    tag = sys.argv[1]
    title = UNRELEASED if "-" in tag else tag
    notes = section(CHANGELOG.read_text(encoding="utf-8-sig"), title)
    if not notes:
        problem = "não existe" if notes is None else "está vazia"
        sys.exit(f'CHANGELOG.md: a seção "## {title}" {problem}. Escreva o texto da {tag} antes de criar a tag.')
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(notes + "\n", encoding="utf-8")
    print(notes)


if __name__ == "__main__":
    main()
