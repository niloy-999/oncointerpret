"""Tests for stdlib-only API modules. Runnable without FastAPI/SQLAlchemy installed."""
import json
import unittest
from datetime import datetime, timedelta, timezone

from app.core import rbac
from app.core.ratelimit import SlidingWindowLimiter
from app.core.security import TokenError, create_token, decode_token, hash_password, validate_password_strength, verify_password, _b64e
from app.services import metrics

FAST = dict(n=2**10, r=8, p=1)  # fast scrypt params for tests only


class Passwords(unittest.TestCase):
    def test_roundtrip_and_salt(self):
        h1, h2 = hash_password("correct horse battery", **FAST), hash_password("correct horse battery", **FAST)
        self.assertNotEqual(h1, h2)
        self.assertTrue(verify_password("correct horse battery", h1))
        self.assertFalse(verify_password("wrong password!!", h1))

    def test_malformed_hashes_never_raise(self):
        for bad in ["", "x", "bcrypt$1$2$3$a$b", "scrypt$a$b$c$d$e", "scrypt$1024$8$1$!!$!!"]:
            self.assertFalse(verify_password("pw", bad))

    def test_default_cost_params_are_strong_and_verifiable(self):
        h = hash_password("a-long-enough-pass")
        self.assertTrue(h.startswith("scrypt$32768$8$1$"))
        self.assertTrue(verify_password("a-long-enough-pass", h))

    def test_strength_policy(self):
        self.assertIsNotNone(validate_password_strength("short"))
        self.assertIsNotNone(validate_password_strength("aaaaaaaaaaaaaaaa"))
        self.assertIsNone(validate_password_strength("a-reasonable-passphrase"))


class Tokens(unittest.TestCase):
    S = "unit-test-secret-which-is-long-enough-1234567890"

    def test_roundtrip(self):
        t = create_token({"sub": "u1"}, self.S, 60, now=1000)
        c = decode_token(t, self.S, now=1030)
        self.assertEqual((c["sub"], c["exp"]), ("u1", 1060))

    def test_expired_tampered_wrong_secret(self):
        t = create_token({"sub": "u1"}, self.S, 60, now=1000)
        with self.assertRaises(TokenError):
            decode_token(t, self.S, now=1061)
        with self.assertRaises(TokenError):
            decode_token(t, "another-secret-another-secret-another", now=1010)
        h, p, s = t.split(".")
        forged = _b64e(json.dumps({"sub": "admin", "exp": 9_999_999_999}).encode())
        with self.assertRaises(TokenError):
            decode_token(f"{h}.{forged}.{s}", self.S, now=1010)

    def test_alg_none_and_garbage_rejected(self):
        head = _b64e(json.dumps({"alg": "none", "typ": "JWT"}).encode())
        body = _b64e(json.dumps({"sub": "u1", "exp": 9_999_999_999}).encode())
        for tok in [f"{head}.{body}.", f"{head}.{body}.AAAA", "not.a.jwt", "x", ""]:
            with self.assertRaises(TokenError):
                decode_token(tok, self.S, now=1)

    def test_unique_jti(self):
        a, b = create_token({"sub": "u"}, self.S, 60), create_token({"sub": "u"}, self.S, 60)
        self.assertNotEqual(decode_token(a, self.S)["jti"], decode_token(b, self.S)["jti"])


class Rbac(unittest.TestCase):
    def test_matrix(self):
        self.assertTrue(rbac.has_permission(["admin"], "anything:at-all"))
        self.assertTrue(rbac.has_permission(["analyst"], "analysis:run"))
        self.assertFalse(rbac.has_permission(["analyst"], "review:write"))
        self.assertTrue(rbac.has_permission(["reviewer"], "review:write"))
        self.assertFalse(rbac.has_permission(["reviewer"], "analysis:run"))
        for perm in ("analysis:run", "review:write", "file:upload", "case:write", "report:generate", "export:download"):
            self.assertFalse(rbac.has_permission(["viewer"], perm), perm)
        self.assertTrue(rbac.has_permission(["viewer"], "variant:read"))
        self.assertTrue(rbac.has_permission(["analyst"], "note:write") and rbac.has_permission(["reviewer"], "note:write"))
        self.assertFalse(rbac.has_permission(["viewer"], "note:write"))

    def test_unknown_role_has_nothing_and_union(self):
        self.assertFalse(rbac.has_permission(["ghost"], "variant:read"))
        self.assertTrue(rbac.has_permission(["viewer", "reviewer"], "review:write"))
        self.assertFalse(rbac.has_permission([], "variant:read"))


class RateLimit(unittest.TestCase):
    def test_window(self):
        r = SlidingWindowLimiter(3, 10)
        self.assertEqual([r.allow("a", now=t) for t in (0, 1, 2, 3)], [True, True, True, False])
        self.assertTrue(r.allow("b", now=3))
        self.assertTrue(r.allow("a", now=11))  # window slid


class Metrics(unittest.TestCase):
    NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)

    def test_pct_delta_never_infinite(self):
        self.assertIsNone(metrics.pct_delta(5, 0))
        self.assertIsNone(metrics.pct_delta(None, 3))
        self.assertEqual(metrics.pct_delta(112, 100), 12.0)
        self.assertEqual(metrics.pct_delta(82, 100), -18.0)

    def test_daily_series_zero_filled_and_windowed(self):
        ts = [self.NOW, self.NOW - timedelta(days=2, hours=5), self.NOW - timedelta(days=40)]
        labels, counts = metrics.daily_series(ts, self.NOW, 30)
        self.assertEqual((len(labels), labels[-1], counts[-1], counts[-3], sum(counts)), (30, "2026-12-08", 1, 1, 2))

    def test_rates_and_means(self):
        self.assertIsNone(metrics.success_rate(0, 0))
        self.assertEqual(metrics.success_rate(2, 1), 66.7)
        self.assertIsNone(metrics.mean([]))
        self.assertEqual(metrics.mean([1, 2]), 1.5)
        self.assertIsNone(metrics.duration_seconds(None, self.NOW))
        self.assertEqual(metrics.duration_seconds(self.NOW, self.NOW + timedelta(seconds=3)), 3.0)

    def test_split_windows(self):
        cur, prev = metrics.split_windows(self.NOW, 30)
        self.assertEqual((self.NOW - cur).days, 30)
        self.assertEqual((cur - prev).days, 30)


if __name__ == "__main__":
    unittest.main()
