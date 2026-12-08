from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.history.attachments import profile_delimited


class HistoryAttachmentProfileTests(unittest.TestCase):
    def test_archive_limits_and_failed_cache_cleanup(self):
        import io
        import zipfile
        from unittest.mock import patch
        from cumcm_lab.history import archives
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "sample.zip"
            with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("data.csv", "a,b\n1,2\n")
            result = archives.extract_archive(source, root / "normal")
            self.assertEqual((Path(result.extracted_root) / "data.csv").read_text(), "a,b\n1,2\n")
            for key, limit, reason in (("MAX_MEMBERS", 0, "member_count"),
                                       ("MAX_MEMBER_BYTES", 4, "member_bytes"),
                                       ("MAX_TOTAL_BYTES", 4, "total_bytes"),
                                       ("MAX_COMPRESSION_RATIO", 0, "compression_ratio")):
                with self.subTest(key=key), patch.object(archives, key, limit):
                    cache = root / key
                    with self.assertRaisesRegex(ValueError, "ARCHIVE_RESOURCE_LIMIT:" + reason):
                        archives.extract_archive(source, cache)
                    self.assertFalse(list(cache.rglob(".complete")))
                    self.assertFalse(list(cache.rglob("data.csv")))
            # A lying stream is checked by actual bytes, not just directory metadata.
            with patch.object(archives, "MAX_MEMBER_BYTES", 16), patch.object(
                    zipfile.ZipFile, "open", return_value=io.BytesIO(b"x" * 32)):
                with self.assertRaisesRegex(ValueError, "ARCHIVE_RESOURCE_LIMIT:member_bytes"):
                    archives.extract_archive(source, root / "lying")
                self.assertFalse(list((root / "lying").rglob(".complete")))

    def test_csv_profile_uses_actual_rows_columns_missing_and_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sample.csv"
            path.write_text("time,id,value\n2025-01-01,a,1\n2025-01-02,b,\n2025-01-02,b,\n", encoding="utf-8")
            profile = profile_delimited(path)
            sheet = profile["sheets"][0]
            self.assertEqual(sheet["row_count"], 4)
            self.assertEqual(sheet["data_row_count"], 3)
            self.assertEqual(sheet["column_count"], 3)
            self.assertEqual(sheet["missing_count"], 2)
            self.assertEqual(sheet["duplicate_rows"], 1)
            self.assertIn("time", sheet["time_columns"])


if __name__ == "__main__":
    unittest.main()
