"""Small, reusable text-cleaning helpers for resumes and job descriptions."""

import re
import unicodedata


_LINE_ENDINGS = re.compile(r"\r\n?|\u0085|\u2028|\u2029")
_HORIZONTAL_WHITESPACE = re.compile(r"[^\S\n]+")
_BULLET_PREFIX = re.compile(
    r"^[ \t]*[\u2022\u25cf\u25aa\u25e6\u2023\u2043\u2219][ \t]*"
)
_SPACE_BEFORE_PUNCTUATION = re.compile(r"[ 	]+([,:])")


def clean_resume_text(text: str) -> str:
    """Normalize whitespace and common list markers without changing wording.

    Meaningful newlines, punctuation, numbers, technical names, and the
    original letter case are preserved. The helper is independent of APIs and
    document parsers, so it can also clean job descriptions later.
    """
    normalized_text = unicodedata.normalize("NFC", text)
    normalized_text = normalized_text.replace("\u00a0", " ")
    normalized_text = _LINE_ENDINGS.sub("\n", normalized_text)

    # Remove control characters, but preserve line breaks and convert tabs to
    # ordinary spaces in the same way as other horizontal whitespace.
    safe_characters: list[str] = []
    for character in normalized_text:
        if character == "\ufeff":
            continue
        if (
            character != "\n"
            and character != "\t"
            and unicodedata.category(character) == "Cc"
        ):
            # A space avoids accidentally joining words around a control code.
            safe_characters.append(" ")
        else:
            safe_characters.append(character)
    normalized_text = "".join(safe_characters)

    cleaned_lines: list[str] = []
    previous_line_was_empty = False

    for line in normalized_text.split("\n"):
        line = _HORIZONTAL_WHITESPACE.sub(" ", line).strip()
        line = _BULLET_PREFIX.sub("- ", line)
        line = _SPACE_BEFORE_PUNCTUATION.sub(r"\1", line)

        if not line:
            if cleaned_lines and not previous_line_was_empty:
                cleaned_lines.append("")
            previous_line_was_empty = True
            continue

        cleaned_lines.append(line)
        previous_line_was_empty = False

    return "\n".join(cleaned_lines).strip()
