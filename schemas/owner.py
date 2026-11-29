from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints, field_validator, model_validator
from typing import Annotated, Optional
from enum import Enum
import re



class GenderType(str, Enum):
    A = "male"
    B = "female"
    C = "non-binary"
    D = "Other"
    E = "prefer_not_to_say"

class AllowedGender(str, Enum):
    A = "Everyone"
    B = "Same_Gender"



_PHONE_CHARACTERS = re.compile(r"[0-9 +()\-]*")


def _check_phone(value: str) -> str:
    if not _PHONE_CHARACTERS.fullmatch(value):
        raise ValueError("may only contain digits, spaces, +, -, ( and )")
    return value


# Text is trimmed first, so a value of only spaces counts as empty.
OwnerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
OwnerAge = Annotated[int, Field(ge=18, le=120)]
Bio = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30), AfterValidator(_check_phone)]


def _round_coordinate(value: float | None) -> float | None:
    # 2 decimals is about 1 km, so an exact home address is never stored.
    return None if value is None else round(value, 2)


class _LocationMixin(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("latitude", "longitude")
    @classmethod
    def round_coordinates(cls, value):
        return _round_coordinate(value)


class OwnerCreate(_LocationMixin):
    name: OwnerName
    gender: Optional[GenderType]  = GenderType.E
    age: OwnerAge | None = None
    city_id: int
    email: EmailStr
    password: str = Field(min_length=8)
    phone_number: Phone | None = None
    bio: Bio | None = None
    allow_message_from: Optional[AllowedGender] = AllowedGender.A

    @field_validator("email", mode="before")
    @classmethod
    def trim_email(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, value: str) -> str:
        # Stored in lower case so the same address can't be registered twice.
        return value.lower()

    @model_validator(mode="after")
    def coordinates_come_together(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be sent together")
        return self


class OwnerUpdate(_LocationMixin):
    """Every field is optional; only the fields that are sent are changed."""
    name: OwnerName | None = None
    gender: Optional[GenderType] = None
    age: OwnerAge | None = None
    city_id: int | None = None
    phone_number: Phone | None = None
    bio: Bio | None = None
    allow_message_from: Optional[AllowedGender] = None

    @model_validator(mode="after")
    def check_fields(self):
        sent = self.model_fields_set
        # latitude/longitude: both sent or neither; null/null means "use the city centre"
        if ("latitude" in sent) != ("longitude" in sent):
            raise ValueError("latitude and longitude must be sent together")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must both be set or both be null")
        # name, city_id and allow_message_from can't be cleared
        for field in ("name", "city_id", "allow_message_from"):
            if field in sent and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class OwnerRead(BaseModel):
    id: int
    name: str
    gender: Optional[GenderType] = GenderType.E
    age: int | None = None
    city_id: int
    latitude: float | None = None
    longitude: float | None = None
    email: str
    phone_number: str | None = None
    bio: str | None = None
    allow_message_from: Optional[AllowedGender] = AllowedGender.A

class OwnerPublic(BaseModel):
    """The little another logged-in owner may see: enough to put a name on a
    conversation. No email, phone or location."""
    id: int
    name: str
    # True for a deleted account (shown as "Deleted account"; can't be messaged).
    deleted: bool = False


class AccountDelete(BaseModel):
    """Deleting an account needs the password, so an unlocked browser isn't enough."""
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str