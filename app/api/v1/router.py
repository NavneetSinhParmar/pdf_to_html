"""Main v1 API router aggregating health and PDF conversion endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import health, pdf

api_router = APIRouter()
api_router.include_router(health.router, tags=["Health & Info"])
api_router.include_router(pdf.router)
