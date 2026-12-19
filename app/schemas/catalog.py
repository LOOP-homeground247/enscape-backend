from pydantic import BaseModel


class EmployeeItem(BaseModel):
    id: str
    name: str
    department: str


class EmployeeList(BaseModel):
    items: list[EmployeeItem]


class ProjectItem(BaseModel):
    id: str
    name: str


class ProjectList(BaseModel):
    items: list[ProjectItem]


class ExpenseSub(BaseModel):
    name: str
    easy: str
    short: str
    mean: str
    examples: list[str]
    caution: str
    keywords: list[str]


class ExpenseCategoryItem(BaseModel):
    account: str
    subs: list[ExpenseSub]


class ExpenseCategoryList(BaseModel):
    items: list[ExpenseCategoryItem]
