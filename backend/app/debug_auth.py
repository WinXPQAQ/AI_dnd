"""Shared boundary for operator-only traces and model controls."""
import os
from functools import partial, wraps
from hmac import compare_digest

from flask import jsonify, make_response, request


def require_debug(view=None, *, hide_missing=False):
    if view is None:
        return partial(require_debug, hide_missing=hide_missing)

    @wraps(view)
    def authorized(*args, **kwargs):
        expected = os.environ.get("AIDND_DEBUG_TOKEN", "")
        supplied = request.headers.get("X-Debug-Token", "")
        if not expected or (hide_missing and not supplied):
            result = jsonify(error="调试接口未开放。"), 404
        elif not compare_digest(expected.encode(), supplied.encode()):
            result = jsonify(error="请提供有效的调试凭证。"), 401
        else:
            result = view(*args, **kwargs)
        response = make_response(result)
        response.headers["Cache-Control"] = "no-store"
        response.vary.add("X-Debug-Token")
        return response

    return authorized
