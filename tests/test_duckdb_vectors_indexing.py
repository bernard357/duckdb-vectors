"""Walk rules: the gitignore subset, the defaults, precedence and the guards."""

from pathlib import Path

from duckdb_vectors.indexing import (
    DEFAULT_MAX_FILE_BYTES,
    RepositoryWalk,
    SkipReason,
    WalkRules,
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


def test_a_nul_byte_marks_a_binary_file(tmp_path):
    path = tmp_path / "image.txt"
    path.write_bytes(b"text\x00more")
    assert _walk(tmp_path).content_reason(path) == SkipReason.BINARY
