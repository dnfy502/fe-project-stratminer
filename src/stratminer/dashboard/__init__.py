"""Local, read-only research dashboard for stratminer.

Public surface::

    from stratminer.dashboard import serve_dashboard

    serve_dashboard(port=8765, project_root=...)

No npm, node or CDN is involved: the server is the Python standard library and
the UI is a single static HTML file.
"""

from __future__ import annotations

from .api import DashboardDataProvider
from .server import DashboardServer, create_server, serve_dashboard

__all__ = [
    "DashboardDataProvider",
    "DashboardServer",
    "create_server",
    "serve_dashboard",
]
