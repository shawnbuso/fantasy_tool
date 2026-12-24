"""Turn a recap into HTML that survives being pasted into Gmail.

Gmail strips <style> blocks and class attributes, so anything that isn't an inline
style attribute is lost the moment the paste lands. Everything here is therefore
inlined per element, which is ugly to read and the only thing that actually works.

Open the output in a browser, select all, copy, paste into the Gmail composer. The
formatting comes across because the clipboard carries the rendered HTML.

    uv run python .../to_email_html.py --recap week-04.txt --out week-04.html

Two recap shapes reach this script and it detects which one it was handed. Week 1 was
drafted as markdown (`## headings`, `**Subject:**`, pipe tables); every week since has
used the plain-text email shape SKILL.md actually specifies -- `Subject:` on line one,
`=== SECTION ===` dividers, a scoreline per matchup, and a space-aligned standings
block. Passing a .txt recap to the markdown parser yields one undifferentiated wall of
paragraphs, which is what made week 3 reach for a throwaway generator instead.

The "Notes for you, not for the league" section is dropped -- it is addressed to the
author and must never reach the league.
"""

import argparse
import html
import re
from pathlib import Path

# One place to change the look. Georgia because it renders well in every mail client
# and reads less like a memo than the sans-serif default.
# Every color is stated outright, including the backgrounds. A browser in dark mode
# will otherwise invert the page, and the inverted colors are what land on the
# clipboard -- white-on-black pasted into a white email.
BODY = (
    "font-family:Georgia,'Times New Roman',serif;font-size:15px;line-height:1.55;"
    "color:#1a1a1a;background:#ffffff;max-width:640px;"
)
H1 = "font-family:Georgia,serif;font-size:24px;font-weight:700;margin:0 0 4px;color:#111111;"
H2 = "font-family:Georgia,serif;font-size:13px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:#8a6d3b;margin:28px 0 10px;border-bottom:1px solid #e0d8c8;padding-bottom:5px;"
H3 = "font-family:Georgia,serif;font-size:17px;font-weight:700;margin:20px 0 6px;color:#111111;"
P = "margin:0 0 14px;"
LI = "margin:0 0 7px;"
TH = (
    "text-align:left;padding:6px 10px;border-bottom:2px solid #8a6d3b;font-size:13px;"
    "font-weight:700;color:#1a1a1a;background:#ffffff;"
)
TD = "padding:5px 10px;border-bottom:1px solid #eeeeee;font-size:14px;color:#1a1a1a;background:#ffffff;"
HR = "border:0;border-top:1px solid #e0d8c8;margin:26px 0;"


def inline(text: str) -> str:
    """Bold, italics and code, escaped first so stray angle brackets can't leak."""
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", out)
    out = re.sub(r"`(.+?)`", r"<code>\1</code>", out)
    return out


