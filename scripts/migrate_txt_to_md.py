#!/usr/bin/env python3
"""
Migrate legacy Rich Text (.txt) notes in GNU Mau storage to clean UTF-8 Markdown (.md).

Pure Python standard library. Defaults to --dry-run. With --apply:
1. Backs up every .txt file into a sibling storage_txt_backup_<YYYYMMDD_HHMMSS>/ folder
   preserving relative paths with shutil.copy2.
2. Verifies SHA-256 checksum between source and backup before touching originals.
3. Converts Qt Rich Text HTML (merging consecutive <pre> blocks) or plain text to .md,
   resolving filename collisions cleanly (<stem>_migrated.md).
4. Validates UTF-8 readability and absence of HTML tag remnants outside code blocks
   before removing the source .txt file.
5. Writes migration_report.json inside the backup directory.
"""
import argparse
import hashlib
import html
import json
import os
import re
import shutil
from datetime import datetime
from html.parser import HTMLParser


_RE_QT_HTML = re.compile(r"<(?:!doctype\s+html|html|head|body|p|h[1-6]|pre|ul|ol)\b", re.IGNORECASE)
_RE_HTML_REMNANT = re.compile(
    r"</?(?:!doctype|html|head|body|meta|style|p|h[1-6]|ul|ol|li|pre|span|div)\b[^>]*>",
    re.IGNORECASE,
)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _strip_code_spans_for_validation(md_text: str) -> str:
    cleaned = re.sub(r"```[\s\S]*?```", "", md_text)
    cleaned = re.sub(r"`[^`\n]*`", "", cleaned)
    return cleaned


def has_html_remnants(md_text: str) -> bool:
    stripped = _strip_code_spans_for_validation(md_text)
    return bool(_RE_HTML_REMNANT.search(stripped))


