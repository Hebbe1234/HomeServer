-- The view Grafana reads: a whitelist of hub sources, with check-in notes removed. Idempotent.
-- Applied by deploy/deploy.sh after every healthy deploy (when the view already exists) and by
-- deploy/grafana-db-reader.sh. Add a new source to the list in the same PR as its dashboard panel
-- (tests/deploy/test_grafana_provisioning.py fails otherwise). CREATE OR REPLACE keeps the grants.
CREATE OR REPLACE VIEW grafana_records AS
  SELECT id, source, kind,
         -- meals: the week only, not the item text; the cast keeps the column type (varchar(255))
         (CASE WHEN source = 'meals' THEN split_part(external_id, '|', 1)
               ELSE external_id END)::varchar(255) AS external_id,
         CASE WHEN source = 'checkin' THEN payload - 'note'
              WHEN source = 'letterboxd' THEN payload - 'review_text'
              WHEN source = 'github' AND kind = 'merged_pr' THEN payload - 'title'
              WHEN source = 'autopsy' THEN payload - 'title' - 'keys'  -- verdict label only
              WHEN source = 'ynab' AND kind = 'transaction'
                THEN payload - 'amount' - 'category_id' - 'category_name' - 'splits'
              WHEN source = 'ynab' AND kind = 'subscription'
                THEN jsonb_build_object('payee', payload->'payee', 'amount', payload->'amount',
                                        'cadence', payload->'cadence')
              ELSE payload END AS payload,
         observed_at
  FROM records
  WHERE source IN ('weather', 'todoist', 'electricity', 'server', 'fuel', 'library', 'github', 'garmin', 'instapaper', 'ynab', 'network', 'whats_on', 'checkin', 'commute', 'claude_usage', 'storygraph', 'letterboxd', 'jellyfin', 'weather_forecast', 'runway', 'space_weather', 'spoken_brief', 'ui_engagement', 'pencilled', 'nature', 'vault', 'light', 'streaming', 'arr', 'fjord', 'edition', 'climate', 'inflation', 'data_diet', 'agent_runs', 'guest_mode', 'meter', 'line', 'dark_launches', 'meals', 'unblock', 'news', 'lumps', 'autopsy', 'detour', 'folketing', 'simkl', 'obsidian');

