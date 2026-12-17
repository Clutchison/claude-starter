"""Which scan reads a test file, for scripts/removed-tests and
scripts/squash-ticket. Imported (not run)."""
import pytest_scan
import ts_scan


def scanner_for(path):
    """The module that reads the test file at path (ts_scan or pytest_scan, by its
    TEST_FILE), or None when path is no test file of either kind."""
    if ts_scan.TEST_FILE.search(path):
        return ts_scan
    if pytest_scan.TEST_FILE.search(path):
        return pytest_scan
    return None
