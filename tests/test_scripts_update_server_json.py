"""server.json carries the release version of the server and its packages."""

import json

import pytest

from scripts.update_server_json import CALVER, check, main, render, stamped

MANIFEST = {
    "$schema": "https://example.test/server.schema.json",
    "name": "io.github.bernard357/duckdb-vectors",
    "version": "261019",
    "packages": [
        {"registryType": "pypi", "identifier": "duckdb-vectors", "version": "261019"},
        {
            "registryType": "pypi",
            "identifier": "duckdb-vectors-extra",
            "version": "261019",
        },
    ],
}


@pytest.fixture
def manifest(tmp_path):
    path = tmp_path / "server.json"
    path.write_text(render(MANIFEST), encoding="utf-8")
    return path


def test_the_stamp_covers_the_server_and_every_package(manifest):
    assert main(["--version", "261212", "--path", str(manifest)]) == 0
    written = json.loads(manifest.read_text(encoding="utf-8"))
    assert written["version"] == "261212"
    assert [package["version"] for package in written["packages"]] == [
        "261212",
        "261212",
    ]


def test_the_stamp_keeps_the_two_space_format_and_final_newline(manifest):
    main(["--version", "261212", "--path", str(manifest)])
    text = manifest.read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert '\n  "name":' in text
    assert text == render(stamped(MANIFEST, "261212"))


def test_the_check_passes_once_stamped(manifest):
    main(["--version", "261212", "--path", str(manifest)])
    assert main(["--check", "--version", "261212", "--path", str(manifest)]) == 0


def test_the_check_fails_on_a_stale_version(manifest, capsys):
    assert main(["--check", "--version", "261212", "--path", str(manifest)]) == 1
    assert "stale" in capsys.readouterr().out


def test_the_check_fails_when_the_fields_disagree(manifest):
    written = json.loads(manifest.read_text(encoding="utf-8"))
    written["packages"][0]["version"] = "261205"
    manifest.write_text(render(written), encoding="utf-8")
    assert main(["--check", "--path", str(manifest)]) == 1


def test_the_check_fails_on_a_malformed_version(manifest):
    written = json.loads(manifest.read_text(encoding="utf-8"))
    written["version"] = "v261212"
    assert not CALVER.match(written["version"])
    assert check(written)


def test_a_second_release_of_the_day_is_a_valid_version(manifest):
    assert main(["--version", "261212.171028", "--path", str(manifest)]) == 0
    written = json.loads(manifest.read_text(encoding="utf-8"))
    assert written["version"] == "261212.171028"
    assert main(["--check", "--version", "261212.171028", "--path", str(manifest)]) == 0


def test_an_explicit_version_must_be_a_release(manifest):
    with pytest.raises(SystemExit):
        main(["--version", "v261212", "--path", str(manifest)])