def convert(markdown: str) -> tuple[str, str]:
    """Returns the pasteable HTML body, and the subject line to type into Gmail.

    Everything above the `**Subject:` line is scaffolding for the author -- the draft
    number, what changed since last night -- and none of it belongs in the email. So
    the body starts *after* the subject, and the subject comes back separately rather
    than being pasted in as a heading nobody wants.
    """
    # The notes are for the author. Cutting them here rather than trusting anyone to
    # remember is the whole point of doing this in a script.
    markdown = markdown.split("## Notes for you")[0]

    subject = ""
    found = re.search(r"^\*\*Subject:\s*(.+?)\*\*\s*$", markdown, re.MULTILINE)
    if found:
        subject = found.group(1).strip()
        markdown = markdown[found.end() :]

    lines = markdown.split("\n")
    parts: list[str] = []
    paragraph: list[str] = []
    numbered: list[str] = []
    table: list[list[str]] = []

    def flush_paragraph() -> None:
        if paragraph:
            parts.append(f'<p style="{P}">{inline(" ".join(paragraph))}</p>')
            paragraph.clear()

    def flush_list() -> None:
        if numbered:
            items = "".join(f'<li style="{LI}">{inline(i)}</li>' for i in numbered)
            parts.append(f'<ol style="margin:0 0 16px;padding-left:22px;">{items}</ol>')
            numbered.clear()

    def flush_table() -> None:
        if not table:
            return
        head, *body = table
        cells = "".join(f'<th style="{TH}">{inline(c)}</th>' for c in head)
        rows = [f"<tr>{cells}</tr>"]
        for row in body:
            rows.append(
                "".join(f'<td style="{TD}">{inline(c)}</td>' for c in row).join(("<tr>", "</tr>"))
            )

        parts.append(
            '<table cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse;width:100%;margin:0 0 18px;">'
            + "".join(rows)
            + "</table>"
        )
        table.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_list()
        flush_table()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):  # the |---|---| separator
                continue
            flush_paragraph()
            flush_list()
            table.append(cells)
            continue
        flush_table()

        if not stripped:
            flush_paragraph()
            flush_list()
            continue
        if stripped == "---":
            flush_all()
            parts.append(f'<hr style="{HR}">')
            continue
        if stripped.startswith("### "):
            flush_all()
            parts.append(f'<h3 style="{H3}">{inline(stripped[4:])}</h3>')
            continue
        if stripped.startswith("## "):
            flush_all()
            parts.append(f'<h2 style="{H2}">{inline(stripped[3:])}</h2>')
            continue
        if stripped.startswith("# "):
            flush_all()
            parts.append(f'<h1 style="{H1}">{inline(stripped[2:])}</h1>')
            continue
        if re.match(r"^\d+\.\s", stripped):
            flush_paragraph()
            numbered.append(re.sub(r"^\d+\.\s", "", stripped))
            continue
        # a wrapped continuation of the numbered item above
        if numbered and raw.startswith("   "):
            numbered[-1] += " " + stripped
            continue
        paragraph.append(stripped)

    flush_all()
    # A leading rule is left over from the scaffolding we just cut.
    while parts and parts[0].startswith("<hr"):
        parts.pop(0)
    return f'<div style="{BODY}">' + "\n".join(parts) + "</div>", subject


# --- the plain-text recap shape ---------------------------------------------------
# Section names are matched rather than guessed at, because the same "N." line means a
# ranking in one section and a standings row in another, and the same em dash separates
# a scoreline from an award.
SECTION_RE = re.compile(r"^=== (.+?) ===$")
SCORE_RE = re.compile(r"^(.+?)\s+(\d+\.\d\d)\s+—\s+(.+?)\s+(\d+\.\d\d)$")
STANDING_RE = re.compile(
    r"^\s*(\d+)\.\s+(.+?)\s{2,}(\d+-\d+)\s+(\d+\.\d\d)(?:\s+(\d+-\d+))?$"
)
RANK_RE = re.compile(r"^(\d+)\.\s+(.*)$")
AWARD_RE = re.compile(r"^(THE [A-Z'’ ]+?)\s+—\s+(.*)$")


