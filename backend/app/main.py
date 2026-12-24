from uuid import uuid4
from pathlib import Path

from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from . import accounts, admin_catalog, applications, articles, clubs, knowledge, matching, moderation, project_outline, projects, tasks, team_workspace, workspace
from .db import engine

app = FastAPI(title="同研 · 校园项目招募")
EXPECTED_REVISION = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations")).get_current_head()
for router in (accounts.router, projects.router, workspace.router, applications.router,
               tasks.router, team_workspace.router, clubs.router, articles.router, moderation.router,
               matching.router, knowledge.router, project_outline.router, admin_catalog.router):
    app.include_router(router, prefix=accounts.PREFIX)

def error(request, status, message, code=None):
    return JSONResponse({"code":code or f"HTTP_{status}", "message":message,
                         "request_id":request.state.request_id},status_code=status)

@app.middleware("http")
async def check_origin(request: Request, call_next):
    request.state.request_id = uuid4().hex
    if request.method not in {"GET","HEAD","OPTIONS"} and request.headers.get("origin") != accounts.ORIGIN:
        return error(request,403,"请求来源无效")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    if request.url.path.startswith(accounts.PREFIX):
        response.headers["Cache-Control"] = "no-store"
    return response

@app.exception_handler(HTTPException)
async def http_error(request, exc):
    response = error(request,exc.status_code,exc.detail,getattr(exc,"code",None))
    if exc.headers and "Retry-After" in exc.headers:
        response.headers["Retry-After"] = exc.headers["Retry-After"]
    return response

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    problem = exc.errors()[0]
    return error(request,422," / ".join(map(str,problem["loc"][1:]))+" "+problem["msg"])

@app.get(accounts.PREFIX + "/live")
def live():
    return {"alive": True}


@app.get(accounts.PREFIX+"/health")
def health():
    try:
        with engine.connect() as conn:
            revisions = conn.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
    except SQLAlchemyError:
        return JSONResponse({"ready": False, "reason": "database_unavailable"}, status_code=503)
    if revisions != [EXPECTED_REVISION]:
        return JSONResponse({"ready": False, "reason": "migration_required"}, status_code=503)
    return {"ready": True, "schema": EXPECTED_REVISION}
