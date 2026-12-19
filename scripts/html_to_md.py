#!/usr/bin/env python3
"""Zero-dependency HTML-to-Markdown converter with optional ready-made engine dispatch.

Reads HTML from stdin or a file path, detects empty SPA shells or anti-bot gates
on the raw HTML before stripping tags, optionally extracts embedded JSON-LD,
and converts content to clean Markdown for low-cost HTTP harvester workers.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

DEFAULT_DROP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe", "nav", "footer"}
CHROME_KEEP_DROP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe"}

ANTI_BOT_MARKERS = (
    "cf-turnstile",
    "g-recaptcha",
    "h-captcha",
    "captcha-delivery",
    "/cdn-cgi/challenge-platform",
    "just a moment...",
    "attention required! | cloudflare",
)

SPA_SHELL_RE = re.compile(
    r'<div[^>]+id=["\'](?:root|__next|app|__nuxt)["\'][^>]*>\s*</div>',
    re.IGNORECASE,
)
JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
TAG_STRIP_RE = re.compile(r"<[^>]+>")


def extract_json_ld(raw_html: str) -> list[str]:
    """Extract valid or raw JSON-LD blocks before script tags are stripped."""
    blocks: list[str] = []
    for match in JSON_LD_RE.finditer(raw_html):
        payload = html.unescape(match.group(1)).strip()
        if not payload:
            continue
        try:
            parsed = json.loads(payload)
            blocks.append(json.dumps(parsed, ensure_ascii=False, indent=2))
        except json.JSONDecodeError:
            blocks.append(payload)
    return blocks


def inspect_raw_html(raw_html: str) -> list[str]:
    """Return diagnostic hints for SPA shells or anti-bot challenges."""
    hints: list[str] = []
    lowered = raw_html.lower()
    if any(marker in lowered for marker in ANTI_BOT_MARKERS):
        hints.append("anti_bot_challenge detected; consider queue_release(status='blocked')")

    no_scripts = re.sub(
        r"<(script|style|noscript)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    visible_text = re.sub(r"\s+", " ", TAG_STRIP_RE.sub(" ", html.unescape(no_scripts))).strip()
    if SPA_SHELL_RE.search(raw_html) and len(visible_text) < 120:
        hints.append("empty_js_shell detected; consider queue_release(status='needs_browser')")
    return hints


class _HTMLToMarkdownParser(HTMLParser):
    """Streaming stdlib HTMLParser converting semantic HTML into clean Markdown."""

    def __init__(self, *, base_url: str = "", keep_chrome: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.drop_tags = CHROME_KEEP_DROP_TAGS if keep_chrome else DEFAULT_DROP_TAGS
        self.drop_depth = 0
        self.parts: list[str] = []
        self.list_stack: list[tuple[str, int]] = []
        self.link_stack: list[tuple[str, list[str]]] = []
        self.in_pre = False
        self.in_code = False
        self.in_blockquote = False
        self.in_table = False
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] | None = None
        self.current_cell: list[str] | None = None

    def _emit(self, text: str) -> None:
        if self.current_cell is not None:
            self.current_cell.append(text)
        elif self.link_stack:
            self.link_stack[-1][1].append(text)
        else:
            self.parts.append(text)

    def _resolve_url(self, url: str) -> str:
        clean = url.strip()
        if not clean or clean.startswith(("javascript:", "data:", "#")):
            return ""
        return urljoin(self.base_url, clean) if self.base_url else clean

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self.drop_depth > 0:
            if tag in self.drop_tags:
                self.drop_depth += 1
            return
        if tag in self.drop_tags:
            self.drop_depth = 1
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self._emit(f"\n\n{'#' * int(tag[1])} ")
        elif tag in {"p", "section", "article", "main", "header"}:
            self._emit("\n\n")
        elif tag == "br":
            self._emit("\n")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "blockquote":
            self.in_blockquote = True
            self._emit("\n\n> ")
        elif tag == "pre":
            self.in_pre = True
            self._emit("\n\n```\n")
        elif tag == "code" and not self.in_pre:
            self.in_code = True
            self._emit("`")
        elif tag in {"strong", "b"}:
            self._emit("**")
        elif tag in {"em", "i"}:
            self._emit("*")
        elif tag == "ul":
            self.list_stack.append(("ul", 0))
            self._emit("\n")
        elif tag == "ol":
            self.list_stack.append(("ol", 0))
            self._emit("\n")
        elif tag == "li":
            indent = "  " * max(len(self.list_stack) - 1, 0)
            if self.list_stack:
                kind, count = self.list_stack[-1]
                count += 1
                self.list_stack[-1] = (kind, count)
                prefix = f"{count}. " if kind == "ol" else "- "
            else:
                prefix = "- "
            self._emit(f"\n{indent}{prefix}")
        elif tag == "a":
            href = self._resolve_url(attr_map.get("href", ""))
            self.link_stack.append((href, []))
        elif tag == "img":
            alt = re.sub(r"\s+", " ", attr_map.get("alt", "")).strip()
            src = self._resolve_url(attr_map.get("src", ""))
            if alt and src:
                self._emit(f"![{alt}]({src})")
            elif alt:
                self._emit(alt)
        elif tag == "table":
            self.in_table = True
            self.table_rows = []
        elif tag == "tr" and self.in_table:
            self.current_row = []
        elif tag in {"th", "td"} and self.current_row is not None:
            self.current_cell = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self.drop_depth > 0:
            if tag in self.drop_tags:
                self.drop_depth -= 1
            return

        if tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "section", "article", "main", "header"}:
            self._emit("\n\n")
        elif tag == "blockquote":
            self.in_blockquote = False
            self._emit("\n\n")
        elif tag == "pre":
            self.in_pre = False
            self._emit("\n```\n\n")
        elif tag == "code" and not self.in_pre and self.in_code:
            self.in_code = False
            self._emit("`")
        elif tag in {"strong", "b"}:
            self._emit("**")
        elif tag in {"em", "i"}:
            self._emit("*")
        elif tag in {"ul", "ol"}:
            if self.list_stack:
                self.list_stack.pop()
            self._emit("\n\n")
        elif tag == "a" and self.link_stack:
            href, text_parts = self.link_stack.pop()
            label = re.sub(r"\s+", " ", "".join(text_parts)).strip()
            if label and href:
                self._emit(f"[{label}]({href})")
            elif label:
                self._emit(label)
        elif tag in {"th", "td"} and self.current_row is not None and self.current_cell is not None:
            cell_text = re.sub(r"\s+", " ", "".join(self.current_cell)).strip().replace("|", "\\|")
            self.current_row.append(cell_text)
            self.current_cell = None
        elif tag == "tr" and self.in_table and self.current_row is not None:
            if any(cell for cell in self.current_row):
                self.table_rows.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.in_table:
            self.in_table = False
            if self.table_rows:
                width = max(len(r) for r in self.table_rows)
                padded = [r + [""] * (width - len(r)) for r in self.table_rows]
                lines = [
                    "| " + " | ".join(padded[0]) + " |",
                    "| " + " | ".join(["---"] * width) + " |",
                ]
                for row in padded[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                self._emit("\n\n" + "\n".join(lines) + "\n\n")
            self.table_rows = []

    def handle_data(self, data: str) -> None:
        if self.drop_depth > 0:
            return
        if self.in_pre:
            self._emit(data)
            return
        collapsed = re.sub(r"[ \t\r\n]+", " ", data)
        if collapsed == " " and (not self.parts or self.parts[-1].endswith((" ", "\n"))):
            return
        self._emit(collapsed)

    def get_markdown(self) -> str:
        raw = "".join(self.parts)
        lines = [line.rstrip() for line in raw.splitlines()]
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
        return cleaned


def convert_with_stdlib(raw_html: str, *, base_url: str = "", keep_chrome: bool = False) -> str:
    """Convert HTML string to clean Markdown using Python's stdlib HTMLParser."""
    parser = _HTMLToMarkdownParser(base_url=base_url, keep_chrome=keep_chrome)
    parser.feed(raw_html)
    parser.close()
    return parser.get_markdown()


