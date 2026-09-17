import asyncio
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import asynccontextmanager
import multiprocessing

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError

from .config import PROJECT_ROOT, get_settings
from .rag.bootstrap import ensure_reference_bundle
from .routers.review import router as review_router
from .worker import initialize_worker
from .auth import MemberGate, SignedMemberGate, router as auth_router
from .security import SecurityMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    app.state.review_slot = asyncio.Lock()
    app.state.review_ready = False
    # Serverless runtimes need no child processes or POSIX semaphore support.
    # One thread serializes native parser/model use within each warm instance.
    app.state.executor = (ThreadPoolExecutor(max_workers=1, thread_name_prefix="mom-review") if settings.serverless
                          else ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")))
    try:
        available = await asyncio.to_thread(ensure_reference_bundle, settings)
        if available and (settings.model_dir / "model.onnx").is_file():
            try:
                await asyncio.get_running_loop().run_in_executor(app.state.executor, initialize_worker)
            except Exception:
                raise RuntimeError("Review resources could not be initialized") from None
            app.state.review_ready = bool(settings.api_key and settings.member_password)
        yield
    finally:
        await asyncio.to_thread(app.state.executor.shutdown, wait=True, cancel_futures=True)


def create_app(settings=None):
    settings = settings or get_settings()
    app = FastAPI(title="MoM Reviewer", version="1.0.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    gate_type = SignedMemberGate if settings.serverless else MemberGate
    app.state.member_gate = gate_type(settings.member_password)
    app.add_middleware(SecurityMiddleware, settings=settings, gate=app.state.member_gate)
    if settings.frontend_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(settings.frontend_origins),
                           allow_credentials=True, allow_methods=["POST", "GET"], allow_headers=["Content-Type"])
    app.include_router(auth_router)
    app.include_router(review_router)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        # Pydantic errors otherwise echo inputs, potentially including passwords.
        return JSONResponse({"detail": "Invalid request. Please check the supplied fields."}, status_code=422)

    @app.get("/health")
    async def health_check():
        return {"status": "ok"}

    @app.get("/ready")
    async def readiness_check():
        ready = getattr(app.state, "review_ready", False)
        return JSONResponse({"status": "ready" if ready else "unavailable"}, status_code=200 if ready else 503)

    app.mount("/", StaticFiles(directory=PROJECT_ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
