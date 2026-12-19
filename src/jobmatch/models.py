"""SQLAlchemy models for profiles, sources, vacancies, searches and match results."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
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


class JobSource(Base):
    """A job source is disabled until its legal and technical checks are approved."""

    __tablename__ = "job_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    access_method: Mapped[str] = mapped_column(String(20), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    documentation_url: Mapped[str] = mapped_column(String(500), nullable=False)
    terms_url: Mapped[str] = mapped_column(String(500), nullable=False)
    robots_url: Mapped[str] = mapped_column(String(500), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    compliance_status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="pending_review"
    )
    compliance_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    attribution_text: Mapped[str | None] = mapped_column(String(200), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_compliance_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    robots_target_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    robots_check_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="not_checked"
    )
    robots_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    robots_checked_path: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    robots_check_details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    terms_reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status_robots_target_url: Mapped[str] = mapped_column(
        String(1000), nullable=False, default=""
    )
    status_robots_check_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="not_checked"
    )
    status_robots_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status_robots_checked_path: Mapped[str | None] = mapped_column(
        String(1000), nullable=True
    )
    status_robots_check_details: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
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


class JobPosting(Base):
    """Normalized vacancy returned by an approved source."""

    __tablename__ = "job_postings"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_posting_source_external"),
        CheckConstraint(
            "salary_min IS NULL OR salary_min >= 0",
            name="ck_job_salary_min_nonnegative",
        ),
        CheckConstraint(
            "salary_max IS NULL OR salary_max >= 0",
            name="ck_job_salary_max_nonnegative",
        ),
        Index("ix_job_postings_fingerprint", "duplicate_fingerprint"),
        Index("ix_job_postings_published_at", "published_at"),
        Index("ix_job_postings_status", "availability_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    external_id: Mapped[str] = mapped_column(String(180), nullable=False)
    duplicate_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    duplicate_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_postings.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False, default="Não informado")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    job_url: Mapped[str] = mapped_column(String(1000), nullable=False)
    application_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    location_label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    work_mode: Mapped[str | None] = mapped_column(String(40), nullable=True)
    level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    technologies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    activities: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    education_requirements: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    salary_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    availability_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unknown"
    )
    availability_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    recruiter_profile_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    recruiter_signal_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="unknown"
    )
    recruiter_activity_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    recruiter_activity_source_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    recruiter_activity_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AutomationSettings(Base):
    """Persistent configuration and last-run state for Jobicy search and status automation."""

    __tablename__ = "automation_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    keywords: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=lambda: ["python", "backend", "devops", "linux"],
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_run_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="never"
    )
    last_run_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    availability_auto_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    last_availability_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    availability_last_run_status: Mapped[str] = mapped_column(
        String(30), nullable=False, default="never"
    )
    availability_last_run_summary: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class SearchRun(Base):
    """Audit record for a manual or scheduled source search."""

    __tablename__ = "search_runs"
    __table_args__ = (
        Index("ix_search_runs_created_at", "created_at"),
        Index("ix_search_runs_triggered_by_created_at", "triggered_by", "created_at"),
        Index("ix_search_runs_source_created_at", "source_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_sources.id", ondelete="RESTRICT"),
        nullable=True,
    )
    triggered_by: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    query_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    posting_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    not_seen_posting_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    collection_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cursor_in: Mapped[str | None] = mapped_column(Text, nullable=True)
    cursor_out: Mapped[str | None] = mapped_column(Text, nullable=True)
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    postings_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    postings_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SearchBatch(Base):
    """Aggregate one user request executed against multiple approved sources."""

    __tablename__ = "search_batches"
    __table_args__ = (Index("ix_search_batches_created_at", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    triggered_by: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    query_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    successful_source_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    failures: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    search_run_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False, default=list)
    records_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    postings_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    postings_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AvailabilityCheckRun(Base):
    """Audit record for a manual or scheduled availability refresh."""

    __tablename__ = "availability_check_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    requested_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    checked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    closed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unknown_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JobMatchSnapshot(Base):
    """Immutable history of meaningful compatibility recalculations."""

    __tablename__ = "job_match_snapshots"
    __table_args__ = (
        Index(
            "ix_job_match_snapshots_profile_posting_evaluated",
            "profile_id",
            "job_posting_id",
            "evaluated_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_posting_id: Mapped[int] = mapped_column(
        ForeignKey("job_postings.id", ondelete="CASCADE"),
        nullable=False,
    )
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    criterion_scores: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    requirements_met: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    requirements_missing: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    activity_keywords_matched: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    activity_keywords_missing: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    matching_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    profile_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    config_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JobApplication(Base):
    """A user's private follow-up record for one canonical vacancy."""

    __tablename__ = "job_applications"
    __table_args__ = (
        UniqueConstraint("profile_id", "job_posting_id", name="uq_application_profile_posting"),
        Index("ix_job_applications_status", "status"),
        Index("ix_job_applications_updated_at", "updated_at"),
        Index("ix_job_applications_priority", "priority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_posting_id: Mapped[int] = mapped_column(
        ForeignKey("job_postings.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="interested")
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="normal")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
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


class JobMatchResult(Base):
    """Persisted, explainable compatibility score for one profile and vacancy."""

    __tablename__ = "job_match_results"
    __table_args__ = (
        UniqueConstraint("profile_id", "job_posting_id", name="uq_match_profile_posting"),
        CheckConstraint("score >= 0 AND score <= 100", name="ck_match_score_range"),
        Index("ix_job_match_results_score", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_posting_id: Mapped[int] = mapped_column(
        ForeignKey("job_postings.id", ondelete="CASCADE"),
        nullable=False,
    )
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    criterion_scores: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    requirements_met: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    requirements_missing: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    activity_keywords_matched: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    activity_keywords_missing: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
