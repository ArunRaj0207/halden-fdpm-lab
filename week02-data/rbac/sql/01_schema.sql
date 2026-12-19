-- Day 10 RBAC: schema. Everything lives in halden_rbac, NOT public, so Supabase's
-- auto-generated REST API (PostgREST on public) never exposes it.
CREATE SCHEMA IF NOT EXISTS halden_rbac;
REVOKE ALL ON SCHEMA halden_rbac FROM PUBLIC;
SET search_path = halden_rbac;

-- Business data (loaded from week02-data/halden.duckdb cln_* tables by migrate.py).
CREATE TABLE distributors (
    distributor_id text PRIMARY KEY,
    name           text NOT NULL,
    region         text NOT NULL
);
CREATE TABLE customers (                 -- full_name / phone / email are PII
    customer_id    text PRIMARY KEY,
    distributor_id text NOT NULL REFERENCES distributors,
    full_name      text,
    phone          text,
    email          text,
    city           text,
    pincode        text
);
CREATE TABLE service_tickets (          -- region is NOT stored: always derived via distributor
    ticket_id      text PRIMARY KEY,
    customer_id    text NOT NULL REFERENCES customers,
    distributor_id text NOT NULL REFERENCES distributors,
    technician_id  text,                -- the CURRENT assignee; can() reads this
    status         text NOT NULL,
    opened_at      timestamptz NOT NULL,
    closed_at      timestamptz,
    close_reason   text,
    tech_notes     text                 -- PII-bearing free text (phone numbers in ~8%)
);
CREATE INDEX ON service_tickets (technician_id);
CREATE INDEX ON service_tickets (distributor_id);
CREATE INDEX ON customers (distributor_id);

-- Permission model.
CREATE TABLE users (
    user_id      text PRIMARY KEY,
    display_name text NOT NULL
);
CREATE TABLE roles (
    role_id     text PRIMARY KEY,
    description text NOT NULL
);
CREATE TABLE permissions (
    action        text NOT NULL CHECK (action IN ('read', 'update', 'assign', 'read_pii')),
    resource_type text NOT NULL CHECK (resource_type IN ('ticket', 'customer')),
    PRIMARY KEY (action, resource_type)
);
CREATE TABLE role_permissions (
    role_id       text NOT NULL REFERENCES roles,
    action        text NOT NULL,
    resource_type text NOT NULL,
    PRIMARY KEY (role_id, action, resource_type),
    FOREIGN KEY (action, resource_type) REFERENCES permissions
);
-- scope_id meaning by scope_type:
--   global -> NULL; region -> region name; distributor -> distributor_id;
--   self   -> the user's technician_id (a technician acts on tickets assigned to them)
CREATE TABLE user_roles (
    user_id    text NOT NULL REFERENCES users,
    role_id    text NOT NULL REFERENCES roles,
    scope_type text NOT NULL CHECK (scope_type IN ('global', 'region', 'distributor', 'self')),
    scope_id   text,
    CHECK ((scope_type = 'global') = (scope_id IS NULL))
);
CREATE UNIQUE INDEX user_roles_uniq ON user_roles (user_id, role_id, scope_type, coalesce(scope_id, ''));
