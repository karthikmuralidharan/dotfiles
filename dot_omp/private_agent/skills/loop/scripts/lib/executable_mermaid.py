#!/usr/bin/env python3
"""Render each Mermaid diagram of a spec. GitHub shows an error box for a broken one.

Usage: mermaid.py SPEC
Exit:  0 every diagram renders, 1 a diagram is broken, 2 the renderer does not work.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Keep its Mermaid version close to GitHub's. A diagram that contains only `info` shows the version.
RENDERER = ("node@24", "npm:@mermaid-js/mermaid-cli@12.2.0")
GOOD = "sequenceDiagram\n    A->>B: Hello\n"


def render(text, folder):
    """Return the error, or None if the diagram renders."""
    (folder / "diagram.mmd").write_text(text)
    image = folder / "diagram.svg"
    image.unlink(missing_ok=True)
    # Use the installed Chrome. PUPPETEER_EXECUTABLE_PATH selects another browser.
    browser = {} if os.environ.get("PUPPETEER_EXECUTABLE_PATH") else {"channel": "chrome"}
    (folder / "browser.json").write_text(json.dumps(browser))
    command = ["mise", "exec", *RENDERER, "--", "mmdc", "--quiet", "--puppeteerConfigFile", "browser.json",
               "--input", "diagram.mmd", "--output", "diagram.svg"]
    try:
        # The temporary folder keeps the mise.toml of the project out of this. The first run installs the renderer.
        result = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=300,
                                env={**os.environ, "MISE_QUIET": "1", "PUPPETEER_SKIP_DOWNLOAD": "1"})
    except FileNotFoundError:
        return "mise is not installed"
    except subprocess.TimeoutExpired:
        return "the renderer did not finish in five minutes"
    if result.returncode == 0 and image.is_file():
        return None
    lines = []
    for line in (result.stderr + result.stdout).splitlines():
        if "https://" in line or line.startswith("    at "):
            break  # The rest is a stack trace.
        if line.strip():
            lines.append(line[:200])
    return "\n".join(lines) or f"the renderer exited with {result.returncode}"


def main():
    parser = Path(__file__).with_name("spec-structure.py")
    diagrams = json.loads(subprocess.run([sys.executable, str(parser), "--diagrams"], input=Path(sys.argv[1]).read_text(),
                                         capture_output=True, text=True, check=True).stdout)
    broken = []
    with tempfile.TemporaryDirectory(prefix="loop-mermaid-") as name:
        folder = Path(name)
        for number, diagram in enumerate(diagrams, 1):
            error = render(diagram["text"], folder)
            if error:
                broken.append(f"Diagram {number} of {len(diagrams)}, under \"{diagram['section']}\", does not render. "
                              f"Fix it, do not remove it. Line 1 is the first line inside the fence, "
                              f"and a ';' in a message or note ends the line.\n{error}")
        if broken and (error := render(GOOD, folder)):
            print(f"The Mermaid renderer does not work, so do not change the diagrams. Tell the user. "
                  f"It needs mise and Chrome.\n{error}",
                  file=sys.stderr)
            return 2
    print("\n\n".join(broken), end="\n" if broken else "", file=sys.stderr)
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