def _run_cli(
    cmd: list[str],
    *,
    raw_html: str,
    use_tempfile: bool = False,
    timeout: int = 20,
) -> str | None:
    """Run an external CLI converter via stdin or a temporary .html file."""
    try:
        if use_tempfile:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".html", encoding="utf-8") as tmp:
                tmp.write(raw_html)
                tmp.flush()
                proc = subprocess.run(
                    [*cmd, tmp.name],
                    text=True,
                    capture_output=True,
                    timeout=timeout,
                )
        else:
            proc = subprocess.run(
                cmd,
                input=raw_html,
                text=True,
                capture_output=True,
                timeout=timeout,
            )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def _build_external_command(engine: str, *, allow_runners: bool = False) -> tuple[list[str], bool] | None:
    """Resolve an external converter command (direct PATH binary first, optional uvx/npx runner)."""
    if engine == "trafilatura":
        if binary := shutil.which("trafilatura"):
            return [binary, "--output-format", "markdown"], False
        if allow_runners and (uvx := shutil.which("uvx")):
            return [uvx, "--quiet", "trafilatura", "--output-format", "markdown"], False
        return None

    if engine == "markitdown":
        if binary := shutil.which("markitdown"):
            return [binary], True
        if allow_runners and (uvx := shutil.which("uvx")):
            return [uvx, "--quiet", "markitdown"], True
        return None

    if engine == "defuddle":
        if binary := shutil.which("defuddle"):
            return [binary, "parse", "--md"], True
        if allow_runners and (npx := shutil.which("npx")):
            return [npx, "-y", "defuddle", "parse", "--md"], True
        return None

    if engine == "pandoc":
        if binary := shutil.which("pandoc"):
            return [binary, "-f", "html", "-t", "gfm", "--wrap=none"], False
        return None

    return None


