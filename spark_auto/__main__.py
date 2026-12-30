"""Start the server:  python -m spark_auto"""
import uvicorn

from .app import create_app
from .config import Settings


def main() -> None:
    settings = Settings.from_env()
    app = create_app(settings)
    print(f"Spark Auto: open http://{settings.host}:{settings.port}  (scanner: {settings.obd_mode})")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
