from pydantic import BaseModel


class DepartmentItem(BaseModel):
    id: str
    name: str


class DepartmentList(BaseModel):
    items: list[DepartmentItem]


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


class ExpenseCategoryItem(BaseModel):
    account: str
    subs: list[ExpenseSub]


class ExpenseCategoryList(BaseModel):
    items: list[ExpenseCategoryItem]
