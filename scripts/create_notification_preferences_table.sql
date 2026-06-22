-- Run once if Alembic migration is not used.
CREATE TABLE IF NOT EXISTS trn_user_notification_preferences (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES mst_users(id) ON DELETE CASCADE,
    alert_blacklist BOOLEAN NOT NULL DEFAULT TRUE,
    alert_whitelist BOOLEAN NOT NULL DEFAULT TRUE,
    alert_unlisted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_notif_prefs_user ON trn_user_notification_preferences (user_id);
