"""Run the active Python file with arguments entered in VS Code."""

import runpy
import shlex
import sys
from pathlib import Path


def main() -> None:
    target = Path(sys.argv[1]).resolve()
    entered_args = sys.argv[2] if len(sys.argv) > 2 else ""
    args = shlex.split(entered_args, posix=False)
    args = [
        arg[1:-1] if arg[:1] == arg[-1:] and arg[:1] in "\"'" else arg
        for arg in args
    ]
    sys.argv = [str(target), *args]
    runpy.run_path(str(target), run_name="__main__")


if __name__ == "__main__":
    main()
