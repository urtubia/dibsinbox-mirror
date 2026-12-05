"""search vector triggers

Revision ID: 8696d9578d6d
Revises: 765c2ebc66f0
Create Date: 2026-12-05 12:03:50.958987

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8696d9578d6d"
down_revision: str | Sequence[str] | None = "765c2ebc66f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


UPGRADE_SQL = r"""
-- Weighted document for one conversation:
--   A: subject, B: customer name/email, C: messages (customer + team), D: internal notes.
-- Drafts are not searchable. Each message is capped to keep the vector small.
CREATE OR REPLACE FUNCTION dibs_conversation_tsv(conv_id uuid, conv_subject text, conv_contact uuid)
RETURNS tsvector LANGUAGE sql STABLE AS $$
  SELECT
    setweight(to_tsvector('english', coalesce(conv_subject, '')), 'A')
    || setweight(to_tsvector('english', coalesce(
         (SELECT c.name || ' ' || c.email FROM contacts c WHERE c.id = conv_contact), '')), 'B')
    || setweight(to_tsvector('english', coalesce(
         (SELECT string_agg(left(m.body_stripped, 20000), ' ')
            FROM messages m
           WHERE m.conversation_id = conv_id AND m.kind <> 'note' AND m.state <> 'draft'), '')), 'C')
    || setweight(to_tsvector('english', coalesce(
         (SELECT string_agg(left(m.body_stripped, 20000), ' ')
            FROM messages m
           WHERE m.conversation_id = conv_id AND m.kind = 'note'), '')), 'D')
$$;
-- ;;
CREATE OR REPLACE FUNCTION dibs_conversations_tsv_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.search_vector := dibs_conversation_tsv(NEW.id, NEW.subject, NEW.contact_id);
  RETURN NEW;
END $$;
-- ;;
CREATE TRIGGER conversations_search_vector
BEFORE INSERT OR UPDATE OF subject, contact_id ON conversations
FOR EACH ROW EXECUTE FUNCTION dibs_conversations_tsv_trigger();
-- ;;
CREATE OR REPLACE FUNCTION dibs_messages_tsv_trigger() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE conv uuid := coalesce(NEW.conversation_id, OLD.conversation_id);
BEGIN
  UPDATE conversations c
     SET search_vector = dibs_conversation_tsv(c.id, c.subject, c.contact_id)
   WHERE c.id = conv;
  RETURN NULL;
END $$;
-- ;;
CREATE TRIGGER messages_search_vector
AFTER INSERT OR DELETE OR UPDATE OF body_stripped, state, kind ON messages
FOR EACH ROW EXECUTE FUNCTION dibs_messages_tsv_trigger();
-- ;;
-- Backfill existing conversations.
UPDATE conversations c SET search_vector = dibs_conversation_tsv(c.id, c.subject, c.contact_id);
"""

DOWNGRADE_SQL = """
DROP TRIGGER IF EXISTS messages_search_vector ON messages;
DROP TRIGGER IF EXISTS conversations_search_vector ON conversations;
DROP FUNCTION IF EXISTS dibs_messages_tsv_trigger();
DROP FUNCTION IF EXISTS dibs_conversations_tsv_trigger();
DROP FUNCTION IF EXISTS dibs_conversation_tsv(uuid, text, uuid);
UPDATE conversations SET search_vector = NULL;
"""


def _run(sql: str, sep: str) -> None:
    # asyncpg executes one statement per call.
    for statement in sql.split(sep):
        if statement.strip():
            op.execute(statement)


def upgrade() -> None:
    """Keep conversations.search_vector up to date with triggers."""
    _run(UPGRADE_SQL, "-- ;;")


def downgrade() -> None:
    _run(DOWNGRADE_SQL, ";\n")
