"""Run the API with one Uvicorn worker and environment-backed settings."""

import uvicorn

from .config import APISettings


def main() -> None:
    settings = APISettings.from_env()
    uvicorn.run(
        "eka.api.app:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        access_log=False,
        server_header=False,
        workers=1,
    )


if __name__ == "__main__":
    main()
