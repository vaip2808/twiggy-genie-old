"""Serves the built web app, so one address covers the site, the API and MCP."""

from starlette.responses import Response
from starlette.staticfiles import StaticFiles


class WebApp(StaticFiles):
    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        # Asset names change with every build, but the page itself must stay fresh.
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable"
            if path.replace("\\", "/").startswith("assets/")
            else "no-cache"
        )
        response.headers["X-Frame-Options"] = "DENY"  # nobody can overlay our buttons
        return response
