from fastapi import APIRouter

from app.api.v1 import compare, health, imports, jobs, requirements

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(requirements.router)
api_router.include_router(compare.router)
api_router.include_router(imports.router)
api_router.include_router(jobs.router)
