"""Instruments and sealed packs identified by independent physical labels."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from domain import bridge_book, calibration

router=APIRouter(tags=["Workshop inventory"])


@router.get("/instruments")
def instruments(_actor=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM instruments ORDER BY code").fetchall()


@router.post("/instruments",status_code=201)
def register(body:bridge_book.Guitar,_actor=Depends(allow("admin"))):
    with transaction() as conn:
        return bridge_book.register(conn,body)


@router.get("/kits")
def kits(_actor=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM sets ORDER BY code").fetchall()


@router.get("/instruments/{code}/calibration")
def instrument_calibration(code:str,_actor=Depends(allow())):
    """Current signed-measurement basis for one guitar's action calibration."""
    with transaction() as conn:
        bridge_book.guitar(conn,code)
        return calibration.live_basis(conn,code)


@router.post("/kits",status_code=201)
def add_kit(body:bridge_book.Kit,_actor=Depends(allow("admin"))):
    with transaction() as conn:
        return bridge_book.inventory(conn,body)
