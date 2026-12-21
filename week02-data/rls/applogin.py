"""Day 14: the app's own login role, halden_app.

Day 11 found the gap: the app logged in as postgres (BYPASSRLS), so a request that forgot
SET LOCAL ROLE app_user saw every distributor. halden_app is a LOGIN role with
NOBYPASSRLS that inherits app_user's grants, so a forgotten SET ROLE or tenant can only
ever give 0 rows (or this tenant's rows), never another tenant's.

Secrets: the password comes from APP_DB_PASSWORD in the environment only (you put it in
.env; this code never reads .env and never prints it). The role is created with a
SCRAM-SHA-256 verifier computed here, so the plain password never appears in a SQL
statement or in the server's statement log. The app connection string is built from
SUPABASE_DB_URL with only the user and password swapped (Supabase's pooler expects
"halden_app.<project-ref>" when the admin user is "postgres.<project-ref>").
"""
import base64
import hashlib
import hmac
import os
import sys

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

APP_ROLE = "halden_app"


def has_password():
    return bool(os.environ.get("APP_DB_PASSWORD", ""))


def scram_verifier(password, iterations=4096):
    """SCRAM-SHA-256 verifier in Postgres's stored format (RFC 5802 / 7677)."""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"SCRAM-SHA-256${iterations}:{b64(salt)}${b64(stored_key)}:{b64(server_key)}"


def ensure_app_role(admin_conn):
    """Create or update halden_app and make it a member of app_user. Needs APP_DB_PASSWORD.
    admin_conn must be autocommit and logged in as the admin (postgres) role."""
    verifier = scram_verifier(os.environ["APP_DB_PASSWORD"])
    exists = admin_conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_ROLE,)).fetchone()
    if exists:
        # Only the password: ALTER ROLE ... NOSUPERUSER needs superuser even when nothing changes.
        # The attributes are set once at CREATE and checked by test_app_login_role_cannot_bypass_rls.
        admin_conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(
            sql.Identifier(APP_ROLE), sql.Literal(verifier)))
    else:
        admin_conn.execute(sql.SQL(
            "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}"
        ).format(sql.Identifier(APP_ROLE), sql.Literal(verifier)))
    admin_conn.execute(sql.SQL("GRANT app_user TO {}").format(sql.Identifier(APP_ROLE)))


def app_conninfo():
    url = os.environ.get("SUPABASE_DB_URL", "").strip()
    if not url:
        sys.exit("SUPABASE_DB_URL is not set in the environment")
    admin_user = conninfo_to_dict(url).get("user", "")
    user = f"{APP_ROLE}.{admin_user.split('.', 1)[1]}" if "." in admin_user else APP_ROLE
    return make_conninfo(url, user=user, password=os.environ["APP_DB_PASSWORD"])


def app_connect(autocommit=True):
    try:
        return psycopg.connect(app_conninfo(), autocommit=autocommit, prepare_threshold=None)
    except psycopg.OperationalError as e:
        state = getattr(e, "sqlstate", None) or "n/a"
        raise RuntimeError(f"could not log in as {APP_ROLE} ({type(e).__name__}, sqlstate {state}; "
                           "details hidden because they can contain the host). Check APP_DB_PASSWORD "
                           "and that the role exists.") from None
