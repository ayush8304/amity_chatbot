"""
FastAPI router for managing NSFW static responses stored in Azure MySQL.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from services.nsfw_database_service import (
    NSFWDatabaseService,
    initialize_nsfw_schema,
    get_nsfw_db_service,
)


class NSFWResponseDTO(BaseModel):
    """Response payload returned to API clients."""

    nsfw_class: str = Field(..., description="The class that was resolved for the response")
    response_text: str = Field(..., description="Static response text")


class NSFWResponseUpdate(BaseModel):
    """Body for upserting or replacing a static response."""

    response_text: str = Field(..., min_length=1, description="Static response text to store")


def get_nsfw_service() -> NSFWDatabaseService:
    """
    FastAPI dependency wrapper so tests can easily override the MySQL service.
    Ensures the schema exists before returning the shared service.
    """
    service = get_nsfw_db_service()
    initialize_nsfw_schema()
    return service


router = APIRouter(
    prefix="/api/nsfw-responses",
    tags=["nsfw-responses"],
)


@router.get("/{nsfw_class}", response_model=NSFWResponseDTO)
async def fetch_nsfw_response(
    nsfw_class: str,
    allow_default: bool = Query(True, description="Allow fallback to DEFAULT response if class is missing"),
    service: NSFWDatabaseService = Depends(get_nsfw_service),
):
    """
    Fetch the static response for a specific NSFW class.

    If `allow_default` is true and the requested class is missing, the DEFAULT
    record will be returned when available.
    """
    resolved_class = nsfw_class.strip().upper()
    response_text = service.fetch_response(resolved_class, allow_default=False)

    if response_text is None and allow_default:
        response_text = service.fetch_response("DEFAULT", allow_default=False)
        if response_text is not None:
            resolved_class = "DEFAULT"

    if response_text is None:
        raise HTTPException(status_code=404, detail=f"No static response found for '{nsfw_class}'.")

    return NSFWResponseDTO(nsfw_class=resolved_class, response_text=response_text)


@router.put("/{nsfw_class}", response_model=NSFWResponseDTO, status_code=201)
async def upsert_nsfw_response(
    nsfw_class: str,
    payload: NSFWResponseUpdate,
    service: NSFWDatabaseService = Depends(get_nsfw_service),
):
    """
    Insert or update the static response for the supplied NSFW class.
    """
    resolved_class = nsfw_class.strip().upper()
    service.upsert_response(resolved_class, payload.response_text)
    response_text = service.fetch_response(resolved_class, allow_default=False)

    return NSFWResponseDTO(nsfw_class=resolved_class, response_text=response_text or payload.response_text)

