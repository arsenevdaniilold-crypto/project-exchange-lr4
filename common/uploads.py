"""Проверка формата и размера учебных документов перед загрузкой."""

from pathlib import PurePath
from typing import BinaryIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zlib import error as DecompressionError

from olefile import OleFileIO


MAX_DOCUMENT_SIZE = 15 * 1024 * 1024
OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_SIGNATURE = b"PK\x03\x04"
OPEN_XML_DOCUMENTS = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
}
ALLOWED_EXTENSIONS = {".doc", ".xls", *OPEN_XML_DOCUMENTS}
CONTENTS_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_RELATIONSHIPS = {
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument",
}
MAX_METADATA_SIZE = 256 * 1024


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
            relationships = _metadata(archive, "_rels/.rels")
            content_types = _metadata(archive, "[Content_Types].xml")
            document_parts = [
                node for node in relationships.findall(f"{{{RELATIONSHIPS_NS}}}Relationship")
                if node.get("Type") in OFFICE_RELATIONSHIPS
            ]
            if len(document_parts) != 1 or document_parts[0].get("TargetMode") == "External":
                return False
            target = document_parts[0].attrib["Target"].lstrip("/")
            archive.getinfo(target)
            return any(
                node.get("PartName") == f"/{target}" and node.get("ContentType") == OPEN_XML_DOCUMENTS[extension]
                for node in content_types.findall(f"{{{CONTENTS_NS}}}Override")
            )
    except (BadZipFile, DecompressionError, ElementTree.ParseError, EOFError, KeyError, OSError, ValueError, RuntimeError):
        return False


def _metadata(archive: ZipFile, name: str) -> ElementTree.Element:
    entry = archive.getinfo(name)
    if entry.file_size > MAX_METADATA_SIZE:
        raise ValueError("Слишком большой файл описания Office.")
    data = archive.read(entry)
    if b"<!DOCTYPE" in data.upper():
        raise ValueError("Недопустимое описание Office.")
    return ElementTree.fromstring(data)


def _is_office_binary(stream: BinaryIO, extension: str) -> bool:
    try:
        with OleFileIO(stream) as document:
            # Use directory entries without loading WordDocument or Workbook into memory.
            streams = {parts[0] for parts in document.listdir() if len(parts) == 1}
            has_word = "WordDocument" in streams and bool({"0Table", "1Table"} & streams)
            has_excel = bool({"Workbook", "Book"} & streams)
            return has_word and not has_excel if extension == ".doc" else has_excel and not has_word
    except (OSError, TypeError, ValueError):
        return False
