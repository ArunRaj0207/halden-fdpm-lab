-- Day 12 step 3: redact_pii(text). Order matters: emails, then 12-digit IDs, then phones,
-- so a 12-digit number is never half-eaten by the phone pattern.
--   [EMAIL]  local@domain.tld
--   [ID]     12 digits, Aadhaar-like: first digit 2-9, optional single space or dash
--            between the 4-digit groups (Aadhaar never starts with 0 or 1). Not preceded by
--            '+': without that, '+919876543210' (+91 then a mobile, a DATA_CARD format)
--            became '+[ID]'. A bare '919876543210' (91 without '+') is still read as [ID].
--   [PHONE]  DATA_CARD.md formats only: optional +91 / +91- / "+91 " / 0 prefix, then
--            10 digits starting 6-9, optional single space after the 5th digit
-- (?<![0-9]) and (?![0-9]) stop matches inside longer digit runs. Letters around the
-- number do NOT stop a match: "SN7654321098X" is redacted (see the hard set).
CREATE FUNCTION halden_rbac.redact_pii(note text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
RETURN regexp_replace(
         regexp_replace(
           regexp_replace(note,
             $re$[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$re$, '[EMAIL]', 'g'),
           $re$(?<![0-9+])[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?![0-9])$re$, '[ID]', 'g'),
         $re$(?<![0-9])(\+91[ -]?|0)?[6-9][0-9]{4} ?[0-9]{5}(?![0-9])$re$, '[PHONE]', 'g');
