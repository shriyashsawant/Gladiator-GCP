"""What a sign-in request and reply look like."""

from pydantic import BaseModel, Field


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class Token(BaseModel):
    access_token: str
