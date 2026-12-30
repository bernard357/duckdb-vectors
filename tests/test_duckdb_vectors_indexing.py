"""Walk rules: the gitignore subset, the defaults, precedence and the guards."""

import os
from pathlib import Path

import pytest

from duckdb_vectors.indexing import (
    DEFAULT_MAX_FILE_BYTES,
    RepositoryWalk,
    SkipReason,
    WalkRules,
    list_files,
)


def _walk(root: Path, **values) -> RepositoryWalk:
    return RepositoryWalk(root, WalkRules(**values))


def test_defaults_claim_matlab_and_leave_json_out(tmp_path):
    rules = WalkRules()
    assert rules.text(tmp_path / "analysis.m")
    assert rules.text(tmp_path / "main.py")
    assert rules.text(tmp_path / "Dockerfile")
    assert not rules.text(tmp_path / "records.json")
    assert rules.max_file_bytes == DEFAULT_MAX_FILE_BYTES == 5 * 1024 * 1024


def test_defaults_claim_avionics_suffixes_as_text(tmp_path):
    rules = WalkRules()
    for name in (
        "blink.asm",
        "boot.s",
        "firmware.a51",
        "guidance.jovial",
        "guidance.j73",
        "guidance.jov",
        "io.plm",
    ):
        assert rules.text(tmp_path / name), name
    assert rules.text(tmp_path / "BLINK.S")
    assert not rules.text(tmp_path / "config.inc")


def test_gitignore_excludes_a_directory_and_its_children(tmp_path):
    (tmp_path / ".gitignore").write_text("generated/\n*.tmp\n", encoding="utf-8")
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated" / "out.py").write_text("x", encoding="utf-8")
    (tmp_path / "scratch.tmp").write_text("x", encoding="utf-8")
    walk = _walk(tmp_path)
    assert walk.reason(tmp_path / "generated" / "out.py") == SkipReason.GITIGNORED
    assert walk.reason(tmp_path / "scratch.tmp") == SkipReason.GITIGNORED
    assert walk.reason(tmp_path / "main.py") is None


def test_nested_gitignore_is_relative_to_its_folder(tmp_path):
    (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / ".gitignore").write_text(
        "!keep.log\nlocal.py\n", encoding="utf-8"
    )
    (tmp_path / "sub" / "keep.log").write_text("x", encoding="utf-8")
    (tmp_path / "sub" / "local.py").write_text("x", encoding="utf-8")
    walk = _walk(tmp_path)
    assert walk.reason(tmp_path / "sub" / "keep.log") is None
    assert walk.reason(tmp_path / "sub" / "local.py") == SkipReason.GITIGNORED


def test_gitignore_wins_over_include(tmp_path):
    (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "keep.py").write_text("x", encoding="utf-8")
    walk = _walk(tmp_path, include=["build", "build/keep.py"])
    assert walk.reason(tmp_path / "build" / "keep.py") == SkipReason.GITIGNORED


def test_include_of_a_file_does_not_reinclude_its_ignored_directory(tmp_path):
    walk = _walk(tmp_path, include=["vendor/lib/foo.js"])
    # The directory itself is still ignored, as in git.
    assert walk.reason(tmp_path / "vendor" / "lib" / "foo.js") == SkipReason.IGNORED


def test_include_reincludes_the_ignored_directory(tmp_path):
    walk = _walk(tmp_path, include=["vendor"])
    assert walk.reason(tmp_path / "vendor" / "lib" / "foo.js") is None


def test_a_secret_is_never_included(tmp_path):
    walk = _walk(tmp_path, include=["credentials.txt"])
    assert walk.reason(tmp_path / "credentials.txt") == SkipReason.SECRET


def test_json_is_opt_in(tmp_path):
    assert not WalkRules().text(tmp_path / "records.json")
    rules = WalkRules(text_extensions=frozenset({".json"}))
    assert rules.text(tmp_path / "records.json")


def test_size_cap_is_checked_before_reading(tmp_path):
    path = tmp_path / "big.txt"
    path.write_text("x" * 100, encoding="utf-8")
    walk = _walk(tmp_path, max_file_bytes=10)
    assert walk.content_reason(path) == SkipReason.TOO_LARGE


def test_a_file_at_the_cap_is_kept_and_one_byte_more_is_skipped(tmp_path):
    walk = _walk(tmp_path, max_file_bytes=10)
    for name, size, expected in (
        ("under.txt", 9, None),
        ("at.txt", 10, None),
        ("over.txt", 11, SkipReason.TOO_LARGE),
    ):
        path = tmp_path / name
        path.write_bytes(b"x" * size)
        assert walk.content_reason(path) == expected


def test_the_default_cap_is_five_mebibytes(tmp_path):
    path = tmp_path / "big.txt"
    path.write_bytes(b"")
    with path.open("r+b") as stream:
        stream.truncate(DEFAULT_MAX_FILE_BYTES + 1)
    assert _walk(tmp_path).content_reason(path) == SkipReason.TOO_LARGE


