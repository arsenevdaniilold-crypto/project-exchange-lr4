"""Проверка формата и размера учебных документов перед загрузкой."""

from pathlib import PurePath
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

from olefile import OleFileIO


MAX_DOCUMENT_SIZE = 15 * 1024 * 1024
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_SIGNATURE = b"PK\x03\x04"
OPEN_XML_DOCUMENTS = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
}
ALLOWED_EXTENSIONS = {".doc", ".xls", *OPEN_XML_DOCUMENTS}


class UploadValidationError(ValueError):
    """Некорректный файл, сообщение об ошибке можно показать пользователю."""


def validate_document(name: str, stream: BinaryIO) -> None:
    """Проверить документ из формы. Поток остаётся на исходной позиции."""
    extension = PurePath(name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise UploadValidationError("Недопустимый формат файла. Выберите DOC, DOCX, XLS или XLSX.")

    original_position = stream.tell()
    try:
        size = stream.seek(0, 2)
        if size > MAX_DOCUMENT_SIZE:
            raise UploadValidationError("Размер файла превышает 15 МБ.")
        stream.seek(0)
        signature = stream.read(8)
        stream.seek(0)
        if extension in OPEN_XML_DOCUMENTS:
            valid = signature.startswith(ZIP_SIGNATURE) and _is_open_xml(stream, extension)
        else:
            valid = signature == OLE_SIGNATURE and _is_office_binary(stream, extension)
        if not valid:
            raise UploadValidationError("Содержимое файла не соответствует его расширению.")
    finally:
        stream.seek(original_position)


def _is_open_xml(stream: BinaryIO, extension: str) -> bool:
    try:
        with ZipFile(stream) as archive:
            entries = set(archive.namelist())
            required = {"[Content_Types].xml", "_rels/.rels", OPEN_XML_DOCUMENTS[extension]}
            return required <= entries
    except (BadZipFile, OSError):
        return False


def _is_office_binary(stream: BinaryIO, extension: str) -> bool:
    try:
        with OleFileIO(stream) as document:
            if extension == ".doc":
                return document.exists("WordDocument") and _word_signature(document)
            for name in ("Workbook", "Book"):
                if document.exists(name):
                    with document.openstream(name) as workbook:
                        return workbook.read(2) in (b"\x09\x08", b"\x09\x04", b"\x09\x02", b"\x09\x00")
            return False
    except (OSError, ValueError):
        return False


def _word_signature(document: OleFileIO) -> bool:
    with document.openstream("WordDocument") as word:
        return word.read(2) == b"\xec\xa5"