-- Auth monitoring (#549). Metadata only: never token hashes, session ids, subjects or emails.
-- The tables come from migrations 0007-0009, which have run by the time this file is applied.
CREATE OR REPLACE VIEW grafana_auth_events AS
  SELECT at, event, client, path, reason, status, proxied FROM auth_event;
CREATE OR REPLACE VIEW grafana_auth_tokens AS
  SELECT id, name, scope, created_at, expires_at, last_used_at, revoked_at FROM api_token;
CREATE OR REPLACE VIEW grafana_auth_sessions AS
  SELECT created_at, last_seen_at, expires_at, revoked_at FROM auth_session;

-- What's on drift sentinel (#635): per adapter run stats (counts only, no event content).
-- The table comes from migration 0010.
CREATE OR REPLACE VIEW grafana_whats_on_run_stat AS
  SELECT adapter, at, events, valid_share, median_span_days FROM whats_on_run_stat;
-- A view that is new on this deploy has no grant yet (CREATE OR REPLACE only keeps existing ones).
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_whats_on_run_stat TO grafana_ro;
  END IF;
END $$;

-- Welfare watch (#755): the current level and since when only, never signals or timestamps of
-- the owner's activity. The table comes from migration 0015.
CREATE OR REPLACE VIEW grafana_welfare_state AS
  SELECT level, since FROM welfare_state;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_welfare_state TO grafana_ro;
  END IF;
END $$;

-- Data completeness (#793): one row per source run, without the error text (it can quote
-- responses or paths). The table comes from migrations 0017 and 0018.
CREATE OR REPLACE VIEW grafana_source_run AS
  SELECT source, started_at, ok, records, backfill FROM source_run;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_source_run TO grafana_ro;
  END IF;
END $$;

-- Tripwires (#876): when a rule was set, fired or cancelled, never its text, predicate or value.
-- The table comes from migrations 0020 and 0022.
CREATE OR REPLACE VIEW grafana_tripwire AS
  SELECT id, source, created_at, fired_at, cancelled_at, rearm FROM tripwire;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_tripwire TO grafana_ro;
  END IF;
END $$;

-- Drop box (#885): when things were shared and what became of them; never the text, URL, app or
-- archive path of a capture. The only trace of the app is whether it came in by mail. The table
-- comes from migrations 0021 and 0023.
CREATE OR REPLACE VIEW grafana_capture AS
  SELECT id, kind, created_at, status, (app = 'mail') AS via_mail FROM capture;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_capture TO grafana_ro;
  END IF;
END $$;

-- Errata (#951): how each claim was graded, never the claim value or the grader key. The table
-- comes from migration 0026.
CREATE OR REPLACE VIEW grafana_claim AS
  SELECT kind, subject_date, made_at, graded_at, outcome, detail FROM claim;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_claim TO grafana_ro;
  END IF;
END $$;

-- Quiet failure sentinel (#960): per source field and day, how many records had it filled. Counts
-- only, never record content. The table comes from migration 0027.
CREATE OR REPLACE VIEW grafana_field_fill AS
  SELECT source, field, day, filled, total FROM field_fill;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_field_fill TO grafana_ro;
  END IF;
END $$;

-- Rut detector (#968): the weekly novelty index per domain with its counts, never the titles or
-- places behind them. The table comes from migration 0028.
CREATE OR REPLACE VIEW grafana_novelty_snapshot AS
  SELECT week_start, domain, "index", new, "distinct" FROM novelty_snapshot;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_novelty_snapshot TO grafana_ro;
  END IF;
END $$;

-- Exposure ledger (#1001): reads per day, token and sensitivity from the rollup, aggregates only.
-- Never the raw mcp_call rows (argument hashes, timings) and not the tool names either.
-- The table comes from migration 0030.
CREATE OR REPLACE VIEW grafana_mcp_exposure AS
  SELECT day, token_name, sensitivity, sum(calls)::int AS calls, sum(errors)::int AS errors
  FROM mcp_call_daily GROUP BY day, token_name, sensitivity;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_mcp_exposure TO grafana_ro;
  END IF;
END $$;

-- Wish log (#880): when an MCP call or search happened, its kind, tool or search name, how it went
-- and how long it took. Never the normalised search term (what was asked). The table comes from
-- migration 0031.
CREATE OR REPLACE VIEW grafana_wish_event AS
  SELECT ts, kind, name, outcome, duration_ms FROM wish_event;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_wish_event TO grafana_ro;
  END IF;
END $$;

-- Taste ledger (#860): how idea issues were treated, by theme. Only the outcome, the theme tags and
-- the created/decided dates; never the title, the owner's quote or the issue number. Rows the owner
-- struck out are left out, like in the ledger's own stats. The table comes from migration 0033.
CREATE OR REPLACE VIEW grafana_taste_decision AS
  SELECT outcome, themes, created_at, decided_at FROM taste_decision WHERE NOT struck;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_taste_decision TO grafana_ro;
  END IF;
END $$;

-- Normals (#929): the climate band per calendar day, derived from the stored base years: the 10th, 50th
-- and 90th percentile of the daily mean temperature within +/-7 days of the day, over all base years
-- (the same window the unusual-day rule uses; 29 February counts as 28 February). Only the band, never
-- the individual days. The table comes from migration 0035.
CREATE OR REPLACE VIEW grafana_climate_normal AS
  SELECT to_char(s.slot, 'MM-DD') AS month_day,
         percentile_cont(0.1) WITHIN GROUP (ORDER BY c.temp_mean) AS p10,
         percentile_cont(0.5) WITHIN GROUP (ORDER BY c.temp_mean) AS p50,
         percentile_cont(0.9) WITHIN GROUP (ORDER BY c.temp_mean) AS p90
  FROM generate_series(date '2001-01-01', date '2001-12-31', interval '1 day') AS s(slot)
  JOIN climate_daily c
    ON c.temp_mean IS NOT NULL
   AND least(abs(extract(doy FROM s.slot)::int
                 - extract(doy FROM make_date(2001, extract(month FROM c.day)::int,
                        CASE WHEN extract(month FROM c.day) = 2 THEN least(extract(day FROM c.day)::int, 28)
                             ELSE extract(day FROM c.day)::int END))::int),
             365 - abs(extract(doy FROM s.slot)::int
                 - extract(doy FROM make_date(2001, extract(month FROM c.day)::int,
                        CASE WHEN extract(month FROM c.day) = 2 THEN least(extract(day FROM c.day)::int, 28)
                             ELSE extract(day FROM c.day)::int END))::int)) <= 7
  GROUP BY s.slot;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_climate_normal TO grafana_ro;
  END IF;
END $$;

-- Ship clock (#1051): the daily counts and hour medians of closed issues and the open queue; no
-- issue text or numbers are ever stored in the table (migration 0038).
CREATE OR REPLACE VIEW grafana_ship_sample AS
  SELECT sample_date, closed_agent, closed_human, median_merge_hours, median_start_hours,
         queue_length, stalled_human, avg_children
  FROM ship_sample;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_ship_sample TO grafana_ro;
  END IF;
END $$;

-- Pruning review (#1149): the owner's latest answer per source or screen; the issue number a retire
-- filed is left out.
CREATE OR REPLACE VIEW grafana_pruning_answer AS
  SELECT kind, name, verdict, answered_at
  FROM pruning_answer;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_pruning_answer TO grafana_ro;
  END IF;
END $$;

-- Papercuts (#1152): when and where annoyances were logged, never the note text, the recent UI
-- events or the build; the cluster view only says when an issue was filed (migrations 0037, 0042).
CREATE OR REPLACE VIEW grafana_papercut AS
  SELECT created_at, screen, card, device_kind, (dismissed_at IS NOT NULL) AS dismissed
  FROM papercut;
CREATE OR REPLACE VIEW grafana_papercut_cluster AS
  SELECT filed_at
  FROM papercut_cluster;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_papercut, grafana_papercut_cluster TO grafana_ro;
  END IF;
END $$;

-- Agent yield (#1187): what and when the cron agents shipped; kind, time and the needs-human flag
-- only. The issue and PR numbers (and everything else about them) are left out.
CREATE OR REPLACE VIEW grafana_agent_ship_event AS
  SELECT kind, occurred_at, needs_human
  FROM agent_ship_event;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_agent_ship_event TO grafana_ro;
  END IF;
END $$;

-- Agent traffic light (#1642): one row per tick a cron agent skipped (records agent_runs /
-- agent_skip from gate-skips.log). Time, agent, level and the reason class only; the reason
-- text itself is never stored in the record and is not selected here.
CREATE OR REPLACE VIEW grafana_agent_skip AS
  SELECT observed_at,
         payload->>'agent' AS agent,
         payload->>'level' AS level,
         payload->>'reason_class' AS reason_class
  FROM records
  WHERE source = 'agent_runs' AND kind = 'agent_skip';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_agent_skip TO grafana_ro;
  END IF;
END $$;

-- Slow drives (#1221): one row per explained slow drive from the nightly job (records
-- commute / slow_drive). Direction, minutes lost, cause kind and venue only; the cause label (it
-- can carry an event title) stays out.
CREATE OR REPLACE VIEW grafana_slow_drive AS
  SELECT observed_at,
         payload->>'direction' AS direction,
         (payload->>'minutes_lost')::numeric AS minutes_lost,
         payload->>'cause_kind' AS cause_kind,
         payload->>'venue' AS venue
  FROM records
  WHERE source = 'commute' AND kind = 'slow_drive';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_slow_drive TO grafana_ro;
  END IF;
END $$;

-- Retyped (#1226): repeated-instruction candidates as counts only. Status, count and first/last
-- seen; never the fingerprint, the quoted examples or the draft text.
CREATE OR REPLACE VIEW grafana_retyped_pattern AS
  SELECT status, count, first_seen, last_seen
  FROM retyped_pattern;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_retyped_pattern TO grafana_ro;
  END IF;
END $$;

-- Shipped log (#1232): PRs merged and sentences shown, as counts only. One row per merged PR
-- (github / merged_pr, n = 1) and one per weekly log (shipped / shipped_week, n = number of
-- sentences). Never the PR titles, authors, labels, sentences or links.
CREATE OR REPLACE VIEW grafana_shipped AS
  SELECT kind, observed_at,
         CASE WHEN kind = 'shipped_week' THEN jsonb_array_length(payload->'items') ELSE 1 END AS n
  FROM records
  WHERE (source = 'github' AND kind = 'merged_pr') OR (source = 'shipped' AND kind = 'shipped_week');
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_shipped TO grafana_ro;
  END IF;
END $$;

-- Worth it? (#1268): the owner's yes / meh / no per budget category and when. The category comes
-- from the stored YNAB transaction; the transaction id, amount, date and payee are left out.
CREATE OR REPLACE VIEW grafana_purchase_verdict AS
  SELECT v.verdict, v.answered_at,
         coalesce(r.payload->>'category_name', r.payload->'splits'->0->>'category_name') AS category
  FROM purchase_verdict v
  LEFT JOIN records r
    ON r.source = 'ynab' AND r.kind = 'transaction' AND r.external_id = v.transaction_id;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_purchase_verdict TO grafana_ro;
  END IF;
END $$;

-- Facts ledger (#1196): when each assumption in the registry was last confirmed. Only the registry
-- key and the time; the fact text lives in code.
CREATE OR REPLACE VIEW grafana_fact_confirmation AS
  SELECT key, confirmed_at
  FROM fact_confirmation;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_fact_confirmation TO grafana_ro;
  END IF;
END $$;

-- Shelf trim (#1195): when a title was removed and how much space it freed. Not the key or the title.
CREATE OR REPLACE VIEW grafana_shelf_trim_removal AS
  SELECT at, freed_bytes
  FROM shelf_trim_decision
  WHERE decision = 'remove';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_shelf_trim_removal TO grafana_ro;
  END IF;
END $$;

-- Box pet (#1342): the final mood of each local day and whether it counted as healthy. Not the
-- cause line (it names sources and figures).
CREATE OR REPLACE VIEW grafana_box_pet_day AS
  SELECT day, mood, healthy
  FROM box_pet_day;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_box_pet_day TO grafana_ro;
  END IF;
END $$;

-- Company ledger (#1348): weekly counts only (evenings with company and shared meals). Never
-- company_day (it holds salted guest-device hashes), visit hours or the guest device count.
CREATE OR REPLACE VIEW grafana_company_week AS
  SELECT week_start, evenings_with_company, shared_meals
  FROM company_week;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_company_week TO grafana_ro;
  END IF;
END $$;

-- Admin almanac (#1124): per entry the next date and when it was last verified, and whether a
-- verification task is open. Entry keys, dates and a flag only: no titles, URLs or task ids.
CREATE OR REPLACE VIEW grafana_almanac_entry AS
  SELECT entry_key, next_date, verified_on,
         COALESCE(task_for = verified_on, false) AS task_open
  FROM almanac_status;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_almanac_entry TO grafana_ro;
  END IF;
END $$;

-- Dead series (#1275): how the owner answered each dying recurring series. Only the answer and
-- when; the calendar series id and title stay out.
CREATE OR REPLACE VIEW grafana_series_answer AS
  SELECT answer, answered_at
  FROM series_answer;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_series_answer TO grafana_ro;
  END IF;
END $$;

-- Meal planner (#1423): recipe and plan counts only. Never recipe names, ingredients, notes or the
-- plan's free text; grocery pushes come through grafana_records (source 'meals', week only).
CREATE OR REPLACE VIEW grafana_recipe AS
  SELECT created_at, servings
  FROM recipe;
CREATE OR REPLACE VIEW grafana_meal_plan AS
  SELECT day, (recipe_id IS NOT NULL) AS from_recipe
  FROM meal_plan;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_recipe, grafana_meal_plan TO grafana_ro;
  END IF;
END $$;

-- Hub-made Todoist tasks (#1460): the rule (key prefix), state and times only. The key itself holds
-- loan and reservation ids, and todoist_task_id is not needed, so neither is exposed.
CREATE OR REPLACE VIEW grafana_hub_task AS
  SELECT split_part(key, ':', 1) AS rule, state, created_at, closed_at
  FROM hub_task;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_hub_task TO grafana_ro;
  END IF;
END $$;

-- Tap tags (#1466): when a tag was tapped, by tag id. Undone taps do not count. No label, token,
-- ack key or timer length: the owner's names for the places stay out of Grafana.
CREATE OR REPLACE VIEW grafana_tap_event AS
  SELECT tag_id, at
  FROM tap_event
  WHERE undone_at IS NULL;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_tap_event TO grafana_ro;
  END IF;
END $$;

-- Contrarian pick (#1470): when a monthly pick was made, where it was available and the verdict.
-- No title, TMDB id, reason or poster: what the owner watches stays out of Grafana. No-pick months
-- keep their skip reason (nothing_available or backoff).
CREATE OR REPLACE VIEW grafana_contrarian_pick AS
  SELECT month, available_on, skip_reason, created_at, verdict, verdict_at
  FROM contrarian_pick;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_contrarian_pick TO grafana_ro;
  END IF;
END $$;

-- Backlog map (#1609): how big the backlog index is and how its issues ended. Kind, fate and times
-- only: no issue number, title, gist or parent. The table comes from migration 0063.
CREATE OR REPLACE VIEW grafana_backlog_index AS
  SELECT kind, state, closed_at, updated_at
  FROM backlog_index;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_backlog_index TO grafana_ro;
  END IF;
END $$;

-- Backlog map searches (#1609): when `search_backlog` was called over MCP and whether it worked.
-- No token name, argument hash, rows or timings. The admin endpoint is not logged, so it is not
-- counted.
CREATE OR REPLACE VIEW grafana_backlog_search AS
  SELECT at, ok
  FROM mcp_call
  WHERE tool = 'search_backlog';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_backlog_search TO grafana_ro;
  END IF;
END $$;

-- Starting context reads (#1702): when a hub:// resource (today, week, rules) was read over MCP and
-- whether it worked. The resource URI is public; no token, argument hash, size or timing.
CREATE OR REPLACE VIEW grafana_context_read AS
  SELECT at, tool AS resource, ok
  FROM mcp_call
  WHERE tool LIKE 'hub://%';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_context_read TO grafana_ro;
  END IF;
END $$;

-- Third-time stop (#1613): answers to the stop card on a task postponed for the third time, one row
-- per answer (todoist / triage_action with action shrink, drop, wait or move_anyway). No task id,
-- title or dates: only which answer was given and when.
CREATE OR REPLACE VIEW grafana_triage_stop AS
  SELECT observed_at, payload->>'action' AS action
  FROM records
  WHERE source = 'todoist' AND kind = 'triage_action'
    AND payload->>'action' IN ('shrink', 'drop', 'wait', 'move_anyway');
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_triage_stop TO grafana_ro;
  END IF;
END $$;

-- Sealed evening (#1617): per month, how the secret evening ended (status) and the 1-3 rating.
-- The event kind only: no title, venue, url, price or alternatives, so the surprise stays out of
-- Grafana. The table comes from migration 0064.
CREATE OR REPLACE VIEW grafana_sealed_evening AS
  SELECT month, evening, status, rating, event->>'kind' AS kind,
         (event->>'swapped')::boolean AS swapped, created_at
  FROM sealed_evening;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_sealed_evening TO grafana_ro;
  END IF;
END $$;

-- Dark launches (#1544): one row per optional feature and start-up snapshot (dark_launches /
-- snapshot). The feature name, whether it is dark (not registered), how long, whether it went
-- dark after being on, and whether the owner parked it. Never the missing setting names, the
-- owner step or the issue number.
CREATE OR REPLACE VIEW grafana_dark_launch AS
  SELECT payload->>'name' AS name,
         observed_at,
         NOT COALESCE((payload->>'registered')::boolean, false) AS dark,
         COALESCE((payload->>'dark_days')::int, 0) AS dark_days,
         COALESCE((payload->>'regressed')::boolean, false) AS regressed,
         COALESCE((payload->>'parked')::boolean, false) AS parked
  FROM records
  WHERE source = 'dark_launches' AND kind = 'snapshot';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_dark_launch TO grafana_ro;
  END IF;
END $$;

-- Squeeze gauge (#1533): numbers only. Hourly pressure rows (kind 'pressure': memory PSI some/full
-- avg10, swap used %, agent process count) and daily Docker ledger rows (kind 'ledger': build cache
-- bytes and reclaimable bytes). The ledger's per-container memory is left out on purpose, so no
-- container name, command line or path can reach Grafana.
CREATE OR REPLACE VIEW grafana_squeeze AS
  SELECT date_trunc('hour', observed_at) AS observed_at,
         'pressure'::text AS kind,
         (payload->>'memory_some_avg10')::float AS memory_some_avg10,
         (payload->>'memory_full_avg10')::float AS memory_full_avg10,
         round((100.0 * (payload->>'swap_used_bytes')::numeric
                / NULLIF((payload->>'swap_total_bytes')::numeric, 0)), 1)::float AS swap_used_pct,
         (payload->>'claude_processes')::int AS agent_processes,
         NULL::bigint AS build_cache_bytes,
         NULL::bigint AS build_cache_reclaimable_bytes
  FROM records
  WHERE source = 'squeeze' AND kind = 'pressure'
  UNION ALL
  SELECT date_trunc('day', observed_at),
         'ledger',
         NULL, NULL, NULL, NULL,
         (payload->>'build_cache_bytes')::bigint,
         (payload->>'build_cache_reclaimable_bytes')::bigint
  FROM records
  WHERE source = 'squeeze' AND kind = 'docker_ledger';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_squeeze TO grafana_ro;
  END IF;
END $$;

-- Fresh start (#1557): offers shown, restarts and whether a restart was still alive 4 weeks later.
-- Kinds, status and times only; the goal or rhythm name, its id and the landmark label stay out.
-- `alive_after_4w` is null until a restart is 4 weeks old (and for everything that is not a
-- restart); false when the same item was offered again within 4 weeks of the restart (it lapsed
-- again), true otherwise.
CREATE OR REPLACE VIEW grafana_fresh_start_offer AS
  SELECT o.item_kind,
         o.landmark_kind,
         o.status,
         o.created_at AS observed_at,
         o.resolved_at,
         CASE
           WHEN o.status <> 'restarted' OR o.resolved_at IS NULL
                OR o.resolved_at > now() - interval '28 days' THEN NULL
           ELSE NOT EXISTS (
             SELECT 1 FROM fresh_start_offer n
             WHERE n.item_kind = o.item_kind AND n.item_id = o.item_id
               AND n.created_at > o.resolved_at
               AND n.created_at <= o.resolved_at + interval '28 days')
         END AS alive_after_4w
  FROM fresh_start_offer o;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_fresh_start_offer TO grafana_ro;
  END IF;
END $$;

-- Moot detector (#1705): one row per suggestion that an open task is already done, so a bad signal
-- rule is visible (suggested, closed = accepted, kept = rejected, by signal). Signal, status and
-- times only: never the task id, title or the why text. The table comes from migration 0067.
CREATE OR REPLACE VIEW grafana_moot AS
  SELECT created_at, answered_at, signal, status
  FROM moot_suggestion;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_moot TO grafana_ro;
  END IF;
END $$;

-- Web card usage (#1713, person card views per day): events per day, card and kind, summed over
-- devices. The hashed device ids stay out. The table comes from the UI events work (ui_event_daily).
CREATE OR REPLACE VIEW grafana_ui_card_day AS
  SELECT day, card_id, kind, sum(count)::int AS events
  FROM ui_event_daily GROUP BY day, card_id, kind;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_ui_card_day TO grafana_ro;
  END IF;
END $$;

-- Rainy-day stockpile (#1581): one row per film the stockpile added to Radarr after a tap: when,
-- the estimated size, whether it was undone or kept (already downloaded) and when that happened.
-- Not the title, TMDB id or Radarr id.
CREATE OR REPLACE VIEW grafana_stockpile AS
  SELECT added_at AS observed_at, status, size_gb, resolved_at
  FROM stockpile_add;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_stockpile TO grafana_ro;
  END IF;
END $$;

-- Standing orders (#1742): the nightly verdict of each promise by kind, verdict, source it waits on
-- and since when (exposed as observed_at for time filters). Never the key, the promise text, the
-- link or the fire time (they quote the owner's own words). The table comes from migration 0070.
CREATE OR REPLACE VIEW grafana_standing_order AS
  SELECT kind, verdict, depends_on_source, since AS observed_at, checked_at
  FROM standing_order_verdict;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_standing_order TO grafana_ro;
  END IF;
END $$;

-- Homework desk (#1749): one row per `lektie` task the agent answered, when only. Not the task id
-- (it points at a Todoist task) and not the comment id. The table comes from migration 0069.
CREATE OR REPLACE VIEW grafana_homework_answer AS
  SELECT answered_at AS observed_at FROM homework_answer;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_homework_answer TO grafana_ro;
  END IF;
END $$;

-- Obsidian (#1879): indexed notes per top-level folder, aggregated. Only the first path segment
-- (notes in the vault root count as '(root)'), the count and the latest index time; never a full
-- path, title, tag, link or text. The table comes from migration 0076.
CREATE OR REPLACE VIEW grafana_note_folder AS
  SELECT CASE WHEN position('/' IN path) > 0 THEN split_part(path, '/', 1) ELSE '(root)' END AS folder,
         count(*) AS notes,
         max(indexed_at) AS indexed_at
  FROM note
  GROUP BY 1;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_note_folder TO grafana_ro;
  END IF;
END $$;

-- Trip planner (#48): dates, status and packing counts only. Never the trip name, destination,
-- coordinates or note, and for bookings never the title, reference or note.
-- The tables come from migrations 0074 and 0075.
CREATE OR REPLACE VIEW grafana_trip AS
  SELECT t.created_at, t.start_date, t.end_date,
         CASE WHEN current_date < t.start_date THEN 'upcoming'
              WHEN current_date > t.end_date THEN 'done'
              ELSE 'under_way' END AS status,
         (SELECT count(*) FROM trip_pack_item p WHERE p.trip_id = t.id AND p.packed) AS packed,
         (SELECT count(*) FROM trip_pack_item p WHERE p.trip_id = t.id) AS pack_total
  FROM trip t;
CREATE OR REPLACE VIEW grafana_trip_booking AS
  SELECT kind, starts_at
  FROM trip_booking;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_trip, grafana_trip_booking TO grafana_ro;
  END IF;
END $$;

-- Parcels (#23): status and timestamps only. Never the tracking number, the label, the carrier or
-- the status text (they identify what was ordered). created_at is exposed as observed_at for time
-- filters. The table comes from migration 0077.
CREATE OR REPLACE VIEW grafana_parcel AS
  SELECT status, created_at AS observed_at, last_event_at, eta, delivered_at, archived FROM parcel;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'grafana_ro') THEN
    GRANT SELECT ON grafana_parcel TO grafana_ro;
  END IF;
END $$;
