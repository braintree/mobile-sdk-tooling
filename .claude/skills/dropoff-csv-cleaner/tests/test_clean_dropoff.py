import csv, json, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import clean_dropoff as cd  # noqa: E402

DAYS = ["Jan 1", "Jan 2", "Jan 3", "Jan 4"]
HEADER = ["Segment", "Row Average", "App Name;error Desc"] + DAYS


def row(app, err, days):
    return ["All Users", round(sum(days) / len(days), 2), f"{app};{err}"] + days


def write_raw(tmp, name, rows):
    p = Path(tmp) / name
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(HEADER); w.writerows(rows)
    return p


def run(tmp, name, rows):
    p = write_raw(tmp, name, rows)
    R = cd.clean(p, cd.detect_product(p), cd.detect_platform(p))
    return p, R


def braintree(url, body):
    return f"Unexpected code Response{{protocol=h2, code=403, message=, url={url}}} with body {json.dumps(body)}"


class VenmoTests(unittest.TestCase):
    def test_ios_sums_row_average_orders_apps_by_volume(self):
        with tempfile.TemporaryDirectory() as t:
            _, R = run(t, "Venmo Drop Off - iOS - x.csv", [
                row("Small", "Err one", [0, 0, 0, 4]),
                row("Big", "Err one", [4, 4, 4, 4]),
                row("Other", "The data couldn’t be read.", [2, 2, 2, 2]),
            ])
        self.assertEqual(R["cols"], ["Error instance per day", "App Name", "Error Desc"])
        self.assertEqual(R["out"][0], [5.0, "Big, Small", "Err one"])
        self.assertEqual(R["out"][1][2], "The data couldn’t be read.")  # no translation/normalization

    def test_android_unwraps_field_message_excludes_sandbox(self):
        cfg = "Request for configuration has failed: " + braintree(
            "https://api.braintreegateway.com/merchants/abc123/client_api/v1/configuration?x=1",
            {"error": {"message": "Auth invalid"}, "fieldErrors": [{"field": "f", "message": "Bad format"}]})
        nested = braintree("https://api.braintreegateway.com/merchants/zzz/client_api/v1/x",
                           {"error": {"message": "Failed"}, "fieldErrors": [{"field": "v", "fieldErrors": [{"message": "n"}]}]})
        sandbox = "Unexpected code Response{protocol=h2, code=403, message=, url=https://payments.sandbox.braintree-api.com/graphql}"
        with tempfile.TemporaryDirectory() as t:
            _, R = run(t, "Venmo Drop Off - Android - x.csv", [
                row("A", cfg, [4, 4, 4, 4]), row("B", cfg, [0, 0, 0, 4]),
                row("C", nested, [1, 1, 1, 1]), row("D", sandbox, [1, 1, 1, 1]),
            ])
        self.assertEqual(R["cols"], ["Error instance per day", "App Name", "Error Desc", "Merchant ID"])
        self.assertEqual(R["out"][0], [5.0, "A, B", "Bad format", "abc123"])
        self.assertEqual(R["out"][1][2], nested)  # nested fieldErrors: left untouched, no merchant id
        self.assertEqual(R["out"][1][3], "")
        self.assertEqual(len(R["excluded"]), 1)
        self.assertEqual(len(R["out"]), 2)


