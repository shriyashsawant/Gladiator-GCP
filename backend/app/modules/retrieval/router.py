from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.errors.domain import not_built

router = APIRouter(prefix="/api/admin/sops", tags=["retrieval"])


@router.post("/reindex", status_code=202)
def reindex_sops(user: User = Depends(require(Role.ADMIN))) -> None:
    raise not_built("EDM-07")
