#!/usr/bin/env python3
"""
Export TiddlyWiki Markdown tiddlers (.md + .md.meta) that carry a given tag
into standalone Markdown files with YAML front matter (Hugo-friendly).

Usage:
    tw2hugo.py INPUT_DIR OUTPUT_DIR [--tag cooking] [--force] [--dry-run]
"""

import argparse
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

# Fields consumed or discarded rather than passed through.
HANDLED_FIELDS = {"title", "tags", "created", "modified"}
DROPPED_FIELDS = {"type", "revision", "bag"}

TW_LIST_RE = re.compile(r"\[\[(.*?)\]\]|(\S+)")


def parse_meta(path):
    """Parse a TiddlyWiki .meta file: one 'name: value' field per line."""
    fields = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        if not sep:
            print(f"warning: {path}: ignoring malformed line: {line!r}", file=sys.stderr)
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


def build_front_matter(fields, tag):
    lines = ["---", f"title: {yaml_str(fields['title'])}"]

    date = tw_date_to_iso(fields.get("created"))
    lastmod = tw_date_to_iso(fields.get("modified"))
    if date:
        lines.append(f"date: {date}")
    if lastmod:
        lines.append(f"lastmod: {lastmod}")

    tags = [t for t in parse_tw_list(fields.get("tags", "")) if t != tag]
    if tags:
        lines.append("tags:")
        lines.extend(f"  - {yaml_str(t)}" for t in tags)
    else:
        lines.append("tags: []")

    for name, value in fields.items():
        if name in HANDLED_FIELDS or name in DROPPED_FIELDS:
            continue
        lines.append(f"{name}: {yaml_str(value)}")

    lines.append("---")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input_dir", type=Path, help="TiddlyWiki tiddlers directory")
    ap.add_argument("output_dir", type=Path, help="directory to write converted files to")
    ap.add_argument("--tag", default="cooking", help="tag to select (case-sensitive, default: cooking)")
    ap.add_argument("--force", action="store_true", help="allow writing into a non-empty output directory")
    ap.add_argument("--dry-run", action="store_true", help="show what would be written, write nothing")
    args = ap.parse_args()

    if not args.input_dir.is_dir():
        sys.exit(f"error: {args.input_dir} is not a directory")
    if args.output_dir.resolve() == args.input_dir.resolve():
        sys.exit("error: output directory must differ from input directory")
    if (not args.dry_run and args.output_dir.exists()
            and any(args.output_dir.iterdir()) and not args.force):
        sys.exit(f"error: {args.output_dir} is not empty (use --force to write anyway)")

    used_slugs = {}
    count = 0

    for meta_path in sorted(args.input_dir.rglob("*.md.meta")):
        md_path = meta_path.with_suffix("")  # strip ".meta"
        if not md_path.is_file():
            print(f"warning: {meta_path}: no matching .md file, skipped", file=sys.stderr)
            continue

        fields = parse_meta(meta_path)
        if args.tag not in parse_tw_list(fields.get("tags", "")):
            continue
        if not fields.get("title"):
            print(f"warning: {meta_path}: no title field, skipped", file=sys.stderr)
            continue

        slug = slugify(fields["title"])
        if slug in used_slugs:
            n = 2
            while f"{slug}-{n}" in used_slugs:
                n += 1
            print(f"warning: slug '{slug}' already used by '{used_slugs[slug]}'; "
                  f"'{fields['title']}' becomes '{slug}-{n}'", file=sys.stderr)
            slug = f"{slug}-{n}"
        used_slugs[slug] = fields["title"]

        body = md_path.read_text(encoding="utf-8")
        content = build_front_matter(fields, args.tag) + "\n" + body
        if not content.endswith("\n"):
            content += "\n"

        out_path = args.output_dir / f"{slug}.md"
        if args.dry_run:
            print(f"{md_path} -> {out_path}")
        else:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            out_path.write_text(content, encoding="utf-8")
        count += 1

    print(f"{count} tiddler(s) {'would be ' if args.dry_run else ''}exported", file=sys.stderr)


if __name__ == "__main__":
    main()