class PayPalTests(unittest.TestCase):
    def test_android_alpha_apps_exact_values_merchant_ids(self):
        e1 = braintree("https://api.braintreegateway.com/merchants/m1/client_api/v1/a",
                       {"error": {"message": "Invalid URL"}, "fieldErrors": []})
        e2 = braintree("https://api.braintreegateway.com/merchants/m2/client_api/v1/a",
                       {"error": {"message": "Invalid URL"}, "fieldErrors": []})
        sandbox = braintree("https://api.sandbox.braintreegateway.com/merchants/s1/x", {"nope": 1})
        with tempfile.TemporaryDirectory() as t:
            _, R = run(t, "PayPal Drop Off - Android - x.csv", [
                row("zeta", e1, [1, 0, 0, 0]), row("Zed", e2, [1, 0, 0, 0]), row("alpha", e1, [1, 0, 0, 0]),
                row("Sbx", sandbox, [1, 1, 1, 1]),
            ])
        self.assertEqual(R["cols"], ["Error instance per day", "App Name", "error Desc", "Merchant IDs"])
        inv = [r for r in R["out"] if r[2] == "Invalid URL"][0]
        self.assertEqual(inv[1:], ["Zed, alpha, zeta", "Invalid URL", "m1, m2"])
        self.assertAlmostEqual(inv[0], 0.75)  # 3 rows * 1/4, not rounded
        self.assertEqual(len(R["excluded"]), 1)  # sandbox rows are removed for PayPal too
        self.assertEqual(len(R["out"]), 1)

    def test_ios_translates_merges_languages_rounds(self):
        with tempfile.TemporaryDirectory() as t:
            _, R = run(t, "PayPal Drop Off - iOS - x.csv", [
                row("X", "The network connection was lost.", [10, 0, 0, 0]),
                row("Y", "Die Netzwerkverbindung wurde unterbrochen.", [1, 0, 0, 0]),
                row("Z", "ASWebAuthenticationSession failed with Impossibile completare l’operazione. "
                         "(Errore com.apple.AuthenticationServices.WebAuthenticationSession 3).", [3, 0, 0, 0]),
                row("W", "ASWebAuthenticationSession failed with The operation couldn’t be completed. "
                         "(com.apple.AuthenticationServices.WebAuthenticationSession error 3.)", [9, 0, 0, 0]),
                row("V", "The request timed out.", [1, 0, 0, 1]),
            ])
        self.assertEqual(R["cols"], ["Error instance per day", "App Name", "Error Desc", "Languages"])
        aswebs = [r for r in R["out"] if r[2].startswith("ASWeb")]
        self.assertEqual(len(aswebs), 1)
        self.assertEqual(aswebs[0][1:], ["W, Z", "ASWebAuthenticationSession failed with The operation could not be completed. "
                                         "(com.apple.AuthenticationServices.WebAuthenticationSession error 3.)", "Italian, English"])  # first appearance in raw order
        net = [r for r in R["out"] if r[2] == "The network connection was lost."][0]
        self.assertEqual(net, [2.75, "X, Y", "The network connection was lost.", "English, German"])
        self.assertEqual(R["unknown"], [])

    def test_ios_excludes_sandbox_rows(self):
        sandbox = braintree("https://api.sandbox.braintreegateway.com/merchants/s1/x", {"nope": 1})
        with tempfile.TemporaryDirectory() as t:
            _, R = run(t, "PayPal Drop Off - iOS - x.csv", [
                row("A", "The request timed out.", [4, 4, 4, 4]), row("B", sandbox, [2, 2, 2, 2])])
        self.assertEqual(len(R["excluded"]), 1)
        self.assertEqual([r[2] for r in R["out"]], ["The request timed out."])

    def test_ios_unmapped_language_is_flagged(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_raw(t, "PayPal Drop Off - iOS - x.csv", [row("Q", "Ceci est inconnu éè", [1, 1, 1, 1])])
            R = cd.clean(p, "paypal", "ios")
            self.assertEqual(len(R["unknown"]), 1)


class MainTests(unittest.TestCase):
    def test_multiple_files_output_and_raw_untouched(self):
        with tempfile.TemporaryDirectory() as t:
            a = write_raw(t, "Venmo Drop Off - iOS - a.csv", [row("A", "E", [1, 1, 1, 1])])
            b = write_raw(t, "PayPal Drop Off - Android - b.csv", [row("B", "E", [1, 1, 1, 1])])
            before = (a.read_bytes(), b.read_bytes())
            sys.argv = ["clean_dropoff.py", str(a), str(b)]
            with self.assertRaises(SystemExit) as cm:
                cd.main()
            self.assertEqual(cm.exception.code, 0)
            self.assertEqual((a.read_bytes(), b.read_bytes()), before)
            for stem in ("Venmo Drop Off - iOS - a", "PayPal Drop Off - Android - b"):
                self.assertTrue((Path(t) / "cleaned" / f"{stem} - Aggregated.csv").exists())
                audit = (Path(t) / "cleaned" / f"{stem} - Audit.txt").read_text()
                self.assertIn("-> OK", audit)

    def test_unknown_product_fails(self):
        with tempfile.TemporaryDirectory() as t:
            p = write_raw(t, "mystery.csv", [row("A", "E", [1, 1, 1, 1])])
            sys.argv = ["clean_dropoff.py", str(p)]
            with self.assertRaises(SystemExit) as cm:
                cd.main()
            self.assertEqual(cm.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
