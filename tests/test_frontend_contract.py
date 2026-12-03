"""Phase 6 frontend integration and asset contract checks."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class FrontendContractTests(unittest.TestCase):
    def test_base_template_exposes_csrf_token_and_mobile_viewport(self):
        base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('name="viewport"', base)
        self.assertIn('name="csrf-token"', base)

    def test_auth_forms_include_csrf_hidden_fields(self):
        for name in ("login.html", "register.html"):
            content = (ROOT / "templates" / name).read_text(encoding="utf-8")
            self.assertIn('name="csrf_token"', content)

    def test_frontend_escapes_api_values_and_sends_csrf_header(self):
        script = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function escapeHTML", script)
        self.assertIn("X-CSRFToken", script)
        self.assertIn("credentials: \"same-origin\"", script)

    def test_live_tracking_handles_gps_and_stale_locations(self):
        script = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("location_fresh", script)
        self.assertIn("watchPosition", script)
        self.assertIn("isSecureContext", script)
        self.assertIn("clearWatch", script)

    def test_admin_edit_controls_expose_existing_bus_values(self):
        template = (ROOT / "templates" / "admin.html").read_text(encoding="utf-8")
        self.assertIn('data-number="{{ bus.number|e }}"', template)
        self.assertIn('data-capacity="{{ bus.capacity }}"', template)

if __name__ == "__main__":
    unittest.main()
