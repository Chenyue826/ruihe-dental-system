"""Start one application server. Browser clients all share this server's database."""
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parent


def main():
    os.chdir(ROOT)
    if sys.version_info < (3, 12):
        raise SystemExit("Please use Python 3.12 or newer.")
    import json
    config_path=Path(os.getenv("ADC_RUNTIME_DIR",str(ROOT/"data/runtime")))/"config.json"
    if "ADC_DATABASE" not in os.environ and config_path.is_file():
        config=json.loads(config_path.read_text(encoding="utf-8"))
        if config.get("database"):os.environ["ADC_DATABASE"]=config["database"]
    import uvicorn
    from adc_app.app import create_app
    from adc_app.db import Settings
    cfg = Settings.from_env()
    host = os.getenv("ADC_HOST", "0.0.0.0")
    port = int(os.getenv("ADC_PORT", "8080"))
    # Fail before showing a misleading URL if another process owns the port.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try:
            probe.bind((host, port))
        except OSError:
            raise SystemExit(f"Port {port} is unavailable. Stop the previous ADC server, or set ADC_PORT.")
    if not (ROOT / "adc_app/static/index.html").is_file():
        raise SystemExit("Frontend not built. Run: cd frontend && npm ci && npm run build")
    print(f"\nADC local URL: http://localhost:{port}/", flush=True)
    print(f"Database: {cfg.db_path.resolve()}", flush=True)
    print("Keep this window open. Ctrl+C stops the server.\n", flush=True)
    log_config=None
    if os.getenv("ADC_LOG_FILE"):
        log_config={"version":1,"disable_existing_loggers":False,
          "formatters":{"default":{"format":"%(asctime)s %(levelname)s %(name)s %(message)s"}},
          "handlers":{"file":{"class":"logging.handlers.RotatingFileHandler","filename":os.environ["ADC_LOG_FILE"],"maxBytes":5_000_000,"backupCount":3,"encoding":"utf-8","formatter":"default"}},
          "root":{"handlers":["file"],"level":"INFO"},
          "loggers":{"uvicorn":{"handlers":["file"],"level":"INFO","propagate":False},"uvicorn.access":{"handlers":["file"],"level":"INFO","propagate":False}}}
    kwargs={"log_config":log_config} if log_config else {}
    uvicorn.run(create_app(cfg), host=host, port=port, workers=1, proxy_headers=False, **kwargs)


if __name__ == "__main__":
    main()
