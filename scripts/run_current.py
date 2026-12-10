# """Run the active Python file with arguments entered in VS Code."""

# import runpy
# import shlex
# import sys
# from pathlib import Path


# def main() -> None:
#     target = Path(sys.argv[1]).resolve()
#     entered_args = sys.argv[2] if len(sys.argv) > 2 else ""
#     args = shlex.split(entered_args, posix=False)
#     args = [
#         arg[1:-1] if arg[:1] == arg[-1:] and arg[:1] in "\"'" else arg
#         for arg in args
#     ]
#     sys.argv = [str(target), *args]
#     runpy.run_path(str(target), run_name="__main__")


# if __name__ == "__main__":
#     main()


import runpy
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def is_package_module(target: Path) -> bool:
    """Check whether target belongs to a Python package."""

    current = target.parent

    if current == PROJECT_ROOT:
        return False

    while current != PROJECT_ROOT:
        if not (current / "__init__.py").is_file():
            return False

        current = current.parent

    return True


def run_target(target: Path) -> None:
    target = target.resolve()

    if not target.is_file():
        raise FileNotFoundError(target)

    if target.suffix != ".py":
        raise ValueError("Target must be a Python file.")

    # Package module: preserve relative imports.
    if is_package_module(target):
        try:
            relative = target.relative_to(PROJECT_ROOT)
        except ValueError:
            raise ValueError("Project package modules must be inside PROJECT_ROOT.")

        module = ".".join(relative.with_suffix("").parts)

        print(f"Running package module: {module}")

        sys.path.insert(0, str(PROJECT_ROOT))

        runpy.run_module(
            module,
            run_name="__main__",
            alter_sys=True,
        )

    # Standalone script: execute directly.
    else:
        print(f"Running standalone script: {target}")

        runpy.run_path(
            str(target),
            run_name="__main__",
        )


def main():
    if len(sys.argv) < 2:
        raise RuntimeError("No target selected. Open a Python file and press F5.")

    target = Path(sys.argv[1])
    run_target(target)


if __name__ == "__main__":
    main()
