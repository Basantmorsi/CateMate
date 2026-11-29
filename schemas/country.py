from pydantic import BaseModel


class CountryRead(BaseModel):
    id: int
    name: str