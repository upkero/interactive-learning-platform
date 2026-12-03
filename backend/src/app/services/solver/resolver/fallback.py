"""Fallback outcome when no resolution succeeds (story 2.4.7)."""

from src.app.contracts.solver.resolve import ResolveOutcome, ResolveRequest


def fallback_outcome(request: ResolveRequest) -> ResolveOutcome:
    """Create a fallback outcome: the original picture, otherwise text.

    The picture is used only when the directive points at an image of the
    part; the alias of the directive is resolved through ``image_ids``.
    """
    image_uuid = request.image_ids.get(request.directive.image_id or "")

    if image_uuid is not None:
        params: dict[str, object] = {"fallback": "image", "image_id": str(image_uuid)}
    else:
        params = {"fallback": "text"}

    return ResolveOutcome(
        directive_ref=request.directive.ref,
        decision="fallback",
        status="fallback",
        widget_id=None,
        params=params,
    )


__all__ = ["fallback_outcome"]
