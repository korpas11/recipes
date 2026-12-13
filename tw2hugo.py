#!/usr/bin/env python3
"""
Export TiddlyWiki Markdown tiddlers (.md + .md.meta) that carry a given tag
into standalone Markdown files with YAML front matter (Hugo-friendly).

Usage:
    tw2hugo.py INPUT_DIR OUTPUT_DIR [--tag cooking] [--log tw2hugo.log]
                                    [--force] [--dry-run]

A tag stars:1 ... stars:5 becomes the front matter field "rating: N" (shown as
stars on the site) instead of an ordinary tag.

Internal TiddlyWiki links ([[Title]], [[text|Title]], [text](#Title)) are
converted to plain Markdown links ([text](slug.md)) when the target tiddler is
part of the same export; other links and {{transclusions}} are left as-is.

A log file records converted and unresolved links, transclusions, files
containing raw HTML (which Hugo drops unless markup.goldmark.renderer.unsafe
= true) and any warnings from the run.
"""

import argparse
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

# Fields consumed or discarded rather than passed through.
HANDLED_FIELDS = {"title", "tags", "created", "modified"}
DROPPED_FIELDS = {"type", "revision", "bag"}

STAR_TAG_RE = re.compile(r"stars:([1-5])")

TW_LIST_RE = re.compile(r"\[\[(.*?)\]\]|(\S+)")

# --- code-aware segmentation -------------------------------------------------
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
CODE_SPAN_RE = re.compile(r"(`+)(?!`)(?:(?!\n[ \t]*\n).)*?(?<!`)\1(?!`)", re.S)


def split_spans(text):
    pos = 0
    for m in CODE_SPAN_RE.finditer(text):
        if m.start() > pos:
            yield False, text[pos:m.start()]
        yield True, m.group(0)
        pos = m.end()
    if pos < len(text):
        yield False, text[pos:]


def split_code(body):
    """Split body into (is_code, text) segments; joining the texts gives back body.
    Code = fenced code blocks and inline code spans."""
    segs, buf, code, fence = [], [], [], None
    for line in body.splitlines(keepends=True):
        m = FENCE_RE.match(line)
        if fence is None:
            if m:
                segs.extend(split_spans("".join(buf)))
                buf, code, fence = [], [line], m.group(1)
            else:
                buf.append(line)
        else:
            code.append(line)
            if (m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence)
                    and not line.strip().lstrip(fence[0])):
                segs.append((True, "".join(code)))
                code, fence = [], None
    if fence is not None:          # unclosed fence runs to end of document
        segs.append((True, "".join(code)))
    segs.extend(split_spans("".join(buf)))
    return segs


# --- raw HTML detection -----------------------------------------------------
AUTOLINK_RE = re.compile(r"<[A-Za-z][A-Za-z0-9+.-]{1,31}:[^\s<>]*>"
                         r"|<[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+>")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
HTML_TAG_RE = re.compile(r"</?([A-Za-z][A-Za-z0-9-]*)(?:\s[^<>]*)?/?>")


def find_raw_html(body):
    """Return a Counter of raw HTML found outside code: tag names and 'comment'."""
    text = "\n".join(t for is_code, t in split_code(body) if not is_code)
    text = AUTOLINK_RE.sub("", text)
    found = Counter()
    found["comment"] += len(HTML_COMMENT_RE.findall(text))
    text = HTML_COMMENT_RE.sub("", text)
    for m in HTML_TAG_RE.finditer(text):
        found[m.group(1).lower()] += 1
    return +found  # drop zero counts


# --- TiddlyWiki links and transclusions ---------------------------------------
# One pass, so links inside a transclusion (e.g. {{{ [[Title]] }}}) are not touched.
TW_REF_RE = re.compile(
    r"(?P<trans>\{\{\{.+?\}\}\}|\{\{.+?\}\})"                       # {{Title}} / {{{ filter }}}
    r"|\[\[(?P<wiki>[^\n]+?)\]\]"                                 # [[Title]] / [[text|Title]]
    r"|(?<![!\\])\[(?P<htext>[^\]\n]*)\]\(#(?P<htarget>[^)\s]+)\)"   # [text](#Tiddler%20Title)
)


def md_link_text(text):
    return re.sub(r"([\[\]\\])", r"\\\1", text)


