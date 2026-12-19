-- Day 13: halden_perf holds the 300k slice for timing. Separate from halden_rbac
-- (Days 10-12), so nothing here touches the RLS / PII setup.
-- Only the columns the six Day 9 queries read are loaded: the full slice is 363 MB in
-- Postgres, too close to Supabase's 500 MB free cap. This also keeps names, phones,
-- emails and tech_notes out of Supabase altogether (data minimisation, Day 12).
-- Primary keys only, no secondary indexes: step 6 starts from what a fresh load gives you.
DROP SCHEMA IF EXISTS halden_perf CASCADE;
CREATE SCHEMA halden_perf;
REVOKE ALL ON SCHEMA halden_perf FROM PUBLIC;
SET search_path = halden_perf;

CREATE TABLE cln_distributors (
    distributor_id text PRIMARY KEY, name text, region text, state text);
CREATE TABLE cln_products (
    sku text PRIMARY KEY, name text, category text, warranty_months int);
CREATE TABLE cln_customers (
    customer_id text PRIMARY KEY, distributor_id text, master_id text);
CREATE TABLE cln_warranty_registrations (
    registration_id text PRIMARY KEY, customer_id text, sku text, serial_no text,
    purchase_date date);
CREATE TABLE cln_service_tickets (
    ticket_id text PRIMARY KEY, customer_id text, registration_id text, distributor_id text,
    status text, priority text, opened_at timestamp, updated_at timestamp, closed_at timestamp,
    closed_before_opened boolean, close_reason text, technician_id text, issue_category text,
    version int);
CREATE TABLE cln_ticket_events (
    event_id text PRIMARY KEY, ticket_id text, from_status text, to_status text, ts timestamp);
