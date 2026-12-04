"""
Helpers for routing critic output back into the agent that produced it.
"""

from __future__ import annotations
from state import CritiqueRecord


def format_feedback(feedback: list[CritiqueRecord]) -> str:
    """Render failing critiques as a bullet list for a retry prompt."""
    lines = []
    for f in feedback:
        target = f["target_record_id"]
        where = f" [{target}]" if target and target != "overall" else ""
        lines.append(f"- ({f['issue_type']}){where} {f['detail']}")
    return "\n".join(lines)


def feedback_for(feedback: list[CritiqueRecord] | None, record_id: str) -> list[CritiqueRecord]:
    """Critiques that point at one specific record."""
    return [f for f in (feedback or []) if f["target_record_id"] == record_id]
