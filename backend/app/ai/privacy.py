"""Small privacy transforms for user-derived prompt context."""


def role_category(job_title: str | None) -> str:
    """Reduce an arbitrary job title to a broad, non-identifying category."""
    title = (job_title or "").casefold()
    categories = (
        ("software_engineering", ("software", "developer", "engineer", "programmer")),
        ("data", ("data", "analytics", "analyst", "scientist")),
        ("design", ("design", "ux", "ui")),
        ("product", ("product", "program manager")),
        ("security", ("security", "cyber")),
        ("operations", ("operations", "support", "administrator")),
    )
    return next((category for category, terms in categories if any(term in title for term in terms)), "general")
