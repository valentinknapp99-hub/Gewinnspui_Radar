"""Endpunkte für die Freundesliste (Instagram-Handles)."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Friend
from ..schemas import FriendIn, FriendOut

router = APIRouter(prefix="/api/friends", tags=["friends"])

HANDLE_PATTERN = re.compile(r"^[A-Za-z0-9._]{1,30}$")


def normalize_handle(raw: str) -> str:
    handle = raw.strip().lstrip("@").strip()
    if not HANDLE_PATTERN.match(handle):
        raise HTTPException(
            status_code=400,
            detail="Ungültiger Handle. Erlaubt sind Buchstaben, Zahlen, Punkt und Unterstrich.",
        )
    return handle


@router.get("", response_model=list[FriendOut])
def list_friends(db: Session = Depends(get_db)) -> list[FriendOut]:
    rows = db.scalars(select(Friend).order_by(Friend.id)).all()
    return [FriendOut.model_validate(row) for row in rows]


@router.post("", response_model=FriendOut, status_code=201)
def add_friend(payload: FriendIn, db: Session = Depends(get_db)) -> FriendOut:
    handle = normalize_handle(payload.handle)
    if db.scalar(select(Friend).where(Friend.handle == handle)):
        raise HTTPException(status_code=409, detail="Handle ist bereits gespeichert")
    friend = Friend(handle=handle)
    db.add(friend)
    db.commit()
    db.refresh(friend)
    return FriendOut.model_validate(friend)


@router.post("/bulk", response_model=list[FriendOut])
def add_friends_bulk(payload: list[FriendIn], db: Session = Depends(get_db)) -> list[FriendOut]:
    existing = set(db.scalars(select(Friend.handle)).all())
    for item in payload:
        try:
            handle = normalize_handle(item.handle)
        except HTTPException:
            continue
        if handle in existing:
            continue
        db.add(Friend(handle=handle))
        existing.add(handle)
    db.commit()
    return list_friends(db)


@router.delete("/{friend_id}", status_code=204, response_class=Response)
def delete_friend(friend_id: int, db: Session = Depends(get_db)) -> Response:
    friend = db.get(Friend, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Freund nicht gefunden")
    db.delete(friend)
    db.commit()
    return Response(status_code=204)
