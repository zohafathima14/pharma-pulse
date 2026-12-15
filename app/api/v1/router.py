"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.batches import router as batches_router
from app.api.v1.health import router as health_router
from app.api.v1.inventory import router as inventory_router
from app.api.v1.medicines import router as medicines_router
from app.api.v1.purchases import router as purchases_router
from app.api.v1.reports import router as reports_router
from app.api.v1.returns import router as returns_router
from app.api.v1.sales import router as sales_router
from app.api.v1.suppliers import router as suppliers_router
from app.api.v1.users import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(medicines_router)
api_v1_router.include_router(suppliers_router)
api_v1_router.include_router(purchases_router)
api_v1_router.include_router(batches_router)
api_v1_router.include_router(sales_router)
api_v1_router.include_router(returns_router)
api_v1_router.include_router(inventory_router)
api_v1_router.include_router(reports_router)
api_v1_router.include_router(audit_router)
