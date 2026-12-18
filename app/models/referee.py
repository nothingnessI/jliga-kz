# JLIGA_REFEREES_STAGE1_V1
from datetime import date
from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.core import Base


class Referee(Base):
    __tablename__ = "referees"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class MatchOfficial(Base):
    __tablename__ = "match_officials"
    __table_args__ = (
        UniqueConstraint("match_id", "role", name="uq_match_officials_match_role"),
        UniqueConstraint("match_id", "referee_id", name="uq_match_officials_match_referee"),
        CheckConstraint(
            "role IN ('MAIN', 'ASSISTANT_1', 'ASSISTANT_2', 'INSPECTOR')",
            name="ck_match_officials_role",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True)
    referee_id: Mapped[int] = mapped_column(ForeignKey("referees.id", ondelete="RESTRICT"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
