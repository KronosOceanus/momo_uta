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
        # evaluate_js has no Promise dependency. Even a missing facade reports false.
        return ("void (async () => { let ok = false; "
                "try { ok = (await window.MomoApp?.prepareShutdown?.()) === true; } catch {} "
                f"try {{ await window.pywebview?.api?.shutdown_ready?.(ok,{attempt}); }} catch {{}} "
                "})()")
    if method == "done":
        if len(args) != 1 or not isinstance(args[0], str):
            raise ValueError("done requires one message string")
    elif args:
        raise ValueError(f"{method} does not take arguments")
    encoded = ",".join(json.dumps(arg, ensure_ascii=True) for arg in args)
    return f"void window.MomoApp?.{method}?.({encoded})"
