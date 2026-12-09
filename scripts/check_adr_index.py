"""Check that the ADR index in docs/README.md matches the ADR files. Run by `task test:repo`.

Every `docs/adr/NNNN-*.md` except the template must have exactly one row in the "Decision log"
table of `docs/README.md`, and that row's link, title, status and date must match the ADR's
frontmatter. Rows must be in number order and must not point at missing files.

Stdlib only, and it must run on any Python >= 3.12 (like the Claude hooks, see ruff.toml). A
small self-test of the parsers and the comparison runs first, so a broken parser can't pass.

Usage: python scripts/check_adr_index.py [REPO_ROOT]
"""

import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path

ADR_FILE = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
TEMPLATE = "0000-template.md"
SECTION = "## Decision log"
NUMBER_CELL = re.compile(r"^\[(\d{4})\]\(([^)\s]+)\)$")
SEPARATOR_CELL = re.compile(r"^:?-{3,}:?$")
REQUIRED_KEYS = ("number", "title", "status", "date")


@dataclass(frozen=True)
class Adr:
    file: str  # file name, e.g. 0009-local-mt.md
    number: str  # 4 digits, from the file name
    meta: dict[str, str]


@dataclass(frozen=True)
class Row:
    line: int
    number: str
    link: str
    title: str
    status: str
    date: str


def parse_frontmatter(text: str) -> dict[str, str]:
    """Top-level `key: value` pairs of a leading `---` block (lists and comments skipped)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        if not line or line[0].isspace() or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        value = value.strip()
        if value[:1] in {'"', "'"} and value[-1:] == value[:1] and len(value) >= 2:
            value = value[1:-1]
        else:
            value = re.sub(r"\s+#.*$", "", value)  # trailing YAML comment
        meta[key.strip()] = value
    return {}  # no closing marker: not frontmatter


def split_row(line: str) -> list[str] | None:
    """Cells of a Markdown table row, or None if the line is not a row. `\\|` is a literal pipe."""
    stripped = line.strip()
    if len(stripped) < 2 or not (stripped.startswith("|") and stripped.endswith("|")):
        return None
    cells = re.split(r"(?<!\\)\|", stripped[1:-1])
    return [cell.strip().replace("\\|", "|") for cell in cells]


def parse_index(text: str) -> tuple[list[Row], list[str]]:
    """Rows of the Decision log table, plus errors for rows that can't be parsed."""
    rows: list[Row] = []
    errors: list[str] = []
    in_section = False
    found = False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            in_section = line.strip() == SECTION
            found = found or in_section
            continue
        if not in_section:
            continue
        cells = split_row(line)
        if cells is None:
            if line.lstrip().startswith("|"):
                errors.append(f"docs/README.md:{number}: malformed index row: {line.strip()}")
            continue
        if cells[0] == "ADR" or all(SEPARATOR_CELL.match(cell) for cell in cells):
            continue  # header and separator
        match = NUMBER_CELL.match(cells[0])
        if len(cells) != 4 or match is None:
            errors.append(f"docs/README.md:{number}: malformed index row: {line.strip()}")
            continue
        rows.append(Row(number, match.group(1), match.group(2), cells[1], cells[2], cells[3]))
    if not found:
        errors.append(f"docs/README.md: section '{SECTION}' not found")
    return rows, errors


def compare(adrs: list[Adr], rows: list[Row]) -> list[str]:
    """Each ADR has exactly one matching row, each row has an ADR, rows are in number order."""
    errors: list[str] = []
    by_number: dict[str, list[Row]] = {}
    for row in rows:
        by_number.setdefault(row.number, []).append(row)

    for adr in adrs:
        missing = [key for key in REQUIRED_KEYS if not adr.meta.get(key)]
        if missing:
            errors.append(f"docs/adr/{adr.file}: frontmatter is missing {', '.join(missing)}")
            continue
        if adr.meta["number"] != str(int(adr.number)):
            errors.append(
                f"docs/adr/{adr.file}: frontmatter number {adr.meta['number']} "
                f"does not match the file name"
            )
        matches = by_number.get(adr.number, [])
        if len(matches) != 1:
            lines = ", ".join(str(row.line) for row in matches) or "none"
            errors.append(
                f"docs/adr/{adr.file}: expected exactly one index row, found {len(matches)} "
                f"(docs/README.md lines: {lines})"
            )
            continue
        row = matches[0]
        expected = {
            "link": f"adr/{adr.file}",
            "title": adr.meta["title"],
            "status": adr.meta["status"],
            "date": adr.meta["date"],
        }
        for field, want in expected.items():
            got = getattr(row, field)
            if got != want:
                errors.append(
                    f"docs/README.md:{row.line}: ADR {adr.number} {field} is {got!r}, "
                    f"expected {want!r} (from docs/adr/{adr.file})"
                )

    known = {adr.number for adr in adrs}
    for row in rows:
        if row.number not in known:
            errors.append(f"docs/README.md:{row.line}: row {row.number} has no ADR file")
    numbers = [row.number for row in rows]
    if numbers != sorted(numbers):
        errors.append("docs/README.md: index rows are not in number order")
    return errors


