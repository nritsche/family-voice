"""Run from a-Shell Execute Command, in its default Shortcuts directory."""

import os
import sys
from pathlib import Path

import voice


def run():
    os.environ.setdefault("SHORTCUTS", str(Path.cwd()))
    result = Path(os.environ["SHORTCUTS"]) / "voice-result.txt"
    result.write_text("Incomplete. Run the Shortcut again with the same export.")
    sys.argv = ["voice.py", "ios"]
    from contextlib import redirect_stdout
    from io import StringIO

    out = StringIO()
    try:
        with redirect_stdout(out):
            voice.main()
        summary = out.getvalue().strip()
    except voice.Stop as e:
        summary = str(e)
    except Exception as e:
        summary = (
            "Import failed ("
            + type(e).__name__
            + "). Check setup and retry the same file."
        )
    result.write_text(summary)
    print(summary)


if __name__ == "__main__":
    run()
