"""Check that the examples in the README are the tested examples.

The tests call the examples, so this keeps the README correct as well. Run it
from the root of the repository. It exits with status 1 and says what to do when
two of them differ.
"""

import re
import sys
from pathlib import Path

README = Path("README.md")
TESTS = Path(".github/test_addons")
EXAMPLES = (
    TESTS / "test_base_api_response/controllers/contacts.py",
    TESTS / "test_base_api_response_key/controllers/callers.py",
)


def readme_example(text, marker):
    """Return the Python block that follows a marker in the README.

    :param str text: the content of the README.
    :param str marker: the comment before the block.
    :return: the code, or ``None`` if there is no such block.
    :rtype: str or None
    """
    match = re.search(re.escape(marker) + r"\s*```python\n(.*?)```", text, re.DOTALL)
    return match and match[1]


def main():
    """Compare each pair and return the exit status.

    :rtype: int
    """
    text = README.read_text(encoding="utf-8")
    status = 0
    for example in EXAMPLES:
        marker = f"<!-- example: {example.name} -->"
        if readme_example(text, marker) != example.read_text(encoding="utf-8"):
            print(f"The Python block after {marker!r} in {README} must be a copy of {example}.")
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
