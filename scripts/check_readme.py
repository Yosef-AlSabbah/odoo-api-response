"""Check that the example in the README is the code of the example module.

The example module is tested, so this keeps the README correct as well. Run it
from the root of the repository. It exits with status 1 and says what to do when
the two differ.
"""

import re
import sys
from pathlib import Path

README = Path("README.md")
EXAMPLE = Path("standardized_responses_example/controllers/contacts.py")
MARKER = "<!-- example: contacts.py -->"


def readme_example(text):
    """Return the Python block that follows the marker in the README.

    :param str text: the content of the README.
    :return: the code, or ``None`` if there is no such block.
    :rtype: str or None
    """
    match = re.search(re.escape(MARKER) + r"\s*```python\n(.*?)```", text, re.DOTALL)
    return match and match[1]


def main():
    """Compare the two and return the exit status.

    :rtype: int
    """
    if readme_example(README.read_text(encoding="utf-8")) == EXAMPLE.read_text(encoding="utf-8"):
        return 0
    print(f"The Python block after {MARKER!r} in {README} must be a copy of {EXAMPLE}.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
