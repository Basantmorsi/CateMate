from fastapi import APIRouter, status
from sqlmodel import select
from CateMate.models.city import City
from CateMate.schemas.city import CityRead
from CateMate.db import SessionDep

router = APIRouter(prefix="/cities", tags=["Cities"])


@router.get("/", response_model=list[CityRead], status_code=status.HTTP_200_OK)
def get_cities(session:SessionDep):
    cities = session.exec(select(City).order_by(City.name)).all()
    return cities