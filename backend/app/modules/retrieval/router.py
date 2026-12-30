"""The administrator's address to rebuild the search index."""

from fastapi import APIRouter, Depends

from app.core.identity import Role, User, require
from app.modules.retrieval import audit

router = APIRouter(prefix="/api/admin/sops", tags=["retrieval"])


@router.post("/reindex", status_code=202)
def reindex_sops(user: User = Depends(require(Role.ADMIN))) -> None:
    audit.reindex(actor_id=user.user_id, automatic=False)