def convert_with_external(engine: str, raw_html: str, *, allow_runners: bool = False) -> str | None:
    """Invoke a ready-made CLI converter (PATH binary or optional uvx/npx runner)."""
    spec = _build_external_command(engine, allow_runners=allow_runners)
    if not spec:
        return None
    cmd, use_tempfile = spec
    if engine == "defuddle":
        # defuddle expects: defuddle parse <file> --md
        with tempfile.NamedTemporaryFile(mode="w", suffix=".html", encoding="utf-8") as tmp:
            tmp.write(raw_html)
            tmp.flush()
            prefix = cmd[:-1]  # strip trailing "--md"
            return _run_cli([*prefix, tmp.name, "--md"], raw_html="", use_tempfile=False)
    return _run_cli(cmd, raw_html=raw_html, use_tempfile=use_tempfile)


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _is_feed_xml(raw_text: str) -> bool:
    head = raw_text.lstrip()[:600].lower()
    return head.startswith(("<?xml", "<rss", "<feed")) and ("<rss" in head or "<feed" in head)


def convert_feed_xml(raw_xml: str, *, base_url: str = "") -> str | None:
    """Convert RSS/Atom XML feeds into compact Markdown entries."""
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return None

    root_tag = _local_tag(root.tag)
    if root_tag not in {"rss", "feed", "rdf"}:
        return None

    lines: list[str] = []
    if root_tag == "feed":
        feed_title = ""
        for child in root:
            if _local_tag(child.tag) == "title" and child.text:
                feed_title = child.text.strip()
                break
        if feed_title:
            lines.append(f"# {feed_title}")
            lines.append("")
        for entry in root:
            if _local_tag(entry.tag) != "entry":
                continue
            title = ""
            link = ""
            date = ""
            summary = ""
            for child in entry:
                lt = _local_tag(child.tag)
                if lt == "title" and child.text:
                    title = child.text.strip()
                elif lt == "link":
                    href = (child.attrib.get("href") or child.text or "").strip()
                    if href and (not link or child.attrib.get("rel", "alternate") == "alternate"):
                        link = urljoin(base_url, href) if base_url else href
                elif lt in {"updated", "published"} and child.text and not date:
                    date = child.text.strip()
                elif lt in {"summary", "content"} and child.text and not summary:
                    summary = re.sub(r"\s+", " ", TAG_STRIP_RE.sub(" ", html.unescape(child.text))).strip()
            label = f"[{title or link}]({link})" if link else (title or "(untitled)")
            meta = f" — `{date}`" if date else ""
            snippet = f": {summary[:240]}" if summary else ""
            lines.append(f"- {label}{meta}{snippet}")
    else:
        channel = next((c for c in root if _local_tag(c.tag) == "channel"), root)
        feed_title = ""
        for child in channel:
            if _local_tag(child.tag) == "title" and child.text:
                feed_title = child.text.strip()
                break
        if feed_title:
            lines.append(f"# {feed_title}")
            lines.append("")
        for item in channel:
            if _local_tag(item.tag) != "item":
                continue
            title = ""
            link = ""
            date = ""
            summary = ""
            for child in item:
                lt = _local_tag(child.tag)
                if lt == "title" and child.text:
                    title = child.text.strip()
                elif lt == "link" and child.text:
                    raw_link = child.text.strip()
                    link = urljoin(base_url, raw_link) if base_url else raw_link
                elif lt in {"pubdate", "date"} and child.text and not date:
                    date = child.text.strip()
                elif lt in {"description", "encoded"} and child.text and not summary:
                    summary = re.sub(r"\s+", " ", TAG_STRIP_RE.sub(" ", html.unescape(child.text))).strip()
            label = f"[{title or link}]({link})" if link else (title or "(untitled)")
            meta = f" — `{date}`" if date else ""
            snippet = f": {summary[:240]}" if summary else ""
            lines.append(f"- {label}{meta}{snippet}")

    out = "\n".join(lines).strip()
    return out if out else None