class QtHtmlToMarkdownParser(HTMLParser):
    """Converts Qt QTextEdit HTML into clean Markdown, merging consecutive <pre> blocks."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self._skip_depth = 0
        self._in_body = False
        self._has_body = False
        self._blocks: list[tuple[str, str]] = []  # [("pre", line), ("text", chunk), ...]
        self._tag_stack: list[str] = []
        self._span_stack: list[dict] = []
        self._list_stack: list[tuple[str, int]] = []  # [("ul"|"ol", counter)]
        self._link_stack: list[tuple[str, list[str]]] = []
        self._in_pre = False
        self._pre_buf: list[str] = []
        self._cur_buf: list[str] = []
        self._heading_level = 0
        self._blockquote_depth = 0

    def _emit_text_chunk(self, text: str):
        if self._span_stack:
            self._span_stack[-1]["buf"].append(text)
        elif self._link_stack:
            self._link_stack[-1][1].append(text)
        else:
            self._cur_buf.append(text)

    def _flush_cur_block(self):
        raw = "".join(self._cur_buf)
        self._cur_buf.clear()
        if raw:
            self._blocks.append(("text", raw))

    @staticmethod
    def _parse_style(attrs: list[tuple[str, str | None]]) -> str:
        for k, v in attrs:
            if k.lower() == "style" and v:
                return v.lower()
        return ""

    @staticmethod
    def _get_attr(attrs: list[tuple[str, str | None]], name: str) -> str:
        for k, v in attrs:
            if k.lower() == name.lower() and v is not None:
                return v
        return ""

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("head", "style", "script", "title"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "html":
            return
        if t == "body":
            self._in_body = True
            self._has_body = True
            return

        self._tag_stack.append(t)

        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush_cur_block()
            self._heading_level = int(t[1])
            self._cur_buf.append(f"{'#' * self._heading_level} ")
        elif t == "p":
            self._flush_cur_block()
            if self._blockquote_depth > 0:
                self._cur_buf.append("> " * self._blockquote_depth)
        elif t == "blockquote":
            self._flush_cur_block()
            self._blockquote_depth += 1
        elif t == "ul":
            self._flush_cur_block()
            self._list_stack.append(("ul", 0))
        elif t == "ol":
            self._flush_cur_block()
            self._list_stack.append(("ol", 0))
        elif t == "li":
            self._flush_cur_block()
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack:
                ltype, cnt = self._list_stack[-1]
                cnt += 1
                self._list_stack[-1] = (ltype, cnt)
                cls = self._get_attr(attrs, "class").lower()
                if "unchecked" in cls:
                    prefix = f"{indent}- [ ] "
                elif "checked" in cls:
                    prefix = f"{indent}- [x] "
                elif ltype == "ol":
                    prefix = f"{indent}{cnt}. "
                else:
                    prefix = f"{indent}- "
            else:
                prefix = "- "
            self._cur_buf.append(prefix)
        elif t == "pre":
            self._flush_cur_block()
            self._in_pre = True
            self._pre_buf.clear()
        elif t == "br":
            if self._in_pre:
                self._pre_buf.append("\n")
            else:
                self._emit_text_chunk("\n")
        elif t == "hr":
            self._flush_cur_block()
            self._blocks.append(("text", "\n---\n"))
        elif t in ("b", "strong"):
            self._emit_text_chunk("**")
        elif t in ("i", "em"):
            self._emit_text_chunk("*")
        elif t == "code" and not self._in_pre:
            self._emit_text_chunk("`")
        elif t == "a":
            href = self._get_attr(attrs, "href").strip()
            self._link_stack.append((href, []))
        elif t == "span":
            style = self._parse_style(attrs)
            compact = style.replace(" ", "")
            is_bold = (
                not self._in_pre
                and not self._heading_level
                and ("font-weight:700" in compact or "font-weight:bold" in compact)
            )
            is_italic = (
                not self._in_pre
                and "font-style:italic" in compact
            )
            is_code = (
                not self._in_pre
                and not self._heading_level
                and ("courier" in style or "consolas" in style or "monospace" in style)
            )
            info = {"bold": is_bold, "italic": is_italic, "code": is_code, "buf": []}
            self._span_stack.append(info)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("head", "style", "script", "title"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == "html":
            return
        if t == "body":
            self._flush_cur_block()
            self._in_body = False
            return

        if self._tag_stack and self._tag_stack[-1] == t:
            self._tag_stack.pop()

        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush_cur_block()
            self._heading_level = 0
            self._blocks.append(("sep", ""))
        elif t == "p":
            raw = "".join(self._cur_buf)
            self._cur_buf.clear()
            if raw.strip():
                self._blocks.append(("text", raw))
                self._blocks.append(("sep", ""))
            else:
                self._blocks.append(("blank_p", ""))
        elif t == "blockquote":
            self._flush_cur_block()
            self._blockquote_depth = max(0, self._blockquote_depth - 1)
            self._blocks.append(("sep", ""))
        elif t in ("ul", "ol"):
            self._flush_cur_block()
            if self._list_stack:
                self._list_stack.pop()
            self._blocks.append(("sep", ""))
        elif t == "li":
            self._flush_cur_block()
            self._blocks.append(("newline", ""))
        elif t == "pre":
            self._in_pre = False
            pre_line = "".join(self._pre_buf).rstrip("\n")
            self._pre_buf.clear()
            self._blocks.append(("pre", pre_line))
        elif t in ("b", "strong"):
            self._emit_text_chunk("**")
        elif t in ("i", "em"):
            self._emit_text_chunk("*")
        elif t == "code" and not self._in_pre:
            self._emit_text_chunk("`")
        elif t == "a":
            if self._link_stack:
                href, text_parts = self._link_stack.pop()
                label = "".join(text_parts).strip() or href
                if href:
                    self._emit_text_chunk(f"[{label}]({href})")
                else:
                    self._emit_text_chunk(label)
        elif t == "span":
            if self._span_stack:
                info = self._span_stack.pop()
                span_text = "".join(info["buf"])
                if not span_text.strip():
                    self._emit_text_chunk(span_text)
                    return
                wrapped = span_text
                if info["code"]:
                    wrapped = f"`{wrapped}`"
                if info["italic"]:
                    wrapped = f"*{wrapped}*"
                if info["bold"]:
                    wrapped = f"**{wrapped}**"
                self._emit_text_chunk(wrapped)

    def handle_data(self, data):
        if self._skip_depth > 0:
            return
        if self._has_body and not self._in_body:
            return
        clean_data = data.replace("\u00a0", " ")
        if self._in_pre:
            self._pre_buf.append(clean_data)
            return
        # Ignore whitespace-only formatting newlines between block tags outside paragraphs/pre
        if not self._cur_buf and not self._tag_stack and not clean_data.strip():
            return
        self._emit_text_chunk(clean_data)

    def handle_entityref(self, name):
        ch = html.unescape(f"&{name};")
        self.handle_data(ch)

    def handle_charref(self, name):
        ch = html.unescape(f"&#{name};")
        self.handle_data(ch)

    def get_markdown(self) -> str:
        self._flush_cur_block()

        # Merge consecutive ('pre', ...) blocks into a single fenced code block
        out_parts: list[str] = []
        i = 0
        blocks = self._blocks
        while i < len(blocks):
            kind, val = blocks[i]
            if kind == "pre":
                pre_lines = [val]
                j = i + 1
                while j < len(blocks):
                    nk, nv = blocks[j]
                    if nk == "pre":
                        pre_lines.append(nv)
                        j += 1
                    elif nk in ("sep", "newline", "blank_p") or (nk == "text" and not nv.strip()):
                        # Look ahead: merge consecutive <pre> blocks separated by blank lines
                        k = j + 1
                        while k < len(blocks) and (
                            blocks[k][0] in ("sep", "newline", "blank_p")
                            or (blocks[k][0] == "text" and not blocks[k][1].strip())
                        ):
                            k += 1
                        if k < len(blocks) and blocks[k][0] == "pre":
                            has_blank_p = any(
                                blocks[m][0] == "blank_p"
                                for m in range(j, k)
                            )
                            if has_blank_p and pre_lines and pre_lines[-1] != "":
                                pre_lines.append("")
                            j = k
                            continue
                        break
                    else:
                        break
                fenced = "\n```\n" + "\n".join(pre_lines) + "\n```\n"
                out_parts.append(fenced)
                i = j
                continue
            elif kind == "text":
                out_parts.append(val)
            elif kind in ("sep", "blank_p"):
                out_parts.append("\n\n")
            elif kind == "newline":
                out_parts.append("\n")
            i += 1

        raw_md = "".join(out_parts)
        return normalize_plain_text(raw_md)


def normalize_plain_text(text: str) -> str:
    """Normalize line endings and excessive blank lines while preserving code blocks."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    out_lines: list[str] = []
    in_fence = False
    blank_streak = 0

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            blank_streak = 0
            out_lines.append(line.rstrip())
            continue

        if in_fence:
            out_lines.append(line.rstrip())
            continue

        cleaned = line.rstrip()
        if not cleaned:
            blank_streak += 1
            if blank_streak <= 1 and out_lines:
                out_lines.append("")
        else:
            blank_streak = 0
            out_lines.append(cleaned)

    while out_lines and not out_lines[-1]:
        out_lines.pop()

    return ("\n".join(out_lines) + "\n") if out_lines else ""


