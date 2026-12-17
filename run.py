from dotenv import load_dotenv

load_dotenv()

from app import create_app
import os
import sys
import threading
import webbrowser

app = create_app()

if __name__ == "__main__":
    from waitress import serve
    host = os.getenv("SOLARMES_HOST", "127.0.0.1")
    port = int(os.getenv("SOLARMES_PORT", "5000"))
    url = f"http://{host}:{port}/auth/login"
    print(f"Tata Power Solar MES is starting at {url}", flush=True)
    if os.getenv("SOLARMES_OPEN_BROWSER", "1").lower() not in {"0", "false", "no"}:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        serve(app, host=host, port=port)
    except OSError as exc:
        print(f"Tata Power Solar MES could not bind to {host}:{port}: {exc}", file=sys.stderr, flush=True)
        print("If another Tata Power Solar MES instance is running, use it; otherwise set SOLARMES_PORT to another free port.", file=sys.stderr, flush=True)
        raise SystemExit(1) from exc
