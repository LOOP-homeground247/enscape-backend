import json
from pathlib import Path
from typing import Any

ORG_PATH = Path(__file__).resolve().parent / "org.json"
PROJECTS_PATH = Path(__file__).resolve().parent / "projects.json"
ACCOUNTS_PATH = Path(__file__).resolve().parent / "accounts.json"


def flatten_org(nodes: list[dict[str, Any]]) -> list[dict[str, str]]:
    employees: list[dict[str, str]] = []
    for node in nodes:
        department = str(node.get("DeptName") or "").strip()
        dept_seq = node.get("DeptSeq")
        for index, person in enumerate(node.get("employees") or [], start=1):
            name = str(person.get("EmpName") or "").strip()
            if not name or not department:
                continue
            employees.append(
                {
                    "id": f"emp_{dept_seq}_{index}",
                    "name": name,
                    "department": department,
                }
            )
        employees.extend(flatten_org(node.get("children") or []))
    return employees


ORG_TREE = json.loads(ORG_PATH.read_text(encoding="utf-8"))
EMPLOYEES = flatten_org(ORG_TREE)


def flatten_departments(nodes: list[dict[str, Any]]) -> list[dict[str, str]]:
    departments: list[dict[str, str]] = []
    for node in nodes:
        dept_seq = node.get("DeptSeq")
        name = str(node.get("DeptName") or "").strip()
        parent_seq = node.get("UppDeptSeq")
        if name and dept_seq is not None and parent_seq not in (None, 0):
            departments.append({"id": str(dept_seq), "name": name})
        departments.extend(flatten_departments(node.get("children") or []))
    return departments


DEPARTMENTS = flatten_departments(ORG_TREE)
DEPARTMENT_NAMES = {item["name"] for item in DEPARTMENTS}


def load_projects() -> list[dict[str, str]]:
    payload = json.loads(PROJECTS_PATH.read_text(encoding="utf-8"))
    items = payload.get("items") if isinstance(payload, dict) else payload
    projects: list[dict[str, str]] = []
    for item in items or []:
        project_id = str(item.get("PJTNo") or "").strip()
        name = str(item.get("PJTName") or "").strip()
        if project_id and name:
            projects.append({"id": project_id, "name": name})
    return projects


PROJECTS = load_projects()


def load_accounts() -> list[dict[str, Any]]:
    payload = json.loads(ACCOUNTS_PATH.read_text(encoding="utf-8"))
    items = payload.get("items") if isinstance(payload, dict) else payload
    categories: list[dict[str, Any]] = []
    for item in items or []:
        account = str(item.get("account") or "").strip()
        if not account:
            continue
        subs = [
            {"name": str(name).strip()}
            for name in item.get("sub_accounts") or []
            if str(name).strip()
        ]
        categories.append({"account": account, "subs": subs})
    return categories


EXPENSE_CATEGORIES = load_accounts()
