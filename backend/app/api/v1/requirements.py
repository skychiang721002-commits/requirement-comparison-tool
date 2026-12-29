from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import QAItem
from app.db.session import get_db
from app.schemas.requirement import (
    FilterOptionsResponse,
    QAItemCreate,
    QAItemOut,
    QAItemUpdate,
    RequirementCreate,
    RequirementListResponse,
    RequirementOut,
    RequirementUpdate,
)
from app.services.embedding.factory import get_embedding_provider
from app.services.requirement_service import (
    add_qa_item,
    create_requirement,
    delete_qa_item,
    delete_requirement,
    get_filter_options,
    get_requirement,
    list_requirements,
    serialize_requirement,
    update_qa_item,
    update_requirement,
)

router = APIRouter(prefix="/requirements", tags=["requirements"])


@router.get("/filters", response_model=FilterOptionsResponse)
def read_filter_options(db: Session = Depends(get_db)) -> FilterOptionsResponse:
    return get_filter_options(db)


@router.get("", response_model=RequirementListResponse)
def read_requirements(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    search: str | None = Query(default=None),
    source_project: str | None = Query(default=None),
    category_sa: str | None = Query(default=None),
    object_type: str | None = Query(default=None),
    asil: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RequirementListResponse:
    items, total = list_requirements(
        db,
        skip=skip,
        limit=limit,
        search=search,
        source_project=source_project,
        category_sa=category_sa,
        object_type=object_type,
        asil=asil,
    )
    return RequirementListResponse(
        items=[serialize_requirement(item) for item in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.post("", response_model=RequirementOut, status_code=status.HTTP_201_CREATED)
def create_requirement_endpoint(
    payload: RequirementCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RequirementOut:
    provider = get_embedding_provider(settings)
    try:
        req = create_requirement(db, payload, provider=provider)
    except RuntimeError:
        # Allow saving requirement even if embedding extra is not installed yet.
        req = create_requirement(db, payload, provider=None)
    return serialize_requirement(req)


@router.get("/{requirement_id}", response_model=RequirementOut)
def read_requirement(requirement_id: int, db: Session = Depends(get_db)) -> RequirementOut:
    req = get_requirement(db, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    return serialize_requirement(req)


@router.patch("/{requirement_id}", response_model=RequirementOut)
def update_requirement_endpoint(
    requirement_id: int,
    payload: RequirementUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RequirementOut:
    req = get_requirement(db, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    provider = get_embedding_provider(settings)
    try:
        updated = update_requirement(db, req, payload, provider=provider)
    except RuntimeError:
        updated = update_requirement(db, req, payload, provider=None)
    return serialize_requirement(updated)


@router.delete("/{requirement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_requirement_endpoint(requirement_id: int, db: Session = Depends(get_db)) -> None:
    req = get_requirement(db, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    delete_requirement(db, req)


@router.post(
    "/{requirement_id}/qa", response_model=QAItemOut, status_code=status.HTTP_201_CREATED
)
def create_qa_endpoint(
    requirement_id: int, payload: QAItemCreate, db: Session = Depends(get_db)
) -> QAItemOut:
    req = get_requirement(db, requirement_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    return add_qa_item(db, requirement_id, payload)


@router.patch("/{requirement_id}/qa/{qa_id}", response_model=QAItemOut)
def update_qa_endpoint(
    requirement_id: int,
    qa_id: int,
    payload: QAItemUpdate,
    db: Session = Depends(get_db),
) -> QAItemOut:
    item = db.get(QAItem, qa_id)
    if item is None or item.requirement_id != requirement_id:
        raise HTTPException(status_code=404, detail="Q&A item not found.")
    return update_qa_item(db, item, payload)


@router.delete("/{requirement_id}/qa/{qa_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_qa_endpoint(
    requirement_id: int, qa_id: int, db: Session = Depends(get_db)
) -> None:
    item = db.get(QAItem, qa_id)
    if item is None or item.requirement_id != requirement_id:
        raise HTTPException(status_code=404, detail="Q&A item not found.")
    delete_qa_item(db, item)
