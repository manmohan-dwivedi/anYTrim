"""anYTrim — download and losslessly clip video on Windows.

The package splits cleanly in two:

* ``anytrim.core`` — all the logic, with no Qt imports anywhere, so the CLI
  and the tests can drive the real pipeline with no display attached.
* ``anytrim.ui``   — the Qt interface.

``anytrim.cli`` is the automation surface; ``python -m anytrim`` opens the
window when given no arguments and runs the CLI when given some.
"""

from .about import APP_NAME, VERSION

__all__ = ["APP_NAME", "VERSION", "__version__"]
__version__ = VERSION