def convert_links(body, title_map):
    """Convert TW internal links whose target is exported; leave the rest.
    Returns (new_body, converted, unresolved, transclusions) — lists of strings."""
    converted, unresolved, transclusions = [], [], []

    def resolve(original, text, target):
        slug = title_map.get(target)
        if slug is None:
            unresolved.append(original)
            return original
        new = f"[{md_link_text(text)}]({slug}.md)"
        converted.append(f"{original} -> {new}")
        return new

    def replace(m):
        if m.group("trans"):
            transclusions.append(m.group(0))
            return m.group(0)
        if m.group("wiki"):
            text, sep, target = m.group("wiki").partition("|")
            return resolve(m.group(0), text, target if sep else text)
        return resolve(m.group(0), m.group("htext"), unquote(m.group("htarget")))

    out = []
    for is_code, text in split_code(body):
        if not is_code:
            text = TW_REF_RE.sub(replace, text)
        out.append(text)
    return "".join(out), converted, unresolved, transclusions


# --- TiddlyWiki parsing -----------------------------------------------------
def parse_meta(path, warn):
    """Parse a TiddlyWiki .meta file: one 'name: value' field per line."""
    fields = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        if not sep:
            warn(f"{path}: ignoring malformed line: {line!r}")
            continue
        fields[name.strip()] = value.strip()
    return fields


def parse_tw_list(value):
    """Parse TiddlyWiki list syntax: space-separated, [[multi word]] items."""
    items = []
    for m in TW_LIST_RE.finditer(value or ""):
        item = m.group(1) if m.group(1) is not None else m.group(2)
        if item and item not in items:
            items.append(item)
    return items


