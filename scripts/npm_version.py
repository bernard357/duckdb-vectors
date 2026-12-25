"""Print the npm version of a release tag.

The TypeScript SDK is published in the version of the Python release of the same
tag. npm wants three numbers with no leading zero, so ``v261223`` gives
``261223.0.0`` and ``v261211.090512`` gives ``261211.90512.0``. The versions keep
the order of the tags. ``typescript/package.json`` stays at ``0.0.0``: the
``release-npm`` workflow writes the version in its own copy.

    $ python -m scripts.npm_version v261223
"""

import argparse
import re
import sys

TAG = re.compile(r"v(\d{6})(?:\.(\d{6}))?")


def npm_version(tag: str) -> str:
    """Return the version of npm for ``vYYMMDD`` or ``vYYMMDD.HHMMSS``."""
    match = TAG.fullmatch(tag)
    if match is None:
        raise ValueError(f"{tag!r} is not a release tag, vYYMMDD or vYYMMDD.HHMMSS")
    day, time = match.groups()
    return f"{int(day)}.{int(time or 0)}.0"


def main(argv: list[str] | None = None) -> int:
    """Print the version of a tag; return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag", help="the git tag of the release, such as v261223")
    args = parser.parse_args(argv)
    try:
        print(npm_version(args.tag))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
