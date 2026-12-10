"""Backward-compatible entry point.

Earlier versions shipped a separate production server with a different
response format that the web UI could not read. Both entry points now share
one implementation in ``server.py``; run it with gunicorn in production:

    gunicorn -w 2 -b 0.0.0.0:$PORT server:app
"""
from server import app  # noqa: F401

if __name__ == "__main__":
    import os

    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "5000")))
