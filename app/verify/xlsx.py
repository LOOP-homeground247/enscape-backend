from __future__ import annotations

import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
WB_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
CELL_REF = re.compile(r"^([A-Z]+)(\d+)$")


class XlsxError(ValueError):
    pass


def col_index(letters: str) -> int:
    value = 0
    for char in letters:
        value = value * 26 + (ord(char) - 64)
    return value - 1


def _text(node: ET.Element | None) -> str:
    if node is None:
        return ""
    return "".join(node.itertext())


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    items: list[str] = []
    for item in root.findall("m:si", NS):
        items.append(_text(item))
    return items


def _sheet_targets(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {
        rel.attrib.get("Id"): rel.attrib.get("Target", "")
        for rel in rels.findall("r:Relationship", REL_NS)
    }
    sheets: list[tuple[str, str]] = []
    for sheet in workbook.findall("m:sheets/m:sheet", NS):
        name = sheet.attrib.get("name") or ""
        rel_id = sheet.attrib.get(WB_REL)
        target = targets.get(rel_id or "", "")
        if target.startswith("/"):
            path = target.lstrip("/")
        elif target.startswith("xl/"):
            path = target
        else:
            path = f"xl/{target.lstrip('/')}"
        sheets.append((name, path))
    return sheets


def _cell_value(cell: ET.Element, shared: list[str]) -> str | float | None:
    kind = cell.attrib.get("t")
    if kind == "inlineStr":
        text = _text(cell.find("m:is", NS)).strip()
        return text or None
    raw = cell.find("m:v", NS)
    if raw is None or raw.text is None:
        return None
    text = raw.text.strip()
    if not text:
        return None
    if kind == "s":
        try:
            return shared[int(text)]
        except (ValueError, IndexError):
            return None
    if kind == "b":
        return text not in {"0", "false", "FALSE"}
    if kind in {"str", "e"}:
        return text
    try:
        number = float(text)
    except ValueError:
        return text
    return int(number) if number.is_integer() else number


def _read_sheet(archive: zipfile.ZipFile, path: str, shared: list[str]) -> list[list[object]]:
    root = ET.fromstring(archive.read(path))
    rows: dict[int, dict[int, object]] = {}
    max_col = 0
    for row in root.findall("m:sheetData/m:row", NS):
        row_idx = int(row.attrib.get("r") or 0)
        cells: dict[int, object] = {}
        for cell in row.findall("m:c", NS):
            ref = cell.attrib.get("r") or ""
            match = CELL_REF.match(ref)
            if not match:
                continue
            col = col_index(match.group(1))
            cells[col] = _cell_value(cell, shared)
            max_col = max(max_col, col)
        if cells:
            rows[row_idx] = cells
    if not rows:
        return []
    width = max_col + 1
    ordered: list[list[object]] = []
    for row_idx in range(1, max(rows) + 1):
        cells = rows.get(row_idx, {})
        ordered.append([cells.get(col) for col in range(width)])
    return ordered


def read_xlsx(data: bytes) -> list[tuple[str, list[list[object]]]]:
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise XlsxError("엑셀 파일을 읽을 수 없습니다.") from exc
    shared = _shared_strings(archive)
    sheets: list[tuple[str, list[list[object]]]] = []
    for name, path in _sheet_targets(archive):
        try:
            sheets.append((name, _read_sheet(archive, path, shared)))
        except KeyError as exc:
            raise XlsxError(f"시트 '{name}'를 읽을 수 없습니다.") from exc
    if not sheets:
        raise XlsxError("엑셀 시트가 없습니다.")
    return sheets


def pick_source_sheet(sheets: list[tuple[str, list[list[object]]]]) -> tuple[str, list[list[object]]]:
    usable = [
        (name, rows)
        for name, rows in sheets
        if "수정 후" not in name and "수정후" not in name.replace(" ", "")
    ]
    if not usable:
        raise XlsxError("수정 전 원본 시트를 찾을 수 없습니다.")
    preferred = [
        item
        for item in usable
        if any(token in item[0] for token in ("원본", "ERP", "전표", "조회"))
    ]
    return (preferred or usable)[0]
