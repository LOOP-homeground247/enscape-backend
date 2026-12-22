from fastapi import APIRouter

from app.api import auth, catalog, me, ocr, receipts, web, web_jobs

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(catalog.router)
api_router.include_router(ocr.router)
api_router.include_router(receipts.router)
api_router.include_router(web.router)
api_router.include_router(web_jobs.router)