def convert_txt_to_markdown(raw_text: str) -> tuple[str, str]:
    """Convert raw .txt content (Qt HTML or plain text) to (markdown_text, source_kind)."""
    if _RE_QT_HTML.search(raw_text):
        parser = QtHtmlToMarkdownParser()
        parser.feed(raw_text)
        parser.close()
        md = parser.get_markdown()
        return md, "qt_html"
    return normalize_plain_text(raw_text), "plain_text"


def _resolve_non_colliding_md_path(directory: str, txt_filename: str, reserved: set[str]) -> str:
    stem = os.path.splitext(txt_filename)[0]
    candidate = f"{stem}.md"
    cand_path = os.path.join(directory, candidate)
    if not os.path.exists(cand_path) and cand_path not in reserved:
        return cand_path

    candidate = f"{stem}_migrated.md"
    cand_path = os.path.join(directory, candidate)
    if not os.path.exists(cand_path) and cand_path not in reserved:
        return cand_path

    idx = 2
    while True:
        candidate = f"{stem}_migrated_{idx}.md"
        cand_path = os.path.join(directory, candidate)
        if not os.path.exists(cand_path) and cand_path not in reserved:
            return cand_path
        idx += 1


def discover_txt_files(storage_dir: str) -> list[str]:
    found: list[str] = []
    for root, _dirs, files in os.walk(storage_dir):
        for fname in sorted(files):
            if fname.lower().endswith(".txt"):
                found.append(os.path.join(root, fname))
    return sorted(found)


