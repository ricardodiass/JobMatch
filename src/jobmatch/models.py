"""Database models for the initial profile workflow."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Integer, Numeric, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from jobmatch.database import Base


class Profile(Base):
    """Single local user profile imported and reviewed by the application."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    github_url: Mapped[str] = mapped_column(String(255), nullable=False)
    career_goal: Mapped[str] = mapped_column(Text, nullable=False)
    desired_level: Mapped[str] = mapped_column(String(40), nullable=False)
    work_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    locations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    priorities: Mapped[str] = mapped_column(Text, nullable=False, default="")
    resume_original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    resume_stored_name: Mapped[str] = mapped_column(String(80), nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="awaiting_import"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
