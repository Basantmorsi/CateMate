from pydantic import BaseModel


class CityRead(BaseModel):
    id: int
    name: str
    country_id: int
    latitude: float | None = None
    longitude: float | None = None
