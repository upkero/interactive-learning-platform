"""Shared quiz key generation for story 2.7.

Both the pipeline (2.7.1) and PageAssembler (2.7.2) must use the same
algorithm to guarantee stable keys across stages.
"""

import hashlib
from uuid import UUID


def quiz_key(part_id: UUID, index: int) -> str:
    """Return the stable 12-character key of a quiz slot.

    The key is computed as sha1(f"{part_id}{index}")[:12], where index
    is the quiz directive's position in the Markdown (0-based among
    quiz directives only). This ensures:
    - Keys are deterministic and stable across re-assembly
    - Dropped quizzes do not shift keys of remaining quizzes
    - Different parts get different keys even at same index
    """
    return hashlib.sha1(f"{part_id}{index}".encode()).hexdigest()[:12]


__all__ = ["quiz_key"]
