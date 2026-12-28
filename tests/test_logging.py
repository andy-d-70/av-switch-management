"""The log file, and what stays out of the log (no network)."""
import logging
import os
import tempfile
import unittest

from switch_overview import __main__ as cli


class LoggingTest(unittest.TestCase):
    def test_no_query_strings_in_the_request_log(self):
        record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                   ("192.0.2.5:1", "GET", "/api/sso/callback?code=one-time&state=x", "1.1", 303), None)
        self.assertTrue(cli._NoQuery().filter(record))
        self.assertEqual(record.getMessage(), '192.0.2.5:1 - "GET /api/sso/callback HTTP/1.1" 303')

    def test_background_checks_are_not_logged_when_they_succeed(self):
        def kept(method, path, status):
            record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                       ("192.0.2.5:1", method, path, "1.1", status), None)
            return cli._NoQuery().filter(record)

        self.assertFalse(kept("GET", "/api/session", 200))
        self.assertFalse(kept("GET", "/api/health?x=1", 200))
        self.assertTrue(kept("GET", "/api/session", 401))
        self.assertTrue(kept("POST", "/api/session", 200))
        self.assertTrue(kept("GET", "/api/sites", 200))
        self.assertTrue(kept("POST", "/api/health/ack-all", 200))

    def test_log_file_survives_rotation(self):
        root = logging.getLogger()
        before = list(root.handlers)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "app.log")
            cli._log_to_file(path)
            handler = next(h for h in root.handlers if h not in before)
            try:
                log = logging.getLogger("switch_overview.test")
                log.error("first")
                os.rename(path, path + ".1")                 # what logrotate does
                log.error("second")
                with open(path, encoding="utf-8") as new, open(path + ".1", encoding="utf-8") as old:
                    self.assertEqual(("second" in new.read(), "first" in old.read()), (True, True))
            finally:
                root.removeHandler(handler)
                handler.close()

    def test_unwritable_log_file_is_not_fatal(self):
        before = list(logging.getLogger().handlers)
        with self.assertLogs("switch_overview", "ERROR"):
            cli._log_to_file("/nonexistent/dir/app.log")
        self.assertEqual(logging.getLogger().handlers, before)


if __name__ == "__main__":
    unittest.main()
