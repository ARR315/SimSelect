"""Run with:  python -m unittest discover -s tests -v"""
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from werkzeug.security import generate_password_hash  # noqa: E402

import admin as admin_module  # noqa: E402
import db as store  # noqa: E402
from app import create_app  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PASSWORD = "correct horse battery"


class AppTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "INSTANCE_PATH": str(self.tmp / "instance"),
            "DATABASE": str(self.tmp / "test.db"),
            "UPLOAD_DIR": str(self.tmp / "uploads"),
        })
        with self.app.app_context():
            conn = store.get_db()
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?,?,?)",
                ("staff", generate_password_hash(PASSWORD), store.utc_now()),
            )
            conn.commit()
        self.client = self.app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def token(self, path="/admin/login"):
        html = self.client.get(path).get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)

    def login(self, password=PASSWORD, username="staff"):
        return self.client.post("/admin/login", data={
            "csrf_token": self.token(), "username": username, "password": password})

    def edit_form(self, **overrides):
        data = {
            "name": "MamaAnne (Birthing Simulator)", "category": "High-Fidelity Simulators / Manikins",
            "description": "", "quantity": "1", "unit": "Units", "location": "4th Floor",
            "active": "on", "capabilities": "Birthing simulation",
            "keywords": "birthing\nchildbirth", "contents": "", "links": "",
        }
        data.update(overrides)
        return data

    def api_item(self, item_id):
        return next((i for i in self.client.get("/api/equipment").get_json() if i["id"] == item_id), None)


class StartupTests(unittest.TestCase):
    def test_secret_key_is_generated_when_not_provided(self):
        """Regression: without SIMSELECT_SECRET_KEY the app must still be able to use sessions."""
        tmp = Path(tempfile.mkdtemp())
        try:
            app = create_app({"DATABASE": str(tmp / "t.db"), "INSTANCE_PATH": str(tmp / "instance")})
            self.assertTrue(app.config["SECRET_KEY"])
            self.assertEqual(app.test_client().get("/admin/login").status_code, 200)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class HttpsSettingTests(unittest.TestCase):
    def make(self, value):
        import os
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        old = os.environ.get("SIMSELECT_HTTPS")
        if value is None:
            os.environ.pop("SIMSELECT_HTTPS", None)
        else:
            os.environ["SIMSELECT_HTTPS"] = value
        self.addCleanup(lambda: os.environ.__setitem__("SIMSELECT_HTTPS", old) if old is not None
                        else os.environ.pop("SIMSELECT_HTTPS", None))
        return create_app({"SECRET_KEY": "x", "DATABASE": str(tmp / "t.db"), "INSTANCE_PATH": str(tmp / "i")})

    def test_cookie_is_secure_only_when_https_setting_is_1(self):
        self.assertFalse(self.make(None).config["SESSION_COOKIE_SECURE"])
        self.assertFalse(self.make("0").config["SESSION_COOKIE_SECURE"])
        self.assertTrue(self.make("1").config["SESSION_COOKIE_SECURE"])


class StaffCommandTests(AppTestCase):
    def run_cli(self, *args, answer=None):
        return self.app.test_cli_runner().invoke(args=list(args), input=answer)

    def usernames(self):
        with self.app.app_context():
            return [r[0] for r in store.get_db().execute("SELECT username FROM users ORDER BY username")]

    def test_create_admin_then_sign_in(self):
        result = self.run_cli("create-admin", "newperson", answer="a-long-password-1\na-long-password-1\n")
        self.assertIn("Created staff account newperson", result.output)
        self.assertEqual(self.login(username="newperson", password="a-long-password-1").status_code, 302)

    def test_create_admin_rejects_short_password(self):
        result = self.run_cli("create-admin", "shorty", answer="short\nshort\n")
        self.assertNotEqual(result.exit_code, 0)
        self.assertNotIn("shorty", self.usernames())

    def test_delete_admin_removes_account_after_confirmation(self):
        self.run_cli("create-admin", "extra", answer="a-long-password-1\na-long-password-1\n")
        result = self.run_cli("delete-admin", "extra", answer="y\n")
        self.assertIn("Deleted staff account extra", result.output)
        self.assertEqual(self.usernames(), ["staff"])
        self.assertEqual(self.login(username="extra", password="a-long-password-1").status_code, 401)

    def test_delete_admin_can_be_cancelled(self):
        result = self.run_cli("delete-admin", "staff", answer="n\n")
        self.assertIn("Nothing was deleted", result.output)
        self.assertEqual(self.usernames(), ["staff"])

    def test_delete_admin_warns_when_it_is_the_last_account(self):
        result = self.run_cli("delete-admin", "staff", answer="n\n")
        self.assertIn("ONLY account", result.output)

    def test_delete_admin_unknown_name(self):
        result = self.run_cli("delete-admin", "ghost", answer="y\n")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("no staff account named ghost", result.output)

    def test_delete_admin_name_is_not_case_sensitive(self):
        result = self.run_cli("delete-admin", "STAFF", answer="y\n")
        self.assertIn("Deleted staff account staff", result.output)


