"""Проверки TASK-035 на реальных документах и ошибках загрузки."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryFile
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from zlib import error as DecompressionError

from common.uploads import MAX_DOCUMENT_SIZE, UploadValidationError, validate_document


FIXTURES = Path(__file__).with_name("fixtures")


class UploadValidationTests(TestCase):
    def test_accepts_real_word_and_excel_formats_and_preserves_position(self):
        for extension in ("doc", "docx", "xls", "xlsx"):
            name = f"sample.{extension}"
            with self.subTest(extension=extension), (FIXTURES / name).open("rb") as stream:
                stream.seek(5)
                validate_document(name, stream)
                self.assertEqual(stream.tell(), 5)

    def test_rejects_unsupported_extension(self):
        with self.assertRaisesRegex(UploadValidationError, "Недопустимый формат"):
            validate_document("work.pdf", BytesIO(b"%PDF-1.7"))

    def test_rejects_mismatched_word_and_excel_formats(self):
        for actual, submitted in (("xlsx", "docx"), ("doc", "xls")):
            with self.subTest(actual=actual), (FIXTURES / f"sample.{actual}").open("rb") as stream:
                with self.assertRaisesRegex(UploadValidationError, "не соответствует"):
                    validate_document(f"work.{submitted}", stream)

    def test_rejects_corrupted_archive(self):
        with self.assertRaisesRegex(UploadValidationError, "не соответствует"):
            validate_document("work.docx", BytesIO(b"PK\x03\x04incomplete"))

    def test_rejects_word_template_renamed_to_docx(self):
        template = BytesIO()
        with ZipFile(FIXTURES / "sample.docx") as document, ZipFile(template, "w") as archive:
            for entry in document.infolist():
                data = document.read(entry)
                if entry.filename == "[Content_Types].xml":
                    data = data.replace(b"wordprocessingml.document.main+xml", b"wordprocessingml.template.main+xml")
                archive.writestr(entry.filename, data)
        with self.assertRaisesRegex(UploadValidationError, "не соответствует"):
            validate_document("renamed.docx", template)

    def test_metadata_read_errors_have_a_user_facing_reason(self):
        for error in (DecompressionError, EOFError):
            with self.subTest(error=error), (FIXTURES / "sample.docx").open("rb") as stream:
                with patch.object(ZipFile, "read", side_effect=error):
                    with self.assertRaisesRegex(UploadValidationError, "не соответствует"):
                        validate_document("work.docx", stream)

    def test_rejects_large_file_before_inspecting_content(self):
        with TemporaryFile() as stream:
            stream.truncate(MAX_DOCUMENT_SIZE + 1)
            with self.assertRaisesRegex(UploadValidationError, "превышает 15 МБ"):
                validate_document("work.docx", stream)
            self.assertEqual(stream.tell(), 0)
