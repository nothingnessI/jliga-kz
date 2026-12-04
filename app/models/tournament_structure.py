
"""Independent tournament stages. Existing Tournament/Match models stay unchanged."""

from sqlalchemy import (
    Boolean, CheckConstraint, ForeignKey, Integer, JSON, String,
    UniqueConstraint, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TournamentStage(Base):
    __tablename__ = "tournament_stages"
    __table_args__ = (
        UniqueConstraint("tournament_id", "name", name="uq_tstage_name"),
        CheckConstraint("circles >= 1", name="ck_tstage_circles"),
        CheckConstraint("kind IN ('league', 'groups', 'knockout')", name="ck_tstage_kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    circles: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    settings: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default=text("'{}'"))


class TournamentStageGroup(Base):
    __tablename__ = "tournament_stage_groups"
    __table_args__ = (
        UniqueConstraint("stage_id", "name", name="uq_tstage_group_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


class TournamentStageEntry(Base):
    __tablename__ = "tournament_stage_entries"
    __table_args__ = (
        UniqueConstraint("stage_id", "team_id", name="uq_tstage_entry_team"),
        CheckConstraint("seed IS NULL OR seed >= 1", name="ck_tstage_entry_seed"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_stage_groups.id", ondelete="CASCADE"), nullable=True, index=True
    )
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TournamentStageRound(Base):
    __tablename__ = "tournament_stage_rounds"
    __table_args__ = (
        UniqueConstraint("stage_id", "group_key", "number", name="uq_tstage_round_number"),
        CheckConstraint("number >= 1", name="ck_tstage_round_number"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_stage_groups.id", ondelete="CASCADE"), nullable=True
    )
    group_key: Mapped[str] = mapped_column(String(24), nullable=False, server_default="")
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)


class TournamentStageFixture(Base):
    __tablename__ = "tournament_stage_fixtures"
    __table_args__ = (
        UniqueConstraint("round_id", "position", name="uq_tstage_fixture_position"),
        UniqueConstraint("match_id", name="uq_tstage_fixture_match"),
        CheckConstraint("position >= 1", name="ck_tstage_fixture_position"),
        CheckConstraint(
            "home_team_id IS NULL OR away_team_id IS NULL OR home_team_id <> away_team_id",
            name="ck_tstage_fixture_distinct_teams",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    round_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stage_rounds.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    home_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    away_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    home_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_stage_fixtures.id", ondelete="SET NULL"), nullable=True
    )
    away_source_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_stage_fixtures.id", ondelete="SET NULL"), nullable=True
    )
    winner_team_id: Mapped[int | None] = mapped_column(
        ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    match_id: Mapped[int | None] = mapped_column(
        ForeignKey("matches.id", ondelete="SET NULL"), nullable=True
    )
    is_bye: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class TournamentStageStanding(Base):
    __tablename__ = "tournament_stage_standings"
    __table_args__ = (
        UniqueConstraint("stage_id", "team_id", name="uq_tstage_standing_team"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    stage_id: Mapped[int] = mapped_column(
        ForeignKey("tournament_stages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("tournament_stage_groups.id", ondelete="CASCADE"), nullable=True
    )
    team_id: Mapped[int] = mapped_column(
        ForeignKey("teams.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    played: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    wins: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    draws: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    losses: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    goals_for: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    goals_against: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    points: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    points_adjustment: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
