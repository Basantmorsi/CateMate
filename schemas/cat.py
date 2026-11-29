from pydantic import BaseModel, Field, StringConstraints, model_validator
from enum import Enum
from typing import Annotated, Optional

class CatGender(str, Enum):
    MALE = "MALE"
    FEMALE = "FEMALE"

# Text is trimmed first, so a value of only spaces counts as empty.
CatName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
CatColor = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
CatAge = Annotated[int, Field(ge=0, le=40)]
CatNotes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class CatCreate(BaseModel):
    name: CatName
    age: CatAge
    breed_id: int
    gender: CatGender
    color: CatColor
    notes: CatNotes | None = None

class CatRead(BaseModel):
    id: int
    owner_id: int
    name: str
    age: int
    breed_id: int
    gender: Optional[CatGender] = CatGender.MALE
    color: str
    notes: Optional[str]= None


class CatBrowseRead(CatRead):
    """A cat as shown on Browse: the cat plus a little public context.

    Never carries coordinates, email or phone. distance_km is None for
    visitors who are not logged in and for owners without a location.
    """
    owner_name: str
    city_name: str
    breed_name: str
    distance_km: int | None = None


class CatUpdate(BaseModel):
    """Every field is optional; only the fields that are sent are changed."""
    name: CatName | None = None
    age: CatAge | None = None
    breed_id: int | None = None
    gender: CatGender | None = None
    color: CatColor | None = None
    notes: CatNotes | None = None

    @model_validator(mode="after")
    def required_fields_not_cleared(self):
        # Only notes may be cleared; the other fields are required on a cat.
        for field in ("name", "age", "breed_id", "gender", "color"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self
