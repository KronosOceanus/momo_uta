"""Narrow JavaScript call builder for the MomoApp desktop facade."""
from __future__ import annotations

import json


_METHODS = frozenset({
    "done",
    "prepareBackgroundFlush",
    "prepareShutdown",
    "mediaPrev",
    "mediaNext",
    "mediaToggle",
})


def momo_app_call(method: str, *args: object) -> str:
    """Build a call to an allowlisted MomoApp method with JSON-safe arguments."""
    if method not in _METHODS:
        raise ValueError(f"unsupported MomoApp method: {method}")
    if method == "prepareShutdown":
        if len(args) != 1 or type(args[0]) is not int:
            raise ValueError("prepareShutdown requires a quit attempt number")
        attempt = args[0]
        # Resolve only after the Python callback has returned its result. The
        # caller waits for evaluate_js's Promise result before closing WebView.
        return ("(async function () { var ok = false; var ready = false; var reply; "
                "try { if (window.MomoApp && window.MomoApp.prepareShutdown) "
                "ok = (await window.MomoApp.prepareShutdown()) === true; } catch (e) {} "
                f"try {{ var api = window.pywebview && window.pywebview.api; "
                f"if (api && api.shutdown_ready) reply = await api.shutdown_ready(ok,{attempt}); "
                "ready = !!reply && reply.ok === true; } catch (e) {} "
                "return ok && ready; })()")
    if method == "done":
        if len(args) != 1 or not isinstance(args[0], str):
            raise ValueError("done requires one message string")
    elif args:
        raise ValueError(f"{method} does not take arguments")
    encoded = ",".join(json.dumps(arg, ensure_ascii=True) for arg in args)
    return f"void window.MomoApp?.{method}?.({encoded})"
