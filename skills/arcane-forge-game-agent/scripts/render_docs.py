#!/usr/bin/env python3
"""Render existing Markdown to safe, standalone dark HTML; invoked by the agent."""
from __future__ import annotations

import argparse
import html
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

DARK_CSS = """
:root{color-scheme:dark;font-family:Inter,system-ui,sans-serif;background:#0b1020;color:#e8edff}
body{margin:0;line-height:1.65}main{max-width:1000px;margin:32px auto;padding:32px;background:#131c30;border:1px solid #2b3954;border-radius:16px}
h1,h2,h3{line-height:1.25}h2{margin-top:2em;border-top:1px solid #2b3954;padding-top:1em}a{color:#94c7ff}
pre{overflow:auto;padding:16px;background:#090e1b;border-radius:8px}code{background:#090e1b;color:#bbd6f8;padding:.1em .3em}pre code{padding:0}p,li{overflow-wrap:anywhere}
table{display:block;overflow:auto;border-collapse:collapse}th,td{border:1px solid #354561;padding:10px;text-align:left}th{background:#1b2b44}
img,video{max-width:100%}blockquote{border-left:3px solid #70aaf0;margin-left:0;padding-left:18px;color:#bdcce4}
@media(max-width:700px){main{margin:0;padding:20px;border-radius:0}}
"""


def markdown_to_html(text: str, title: str) -> str:
    try:
        import markdown
    except ImportError:
        # Keep the core AF CLI stdlib-only; video dependencies enable rich formatting.
        body = '<pre style="white-space:pre-wrap">' + html.escape(text) + '</pre>'
    else:
        engine = markdown.Markdown(extensions=["fenced_code", "tables", "toc", "sane_lists"])
        # Source quotes must not execute as HTML in local reports.
        engine.preprocessors.deregister("html_block")
        engine.inlinePatterns.deregister("html")
        body = engine.convert(text)
    def safe_link(match):
        value = html.unescape(match[2])
        if re.match(r'\s*(javascript|vbscript|data):', value, re.I):
            return f'{match[1]}="#"'
        parts = urlsplit(value)
        if match[1] == "href" and not parts.scheme and not parts.netloc and parts.path.endswith(".md"):
            value = urlunsplit(parts._replace(path=parts.path[:-3] + ".html"))
            return f'href="{html.escape(value, quote=True)}"'
        return match[0]
    body = re.sub(r'(href|src)="([^"]*)"', safe_link, body)
    return (f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; img-src https: http: file:; media-src https: http: file:">'
            f'<title>{html.escape(title)}</title><style>{DARK_CSS}</style></head><body><main>{body}</main></body></html>\n')


def render_existing(path: Path) -> Path:
    if path.suffix.lower() != ".md":
        raise ValueError("Only Markdown documents can be rendered")
    text = path.read_text(encoding="utf-8")
    title = next((line[2:] for line in text.splitlines() if line.startswith("# ")), path.stem)
    output = path.with_suffix(".html")
    # Render authored source faithfully; provider-artifact redaction would also
    # destroy documentation placeholders such as Authorization: Bearer <token>.
    output.write_text(markdown_to_html(text, title), encoding="utf-8")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.paths:
        print(render_existing(path.resolve()))


if __name__ == "__main__":
    main()
