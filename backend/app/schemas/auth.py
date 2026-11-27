from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.qa import Locale, PlayedGameEntry

AccountTier = Literal["guest", "member", "supporter_1", "supporter_2"]
QuotaKind = Literal["qa", "upload"]
ReservationStatus = Literal["reserved", "committed", "refunded", "refunded_judge"]


class UserProfile(BaseModel):
    """Authenticated user account snapshot."""

    user_id: str
    email: str | None = None
    display_name: str
    avatar_url: str | None = None
    tier: AccountTier = "member"
    ads_removed_forever: bool = False
    ui_locale: Locale = "ko"


class AdPolicy(BaseModel):
    """Server-authoritative ad placement switches resolved by tier and feature flags."""

    banner_enabled: bool = False
    preroll_enabled: bool = False
    ads_enabled_flag: bool = False


class QuotaSnapshot(BaseModel):
    """Daily KST quota counters and limits for Q&A (cache-miss) and uploads."""

    kst_date: date
    qa_used: int = Field(default=0, ge=0)
    qa_limit: int = Field(default=0, ge=0)
    qa_remaining: int = Field(default=0, ge=0)
    upload_used: int = Field(default=0, ge=0)
    upload_limit: int = Field(default=0, ge=0)
    upload_remaining: int = Field(default=0, ge=0)
    resets_at_kst: datetime


class MeResponse(BaseModel):
    """Unified session, tier, quota, and ad-policy response from `GET /api/v1/me`."""

    authenticated: bool
    tier: AccountTier = "guest"
    user: UserProfile | None = None
    ads: AdPolicy
    quota: QuotaSnapshot
    is_admin: bool = False


class TierSpecItem(BaseModel):
    """Server-authoritative tier quota and privilege entry."""

    tier: AccountTier
    qa_limit: int = Field(ge=0)
    upload_limit: int = Field(ge=0)
    upload_priority: int = Field(ge=0)
    ad_free: bool = False


class TiersPolicyResponse(BaseModel):
    """Dynamic tier policy table served by `GET /api/v1/tiers`."""

    tiers: list[TierSpecItem]


class QuotaReservation(BaseModel):
    """Atomic KST-dated reservation ledger entry preventing midnight rollback skew."""

    reservation_id: str
    user_id: str
    kst_date: date
    kind: QuotaKind
    resource_id: str
    status: ReservationStatus = "reserved"


class DevLoginRequest(BaseModel):
    """Local/test-only session impersonation payload disabled in production."""

    email: str = Field(default="dev@example.com", min_length=3, max_length=200)
    display_name: str = Field(default="Dev Player", min_length=1, max_length=120)
    tier: AccountTier = "member"
    ads_removed_forever: bool = False


class GoogleTokenRequest(BaseModel):
    """Client-submitted Google ID token or OAuth authorization code verification request."""

    id_token: str | None = Field(default=None, min_length=16, max_length=8192)
    code: str | None = Field(default=None, min_length=8, max_length=2048)
    redirect_uri: str | None = Field(default=None, max_length=512)


class PlayedGamesSyncRequest(BaseModel):
    """Replace or merge authenticated user's played/mastered game library."""

    games: list[PlayedGameEntry] = Field(default_factory=list, max_length=250)


class SearchMissRequest(BaseModel):
    """0-result client search telemetry logged for catalog expansion analytics."""

    query_text: str = Field(min_length=1, max_length=200)
    locale: Locale = "ko"
    result_count: int = Field(default=0, ge=0, le=50)


class SearchMissAck(BaseModel):
    recorded: bool = True
