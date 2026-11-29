from pathlib import Path

import uvicorn

APP_DIR = Path(__file__).resolve().parent


def main() -> None:
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
        reload=True,
        reload_dirs=[str(APP_DIR)],
        reload_includes=["*.html", "*.css", "*.js"],
    )


if __name__ == "__main__":
    main()
