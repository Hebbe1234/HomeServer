-- The view Grafana reads: a whitelist of hub sources, with check-in notes removed. Idempotent.
-- Applied by deploy/deploy.sh after every healthy deploy (when the view already exists) and by
-- deploy/grafana-db-reader.sh. Add a new source to the list in the same PR as its dashboard panel
-- (tests/deploy/test_grafana_provisioning.py fails otherwise). CREATE OR REPLACE keeps the grants.
CREATE OR REPLACE VIEW grafana_records AS
  SELECT id, source, kind, external_id,
         CASE WHEN source = 'checkin' THEN payload - 'note' ELSE payload END AS payload,
         observed_at
  FROM records
  WHERE source IN ('weather', 'todoist', 'electricity', 'server', 'fuel', 'library', 'github', 'garmin', 'instapaper', 'ynab', 'network', 'whats_on', 'checkin', 'commute', 'claude_usage', 'storygraph');
