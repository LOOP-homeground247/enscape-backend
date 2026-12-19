from pydantic import BaseModel, Field


class SignupRequest(BaseModel):
    department: str = ""
    name: str = ""
    username: str = ""
    password: str = ""


class LoginRequest(BaseModel):
    username: str = ""
    password: str = ""


class AuthUser(BaseModel):
    id: str
    username: str
    name: str
    role: str
    department: str


class AuthSuccess(BaseModel):
    token: str
    tokenType: str = "Bearer"
    expiresIn: int
    user: AuthUser


class LogoutResponse(BaseModel):
    ok: bool = True


USERNAME_PATTERN = r"^[a-z0-9_]{3,20}$"
DEFAULT_ROLE = "일반 사원"
