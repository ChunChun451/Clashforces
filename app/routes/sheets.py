"""Practice sheets: list, view, import, delete, and re-check Codeforces for progress."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import sheets
from app.auth import session
from app.cf.client import CFError
from app.poller import upsolve

router = APIRouter(prefix="/api")


class SheetIn(BaseModel):
    title: str
    text: str
    dry_run: bool = False


@router.get("/sheets")
async def list_sheets(user=Depends(session.require_user)):
    return {**sheets.listing(user["id"]), "can_refresh": upsolve.can_refresh(user["id"])}


@router.get("/sheets/{sheet_id}")
async def get_sheet(sheet_id: str, user=Depends(session.current_user)):
    sheet = sheets.get(sheet_id)
    if sheet is None:
        raise HTTPException(404, "No sheet with that link.")
    out = sheets.detail(sheet, user["id"] if user else None)
    out["can_refresh"] = bool(user) and upsolve.can_refresh(user["id"])
    return out


@router.post("/sheets")
async def import_sheet(body: SheetIn, user=Depends(session.require_user)):
    try:
        return sheets.create(user["id"], body.title, body.text, dry_run=body.dry_run)
    except sheets.SheetError as e:
        raise HTTPException(400, str(e))


@router.delete("/sheets/{sheet_id}")
async def delete_sheet(sheet_id: str, user=Depends(session.require_user)):
    try:
        sheets.delete(user["id"], sheet_id)
    except sheets.SheetError as e:
        raise HTTPException(403, str(e))
    return {"ok": True}


@router.post("/sheets/refresh")
async def refresh(user=Depends(session.require_user)):
    """Check Codeforces for new submissions (shared cooldown with the upsolve page)."""
    try:
        done = await upsolve.refresh(user["id"])
    except CFError:
        raise HTTPException(503, "Codeforces is not answering. Try again later.")
    if not done:
        raise HTTPException(429, "You checked recently. Try again in a few minutes.")
    return {"ok": True}
