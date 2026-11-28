"""HTML rendering and source-level splitting for MAX messages.

Split fenced code before adding Markdown fences or HTML tags to each message.
Budget the serialized text, including tags and entities, for the MAX API.
"""

from __future__ import annotations

import html
import re
from typing import Callable, Iterable, Iterator

MAX_TEXT_LENGTH = 4000
_FENCE_RE = re.compile(r"^\s*(`{3,})([^`]*)$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.S)
_ITALIC_RE = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", re.S)
_CODE_RE = re.compile(r"`([^`\n]+)`")
_CODE_MARKUP_ESCAPES = str.maketrans({"*": "&#42;", "[": "&#91;"})
_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_BULLET_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
_MEDIA_REF_RE = re.compile(r"^MEDIA:\S+", re.M)


def _render_inline(line: str) -> str:
    text = html.escape(line, quote=False)
    text = _CODE_RE.sub(lambda m: f"<code>{m.group(1).translate(_CODE_MARKUP_ESCAPES)}</code>", text)
    text = _LINK_RE.sub(
        lambda m: f'<a href="{html.escape(html.unescape(m.group(2)), quote=True)}">{m.group(1)}</a>', text
    )
    text = _BOLD_RE.sub(lambda m: f"<b>{m.group(1)}</b>", text)
    text = _ITALIC_RE.sub(lambda m: f"<i>{m.group(1)}</i>", text)
    return text


def _render_line(line: str) -> str:
    if heading := _HEADING_RE.match(line):
        return f"<b>{_render_inline(heading.group(2).strip())}</b>"
    if bullet := _BULLET_RE.match(line):
        return f"• {_render_inline(bullet.group(1))}"
    if numbered := _NUMBERED_RE.match(line):
        return f"{numbered.group(1)}. {_render_inline(numbered.group(2))}"
    return _render_inline(line)


def _blocks(content: str, as_html: bool) -> Iterator[tuple[str, list[str], str]]:
    """Yield a block's opening, body lines and closing; prose has no wrapper."""
    opening = closing = fence = ""
    lines: list[str] = []
    for line in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        marker = _FENCE_RE.match(line)
        if marker and not fence:
            if lines:
                yield "", lines, ""
                lines = []
            fence, language = marker.groups()
            language = language.strip()
            if as_html:
                attr = f' class="language-{html.escape(language)}"' if language else ""
                opening, closing = f"<pre><code{attr}>", "</code></pre>"
            else:
                opening, closing = line, fence
        elif marker and len(marker[1]) >= len(fence) and not marker[2].strip():
            yield opening, lines, closing
            opening = closing = fence = ""
            lines = []
        else:
            lines.append(line)
    if lines or fence:
        yield opening, lines, closing


def _line_renderer(as_html: bool, in_code: bool) -> Callable[[str], str]:
    if not as_html:
        return str
    if in_code:
        return _escape_code
    return _render_line


def _escape_code(text: str) -> str:
    return html.escape(text, quote=False)


def _wrap(opening: str, body: str, closing: str) -> str:
    if not opening:
        return body
    return f"{opening}\n{body}\n{closing}" if body else f"{opening}\n{closing}"


def render_html(content: str) -> str:
    """Render Markdown as the HTML subset MAX understands."""
    return "\n".join(
        _wrap(opening, "\n".join(map(_line_renderer(True, bool(opening)), lines)), closing)
        for opening, lines, closing in _blocks(content or "", True)
    )


def _split_body(lines: list[str], render: Callable[[str], str], limit: int) -> Iterator[str]:
    """Prefer line breaks and re-render long line fragments before adding markup."""
    current = ""
    for index, line in enumerate(lines):
        newline = "\n" if index < len(lines) - 1 else ""
        rendered = render(line) + newline
        if len(current) + len(rendered) <= limit:
            current += rendered
            continue
        if current:
            yield current
            current = ""
        # A single line can exceed the budget after HTML escaping. Cut the
        # source and render each piece, so no tag or entity is sliced in half.
        while len(rendered) > limit and line:
            low, high = 1, min(len(line), limit)
            while low < high:
                mid = (low + high + 1) // 2
                if len(render(line[:mid])) <= limit:
                    low = mid
                else:
                    high = mid - 1
            yield render(line[:low])
            line = line[low:]
            rendered = render(line) + newline
        current = rendered
    if current or not lines:
        yield current


def _split_blocks(text: str, limit: int, *, as_html: bool) -> list[str]:
    chunks: list[str] = []
    for opening, lines, closing in _blocks(text, as_html):
        budget = limit - len(opening) - len(closing) - (2 if opening else 0)
        if budget < 5 and opening:
            # The language label is optional. Leave space for a code point
            # escaped as an entity, even with a pathological opening fence.
            opening, closing = ("<pre><code>", "</code></pre>") if as_html else ("```", "```")
            budget = limit - len(opening) - len(closing) - 2
        if budget < (5 if as_html else 1):
            raise ValueError("message limit is too small for MAX formatting")
        render = _line_renderer(as_html, bool(opening))
        for index, piece in enumerate(_split_body(lines, render, budget)):
            chunk = _wrap(opening, piece, closing)
            if not chunk.strip():
                continue
            # Keep prose and a short code block together when they fit. The
            # block separator is supplied here; each long fence stands alone.
            if chunks and index == 0:
                combined = f"{chunks[-1]}\n{chunk}"
                if len(combined) <= limit:
                    chunks[-1] = combined
                    continue
            chunks.append(chunk)
    return chunks


def split_source(content: str, limit: int) -> list[str]:
    """Chunk source text without cutting through an open code fence."""
    text = content or ""
    if len(text) <= limit or limit <= 0:
        return [text]
    return _split_blocks(text, limit, as_html=False) or [""]


def render_chunks(content: str, fmt: str, limit: int = MAX_TEXT_LENGTH) -> list[str]:
    """Return chunks that respect ``limit`` in the rendered representation."""
    text = _MEDIA_REF_RE.sub("", content or "").strip()
    if not text:
        return []
    fmt = (fmt or "html").lower()
    if fmt in {"plain", "markdown"}:
        return split_source(text, limit)
    rendered = render_html(text)
    return [rendered] if len(rendered) <= limit else _split_blocks(text, limit, as_html=True)


def iter_media_refs(content: str) -> Iterable[str]:
    """Absolute paths named by ``MEDIA:/path`` markers (agent media contract)."""
    for match in re.finditer(r"(?m)^MEDIA:(\S+)\s*$", content or ""):
        yield match.group(1)
