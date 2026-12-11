"""
Точка входа FastAPI.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import settings
from .core.errors import install_error_handlers
from .core.database import engine, SessionLocal
from .seed import seed_database
from .services.deployment import validate_production_secrets, verify_production_accounts
from .services.showcase import verify_showcase_database
from .api.v1.router import api_router
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse

@asynccontextmanager
async def lifespan(app: FastAPI):
    production = settings.deployment_mode == "production"
    showcase = settings.deployment_mode == "showcase"
    if production or showcase:
        validate_production_secrets(settings)
    # Наполнить справочники
    db = SessionLocal()
    try:
        if production:
            verify_production_accounts(db)
        if showcase:
            verify_showcase_database(db)
        seed_database(db)
        print("INFO:     Database seed completed successfully.")
    except Exception as e:
        print(f"ERROR:    Seed failed: {e}")
        raise
    finally:
        db.close()

    yield


app = FastAPI(
    title="Migration Desk API",
    version="1.0.0",
    description="Сервис аудита готовности АРМ к миграции на отечественное ПО",
    lifespan=lifespan,
)

install_error_handlers(app)

@app.middleware("http")
async def csrf_protection(request: Request, call_next):
    if (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.url.path.startswith("/api/v1/")
    ):
        origin = request.headers.get("origin")

        # Проверяем источник всех изменяющих запросов.
        if origin not in settings.cors_origins:
            return JSONResponse(
                status_code=403,
                content={"detail": "Недопустимый источник запроса"},
            )

        # Для первичного входа CSRF-cookie ещё не существует.
        csrf_exempt = {
            "/api/v1/auth/token",
            "/api/v1/auth/register",
            "/api/v1/auth/showcase",
        }

        if request.url.path not in csrf_exempt:
            csrf_cookie = request.cookies.get("csrf_token")
            csrf_header = request.headers.get("x-csrf-token")

            if (
                not csrf_cookie
                or not csrf_header
                or not secrets.compare_digest(csrf_cookie, csrf_header)
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Ошибка CSRF-проверки"},
                )

    return await call_next(request)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Подключаем API v1
app.include_router(api_router)


@app.get("/health", tags=["system"])
def healthcheck():
    return {"status": "ok", "service": "alrosa-audit-backend"}

@app.get("/ready", tags=["system"])
def readiness():
    from sqlalchemy import text
    from fastapi.responses import JSONResponse
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "reachable"}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
