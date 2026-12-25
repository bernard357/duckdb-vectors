"""The npm version of the TypeScript SDK comes from the tag of the release."""

import pytest

from scripts.npm_version import main, npm_version

pytestmark = pytest.mark.requirement("175-typescript-sdk", "FR-027")


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v261223", "261223.0.0"),
        ("v261211.210249", "261211.210249.0"),
        # npm refuses a number that starts with a zero.
        ("v261211.090512", "261211.90512.0"),
        ("v261211.000007", "261211.7.0"),
    ],
)
def test_a_tag_gives_a_version_that_npm_accepts(tag, version):
    assert npm_version(tag) == version


def test_the_versions_keep_the_order_of_the_tags():
    tags = ["v261211", "v261211.090512", "v261211.210249", "v261212", "v270101"]
    numbers = [tuple(map(int, npm_version(tag).split("."))) for tag in tags]
    assert numbers == sorted(set(numbers))


@pytest.mark.parametrize(
    "tag", ["", "261223", "v26122", "v261223.1", "v261223-rc1", "main", "v261223\n"]
)
def test_another_name_is_refused(tag):
    with pytest.raises(ValueError, match="vYYMMDD"):
        npm_version(tag)


def test_the_command_prints_the_version_alone(capsys):
    assert main(["v261223"]) == 0
    assert capsys.readouterr().out == "261223.0.0\n"


def test_the_command_fails_on_another_name(capsys):
    assert main(["main"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "vYYMMDD" in captured.err