class PublicTests(AppTestCase):
    def test_seed_loaded_and_inactive_hidden(self):
        items = self.client.get("/api/equipment").get_json()
        self.assertEqual(len(items), 72)  # 74 seeded, 2 inactive
        self.assertNotIn("SIM-009", [i["id"] for i in items])

    def test_public_api_hides_internal_fields(self):
        item = self.client.get("/api/equipment").get_json()[0]
        for private in ("inventoryNotes", "verificationNotes", "updatedBy", "active", "status", "lastVerified"):
            self.assertNotIn(private, item)

    def test_index_page_has_staff_sign_in_button_in_header(self):
        page = self.client.get("/").get_data(as_text=True)
        header = page[page.index("<header"):page.index("</header>")]
        self.assertIn('href="/admin/"', header)
        self.assertIn("Staff sign in", header)

    def test_static_assets_served(self):
        self.assertEqual(self.client.get("/static/js/app.js").status_code, 200)
        self.assertEqual(self.client.get("/static/images/equipment/sim-010-01.jpg").status_code, 200)

    def test_public_page_can_be_embedded_but_admin_cannot(self):
        public = self.client.get("/")
        self.assertNotIn("frame-ancestors", public.headers["Content-Security-Policy"])
        self.assertNotIn("X-Frame-Options", public.headers)
        admin = self.client.get("/admin/login")
        self.assertIn("frame-ancestors 'none'", admin.headers["Content-Security-Policy"])
        self.assertEqual(admin.headers["X-Frame-Options"], "DENY")

    def test_search_logging_endpoint_is_gone(self):
        self.assertEqual(self.client.post("/api/search-log", json={"query": "x", "resultCount": 1}).status_code, 404)

    def test_healthz(self):
        self.assertEqual(self.client.get("/healthz").get_json(), {"status": "ok"})