def test_a_zero_cap_disables_the_size_check(tmp_path):
    path = tmp_path / "big.txt"
    path.write_text("x" * 100, encoding="utf-8")
    assert _walk(tmp_path, max_file_bytes=0).content_reason(path) is None


def test_a_negative_cap_is_rejected():
    with pytest.raises(ValueError):
        WalkRules(max_file_bytes=-1)


def test_a_nul_byte_marks_a_binary_file(tmp_path):
    path = tmp_path / "image.txt"
    path.write_bytes(b"text\x00more")
    assert _walk(tmp_path).content_reason(path) == SkipReason.BINARY


def test_list_files_matches_the_glob_order(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.md").write_text("a", encoding="utf-8")
    (tmp_path / "sub" / "b.md").write_text("b", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("x\n", encoding="utf-8")
    expected = sorted(path for path in tmp_path.glob("**/*") if path.is_file())
    assert list_files(tmp_path) == expected


def test_list_files_scans_each_directory_once(tmp_path, monkeypatch):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    (tmp_path / "one" / "a.md").write_text("a", encoding="utf-8")
    (tmp_path / "two" / "b.md").write_text("b", encoding="utf-8")
    scanned = []
    original = os.scandir

    def counting(path):
        scanned.append(Path(path))
        return original(path)

    monkeypatch.setattr(os, "scandir", counting)
    list_files(tmp_path)
    assert sorted(scanned) == sorted([tmp_path, tmp_path / "one", tmp_path / "two"])


def test_list_files_names_the_folders_it_could_not_list(tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.md").write_text("a", encoding="utf-8")
    original = os.scandir

    def refuse(path):
        if Path(path) == tmp_path / "sub":
            raise PermissionError(13, "Permission denied", str(path))
        return original(path)

    monkeypatch.setattr(os, "scandir", refuse)
    unread = []
    assert list_files(tmp_path, unread=unread) == [tmp_path / "a.md"]
    assert unread == [tmp_path / "sub"]


def test_list_files_stays_in_the_root_when_not_recursive(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.md").write_text("a", encoding="utf-8")
    (tmp_path / "sub" / "b.md").write_text("b", encoding="utf-8")
    assert list_files(tmp_path, recursive=False) == [tmp_path / "a.md"]


# Files and folders whose name starts with a dot (#187)


@pytest.mark.requirement("141-repository-as-corpus", "FR-016")
@pytest.mark.parametrize(
    "name",
    [
        ".hadolint.yaml",
        ".vitepress/theme/index.ts",
        "guide/.obsidian/app.md",
        "guide/.draft.md",
    ],
)
@pytest.mark.parametrize("ignore", [None, ("archive/",)])
def test_a_dot_name_is_hidden_at_any_depth(tmp_path, name, ignore):
    walk = _walk(tmp_path, **({} if ignore is None else {"ignore": ignore}))
    assert walk.reason(tmp_path / name) == SkipReason.HIDDEN


def test_only_the_path_below_the_indexed_folder_counts(tmp_path):
    root = tmp_path / ".notes"
    assert _walk(root).reason(root / "a.md") is None


@pytest.mark.requirement("141-repository-as-corpus", "FR-007")
def test_include_brings_back_a_dot_folder(tmp_path):
    walk = _walk(tmp_path, include=[".github/"])
    assert walk.reason(tmp_path / ".github" / "workflows" / "ci.yml") is None
    assert walk.reason(tmp_path / ".github", is_dir=True) is None
    assert walk.reason(tmp_path / ".vitepress" / "a.md") == SkipReason.HIDDEN


@pytest.mark.parametrize("include", ["*.md", ".github/docs/", ".github/docs/a.md"])
def test_include_must_name_the_dot_folder_itself(tmp_path, include):
    walk = _walk(tmp_path, include=[include])
    path = tmp_path / ".github" / "docs" / "a.md"
    assert walk.reason(path) == SkipReason.HIDDEN


def test_include_of_a_dot_folder_brings_back_no_secret_nor_gitignored_file(tmp_path):
    (tmp_path / ".gitignore").write_text(".github/tmp.md\n", encoding="utf-8")
    walk = _walk(tmp_path, include=[".github/", ".env"])
    assert walk.reason(tmp_path / ".env") == SkipReason.SECRET
    assert walk.reason(tmp_path / ".github" / ".env") == SkipReason.SECRET
    assert walk.reason(tmp_path / ".github" / "tmp.md") == SkipReason.GITIGNORED


def test_the_memory_folder_escapes_the_rule_on_dot_names_only(tmp_path):
    note = tmp_path / ".agent" / ".notes" / "2026" / "a.md"
    walk = _walk(tmp_path, memory=".agent/.notes")
    assert walk.reason(note) is None
    assert walk.reason(note.parent.parent.parent, is_dir=True) is None
    assert walk.reason(tmp_path / ".agent" / "state.md") == SkipReason.HIDDEN
    assert walk.reason(note.parent / ".trash" / "b.md") == SkipReason.HIDDEN
    walk = _walk(tmp_path, memory=".agent/.notes", ignore=[".notes"])
    assert walk.reason(note) == SkipReason.IGNORED
