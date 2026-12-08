"""A stand-in for the Google Picker, for Playwright and offline demos (F11, MVP2 4).

The real Picker is a Google-hosted widget: the user chooses files, the widget calls back with
``{"action": "picked", "docs": [{"id", "name", "mimeType"}]}``, and Google grants those files to
the app under ``drive.file``. The stub page does the same against the mock Drive:

* ``GET  /picker?origin=<web app origin>``: a page listing the account's Drive files;
* ``POST /picker/select``: grants the chosen files, then posts the Picker's callback object to
  ``window.opener`` at ``origin`` (never ``*``) and also embeds it as JSON for tests.
"""

import html
import json
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import urlparse

from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, JSONResponse, Response

from autonoetic_mock_providers.drive import DriveState


def _valid_origin(origin: str) -> bool:
    parsed = urlparse(origin)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc) and parsed.path in ("", "/")


def _script_json(value: Any) -> str:
    """JSON that is safe inside a <script> element."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def add_picker_routes(app: FastAPI, drive: Callable[[], DriveState]) -> None:
    @app.get("/picker")
    def picker_page(origin: str) -> Response:
        if not _valid_origin(origin):
            return JSONResponse({"error": "origin must be an http(s) origin"}, status_code=400)
        state = drive()
        rows = "\n".join(
            f'<li><label><input type="checkbox" name="file_ids" value="{html.escape(f["id"])}">'
            f" {html.escape(f['name'])}</label></li>"
            for f in sorted(state.files.values(), key=lambda f: f["name"])
            if f["id"] not in state.deleted
        )
        page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Select files (mock Picker)</title></head>
<body>
<h1>Select files</h1>
<form method="post" action="/picker/select">
<input type="hidden" name="origin" value="{html.escape(origin)}">
<ul>
{rows}
</ul>
<button type="submit" name="action" value="picked">Select</button>
<button type="submit" name="action" value="cancel">Cancel</button>
</form>
</body></html>"""
        return HTMLResponse(page)

    @app.post("/picker/select")
    def picker_select(
        origin: str = Form(),
        action: str = Form("picked"),
        file_ids: Annotated[list[str] | None, Form()] = None,
    ) -> Response:
        if not _valid_origin(origin):
            return JSONResponse({"error": "origin must be an http(s) origin"}, status_code=400)
        state = drive()
        result: dict[str, Any]
        if action == "cancel":
            result = {"action": "cancel"}
        else:
            chosen = [i for i in (file_ids or []) if i in state.files and i not in state.deleted]
            state.pick(chosen)
            result = {
                "action": "picked",
                "docs": [
                    {
                        "id": i,
                        "name": state.files[i]["name"],
                        "mimeType": state.files[i]["mimeType"],
                    }
                    for i in chosen
                ],
            }
        page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Mock Picker</title></head>
<body>
<p>Done. You can close this window.</p>
<script type="application/json" id="picker-result">{_script_json(result)}</script>
<script>
if (window.opener) {{
  window.opener.postMessage({_script_json(result)}, {_script_json(origin)});
  window.close();
}}
</script>
</body></html>"""
        return HTMLResponse(page)