def load_adrs(adr_dir: Path) -> tuple[list[Adr], list[str]]:
    adrs: list[Adr] = []
    errors: list[str] = []
    for path in sorted(adr_dir.glob("*.md")):
        if path.name == TEMPLATE:
            continue
        match = ADR_FILE.match(path.name)
        if match is None:
            errors.append(f"docs/adr/{path.name}: file name is not NNNN-kebab-case-title.md")
            continue
        meta = parse_frontmatter(path.read_text(encoding="utf-8"))
        adrs.append(Adr(path.name, match.group(1), meta))
    return adrs, errors


def self_test() -> list[str]:
    """Checks of the parsers and the comparison on synthetic input. Returns failure messages."""
    failures: list[str] = []

    def expect(name: str, condition: bool) -> None:
        if not condition:
            failures.append(f"self-test failed: {name}")

    meta = parse_frontmatter(
        "---\nnumber: 7\ntitle: 'A: quoted # title'\nstatus: proposed  # note\n"
        "tags: [a]\ndeciders:\n  - owner\n---\n# body: x\n"
    )
    expect("frontmatter values", meta.get("number") == "7" and meta.get("status") == "proposed")
    expect("frontmatter quoted title keeps ': ' and '#'", meta.get("title") == "A: quoted # title")
    expect("frontmatter skips nested lines", "  - owner" not in meta.values())
    expect("frontmatter needs a closing marker", parse_frontmatter("---\nnumber: 1\n") == {})
    expect("frontmatter needs a leading marker", parse_frontmatter("number: 1\n") == {})
    expect("row with escaped pipe", split_row(r"| a | b \| c |") == ["a", "b | c"])
    expect("non-row", split_row("text | not a row") is None)

    index = (
        "# Docs\n\n| ADR | x |\n|---|---|\n| [0099](adr/x.md) | outside | the | section |\n\n"
        "## Decision log\n\n| ADR | Title | Status | Date |\n|---|---|---|---|\n"
        "| [0001](adr/0001-a.md) | First | accepted | 2026-01-01 |\n"
        "| [0002](adr/0002-b.md) | Second | superseded by ADR-0003 | 2026-01-02 |\n"
        "| 0003 | broken | row | here |\n\n## Next\n| [0004](adr/z.md) | after | the | section |\n"
    )
    rows, errors = parse_index(index)
    expect("index rows only from the section", [row.number for row in rows] == ["0001", "0002"])
    expect("index row fields", len(rows) == 2 and rows[1].status == "superseded by ADR-0003")
    expect("malformed row reported", len(errors) == 1 and "malformed" in errors[0])
    expect("missing section reported", parse_index("# x\n")[1] != [])

    one = Adr(
        "0001-one.md", "0001", {"number": "1", "title": "One", "status": "accepted", "date": "d"}
    )
    two = Adr(
        "0002-two.md", "0002", {"number": "2", "title": "Two", "status": "accepted", "date": "d"}
    )
    row_one = Row(1, "0001", "adr/0001-one.md", "One", "accepted", "d")
    row_two = Row(2, "0002", "adr/0002-two.md", "Two", "accepted", "d")
    expect("matching index passes", compare([one, two], [row_one, row_two]) == [])
    cases: dict[str, tuple[list[Adr], list[Row], str]] = {
        "missing row": ([one, two], [row_one], "found 0"),
        "duplicate row": ([one, two], [row_one, row_two, replace(row_two, line=3)], "found 2"),
        "title": ([one, two], [row_one, replace(row_two, title="Deux")], "title is 'Deux'"),
        "status": ([one, two], [row_one, replace(row_two, status="proposed")], "status is"),
        "date": ([one, two], [row_one, replace(row_two, date="x")], "date is"),
        "link": ([one, two], [row_one, replace(row_two, link="adr/0002-old.md")], "link is"),
        "orphan row": ([one], [row_one, row_two], "row 0002 has no ADR file"),
        "order": ([one, two], [row_two, row_one], "not in number order"),
        "number": (
            [one, replace(two, meta={**two.meta, "number": "3"})],
            [row_one, row_two],
            "number 3",
        ),
        "no frontmatter": ([one, replace(two, meta={})], [row_one, row_two], "missing number"),
    }
    for name, (case_adrs, case_rows, message) in cases.items():
        found = compare(case_adrs, case_rows)
        expect(f"{name} is reported", any(message in error for error in found))
    return failures


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # Windows consoles may not be UTF-8
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent

    failures = self_test()
    if failures:
        print("\n".join(failures))
        return 1

    adrs, errors = load_adrs(root / "docs" / "adr")
    rows, index_errors = parse_index((root / "docs" / "README.md").read_text(encoding="utf-8"))
    errors += index_errors + compare(adrs, rows)
    if errors:
        print("\n".join(errors))
        print(f"adr-index: {len(errors)} problem(s) in docs/README.md 'Decision log' vs docs/adr/")
        return 1
    print(
        f"adr-index: {len(adrs)} ADRs, {len(rows)} index rows, all match (parser self-test passed)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
