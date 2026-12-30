"""Opt-in text screening. Approval for the data scope is still required."""

import re
from typing import Literal
from uuid import UUID

# Credential screening only. Never use the content of a message to pick a tool.
_SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|(?:AIza|sk-|ghp_|github_pat_|AKIA)[\w-]{12,}"
    r"|\bBearer\s+\S+|(?:password|api[_ -]?key|secret|token|cookie|密码|密钥)\s*[:=：]\s*\S+"
    r"|\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|://[^\s/]+:[^\s/]+@"
    r"|\b(?:authorization|proxy-authorization|cookie|set-cookie)\s*:\s*\S+"
    r"|\b(?:\+?\d[ -]?){10,15}\b|(?<![\w-])[A-Za-z0-9_+/=-]{40,}(?![\w-])",
    re.IGNORECASE,
)


def review_screened_text(
    member_id: UUID,
    conversation_id: UUID,
    source: Literal["current", "history", "reply"],
    text: str,
) -> str | None:
    if source == "reply":
        # Business tool display strings can contain names or private configuration.
        return "Prior answer rendered locally. Recheck facts with tools."
    if _SECRET.search(text):
        return None
    return text
