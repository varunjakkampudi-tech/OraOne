"""Office-package expansion guard coverage for every accepted Office type.

The document pipeline accepts .docx, .xlsx, .xlsm and .pptx (see
``app.services.quotas.validate_document_type``) and parses .xlsm with the
spreadsheet extractor. The zip-expansion guard must therefore inspect
.xlsm packages exactly like the other Office formats, on both the upload
route and the Drive sync path that share ``assert_office_package_safe``.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from fastapi import HTTPException

from app.services import quotas
from app.services.upload_limits import assert_office_package_safe

_XLSM_MIME = "application/vnd.ms-excel.sheet.macroenabled.12"


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _expansion_bomb() -> bytes:
    # 4 MiB of zeros compresses to a few KB: member ratio far above the cap.
    bomb = _zip_bytes({"xl/worksheets/sheet1.xml": b"\x00" * (4 * 1024 * 1024)})
    assert len(bomb) < 64 * 1024
    return bomb


def test_xlsm_is_an_accepted_document_type() -> None:
    # Reachability: the upload/sync type gate admits .xlsm packages, so the
    # expansion guard is the only thing standing between them and the parser.
    quotas.validate_document_type("sheet.xlsm", _XLSM_MIME, _expansion_bomb())


@pytest.mark.parametrize(
    "filename",
    ["report.docx", "sheet.xlsx", "sheet.xlsm", "deck.pptx", "SHEET.XLSM"],
)
def test_expansion_bomb_refused_for_every_office_extension(filename: str) -> None:
    with pytest.raises(HTTPException) as exc:
        assert_office_package_safe(filename, _expansion_bomb())
    assert exc.value.status_code == 413


def test_xlsm_with_non_zip_content_is_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        assert_office_package_safe("fake.xlsm", b"plain text, not a package")
    assert exc.value.status_code == 422


def test_legitimate_xlsm_package_passes() -> None:
    package = _zip_bytes(
        {
            "[Content_Types].xml": b"<Types/>",
            "xl/workbook.xml": b"<workbook/>" * 100,
            "xl/worksheets/sheet1.xml": b"<worksheet/>" * 100,
        }
    )
    assert_office_package_safe("sheet.xlsm", package)
