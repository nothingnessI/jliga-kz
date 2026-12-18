"""J-Liga referees and match officials — stage 1.

Revision ID: ref5530dead5
"""
from alembic import op
import sqlalchemy as sa

revision = "ref5530dead5"
down_revision = 'c9f7a2d41e60'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "referees",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("first_name", sa.String(length=100), nullable=False),
        sa.Column("last_name", sa.String(length=100), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("photo_url", sa.String(length=500), nullable=True),
    )
    op.create_table(
        "match_officials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("match_id", sa.Integer(), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("referee_id", sa.Integer(), sa.ForeignKey("referees.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.UniqueConstraint("match_id", "role", name="uq_match_officials_match_role"),
        sa.UniqueConstraint("match_id", "referee_id", name="uq_match_officials_match_referee"),
        sa.CheckConstraint("role IN ('MAIN', 'ASSISTANT_1', 'ASSISTANT_2', 'INSPECTOR')", name="ck_match_officials_role"),
    )
    op.create_index("ix_match_officials_match_id", "match_officials", ["match_id"])
    op.create_index("ix_match_officials_referee_id", "match_officials", ["referee_id"])


def downgrade():
    op.drop_index("ix_match_officials_referee_id", table_name="match_officials")
    op.drop_index("ix_match_officials_match_id", table_name="match_officials")
    op.drop_table("match_officials")
    op.drop_table("referees")
