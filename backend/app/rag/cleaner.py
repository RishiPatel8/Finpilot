"""
Text Cleaning and Normalization Pipeline for FinPilot Statutory RAG.

Performs:
1. Header and footer removal (page numbers, stamps, disclaimers).
2. Line-wrap unbreaking (restoring sentences broken across hard wraps).
3. Whitespace normalization (excessive spaces, tabs, empty lines).
4. Prompt-injection defense and script-tag stripping.
"""

import re
from typing import Optional


def clean_statutory_text(raw_text: str) -> str:
    """
    Cleans raw statutory document text:
    - Removes running headers/footers and page markings
    - Unwraps mid-sentence line wraps
    - Normalizes paragraph spacing
    - Strips malicious prompt injections and script tags
    """
    if not raw_text:
        return ""

    text = raw_text

    # 1. Remove script tags and HTML
    text = re.sub(r"(?i)<script.*?>.*?</script>", "", text)
    text = re.sub(r"<[^>]+>", " ", text)

    # 2. Neutralize prompt injections
    text = re.sub(r"(?i)\bignore\s+(all\s+)?(previous|prior)\s+instructions\b", "[redacted instruction]", text)
    text = re.sub(r"(?i)\bsystem\s+prompt\b", "[redacted prompt]", text)

    # 3. Strip running headers and footers (e.g., "Page 1 of 12", "CONFIDENTIAL", regulatory stamps)
    text = re.sub(r"(?im)^\s*(page\s+\d+(\s+of\s+\d+)?|confidential|all\s+rights\s+reserved|internal\s+use\s+only)\s*$", "", text)
    text = re.sub(r"(?im)^\s*---\s*page\s+\d+\s*---\s*$", "", text)

    # 4. Unbreak line-wraps within paragraphs (join words separated by hyphen and newline)
    text = re.sub(r"(\w+)-\n(\w+)", r"\1\2", text)

    # Join lines where the line does not end with a sentence terminator or colon/bullet
    lines = text.split("\n")
    cleaned_lines = []
    buffer = ""

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if buffer:
                cleaned_lines.append(buffer)
                buffer = ""
            cleaned_lines.append("")  # preserve paragraph break
            continue

        # If it looks like a heading (# or ###) or bullet (1. or -), flush buffer first
        is_structural = (
            stripped.startswith("#")
            or re.match(r"^(\d+\.|\-|\*)\s+", stripped)
            or re.match(r"^(Section|Rule|Article)\s+\d+", stripped, re.IGNORECASE)
        )

        if is_structural and buffer:
            cleaned_lines.append(buffer)
            buffer = ""

        if not buffer:
            buffer = stripped
        else:
            # Check if previous buffer was a heading or ended with sentence terminator
            if buffer.startswith("#") or buffer.endswith((".", ":", ";", "?", "!")):
                cleaned_lines.append(buffer)
                buffer = stripped
            else:
                # Merge line wrap with single space
                buffer = f"{buffer} {stripped}"

    if buffer:
        cleaned_lines.append(buffer)

    result = "\n".join(cleaned_lines)

    # 5. Collapse excessive whitespace
    result = re.sub(r"[ \t]+", " ", result)
    result = re.sub(r"\n{3,}", "\n\n", result)

    return result.strip()
