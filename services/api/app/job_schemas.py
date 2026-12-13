from pydantic import BaseModel, Field, HttpUrl


class JobImport(BaseModel):
    title: str = Field(min_length=2, max_length=250)
    company: str = Field(min_length=1, max_length=250)
    location: str | None = Field(default=None, max_length=250)
    url: HttpUrl | None = None
    description: str = Field(min_length=30, max_length=50000)


class CandidateSkillsPatch(BaseModel):
    skills: list[str] = Field(max_length=300)