class AuthTests(AppTestCase):
    def test_login_page_has_back_button_to_home(self):
        html = self.client.get("/admin/login").get_data(as_text=True)
        self.assertRegex(html, r'<a class="button secondary back" href="/">← Back to SIMSelect</a>')

    def test_admin_requires_login(self):
        for path in ("/admin/", "/admin/item/SIM-010", "/admin/export.json", "/admin/item/new",
                     "/admin/item/SIM-010/delete"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/admin/login", response.headers["Location"])

    def test_post_requires_csrf_token(self):
        self.login()
        self.assertEqual(self.client.post("/admin/item/SIM-010", data=self.edit_form()).status_code, 400)
        self.assertEqual(self.client.post("/admin/item/SIM-010/delete", data={}).status_code, 400)
        self.assertEqual(self.client.post("/admin/logout", data={"csrf_token": "wrong"}).status_code, 400)

    def test_login_wrong_password_and_unknown_user(self):
        self.assertEqual(self.login(password="nope").status_code, 401)
        self.assertEqual(self.login(username="ghost").status_code, 401)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_login_success_then_logout_returns_to_public_site(self):
        self.assertEqual(self.login().status_code, 302)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        out = self.client.post("/admin/logout", data={"csrf_token": self.token("/admin/")})
        self.assertEqual(out.headers["Location"], "/")
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_login_is_throttled_after_repeated_failures(self):
        for _ in range(5):
            self.assertEqual(self.login(password="bad").status_code, 401)
        self.assertEqual(self.login(password="bad").status_code, 429)
        self.assertEqual(self.login().status_code, 429)


class AdminTests(AppTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def post_edit(self, item_id="SIM-010", **overrides):
        data = self.edit_form(**overrides)
        data["csrf_token"] = self.token(f"/admin/item/{item_id}")
        return self.client.post(f"/admin/item/{item_id}", data=data)

    def test_list_is_plain_and_has_add_edit_delete(self):
        html = self.client.get("/admin/").get_data(as_text=True)
        self.assertIn('href="/admin/item/new"', html)
        self.assertIn('href="/admin/item/SIM-010"', html)
        self.assertIn('href="/admin/item/SIM-010/delete"', html)
        for removed in ("Needs verification", "Missing location", "Missing photo", "Searches"):
            self.assertNotIn(removed, html)

    def test_list_name_search(self):
        html = self.client.get("/admin/?q=mamaanne").get_data(as_text=True)
        self.assertIn("MamaAnne", html)
        self.assertNotIn("Defibrillator", html)

    def test_edit_updates_public_api_and_audit_log(self):
        self.assertEqual(self.post_edit(location="Room 221", quantity="3").status_code, 302)
        item = self.api_item("SIM-010")
        self.assertEqual((item["location"], item["quantity"]), ("Room 221", 3))
        with self.app.app_context():
            entry = store.recent_audit(store.get_db(), "SIM-010")[0]
        self.assertEqual(entry["username"], "staff")
        self.assertEqual(entry["changes"]["location"], ["4th Floor", "Room 221"])

    def test_edit_page_has_no_verification_controls(self):
        html = self.client.get("/admin/item/SIM-011").get_data(as_text=True)
        for removed in ("confirm_verified", "verification_notes", "inventory_notes", "Recent changes",
                        'name="status"'):
            self.assertNotIn(removed, html)

    def test_validation_errors_do_not_save(self):
        for overrides, message in (
            ({"name": ""}, "Name is required"),
            ({"quantity": "-4"}, "Quantity must be a whole number"),
            ({"quantity": "abc"}, "Quantity must be a whole number"),
            ({"links": "Demo | javascript:alert(1)"}, "must start with http"),
            ({"links": "just some words"}, "use  Title | https"),
            ({"links": "| https://x.edu"}, "use  Title | https"),
        ):
            response = self.post_edit(**overrides)
            self.assertEqual(response.status_code, 400, overrides)
            self.assertIn(message, response.get_data(as_text=True), overrides)

    def test_html_in_fields_is_escaped(self):
        self.post_edit(name="<script>alert(1)</script>")
        page = self.client.get("/admin/item/SIM-010").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_links_round_trip_including_pipes_in_titles(self):
        self.post_edit(links="Setup video | https://example.edu/v\nMamaAnne | Laerdal Medical | https://laerdal.com/x")
        links = self.api_item("SIM-010")["resources"]
        self.assertEqual([l["title"] for l in links], ["Setup video", "MamaAnne | Laerdal Medical"])
        self.assertEqual(links[1]["url"], "https://laerdal.com/x")

    def test_every_seeded_item_survives_the_edit_form(self):
        """Regression: real titles contain '|', which once made saving impossible."""
        with self.app.app_context():
            items = store.all_items(store.get_db())
        self.assertGreater(len(items), 70)
        for item in items:
            values, errors = admin_module.parse_form(admin_module.form_values(item))
            self.assertEqual(errors, [], item["id"])
            for field in ("capabilities", "contents", "keywords"):
                self.assertEqual(values[field], item[field], f"{item['id']} {field}")
            self.assertEqual([(r["title"], r["url"]) for r in values["resources"]],
                             [(r["title"], r["url"]) for r in item["resources"]], item["id"])

    def test_add_new_item(self):
        data = self.edit_form(name="New Task Trainer", category="New", quantity="2")
        data["csrf_token"] = self.token("/admin/item/new")
        response = self.client.post("/admin/item/new", data=data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin/item/SIM-075"))
        self.assertEqual(self.api_item("SIM-075")["name"], "New Task Trainer")

    def test_unchecking_show_hides_item_from_public(self):
        data = self.edit_form()
        data.pop("active")
        data["csrf_token"] = self.token("/admin/item/SIM-010")
        self.client.post("/admin/item/SIM-010", data=data)
        self.assertIsNone(self.api_item("SIM-010"))
        self.assertIn("hidden from public", self.client.get("/admin/").get_data(as_text=True))

    def test_delete_requires_confirmation_then_removes_item(self):
        page = self.client.get("/admin/item/SIM-010/delete")
        self.assertEqual(page.status_code, 200)
        self.assertIsNotNone(self.api_item("SIM-010"))  # visiting the page deletes nothing
        response = self.client.post("/admin/item/SIM-010/delete", data={"csrf_token": self.token("/admin/")})
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.api_item("SIM-010"))
        self.assertEqual(self.client.get("/admin/item/SIM-010").status_code, 404)
        with self.app.app_context():
            self.assertEqual(store.recent_audit(store.get_db(), "SIM-010")[0]["action"], "deleted")

    def test_unknown_item_is_404(self):
        self.assertEqual(self.client.get("/admin/item/NOPE").status_code, 404)
        self.assertEqual(self.client.get("/admin/item/NOPE/delete").status_code, 404)

    def upload(self, content, filename="photo.png", alt="A simulator on a stretcher", item="SIM-010"):
        return self.client.post(
            f"/admin/item/{item}/photos",
            data={"csrf_token": self.token(f"/admin/item/{item}"), "alt": alt,
                  "photo": (io.BytesIO(content), filename)},
            content_type="multipart/form-data",
        )

    def photos(self, item="SIM-010"):
        return self.api_item(item)["photos"]

    def test_upload_valid_png(self):
        before = len(self.photos())
        self.assertEqual(self.upload(PNG).status_code, 302)
        photos = self.photos()
        self.assertEqual(len(photos), before + 1)
        saved = Path(self.app.config["UPLOAD_DIR"]) / photos[-1]["src"].split("/")[-1]
        self.assertTrue(saved.exists())

    def test_upload_rejects_fake_images_and_missing_alt(self):
        before = len(self.photos())
        self.upload(b"<html>not an image</html>", filename="evil.jpg")
        self.upload(b"GIF89a....", filename="x.gif")
        self.upload(PNG, alt="")
        self.assertEqual(len(self.photos()), before)

    def test_upload_over_limit_rejected(self):
        before = len(self.photos())
        response = self.upload(PNG + b"\x00" * (5 * 1024 * 1024))
        self.assertIn(response.status_code, (302, 413))
        self.assertEqual(len(self.photos()), before)

    def test_filename_cannot_escape_upload_folder(self):
        self.upload(PNG, filename="../../../../etc/evil.png")
        folder = Path(self.app.config["UPLOAD_DIR"])
        for path in folder.rglob("*"):
            self.assertEqual(path.parent, folder)
            self.assertNotIn("evil", path.name)

    def test_make_main_and_remove_photo(self):
        self.upload(PNG, alt="second")
        self.assertEqual(len(self.photos()), 2)
        self.client.post("/admin/item/SIM-010/photos/1/primary", data={"csrf_token": self.token("/admin/item/SIM-010")})
        self.assertEqual(self.photos()[0]["alt"], "second")
        self.client.post("/admin/item/SIM-010/photos/0/remove", data={"csrf_token": self.token("/admin/item/SIM-010")})
        self.assertEqual(len(self.photos()), 1)
        self.assertEqual(self.client.post("/admin/item/SIM-010/photos/9/remove",
                                          data={"csrf_token": self.token("/admin/item/SIM-010")}).status_code, 404)

    def test_export_backup(self):
        response = self.client.get("/admin/export.json")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertEqual(len(json.loads(response.data)), 74)


if __name__ == "__main__":
    unittest.main()