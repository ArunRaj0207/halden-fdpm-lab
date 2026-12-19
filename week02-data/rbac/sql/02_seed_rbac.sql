-- Day 10 RBAC: the five roles, their permissions, 11 users and their grants.
SET search_path = halden_rbac;

INSERT INTO permissions (action, resource_type) VALUES
    ('read', 'ticket'), ('update', 'ticket'), ('assign', 'ticket'), ('read_pii', 'ticket'),
    ('read', 'customer'), ('update', 'customer'), ('read_pii', 'customer');

INSERT INTO roles (role_id, description) VALUES
    ('halden_admin',      'Halden HQ admin: everything, everywhere'),
    ('regional_manager',  'Region: read/update tickets and customers, incl. PII'),
    ('distributor_admin', 'Distributor: read/update tickets, assign technicians; customer contact only via own tickets'),
    ('technician',        'Self: read/update tickets currently assigned to them; PII only while open or <=7 days after close'),
    ('finance_auditor',   'Global read-only; no PII, no tech_notes (lacks read_pii)');

INSERT INTO role_permissions (role_id, action, resource_type)
SELECT 'halden_admin', action, resource_type FROM permissions;
INSERT INTO role_permissions (role_id, action, resource_type) VALUES
    ('regional_manager',  'read',     'ticket'),
    ('regional_manager',  'update',   'ticket'),
    ('regional_manager',  'read_pii', 'ticket'),
    ('regional_manager',  'read',     'customer'),
    ('regional_manager',  'update',   'customer'),
    ('regional_manager',  'read_pii', 'customer'),
    ('distributor_admin', 'read',     'ticket'),
    ('distributor_admin', 'update',   'ticket'),
    ('distributor_admin', 'assign',   'ticket'),
    ('distributor_admin', 'read_pii', 'ticket'),
    ('technician',        'read',     'ticket'),
    ('technician',        'update',   'ticket'),
    ('technician',        'read_pii', 'ticket'),   -- time-limited inside can()
    ('finance_auditor',   'read',     'ticket'),
    ('finance_auditor',   'read',     'customer');

INSERT INTO users (user_id, display_name) VALUES
    ('asha_admin',     'Asha (Halden HQ admin)'),
    ('ravi_rm_south',  'Ravi (regional manager, South)'),
    ('neha_rm_north',  'Neha (regional manager, North)'),
    ('vikram_rm_ne',   'Vikram (regional manager, North + East)'),
    ('kiran_da_d08',   'Kiran (distributor admin, DIST08)'),
    ('meera_da_d12',   'Meera (distributor admin, DIST12)'),
    ('arjun_t0330',    'Arjun (technician TECH0330, DIST08)'),
    ('sunil_t0344',    'Sunil (technician TECH0344, DIST08)'),
    ('farah_t0544',    'Farah (technician TECH0544, DIST12)'),
    ('priya_finance',  'Priya (finance auditor)'),
    ('guest_noroles',  'Guest (no roles)');

INSERT INTO user_roles (user_id, role_id, scope_type, scope_id) VALUES
    ('asha_admin',    'halden_admin',      'global',      NULL),
    ('ravi_rm_south', 'regional_manager',  'region',      'South'),
    ('neha_rm_north', 'regional_manager',  'region',      'North'),
    ('vikram_rm_ne',  'regional_manager',  'region',      'North'),
    ('vikram_rm_ne',  'regional_manager',  'region',      'East'),
    ('kiran_da_d08',  'distributor_admin', 'distributor', 'DIST08'),
    ('meera_da_d12',  'distributor_admin', 'distributor', 'DIST12'),
    ('arjun_t0330',   'technician',        'self',        'TECH0330'),
    ('sunil_t0344',   'technician',        'self',        'TECH0344'),
    ('farah_t0544',   'technician',        'self',        'TECH0544'),
    ('priya_finance', 'finance_auditor',   'global',      NULL);