def tw_date_to_iso(value):
    """Convert TW UTC timestamp (YYYYMMDDHHMMSSmmm) to RFC 3339, e.g. 2026-12-09T16:49:00Z."""
    digits = (value or "").strip()
    if not re.fullmatch(r"\d{12,17}", digits):
        return None
    digits = digits.ljust(17, "0")
    dt = datetime.strptime(digits[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


# --- output -----------------------------------------------------------------
def slugify(title):
    s = unicodedata.normalize("NFKD", title)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "untitled"


def yaml_str(s):
    """Emit a double-quoted YAML scalar."""
    out = []
    for c in s:
        if c == "\\":
            out.append("\\\\")
        elif c == '"':
            out.append('\\"')
        elif c == "\t":
            out.append("\\t")
        elif ord(c) < 0x20 or ord(c) == 0x7F:
            out.append(f"\\x{ord(c):02x}")
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


def split_rating(tags, where, warn):
    """Take the stars:1 ... stars:5 tag out of tags; return (rating or None, other tags)."""
    rating, rest = None, []
    for t in tags:
        m = STAR_TAG_RE.fullmatch(t)
        if m:
            if rating is None:
                rating = int(m.group(1))
            else:
                warn(f"{where}: more than one star tag, using stars:{rating} and ignoring '{t}'")
            continue
        if t.startswith("stars:"):
            warn(f"{where}: '{t}' is not stars:1 to stars:5, kept as an ordinary tag")
        rest.append(t)
    return rating, rest


def build_front_matter(fields, tag, where, warn):
    lines = ["---", f"title: {yaml_str(fields['title'])}"]

    date = tw_date_to_iso(fields.get("created"))
    lastmod = tw_date_to_iso(fields.get("modified"))
    if date:
        lines.append(f"date: {date}")
    if lastmod:
        lines.append(f"lastmod: {lastmod}")

    tags = [t for t in parse_tw_list(fields.get("tags", "")) if t != tag]
    rating, tags = split_rating(tags, where, warn)
    lines.append(f"tags: [{', '.join(yaml_str(t) for t in tags)}]")
    if rating is not None:
        lines.append(f"rating: {rating}")

    for name, value in fields.items():
        if name in HANDLED_FIELDS or name in DROPPED_FIELDS:
            continue
        if name == "rating" and rating is not None:
            warn(f"{where}: has both a star tag and a 'rating' field; the field is left out")
            continue
        lines.append(f"{name}: {yaml_str(value)}")

    lines.append("---")
    return "\n".join(lines) + "\n"


def write_log(path, args, results, warnings, count):
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    lines = [
        f"# tw2hugo run {now}{' (dry run)' if args.dry_run else ''}",
        f"# input: {args.input_dir}  output: {args.output_dir}  tag: {args.tag}",
    ]

    def section(heading, key, fmt):
        hits = [r for r in results if r[key]]
        lines.extend(["", f"## {heading}"])
        if not hits:
            lines.append("(none)")
        for r in hits:
            lines.append(f"{r['out']}  <-  {r['src']}")
            lines.extend(f"    {item}" for item in fmt(r[key]))
        return len(hits)

    n_html = section("Raw HTML (dropped by Hugo unless markup.goldmark.renderer.unsafe = true)",
                     "html", lambda c: [", ".join(f"{t} x{n}" for t, n in sorted(c.items()))])
    section("Converted links", "converted", list)
    n_unres = section("Unresolved links (target not in this export; left unchanged)",
                      "unresolved", list)
    n_trans = section("Transclusions (left unchanged)", "transclusions", list)

    lines += ["", "## Warnings"]
    lines += warnings or ["(none)"]
    n_conv = sum(len(r["converted"]) for r in results)
    lines += ["", f"## Summary: {count} exported, {n_conv} link(s) converted, "
                  f"{n_html} file(s) with raw HTML, {n_unres} with unresolved links, "
                  f"{n_trans} with transclusions, {len(warnings)} warning(s)"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines[-1][3:]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input_dir", type=Path, help="TiddlyWiki tiddlers directory")
    ap.add_argument("output_dir", type=Path, help="directory to write converted files to")
    ap.add_argument("--tag", default="cooking", help="tag to select (case-sensitive, default: cooking)")
    ap.add_argument("--log", type=Path, default=Path("tw2hugo.log"),
                    help="log file, overwritten each run (default: ./tw2hugo.log)")
    ap.add_argument("--force", action="store_true", help="allow writing into a non-empty output directory")
    ap.add_argument("--dry-run", action="store_true", help="show what would be written, write no output files")
    args = ap.parse_args()

    if not args.input_dir.is_dir():
        sys.exit(f"error: {args.input_dir} is not a directory")
    if args.output_dir.resolve() == args.input_dir.resolve():
        sys.exit("error: output directory must differ from input directory")
    if (not args.dry_run and args.output_dir.exists()
            and any(args.output_dir.iterdir()) and not args.force):
        sys.exit(f"error: {args.output_dir} is not empty (use --force to write anyway)")

    warnings = []

    def warn(msg):
        warnings.append(msg)
        print(f"warning: {msg}", file=sys.stderr)

    # Pass 1: select tiddlers and assign output names (needed to resolve links).
    selected = []          # (md_path, fields, slug)
    title_map = {}         # title -> slug
    for meta_path in sorted(args.input_dir.rglob("*.md.meta")):
        md_path = meta_path.with_suffix("")  # strip ".meta"
        if not md_path.is_file():
            warn(f"{meta_path}: no matching .md file, skipped")
            continue

        fields = parse_meta(meta_path, warn)
        if args.tag not in parse_tw_list(fields.get("tags", "")):
            continue
        title = fields.get("title")
        if not title:
            warn(f"{meta_path}: no title field, skipped")
            continue
        if title in title_map:
            warn(f"{meta_path}: duplicate title '{title}', skipped")
            continue

        slug = slugify(title)
        used = set(title_map.values())
        if slug in used:
            n = 2
            while f"{slug}-{n}" in used:
                n += 1
            owner = next(t for t, s in title_map.items() if s == slug)
            warn(f"slug '{slug}' already used by '{owner}'; '{title}' becomes '{slug}-{n}'")
            slug = f"{slug}-{n}"
        title_map[title] = slug
        selected.append((md_path, fields, slug))

    # Pass 2: convert and write.
    results = []
    for md_path, fields, slug in selected:
        body = md_path.read_text(encoding="utf-8")
        body, converted, unresolved, transclusions = convert_links(body, title_map)
        where = str(md_path.relative_to(args.input_dir))
        content = build_front_matter(fields, args.tag, where, warn) + "\n" + body
        if not content.endswith("\n"):
            content += "\n"

        out_path = args.output_dir / f"{slug}.md"
        results.append({
            "out": out_path.name,
            "src": where,
            "html": find_raw_html(body),
            "converted": converted,
            "unresolved": unresolved,
            "transclusions": transclusions,
        })

        if args.dry_run:
            print(f"{md_path} -> {out_path}")
        else:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            out_path.write_text(content, encoding="utf-8")

    summary = write_log(args.log, args, results, warnings, len(selected))
    print(f"{summary}{' (dry run)' if args.dry_run else ''}; log: {args.log}", file=sys.stderr)


if __name__ == "__main__":
    main()