def convert_html(
    raw_html: str,
    *,
    engine: str = "auto",
    base_url: str = "",
    keep_chrome: bool = False,
    include_json_ld: bool = False,
    allow_runners: bool = False,
    max_chars: int = 0,
) -> tuple[str, list[str], str]:
    """Convert HTML (or RSS/Atom XML) to Markdown and return (markdown, diagnostic_hints, engine_used)."""
    if _is_feed_xml(raw_html):
        feed_md = convert_feed_xml(raw_html, base_url=base_url)
        if feed_md:
            if max_chars > 0 and len(feed_md) > max_chars:
                feed_md = feed_md[:max_chars].rstrip() + "\n\n...[truncated]"
            return feed_md + "\n", [], "feed_xml"

    hints = inspect_raw_html(raw_html)
    json_ld_blocks = extract_json_ld(raw_html) if include_json_ld else []

    markdown = ""
    engine_used = "stdlib"

    if engine == "auto":
        for candidate in ("trafilatura", "markitdown", "defuddle"):
            output = convert_with_external(candidate, raw_html, allow_runners=allow_runners)
            if output:
                markdown = output
                engine_used = candidate
                break
        if not markdown:
            markdown = convert_with_stdlib(raw_html, base_url=base_url, keep_chrome=keep_chrome)
    elif engine == "stdlib":
        markdown = convert_with_stdlib(raw_html, base_url=base_url, keep_chrome=keep_chrome)
    else:
        output = convert_with_external(engine, raw_html, allow_runners=allow_runners)
        if output is None:
            raise RuntimeError(f"Requested converter engine '{engine}' is unavailable or returned empty output.")
        markdown = output
        engine_used = engine

    sections: list[str] = []
    if json_ld_blocks:
        joined = "\n\n".join(f"```json\n{block}\n```" for block in json_ld_blocks)
        sections.append(f"## Embedded JSON-LD\n\n{joined}")
    if markdown:
        sections.append(markdown)

    result = "\n\n".join(sections).strip()
    if max_chars > 0 and len(result) > max_chars:
        result = result[:max_chars].rstrip() + "\n\n...[truncated]"

    return (result + "\n" if result else ""), hints, engine_used


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert HTML from stdin or a file into clean Markdown for HTTP harvesters."
    )
    parser.add_argument("input", nargs="?", default="-", help="HTML file path or '-' for stdin")
    parser.add_argument("--base-url", default="", help="Base URL for resolving relative links")
    parser.add_argument(
        "--engine",
        choices=("auto", "stdlib", "trafilatura", "markitdown", "defuddle", "pandoc"),
        default="auto",
        help="Conversion engine (default: auto -> local trafilatura/markitdown/defuddle, else stdlib fallback)",
    )
    parser.add_argument(
        "--allow-runners",
        action="store_true",
        help="Allow uvx/npx on-demand runner dispatch when direct PATH binaries are absent",
    )
    parser.add_argument(
        "--keep-chrome",
        action="store_true",
        help="Keep <nav> and <footer> elements in stdlib mode",
    )
    parser.add_argument(
        "--json-ld",
        action="store_true",
        help="Extract <script type='application/ld+json'> blocks before stripping scripts",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=0,
        help="Optional output character cap (0 = unlimited)",
    )
    args = parser.parse_args()

    if args.input == "-":
        raw_html = sys.stdin.read()
    else:
        raw_html = Path(args.input).read_text(encoding="utf-8", errors="replace")

    try:
        markdown, hints, _ = convert_html(
            raw_html,
            engine=args.engine,
            base_url=args.base_url,
            keep_chrome=args.keep_chrome,
            include_json_ld=args.json_ld,
            allow_runners=args.allow_runners,
            max_chars=args.max_chars,
        )
    except RuntimeError as exc:
        print(f"[html_to_md] error: {exc}", file=sys.stderr)
        return 1

    for hint in hints:
        print(f"[html_to_md] hint: {hint}", file=sys.stderr)

    sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
