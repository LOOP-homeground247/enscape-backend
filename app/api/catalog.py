from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.data.catalog import DEPARTMENTS
from app.db.models import Employee, ExpenseCategory, Project, User
from app.db.session import get_db
from app.schemas.catalog import (
    DepartmentItem,
    DepartmentList,
    EmployeeItem,
    EmployeeList,
    ExpenseCategoryItem,
    ExpenseCategoryList,
    ProjectItem,
    ProjectList,
)

router = APIRouter(tags=["catalog"])


@router.get("/departments", response_model=DepartmentList)
async def list_departments() -> DepartmentList:
    return DepartmentList(
        items=[DepartmentItem(id=item["id"], name=item["name"]) for item in DEPARTMENTS]
    )


@router.get("/employees", response_model=EmployeeList)
async def search_employees(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    query: str = Query(default=""),
) -> EmployeeList:
    keyword = query.strip()
    if not keyword:
        return EmployeeList(items=[])

    employees = (
        await db.scalars(
            select(Employee)
            .where(
                or_(
                    Employee.name.contains(keyword),
                    Employee.department.contains(keyword),
                )
            )
            .order_by(Employee.department, Employee.name)
        )
    ).all()
    return EmployeeList(
        items=[
            EmployeeItem(id=employee.id, name=employee.name, department=employee.department)
            for employee in employees
        ]
    )


@router.get("/projects", response_model=ProjectList)
async def list_projects(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ProjectList:
    projects = (await db.scalars(select(Project).order_by(Project.sort_order, Project.name))).all()
    return ProjectList(items=[ProjectItem(id=item.id, name=item.name) for item in projects])


@router.get("/expense-categories", response_model=ExpenseCategoryList)
async def list_expense_categories(
    _: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ExpenseCategoryList:
    categories = (
        await db.scalars(select(ExpenseCategory).order_by(ExpenseCategory.sort_order))
    ).all()
    return ExpenseCategoryList(
        items=[
            ExpenseCategoryItem(account=item.account, subs=item.subs)
            for item in categories
        ]
    )
