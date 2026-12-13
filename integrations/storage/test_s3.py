import os
import tracemalloc
from tempfile import TemporaryFile
from time import monotonic
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import ObjectNotFound, StorageUnavailable, new_file_key, storage_from_environment


class ConfigurationTest(TestCase):
    def test_missing_configuration_uses_public_error(self):
        with patch.dict(os.environ, {"S3_ENDPOINT": ""}):
            with self.assertRaises(StorageUnavailable):
                storage_from_environment()


@skipUnless(os.environ.get("TEST_LOCAL_S3") == "1", "Нет локального стенда S3")
class LocalStorageTest(TestCase):
    def test_round_trip_with_bounded_memory(self):
        storage = storage_from_environment()
        key = new_file_key()
        self.addCleanup(storage.delete, key)
        self.assertNotEqual(key, new_file_key())
        self.assertEqual(list(storage.list(key)), [])
        chunk_size = 64 * 1024
        with TemporaryFile() as original:
            for _ in range(15 * 1024 * 1024 // chunk_size):
                original.write(os.urandom(chunk_size))
            original.seek(0)
            tracemalloc.start()
            try:
                storage.put(key, original)
                _, peak_memory = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertLess(peak_memory, 5 * 1024 * 1024, f"Пиковая память: {peak_memory}")
            print(f"Пиковый рост отслеживаемой памяти Python при записи: {peak_memory} Б.")
            self.assertEqual(list(storage.list(key)), [key])
            original.seek(0)
            with storage.get(key) as stored:
                for block in iter(lambda: original.read(chunk_size), b""):
                    self.assertEqual(stored.read(len(block)), block)
                self.assertEqual(stored.read(1), b"")
        storage.delete(key)
        self.assertEqual(list(storage.list(key)), [])
        with self.assertRaises(ObjectNotFound):
            with storage.get(key):
                self.fail("Объект остался доступен после удаления.")

    def test_connection_failure_is_returned_within_ten_seconds(self):
        with patch.dict(os.environ, {"S3_ENDPOINT": "http://127.0.0.1:1"}):
            storage = storage_from_environment()
        with TemporaryFile() as stream:
            start = monotonic()
            with self.assertRaises(StorageUnavailable):
                storage.put(new_file_key(), stream)
            elapsed = monotonic() - start
        self.assertLess(elapsed, 10)
        print(f"Отказ локального подключения получен за {elapsed:.3f} с.")
