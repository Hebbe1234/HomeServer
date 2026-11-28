-- The view Grafana reads: a whitelist of hub sources, with check-in notes removed. Idempotent.
-- Applied by deploy/deploy.sh after every healthy deploy (when the view already exists) and by
-- deploy/grafana-db-reader.sh. Add a new source to the list in the same PR as its dashboard panel
-- (tests/deploy/test_grafana_provisioning.py fails otherwise). CREATE OR REPLACE keeps the grants.
CREATE OR REPLACE VIEW grafana_records AS
  SELECT id, source, kind, external_id,
         CASE WHEN source = 'checkin' THEN payload - 'note'
              WHEN source = 'letterboxd' THEN payload - 'review_text'
              ELSE payload END AS payload,
         observed_at
  FROM records
  WHERE source IN ('weather', 'todoist', 'electricity', 'server', 'fuel', 'library', 'github', 'garmin', 'instapaper', 'ynab', 'network', 'whats_on', 'checkin', 'commute', 'claude_usage', 'storygraph', 'letterboxd');

-- Auth monitoring (#549). Metadata only: never token hashes, session ids, subjects or emails.
-- The tables come from migrations 0007-0009, which have run by the time this file is applied.
CREATE OR REPLACE VIEW grafana_auth_events AS
  SELECT at, event, client, path, reason, status, proxied FROM auth_event;
CREATE OR REPLACE VIEW grafana_auth_tokens AS
  SELECT id, name, scope, created_at, expires_at, last_used_at, revoked_at FROM api_token;
CREATE OR REPLACE VIEW grafana_auth_sessions AS
  SELECT created_at, last_seen_at, expires_at, revoked_at FROM auth_session;
