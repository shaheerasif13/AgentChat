from __future__ import annotations
from typing import Any


def merge_patch(target: Any, patch: Any) -> Any:
    # Per the RFC: if the patch is not an object, the result is the patch itself
    # This is what makes arrays and scalars replace wholesale
    if not isinstance(patch, dict):
        return patch

    result = dict(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)  # null deletes
        elif isinstance(value, dict):
            result[key] = merge_patch(result.get(key), value)
        else:
            result[key] = value
    return result
