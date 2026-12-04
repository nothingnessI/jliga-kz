
"""Add independent tournament stages, tables and knockout brackets.

Revision ID: c9f7a2d41e60
Revises: b39d13df38ef

IMPORTANT: 1ea283a3d185 is the last confirmed revision from the project.
Check `alembic heads` before running this migration. If the real head
has changed, update down_revision to that exact revision first.
"""

from alembic import op
import sqlalchemy as sa

revision = "c9f7a2d41e60"
down_revision = "b39d13df38ef"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tournament_stages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tournament_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("circles", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.ForeignKeyConstraint(["tournament_id"], ["tournaments.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("tournament_id", "name", name="uq_tstage_name"),
        sa.CheckConstraint("circles >= 1", name="ck_tstage_circles"),
        sa.CheckConstraint("kind IN ('league', 'groups', 'knockout')", name="ck_tstage_kind"),
    )
    op.create_index("ix_tournament_stages_tournament_id", "tournament_stages", ["tournament_id"])

    op.create_table(
        "tournament_stage_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["stage_id"], ["tournament_stages.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("stage_id", "name", name="uq_tstage_group_name"),
    )
    op.create_index("ix_tournament_stage_groups_stage_id", "tournament_stage_groups", ["stage_id"])

    op.create_table(
        "tournament_stage_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["stage_id"], ["tournament_stages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["tournament_stage_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("stage_id", "team_id", name="uq_tstage_entry_team"),
        sa.CheckConstraint("seed IS NULL OR seed >= 1", name="ck_tstage_entry_seed"),
    )
    op.create_index("ix_tournament_stage_entries_stage_id", "tournament_stage_entries", ["stage_id"])
    op.create_index("ix_tournament_stage_entries_group_id", "tournament_stage_entries", ["group_id"])
    op.create_index("ix_tournament_stage_entries_team_id", "tournament_stage_entries", ["team_id"])

    op.create_table(
        "tournament_stage_rounds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("group_key", sa.String(24), nullable=False, server_default=""),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.ForeignKeyConstraint(["stage_id"], ["tournament_stages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["tournament_stage_groups.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("stage_id", "group_key", "number", name="uq_tstage_round_number"),
        sa.CheckConstraint("number >= 1", name="ck_tstage_round_number"),
    )
    op.create_index("ix_tournament_stage_rounds_stage_id", "tournament_stage_rounds", ["stage_id"])

    op.create_table(
        "tournament_stage_fixtures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage_id", sa.Integer(), nullable=False),
        sa.Column("round_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("home_team_id", sa.Integer(), nullable=True),
        sa.Column("away_team_id", sa.Integer(), nullable=True),
        sa.Column("home_source_id", sa.Integer(), nullable=True),
        sa.Column("away_source_id", sa.Integer(), nullable=True),
        sa.Column("winner_team_id", sa.Integer(), nullable=True),
        sa.Column("match_id", sa.Integer(), nullable=True),
        sa.Column("is_bye", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["stage_id"], ["tournament_stages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["round_id"], ["tournament_stage_rounds.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["home_team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["away_team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["home_source_id"], ["tournament_stage_fixtures.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["away_source_id"], ["tournament_stage_fixtures.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["winner_team_id"], ["teams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["match_id"], ["matches.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("round_id", "position", name="uq_tstage_fixture_position"),
        sa.UniqueConstraint("match_id", name="uq_tstage_fixture_match"),
        sa.CheckConstraint("position >= 1", name="ck_tstage_fixture_position"),
        sa.CheckConstraint(
            "home_team_id IS NULL OR away_team_id IS NULL OR home_team_id <> away_team_id",
            name="ck_tstage_fixture_distinct_teams",
        ),
    )
    op.create_index("ix_tournament_stage_fixtures_stage_id", "tournament_stage_fixtures", ["stage_id"])
    op.create_index("ix_tournament_stage_fixtures_round_id", "tournament_stage_fixtures", ["round_id"])

    op.create_table(
        "tournament_stage_standings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("played", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("wins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("draws", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("losses", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("goals_for", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("goals_against", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("points_adjustment", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["stage_id"], ["tournament_stages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["tournament_stage_groups.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("stage_id", "team_id", name="uq_tstage_standing_team"),
    )
    op.create_index("ix_tournament_stage_standings_stage_id", "tournament_stage_standings", ["stage_id"])
    op.create_index("ix_tournament_stage_standings_team_id", "tournament_stage_standings", ["team_id"])


def downgrade() -> None:
    op.drop_index("ix_tournament_stage_standings_team_id", table_name="tournament_stage_standings")
    op.drop_index("ix_tournament_stage_standings_stage_id", table_name="tournament_stage_standings")
    op.drop_table("tournament_stage_standings")
    op.drop_index("ix_tournament_stage_fixtures_round_id", table_name="tournament_stage_fixtures")
    op.drop_index("ix_tournament_stage_fixtures_stage_id", table_name="tournament_stage_fixtures")
    op.drop_table("tournament_stage_fixtures")
    op.drop_index("ix_tournament_stage_rounds_stage_id", table_name="tournament_stage_rounds")
    op.drop_table("tournament_stage_rounds")
    op.drop_index("ix_tournament_stage_entries_team_id", table_name="tournament_stage_entries")
    op.drop_index("ix_tournament_stage_entries_group_id", table_name="tournament_stage_entries")
    op.drop_index("ix_tournament_stage_entries_stage_id", table_name="tournament_stage_entries")
    op.drop_table("tournament_stage_entries")
    op.drop_index("ix_tournament_stage_groups_stage_id", table_name="tournament_stage_groups")
    op.drop_table("tournament_stage_groups")
    op.drop_index("ix_tournament_stages_tournament_id", table_name="tournament_stages")
    op.drop_table("tournament_stages")
