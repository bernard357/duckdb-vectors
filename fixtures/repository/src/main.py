"""A tiny entry point, never executed."""

from util import greeting


def main() -> str:
    return greeting("repository")


if __name__ == "__main__":
    print(main())
