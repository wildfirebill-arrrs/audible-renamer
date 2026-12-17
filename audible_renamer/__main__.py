"""Allow ``python -m audible_renamer`` to launch the GUI."""

from .gui.main import main

if __name__ == "__main__":
    raise SystemExit(main())
