"""Review vocabulary shared by the registry client and server.

Lives in the core package because registry entries carry a review state in the
data model; the recipe layer also uses it, so the full SDK re-exports it from
:mod:`geonexus.review` instead of defining a second copy.
"""

from __future__ import annotations

REVIEW_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected")
STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"

ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "pending": ("approved", "rejected"),
    "approved": ("rejected",),
    "rejected": ("pending",),
}

__all__ = [
    "REVIEW_STATUSES",
    "STATUS_PENDING",
    "STATUS_APPROVED",
    "STATUS_REJECTED",
    "ALLOWED_TRANSITIONS",
]
