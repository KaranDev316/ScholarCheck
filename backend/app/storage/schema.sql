CREATE TABLE IF NOT EXISTS opportunities (
    id text PRIMARY KEY,
    payload jsonb NOT NULL,
    content_hash text NOT NULL,
    loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS publication_state (
    opportunity_id text PRIMARY KEY REFERENCES opportunities(id) ON DELETE CASCADE,
    assurance text NOT NULL DEFAULT 'insufficient_evidence',
    source_checked_at timestamptz,
    validation_policy_version text,
    freshness text NOT NULL DEFAULT 'not_checked'
        CHECK (freshness IN ('not_checked', 'current', 'needs_recheck', 'stale')),
    revision integer,
    CONSTRAINT publication_state_assurance_check
        CHECK (assurance IN ('insufficient_evidence', 'source_checked')),
    CONSTRAINT publication_state_metadata_check
        CHECK (
            (assurance = 'insufficient_evidence' AND source_checked_at IS NULL
                AND validation_policy_version IS NULL AND revision IS NULL)
            OR (assurance = 'source_checked' AND source_checked_at IS NOT NULL
                AND validation_policy_version IS NOT NULL AND revision IS NOT NULL)
        )
);

CREATE TABLE IF NOT EXISTS programmes (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    id text NOT NULL,
    position integer NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (opportunity_id, id),
    UNIQUE (opportunity_id, position)
);

CREATE TABLE IF NOT EXISTS rounds (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    id text NOT NULL,
    position integer NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (opportunity_id, id),
    UNIQUE (opportunity_id, position)
);

CREATE TABLE IF NOT EXISTS eligibility_rules (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    id text NOT NULL,
    position integer NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (opportunity_id, id),
    UNIQUE (opportunity_id, position)
);

CREATE TABLE IF NOT EXISTS funding_components (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    id text NOT NULL,
    position integer NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (opportunity_id, id),
    UNIQUE (opportunity_id, position)
);

CREATE TABLE IF NOT EXISTS evidence (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    id text NOT NULL,
    position integer NOT NULL,
    payload jsonb NOT NULL,
    PRIMARY KEY (opportunity_id, id),
    UNIQUE (opportunity_id, position)
);

CREATE TABLE IF NOT EXISTS source_snapshots (
    id text PRIMARY KEY,
    url text NOT NULL,
    body text NOT NULL,
    content_hash text NOT NULL,
    response_status integer NOT NULL,
    retrieved_at timestamptz NOT NULL,
    parser_version text NOT NULL,
    stored_at timestamptz NOT NULL DEFAULT now()
);

-- A retained snapshot is the evidence a decision points at; rewriting it would
-- silently change what a published record was checked against.
CREATE OR REPLACE FUNCTION reject_source_snapshot_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'source snapshots are immutable';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS source_snapshots_immutable ON source_snapshots;
CREATE TRIGGER source_snapshots_immutable
    BEFORE UPDATE OR DELETE ON source_snapshots
    FOR EACH ROW EXECUTE FUNCTION reject_source_snapshot_change();

CREATE TABLE IF NOT EXISTS opportunity_revisions (
    opportunity_id text NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    revision integer NOT NULL CHECK (revision >= 1),
    content_hash text NOT NULL,
    payload jsonb NOT NULL,
    policy_version text NOT NULL,
    checked_at timestamptz NOT NULL,
    report jsonb NOT NULL,
    published_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (opportunity_id, revision)
);

CREATE TABLE IF NOT EXISTS revision_snapshots (
    opportunity_id text NOT NULL,
    revision integer NOT NULL,
    snapshot_id text NOT NULL REFERENCES source_snapshots(id),
    PRIMARY KEY (opportunity_id, revision, snapshot_id),
    FOREIGN KEY (opportunity_id, revision)
        REFERENCES opportunity_revisions(opportunity_id, revision)
        ON DELETE CASCADE
);

-- Migration: human verification is no longer an assurance level (D-11), and a
-- claimed source check must name the published revision behind it. Rows that
-- predate the gate cannot satisfy either rule, so they fall back to
-- insufficient_evidence and ask for a recheck instead of keeping a label.
ALTER TABLE publication_state
    DROP CONSTRAINT IF EXISTS publication_state_assurance_check,
    DROP CONSTRAINT IF EXISTS publication_state_metadata_check,
    DROP CONSTRAINT IF EXISTS publication_state_check,
    ADD COLUMN IF NOT EXISTS revision integer;

UPDATE publication_state
SET assurance = 'insufficient_evidence',
    source_checked_at = NULL,
    validation_policy_version = NULL,
    revision = NULL,
    freshness = 'needs_recheck'
WHERE assurance = 'human_verified'
    OR (assurance = 'source_checked' AND revision IS NULL);

ALTER TABLE publication_state
    ADD CONSTRAINT publication_state_assurance_check
        CHECK (assurance IN ('insufficient_evidence', 'source_checked')),
    ADD CONSTRAINT publication_state_metadata_check
        CHECK (
            (assurance = 'insufficient_evidence' AND source_checked_at IS NULL
                AND validation_policy_version IS NULL AND revision IS NULL)
            OR (assurance = 'source_checked' AND source_checked_at IS NOT NULL
                AND validation_policy_version IS NOT NULL AND revision IS NOT NULL)
        ),
    DROP CONSTRAINT IF EXISTS publication_state_revision_fkey,
    ADD CONSTRAINT publication_state_revision_fkey
        FOREIGN KEY (opportunity_id, revision)
        REFERENCES opportunity_revisions(opportunity_id, revision);

-- Published history and its evidence links cannot be rewritten.
DROP TRIGGER IF EXISTS opportunity_revisions_immutable ON opportunity_revisions;
CREATE TRIGGER opportunity_revisions_immutable BEFORE UPDATE OR DELETE ON opportunity_revisions
FOR EACH ROW EXECUTE FUNCTION reject_source_snapshot_change();
DROP TRIGGER IF EXISTS revision_snapshots_immutable ON revision_snapshots;
CREATE TRIGGER revision_snapshots_immutable BEFORE UPDATE OR DELETE ON revision_snapshots
FOR EACH ROW EXECUTE FUNCTION reject_source_snapshot_change();

CREATE TABLE IF NOT EXISTS problem_reports (
 id uuid PRIMARY KEY,
 opportunity_id text NOT NULL REFERENCES opportunities(id),
 reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 80),
 details text NOT NULL CHECK (length(details) <= 2000),
 client_hash text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS problem_reports_rate ON problem_reports(client_hash, created_at);
CREATE TABLE IF NOT EXISTS monitor_runs (
 id uuid PRIMARY KEY,
 opportunity_id text NOT NULL,
 attempted_at timestamptz NOT NULL DEFAULT now(),
 outcome text NOT NULL,
 detail text NOT NULL,
 snapshot_hashes jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS monitor_state (
 opportunity_id text PRIMARY KEY REFERENCES opportunities(id),
 next_run_at timestamptz NOT NULL DEFAULT now(),
 failures integer NOT NULL DEFAULT 0,
 last_hashes jsonb NOT NULL DEFAULT '{}'
);

-- Candidate queue: every scholarship considered, whatever became of it.
CREATE TABLE IF NOT EXISTS candidates (
 id text PRIMARY KEY,
 name text NOT NULL,
 provider text NOT NULL,
 country text NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
 official_url text NOT NULL,
 supporting_urls jsonb NOT NULL DEFAULT '[]',
 apply_url text,
 study_levels text[] NOT NULL DEFAULT '{}',
 target text,
 source_name text NOT NULL,
 cohort text NOT NULL DEFAULT 'catalogue',
 url_key text NOT NULL,
 name_key text NOT NULL,
 provider_key text NOT NULL,
 state text NOT NULL DEFAULT 'queued' CHECK (state IN
   ('discovered','queued','fetched','extracted','validating','published','on_hold','failed')),
 source_status text NOT NULL DEFAULT 'unknown' CHECK (source_status IN
   ('unknown','accessible','blocked','not_found','unavailable','unreadable')),
 evidence_status text NOT NULL DEFAULT 'unknown' CHECK (evidence_status IN
   ('unknown','sufficient','insufficient')),
 failure_category text,
 failure_reason text,
 attempts integer NOT NULL DEFAULT 0,
 retries integer NOT NULL DEFAULT 0,
 last_attempt_at timestamptz,
 next_attempt_at timestamptz,
 lease_until timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE (url_key, name_key),
 UNIQUE (provider_key, name_key)
);
CREATE TABLE IF NOT EXISTS candidate_attempts (
 id uuid PRIMARY KEY,
 candidate_id text NOT NULL REFERENCES candidates(id),
 number integer NOT NULL,
 trigger text NOT NULL DEFAULT 'queue',
 started_at timestamptz NOT NULL,
 seconds numeric,
 fetched boolean NOT NULL DEFAULT false,
 first_extraction_ok boolean,
 first_decision text,
 model_retries integer NOT NULL DEFAULT 0,
 outcome text NOT NULL CHECK (outcome IN ('published','on_hold','failed')),
 category text,
 reasons jsonb NOT NULL DEFAULT '[]',
 snapshot_ids jsonb NOT NULL DEFAULT '[]',
 proposal jsonb,
 models jsonb NOT NULL DEFAULT '{}',
 tokens integer,
 audit text,
 UNIQUE (candidate_id, number)
);

ALTER TABLE monitor_state
 ADD COLUMN IF NOT EXISTS last_run_at timestamptz,
 ADD COLUMN IF NOT EXISTS last_success_at timestamptz,
 ADD COLUMN IF NOT EXISTS last_outcome text,
 ADD COLUMN IF NOT EXISTS last_category text,
 ADD COLUMN IF NOT EXISTS last_detail text,
 ADD COLUMN IF NOT EXISTS held_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE monitor_runs
 ADD COLUMN IF NOT EXISTS category text,
 ADD COLUMN IF NOT EXISTS reasons jsonb NOT NULL DEFAULT '[]',
 ADD COLUMN IF NOT EXISTS seconds numeric,
 ADD COLUMN IF NOT EXISTS trigger text NOT NULL DEFAULT 'schedule',
 ADD COLUMN IF NOT EXISTS proposal jsonb,
 ADD COLUMN IF NOT EXISTS revision integer;
CREATE INDEX IF NOT EXISTS monitor_runs_history ON monitor_runs(opportunity_id, attempted_at DESC);
-- Every published record is on the monitoring schedule, including earlier ones.
INSERT INTO monitor_state(opportunity_id)
 SELECT opportunity_id FROM publication_state WHERE assurance = 'source_checked'
 ON CONFLICT DO NOTHING;

-- What an operator did, for the manual-intervention measure and accountability.
CREATE TABLE IF NOT EXISTS operator_actions (
 id uuid PRIMARY KEY,
 action text NOT NULL CHECK (action IN ('retry_candidate','recheck_record')),
 target text NOT NULL,
 channel text NOT NULL CHECK (channel IN ('api','cli')),
 created_at timestamptz NOT NULL DEFAULT now()
);
-- Named countries of an award studied in several; country is then XX.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS destinations text[] NOT NULL DEFAULT '{}';
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS next_trigger text NOT NULL DEFAULT 'queue';

-- Proposals and detected source changes that wait for something: the model
-- service, a person's decision, or better evidence. Nothing here is public.
CREATE TABLE IF NOT EXISTS pending_revisions (
 id uuid PRIMARY KEY,
 opportunity_id text NOT NULL,
 kind text NOT NULL CHECK (kind IN ('new','change')),
 status text NOT NULL CHECK (status IN ('detected','ready','held','approved','rejected','superseded','resolved')),
 base_revision integer,
 source_hashes jsonb NOT NULL DEFAULT '{}',
 changed_lines jsonb NOT NULL DEFAULT '[]',
 record jsonb,
 report jsonb,
 snapshot_ids jsonb NOT NULL DEFAULT '[]',
 changes jsonb NOT NULL DEFAULT '[]',
 reasons jsonb NOT NULL DEFAULT '[]',
 waiting_for text,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 decided_at timestamptz,
 decision_note text,
 CHECK (status NOT IN ('ready','approved') OR (record IS NOT NULL AND report IS NOT NULL))
);
-- "ready" was called awaiting_approval while a person released each record.
ALTER TABLE pending_revisions DROP CONSTRAINT IF EXISTS pending_revisions_status_check, DROP CONSTRAINT IF EXISTS pending_revisions_check;
UPDATE pending_revisions SET status = 'ready', waiting_for = 'reliability_evaluation' WHERE status = 'awaiting_approval';
ALTER TABLE pending_revisions
 ADD CONSTRAINT pending_revisions_status_check CHECK (status IN ('detected','ready','held','approved','rejected','superseded','resolved')),
 ADD CONSTRAINT pending_revisions_check CHECK (status NOT IN ('ready','approved') OR (record IS NOT NULL AND report IS NOT NULL));
DROP INDEX IF EXISTS pending_revisions_open;
CREATE UNIQUE INDEX IF NOT EXISTS pending_revisions_open ON pending_revisions(opportunity_id)
 WHERE status IN ('detected','ready','held');

-- How each published revision came to be. Kept beside the immutable revision.
CREATE TABLE IF NOT EXISTS revision_provenance (
 opportunity_id text NOT NULL,
 revision integer NOT NULL,
 origin text NOT NULL CHECK (origin IN ('automatic','operator_approved','operator_assisted','rules_revalidated','imported','hand_authored')),
 action_id uuid,
 note text,
 recorded_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (opportunity_id, revision),
 FOREIGN KEY (opportunity_id, revision) REFERENCES opportunity_revisions(opportunity_id, revision) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
 name text PRIMARY KEY,
 started_at timestamptz NOT NULL,
 seen_at timestamptz NOT NULL,
 interval_seconds integer NOT NULL,
 model_status text NOT NULL,
 model_checked_at timestamptz
);

ALTER TABLE candidates DROP CONSTRAINT IF EXISTS candidates_state_check;
UPDATE candidates SET state = 'ready' WHERE state = 'awaiting_approval';
ALTER TABLE candidates ADD CONSTRAINT candidates_state_check CHECK (state IN
 ('discovered','queued','fetched','extracted','validating','ready','published','on_hold','failed'));
ALTER TABLE candidate_attempts DROP CONSTRAINT IF EXISTS candidate_attempts_outcome_check;
UPDATE candidate_attempts SET outcome = 'ready' WHERE outcome = 'awaiting_approval';
ALTER TABLE candidate_attempts ADD CONSTRAINT candidate_attempts_outcome_check
 CHECK (outcome IN ('published','ready','on_hold','failed'));
ALTER TABLE operator_actions DROP CONSTRAINT IF EXISTS operator_actions_action_check;
ALTER TABLE operator_actions ADD CONSTRAINT operator_actions_action_check
 CHECK (action IN ('retry_candidate','recheck_record','approve_revision','reject_revision'));
ALTER TABLE operator_actions ADD COLUMN IF NOT EXISTS detail jsonb NOT NULL DEFAULT '{}';
ALTER TABLE revision_provenance DROP CONSTRAINT IF EXISTS revision_provenance_origin_check;
ALTER TABLE revision_provenance ADD CONSTRAINT revision_provenance_origin_check CHECK (origin IN
 ('automatic','operator_approved','operator_assisted','rules_revalidated','imported','hand_authored'));

-- What the platform needs to run without a person.
-- A held candidate is read again later; nothing waits for an operator.
ALTER TABLE candidates ADD COLUMN IF NOT EXISTS deferrals integer NOT NULL DEFAULT 0;
UPDATE candidates SET next_attempt_at = now() + interval '7 days'
 WHERE state IN ('on_hold','failed') AND next_attempt_at IS NULL AND failure_category IS DISTINCT FROM 'out_of_scope'
   AND failure_category IS DISTINCT FROM 'operator_rejected';
-- The rules an attempt was judged by: with the same page and rules, a new attempt needs no model.
ALTER TABLE candidate_attempts ADD COLUMN IF NOT EXISTS rules text;
ALTER TABLE monitor_runs ADD COLUMN IF NOT EXISTS tokens integer;
-- Facts whose quoted line is gone from a changed page: not shown as confirmed until the change is read.
ALTER TABLE monitor_state ADD COLUMN IF NOT EXISTS uncertain jsonb NOT NULL DEFAULT '[]';
CREATE TABLE IF NOT EXISTS platform_settings (
 name text PRIMARY KEY,
 value jsonb NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now()
);
-- Official pages that list awards, read on a schedule to find new ones.
CREATE TABLE IF NOT EXISTS listing_state (
 url text PRIMARY KEY,
 next_run_at timestamptz NOT NULL DEFAULT now(),
 last_run_at timestamptz,
 last_hash text,
 last_result text,
 found integer NOT NULL DEFAULT 0
);
