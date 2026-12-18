"""J-Liga YouTube live streams.

Revision ID: yt01f11fa145
"""
from alembic import op
import sqlalchemy as sa
revision = "yt01f11fa145"
down_revision = 'ref5530dead5'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("youtube_lives",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("video_id", sa.String(11), unique=True, nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("state", sa.String(16), nullable=False, server_default="upcoming"),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True))

def downgrade():
    op.drop_table("youtube_lives")
