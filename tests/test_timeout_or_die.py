import unittest

from timeout_or_die.cli import scan_js, scan_python


class Python(unittest.TestCase):
    def test_requests_without_timeout(self):
        code = "import requests\nrequests.get('https://example.com')\n"
        self.assertEqual(len(scan_python(code)), 1)

    def test_requests_with_timeout(self):
        code = "import requests\nrequests.get('https://example.com', timeout=5)\n"
        self.assertEqual(scan_python(code), [])

    def test_timeout_none_still_flagged(self):
        code = "import requests\nrequests.post(url, timeout=None)\n"
        self.assertEqual(len(scan_python(code)), 1)

    def test_alias_and_from_import(self):
        code = ("import subprocess as sp\nfrom httpx import get\n"
                "sp.run(['ls'])\nget(url)\n")
        self.assertEqual(len(scan_python(code)), 2)

    def test_kwargs_get_benefit_of_doubt(self):
        code = "import requests\nrequests.get(url, **opts)\n"
        self.assertEqual(scan_python(code), [])

    def test_unrelated_get_not_flagged(self):
        code = "cache = {}\ncache.get('key')\nd = {}\nd.get('x')\n"
        self.assertEqual(scan_python(code), [])

    def test_timeout_ok_comment(self):
        code = "import requests\nrequests.get(url)  # timeout-ok: local socket\n"
        self.assertEqual(scan_python(code), [])


class JavaScript(unittest.TestCase):
    def test_fetch_without_signal(self):
        self.assertEqual(len(scan_js("await fetch('/api')")), 1)

    def test_fetch_with_signal(self):
        code = "await fetch('/api', { signal: AbortSignal.timeout(5000) })"
        self.assertEqual(scan_js(code), [])

    def test_axios(self):
        self.assertEqual(len(scan_js("axios.get('/api')")), 1)
        self.assertEqual(scan_js("axios.get('/api', { timeout: 3000 })"), [])


if __name__ == "__main__":
    unittest.main()