def convert_plaintext(text: str) -> tuple[str, str]:
    """Same contract as convert(): the pasteable body, and the subject line."""
    text = text.split("## Notes for you")[0]
    lines = text.split("\n")

    subject = ""
    if lines and lines[0].startswith("Subject:"):
        subject = lines[0].split(":", 1)[1].strip()
        lines = lines[1:]

    parts: list[str] = []
    paragraph: list[str] = []
    numbered: list[str] = []
    table: list[list[str]] = []
    section = ""

    def flush_paragraph() -> None:
        if not paragraph:
            return
        joined = " ".join(paragraph)
        # An award is a paragraph whose name runs up to the first em dash. Bolding the
        # name is the only thing separating four awards from four more paragraphs.
        award = AWARD_RE.match(joined)
        if award:
            parts.append(
                f'<p style="{P}"><strong>{inline(award.group(1))}</strong> — '
                f"{inline(award.group(2))}</p>"
            )
        else:
            parts.append(f'<p style="{P}">{inline(joined)}</p>')
        paragraph.clear()

    def flush_list() -> None:
        if numbered:
            items = "".join(f'<li style="{LI}">{inline(i)}</li>' for i in numbered)
            parts.append(f'<ol style="margin:0 0 16px;padding-left:24px;">{items}</ol>')
            numbered.clear()

    def flush_table() -> None:
        if not table:
            return
        head = ["#", "Team", "W-L", "PF"]
        if max(len(r) for r in table) > 4:
            head.append("All-play")
        cells = "".join(f'<th style="{TH}">{inline(c)}</th>' for c in head)
        rows = [f"<tr>{cells}</tr>"]
        for row in table:
            rows.append(
                "<tr>"
                + "".join(f'<td style="{TD}">{inline(c)}</td>' for c in row)
                + "</tr>"
            )
        parts.append(
            '<table cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse;width:100%;margin:0 0 18px;">'
            + "".join(rows)
            + "</table>"
        )
        table.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_list()
        flush_table()

    for raw in lines:
        stripped = raw.strip()

        if not stripped:
            flush_all()
            continue

        heading = SECTION_RE.match(stripped)
        if heading:
            flush_all()
            title = heading.group(1).strip()
            # "POWER RANKINGS (final regular season)" is still the rankings section: the
            # parenthetical is for the reader, so it stays in the heading but not the key.
            section = re.sub(r"\s*\(.*\)$", "", title)
            parts.append(f'<h2 style="{H2}">{inline(title.title())}</h2>')
            continue

        if section == "STANDINGS":
            row = STANDING_RE.match(raw)
            if row:
                flush_paragraph()
                table.append([g for g in row.groups() if g is not None])
                continue
            flush_table()

        if section == "THE MATCHUPS":
            score = SCORE_RE.match(stripped)
            if score:
                flush_all()
                parts.append(f'<h3 style="{H3}">{inline(stripped)}</h3>')
                continue

        if section == "POWER RANKINGS":
            rank = RANK_RE.match(stripped)
            if rank:
                flush_paragraph()
                numbered.append(rank.group(2))
                continue
            if numbered and raw.startswith("    "):
                numbered[-1] += " " + stripped
                continue

        paragraph.append(stripped)

    flush_all()
    return f'<div style="{BODY}">' + "\n".join(parts) + "</div>", subject


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recap", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--fragment",
        action="store_true",
        help="Emit body content only, for publishing as an Artifact (which supplies its "
        "own document shell). Markdown artifacts follow the viewer's theme and go dark; "
        "an HTML fragment that paints every color itself does not.",
    )
    args = parser.parse_args()
    source = args.recap.read_text()
    # A "=== SECTION ===" divider is the unambiguous marker of the plain-text shape.
    if re.search(r"^=== .+ ===$", source, re.MULTILINE):
        body, subject = convert_plaintext(source)
    else:
        body, subject = convert(source)

    if args.fragment:
        # Artifacts supply their own document shell, so emit content only. A *Markdown*
        # artifact is rendered with claude.ai's own theme-aware stylesheet and turns
        # dark with the viewer; an HTML fragment that paints every color itself keeps
        # the page light regardless, which is what makes it safe to copy from.
        args.out.write_text(
            "<title>Weekly recap</title>\n"
            "<style>:root{color-scheme:only light}"
            "html,body{background:#ffffff !important;color:#1a1a1a !important;margin:0}"
            "</style>\n"
            f"<div style='background:#ffffff;padding:28px 24px;'>{body}</div>\n"
        )
        print(f"wrote {args.out} (artifact fragment)")
        if subject:
            print(f"\nSubject line:  {subject}")
        return

    # `color-scheme: only light` is what actually stops Chrome and Brave applying their
    # automatic dark treatment. Without it the page renders inverted and the inverted
    # colors are what get copied.
    args.out.write_text(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='color-scheme' content='light only'>"
        "<title>Weekly recap</title>"
        "<style>:root{color-scheme:only light}"
        "html,body{background:#ffffff;color:#1a1a1a}</style></head>"
        "<body style='margin:32px;background:#ffffff;color:#1a1a1a'>" + body + "</body></html>"
    )
    print(f"wrote {args.out}")
    if subject:
        print(f"\nSubject line:  {subject}")
    print("\nOpen the file in a browser, select all, copy, paste into the Gmail body.")


if __name__ == "__main__":
    main()
