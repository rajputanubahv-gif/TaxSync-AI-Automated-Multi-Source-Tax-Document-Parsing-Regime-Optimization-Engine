"""Production server (Windows and Linux): waitress, a pure-Python multi-threaded WSGI server.
    python serve.py            ->  http://127.0.0.1:5000  (HOST/PORT in .env)
Run ONE process: the models live in its memory and the job worker is a thread inside it.
Put a reverse proxy with HTTPS (nginx, Caddy, a cloud load balancer) in front for internet use."""
import config
from waitress import serve

from app import create_app

if __name__ == "__main__":
    app = create_app()
    print(f"TaxSync AI serving on http://{config.HOST}:{config.PORT}  (docs: /api/docs)")
    serve(app, host=config.HOST, port=config.PORT, threads=8, channel_timeout=900,
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"], ident="TaxSync")
