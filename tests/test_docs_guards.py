"""The documentation guards: llms.txt generation, structure and link checks.

Each rule has a failing-input test. The mini sites live in ``fixtures/docs/``;
a test that needs a broken source site copies ``site-valid`` and breaks it.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import docs_link_check  # noqa: E402
import docs_llms_txt  # noqa: E402
import docs_site  # noqa: E402
import docs_structure_check  # noqa: E402

FIXTURES = REPO_ROOT / "fixtures" / "docs"


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """A writable copy of the valid mini site."""
    target = tmp_path / "site"
    shutil.copytree(FIXTURES / "site-valid", target)
    return target


def test_split_front_matter_reads_the_mapping_and_the_body() -> None:
    meta, body = docs_site.split_front_matter('---\ndescription: "x"\n---\nBody\n')
    assert meta == {"description": "x"}
    assert body == "Body\n"


def test_count_words_leaves_out_fenced_code() -> None:
    assert docs_site.count_words("one two\n```text\na b c d\n```\nthree\n") == 3


def test_sidebar_group_titles_drop_badges_and_external_links(site: Path) -> None:
    groups = docs_site.read_sidebar(site)
    assert [group.text for group in groups] == ["Get started", "Connect"]
    assert docs_site.sidebar_stems(groups) == {"first-tutorial", "connect-guide"}


def test_llms_txt_lists_the_sidebar_groups_with_descriptions() -> None:
    text = docs_llms_txt.build_llms_txt(FIXTURES / "site-valid")
    assert text.startswith("# duckdb-vectors\n\n> A small site")
    assert "## Get started" in text
    assert "/first-tutorial): Learn the basics in a few steps." in text
    assert text.rstrip().endswith("code, examples, and issues.")


def test_llms_txt_check_passes_on_the_committed_fixture() -> None:
    root = FIXTURES / "site-valid"
    assert docs_llms_txt.main(["--root", str(root), "--check"]) == 0


def test_llms_txt_check_fails_when_the_file_is_stale(site: Path) -> None:
    (site / "public" / "llms.txt").write_text("stale\n", encoding="utf-8")
    assert docs_llms_txt.main(["--root", str(site), "--check"]) == 1


def test_llms_txt_check_fails_when_a_description_changes(site: Path) -> None:
    page = site / "connect-guide.md"
    page.write_text(
        page.read_text(encoding="utf-8").replace(
            "Connect an agent", "Plug in an agent"
        ),
        encoding="utf-8",
    )
    assert docs_llms_txt.main(["--root", str(site), "--check"]) == 1


def test_llms_txt_write_creates_the_file(site: Path) -> None:
    (site / "public" / "llms.txt").unlink()
    assert docs_llms_txt.main(["--root", str(site)]) == 0
    assert docs_llms_txt.main(["--root", str(site), "--check"]) == 0


def test_structure_passes_on_the_valid_site() -> None:
    assert docs_structure_check.check_structure(FIXTURES / "site-valid") == []


def test_structure_reports_a_page_missing_from_the_sidebar(site: Path) -> None:
    (site / "orphan-guide.md").write_text(
        '---\ndescription: "Orphan."\n---\n# Orphan\n## Next steps\n', encoding="utf-8"
    )
    problems = docs_structure_check.check_structure(site)
    assert problems == ["orphan-guide.md: not in the sidebar"]


def test_structure_skips_fragments(site: Path) -> None:
    (site / "_include-other.md").write_text(
        "Fragment without description.\n", encoding="utf-8"
    )
    assert docs_structure_check.check_structure(site) == []


def test_structure_reports_a_missing_description(site: Path) -> None:
    (site / "connect-guide.md").write_text(
        "# Connect to an agent\n## Next steps\n", encoding="utf-8"
    )
    problems = docs_structure_check.check_structure(site)
    assert problems == ["connect-guide.md: no description in the front matter"]


def test_structure_reports_a_sidebar_link_to_no_page(site: Path) -> None:
    (site / "connect-guide.md").unlink()
    problems = docs_structure_check.check_structure(site)
    assert problems == ["sidebar links to /connect-guide, which is not a page"]


@pytest.mark.parametrize(
    ("name", "limit"),
    [("first-tutorial.md", 1200), ("connect-guide.md", 2500), ("index.md", 600)],
)
def test_structure_reports_a_page_over_its_budget(
    site: Path, name: str, limit: int
) -> None:
    page = site / name
    page.write_text(
        page.read_text(encoding="utf-8") + "word " * (limit + 1), encoding="utf-8"
    )
    problems = docs_structure_check.check_structure(site)
    assert len(problems) == 1
    assert problems[0].startswith(f"{name}: ")
    assert f"over the budget of {limit}" in problems[0]


def test_structure_accepts_a_page_at_its_budget(site: Path) -> None:
    page = site / "connect-guide.md"
    page.write_text(page.read_text(encoding="utf-8") + "word " * 2400, encoding="utf-8")
    assert docs_structure_check.check_structure(site) == []


def test_structure_honours_the_budget_override(site: Path) -> None:
    page = site / "connect-guide.md"
    text = page.read_text(encoding="utf-8").replace("---\n#", "budget: 4000\n---\n#", 1)
    page.write_text(text + "word " * 3000, encoding="utf-8")
    assert docs_structure_check.check_structure(site) == []


def test_structure_counts_the_words_of_includes(site: Path) -> None:
    (site / "_include-step.md").write_text("word " * 1300, encoding="utf-8")
    problems = docs_structure_check.check_structure(site)
    assert problems == ["first-tutorial.md: 1316 words, over the budget of 1200"]


TOC = "- [One](#one)\n- [Two](#two)\n- [Three](#three)\n"


def write_connect(site: Path, body: str) -> None:
    head = (
        '---\ndescription: "Connect an agent to the mini site."\n---\n'
        "# Connect to an agent\n"
    )
    (site / "connect-guide.md").write_text(
        head + body + "\n## Next steps\n", encoding="utf-8"
    )


def test_structure_reports_a_table_of_contents_in_the_body(site: Path) -> None:
    write_connect(site, "Intro.\n" + TOC + "## One\n")
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        "connect-guide.md: table of contents in the body, the aside shows it"
    ]


def test_structure_accepts_two_anchor_links(site: Path) -> None:
    write_connect(site, "- [One](#one)\n- [Two](#two)\n## One\n")
    assert docs_structure_check.check_structure(site) == []


def test_structure_accepts_links_to_other_pages_and_lists_after_the_first_h2(
    site: Path,
) -> None:
    others = "- [A](a)\n- [B](b)\n- [C](c)\n"
    write_connect(site, others + "## One\n" + TOC)
    assert docs_structure_check.check_structure(site) == []


def test_link_check_passes_on_a_valid_site() -> None:
    assert docs_link_check.check_links(FIXTURES / "dist-valid") == []


def test_link_check_reports_a_dead_page_link() -> None:
    problems = docs_link_check.check_links(FIXTURES / "dist-dead-link")
    assert problems == ["broken.html: dead link /duckdb-vectors/missing"]


def test_link_check_reports_a_dead_anchor() -> None:
    problems = docs_link_check.check_links(FIXTURES / "dist-dead-anchor")
    assert problems == ["broken.html: dead anchor /duckdb-vectors/other#nowhere"]


@pytest.mark.parametrize(
    ("name", "code"),
    [("dist-valid", 0), ("dist-dead-link", 1), ("dist-dead-anchor", 1)],
)
def test_link_check_exit_code(name: str, code: int) -> None:
    assert docs_link_check.main(["--dist", str(FIXTURES / name)]) == code


def write_guide(site: Path, body: str, h1: str = "Connect to an agent") -> None:
    head = f'---\ndescription: "Connect an agent to the mini site."\n---\n# {h1}\n'
    (site / "connect-guide.md").write_text(head + body, encoding="utf-8")


def test_structure_reports_a_step_heading_with_a_dash(site: Path) -> None:
    write_guide(site, "## Step 1 \u2014 install\n\n## Next steps\n")
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        "connect-guide.md: step heading 'Step 1 \u2014 install' "
        "should read 'Step N: <verb> <object>'"
    ]


def test_structure_ignores_headings_inside_fenced_code(site: Path) -> None:
    body = "```text\n# Other title\n## Step 1 \u2014 x\n```\n## Next steps\n"
    write_guide(site, body)
    assert docs_structure_check.check_structure(site) == []


@pytest.mark.parametrize(
    ("name", "closing"),
    [
        ("connect-guide.md", "Next steps"),
        ("first-tutorial.md", "Next steps"),
    ],
)
def test_structure_reports_a_missing_closing_section(
    site: Path, name: str, closing: str
) -> None:
    page = site / name
    page.write_text(
        page.read_text(encoding="utf-8").replace(f"## {closing}", "## Follow-up"),
        encoding="utf-8",
    )
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        f"{name}: the last section is 'Follow-up', expected '{closing}'"
    ]


def test_structure_expects_see_also_on_a_reference(site: Path) -> None:
    (site / "cli-reference.md").write_text(
        '---\ndescription: "The CLI."\n---\n# CLI\n## Next steps\n', encoding="utf-8"
    )
    sidebar = site / ".vitepress" / "sidebar.json"
    sidebar.write_text(
        sidebar.read_text(encoding="utf-8").replace(
            '{ "text": "Source"',
            '{ "text": "CLI", "link": "/cli-reference" },\n      { "text": "Source"',
        ),
        encoding="utf-8",
    )
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        "cli-reference.md: the last section is 'Next steps', expected 'See also'"
    ]


def test_structure_reports_an_h1_that_differs_from_the_sidebar_label(
    site: Path,
) -> None:
    write_guide(site, "## Next steps\n", h1="Connect guide")
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        "connect-guide.md: H1 'Connect guide' differs from the sidebar label "
        "'Connect to an agent'"
    ]


def test_structure_accepts_a_declared_sidebar_label(site: Path) -> None:
    head = (
        '---\ndescription: "Connect an agent."\nsidebar_label: Connect to an agent\n'
        "---\n# Connect your agent to the mini site\n## Next steps\n"
    )
    (site / "connect-guide.md").write_text(head, encoding="utf-8")
    assert docs_structure_check.check_structure(site) == []


def test_structure_compares_the_h1_with_the_label_without_its_badge(
    site: Path,
) -> None:
    sidebar = site / ".vitepress" / "sidebar.json"
    sidebar.write_text(
        sidebar.read_text(encoding="utf-8").replace(
            "Connect to an agent",
            'Connect to an agent <span class=\\"VPBadge\\">New</span>',
        ),
        encoding="utf-8",
    )
    assert docs_structure_check.check_structure(site) == []


STUB = "## Old section\n\nMoved to the [connect guide](connect-guide#new-section).\n"


def test_structure_reports_a_stub_section(site: Path) -> None:
    write_connect(site, "Intro.\n" + STUB + "## Real section\n\nContent.\n")
    problems = docs_structure_check.check_structure(site)
    assert problems == [
        'connect-guide.md: section "Old section" is only a "Moved to" link'
    ]


def test_structure_accepts_a_moved_to_sentence_inside_a_real_section(
    site: Path,
) -> None:
    body = "## Section\n\nMoved to the [guide](a#b). It also says more.\n\nMore.\n"
    write_connect(site, body)
    assert docs_structure_check.check_structure(site) == []


def write_redirects(tmp_path: Path, mapping: dict[str, str]) -> Path:
    path = tmp_path / "redirects.json"
    path.write_text(json.dumps(mapping), encoding="utf-8")
    return path


def test_redirects_pass_when_every_target_exists(tmp_path: Path) -> None:
    redirects = write_redirects(
        tmp_path, {"index#old": "other#details", "index": "other"}
    )
    assert docs_link_check.check_redirects(redirects, FIXTURES / "dist-valid") == []


def test_redirects_report_an_old_page_that_is_not_built(tmp_path: Path) -> None:
    redirects = write_redirects(tmp_path, {"gone#old": "other#details"})
    problems = docs_link_check.check_redirects(redirects, FIXTURES / "dist-valid")
    assert problems == ['redirects.json: gone is not built, add "gone"']


def test_sidebar_reads_the_items_of_nested_groups(site: Path) -> None:
    nested = [
        {
            "text": "Research",
            "items": [
                {"text": "Summary", "link": "/first-tutorial"},
                {"text": "More", "items": [{"text": "B", "link": "/connect-guide"}]},
            ],
        }
    ]
    path = site / ".vitepress" / "sidebar.json"
    path.write_text(json.dumps(nested), encoding="utf-8")
    (group,) = docs_site.read_sidebar(site)
    assert [item.stem for item in group.items] == ["first-tutorial", "connect-guide"]


def test_redirects_report_a_missing_page(tmp_path: Path) -> None:
    redirects = write_redirects(tmp_path, {"index#old": "missing#details"})
    problems = docs_link_check.check_redirects(redirects, FIXTURES / "dist-valid")
    assert problems == [
        "redirects.json: index#old points to a missing page missing#details"
    ]


def test_redirects_report_a_missing_anchor(tmp_path: Path) -> None:
    redirects = write_redirects(tmp_path, {"index#old": "other#nowhere"})
    problems = docs_link_check.check_redirects(redirects, FIXTURES / "dist-valid")
    assert problems == [
        "redirects.json: index#old points to a missing anchor other#nowhere"
    ]