def migrate_storage(storage_dir: str, *, apply: bool = False) -> dict:
    abs_storage = os.path.abspath(os.path.expanduser(storage_dir))
    if not os.path.isdir(abs_storage):
        raise FileNotFoundError(f"Storage directory not found: {abs_storage}")

    txt_files = discover_txt_files(abs_storage)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = os.path.join(
        os.path.dirname(abs_storage), f"storage_txt_backup_{timestamp}"
    )

    reserved_targets: set[str] = set()
    entries: list[dict] = []

    if apply and txt_files:
        os.makedirs(backup_dir, exist_ok=True)

    for src_path in txt_files:
        rel_path = os.path.relpath(src_path, abs_storage)
        parent_dir = os.path.dirname(src_path)
        fname = os.path.basename(src_path)

        with open(src_path, "r", encoding="utf-8", errors="replace") as fh:
            raw_content = fh.read()

        md_content, source_kind = convert_txt_to_markdown(raw_content)
        if has_html_remnants(md_content):
            raise ValueError(f"HTML remnants detected in converted output for {src_path}")

        target_path = _resolve_non_colliding_md_path(parent_dir, fname, reserved_targets)
        reserved_targets.add(target_path)

        record = {
            "source": src_path,
            "relative_path": rel_path,
            "target": target_path,
            "source_kind": source_kind,
            "source_bytes": os.path.getsize(src_path),
            "target_bytes": len(md_content.encode("utf-8")),
            "collision_renamed": os.path.basename(target_path) != f"{os.path.splitext(fname)[0]}.md",
        }

        if apply:
            backup_path = os.path.join(backup_dir, rel_path)
            os.makedirs(os.path.dirname(backup_path), exist_ok=True)
            shutil.copy2(src_path, backup_path)

            src_hash = _sha256_file(src_path)
            bak_hash = _sha256_file(backup_path)
            if src_hash != bak_hash:
                raise RuntimeError(f"Backup SHA-256 mismatch for {src_path}")

            with open(target_path, "w", encoding="utf-8") as fh:
                fh.write(md_content)

            # Verify written UTF-8 target before removing source .txt
            with open(target_path, "r", encoding="utf-8") as fh:
                written_back = fh.read()
            if written_back != md_content or has_html_remnants(written_back):
                raise RuntimeError(f"Verification failed for {target_path}")

            os.remove(src_path)
            record["backup_path"] = backup_path
            record["sha256"] = src_hash

        entries.append(record)

    report = {
        "mode": "apply" if apply else "dry_run",
        "storage_dir": abs_storage,
        "backup_dir": backup_dir if (apply and txt_files) else None,
        "txt_found": len(txt_files),
        "migrated_count": len(entries),
        "remaining_txt": len(discover_txt_files(abs_storage)) if apply else len(txt_files),
        "entries": entries,
    }

    if apply and txt_files:
        report_path = os.path.join(backup_dir, "migration_report.json")
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        report["report_path"] = report_path

    return report


def main():
    parser = argparse.ArgumentParser(
        description="Migrate legacy .txt Rich Text notes in GNU Mau storage to .md."
    )
    parser.add_argument(
        "storage_dir",
        nargs="?",
        default=None,
        help="Path to GNU Mau storage directory.",
    )
    parser.add_argument(
        "--storage-dir",
        dest="storage_dir_flag",
        default=None,
        help="Path to GNU Mau storage directory.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Preview migration without modifying files (default).",
    )
    mode_group.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help="Create verified backups, write .md files, and remove migrated .txt files.",
    )
    args = parser.parse_args()

    target_dir = args.storage_dir_flag or args.storage_dir
    if not target_dir:
        parser.error("You must specify a storage directory.")

    report = migrate_storage(target_dir, apply=bool(args.apply))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
