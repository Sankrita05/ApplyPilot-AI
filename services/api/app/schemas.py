from pydantic import BaseModel, EmailStr, Field, field_validator


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class UserOut(BaseModel):
    id: str
    email: EmailStr


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ProfilePatch(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=200)
    verified_fields: dict[str, bool] | None = None
    preferences: dict | None = None
    skills: list[str] | None = Field(default=None, max_length=300)

    @field_validator("skills")
    @classmethod
    def bound_skill_lengths(cls, values):
        if values is not None and any(len(value) > 100 for value in values):
            raise ValueError("Each skill must be at most 100 characters")
        return values


class ProfileOut(ProfilePatch):
    email: str
    skills: list[str] = []
    profile_version: int
