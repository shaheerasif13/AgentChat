"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2025-01-01
"""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE chat_role AS ENUM ('user', 'agent', 'system');
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE criteria_version_source AS ENUM (
                'initial', 'agent_edit', 'manual_revert'
            );
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          BIGSERIAL PRIMARY KEY,
            org_id      BIGINT NOT NULL,
            email       VARCHAR(320) NOT NULL UNIQUE,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_users_org_id ON users (org_id);")

    op.execute("""
        CREATE TABLE IF NOT EXISTS search_configurations (
            id                  BIGSERIAL PRIMARY KEY,
            org_id              BIGINT NOT NULL,
            created_by_user_id  BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_search_configurations_org_id "
        "ON search_configurations (org_id);"
    )

    op.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id          BIGSERIAL PRIMARY KEY,
            sc_id       BIGINT NOT NULL
                        REFERENCES search_configurations(id)
                        ON DELETE CASCADE,
            role        chat_role NOT NULL,
            content     TEXT NOT NULL,
            metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
            user_id     BIGINT REFERENCES users(id) ON DELETE SET NULL,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chat_messages_sc_id_id "
        "ON chat_messages (sc_id, id);"
    )

    op.execute("""
        CREATE TABLE IF NOT EXISTS criterias (
            id                  BIGSERIAL PRIMARY KEY,
            sc_id               BIGINT NOT NULL UNIQUE
                                REFERENCES search_configurations(id)
                                ON DELETE CASCADE,
            content             JSONB NOT NULL,
            version             INTEGER NOT NULL,
            updated_by_user_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """)

    op.execute("""
        CREATE TABLE IF NOT EXISTS criteria_versions (
            id                    BIGSERIAL PRIMARY KEY,
            criteria_id           BIGINT NOT NULL
                                  REFERENCES criterias(id) ON DELETE CASCADE,
            version               INTEGER NOT NULL,
            content               JSONB NOT NULL,
            diff                  JSONB,
            editor_user_id        BIGINT REFERENCES users(id)
                                  ON DELETE SET NULL,
            source                criteria_version_source NOT NULL,
            caused_by_message_id  BIGINT
                                  REFERENCES chat_messages(id)
                                  ON DELETE SET NULL,
            created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_criteria_versions_criteria_version
                UNIQUE (criteria_id, version)
        );
        """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_criteria_versions_criteria_id_version "
        "ON criteria_versions (criteria_id, version);"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS criteria_versions CASCADE;")
    op.execute("DROP TABLE IF EXISTS criterias CASCADE;")
    op.execute("DROP TABLE IF EXISTS chat_messages CASCADE;")
    op.execute("DROP TABLE IF EXISTS search_configurations CASCADE;")
    op.execute("DROP TABLE IF EXISTS users CASCADE;")
    op.execute("DROP TYPE IF EXISTS criteria_version_source;")
    op.execute("DROP TYPE IF EXISTS chat_role;")
