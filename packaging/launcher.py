"""PyInstaller entry script.

PyInstaller cannot freeze `python -m anytrim` directly, so it freezes this
one-liner instead. Keep it free of logic.
"""

from anytrim.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
