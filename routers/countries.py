from fastapi import APIRouter, status
from sqlmodel import select
from CateMate.models.country import Country
from CateMate.schemas.country import CountryRead
from CateMate.db import SessionDep

router = APIRouter(prefix="/countries", tags=["Countries"])

@router.get("/", response_model= list[CountryRead], status_code=status.HTTP_200_OK)
def get_countries(session:SessionDep):
    countries = session.exec(select(Country).order_by(Country.name)).all()
    return countries