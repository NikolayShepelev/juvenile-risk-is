from fastapi import FastAPI

app = FastAPI(title="Juvenile Risk IS", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Проверка доступности серверного приложения."""
    return {"status": "ok"}
