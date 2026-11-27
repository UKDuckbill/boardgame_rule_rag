from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.schemas.auth import (
    AccountTier,
    AdPolicy,
    MeResponse,
    QuotaKind,
    QuotaReservation,
    QuotaSnapshot,
    TierSpecItem,
    TiersPolicyResponse,
    UserProfile,
)
from app.schemas.qa import Locale, PlayedGameEntry, SkillLevel

KST = ZoneInfo("Asia/Seoul")

# Default tier policy table matching entry_flow_search_first.md §7.1 & §7.5:
# tier -> (daily_qa_limit, daily_upload_limit, upload_priority)
TIER_POLICY: dict[AccountTier, tuple[int, int, int]] = {
    "guest": (0, 0, 0),
    "member": (10, 1, 0),
    "supporter_1": (25, 1, 1),
    "supporter_2": (40, 3, 10),
}


def build_tier_policy_table(
    settings: Settings | None = None,
) -> dict[AccountTier, tuple[int, int, int]]:
    """Build tier policy mapping dynamically from server Settings (env-overridable)."""
    if settings is None:
        return dict(TIER_POLICY)
    return {
        "guest": (0, 0, 0),
        "member": (settings.quota_member_qa, settings.quota_member_upload, 0),
        "supporter_1": (settings.quota_supporter_1_qa, settings.quota_supporter_1_upload, 1),
        "supporter_2": (settings.quota_supporter_2_qa, settings.quota_supporter_2_upload, 10),
    }


def build_tiers_response(settings: Settings | None = None) -> TiersPolicyResponse:
    """Serialize server tier quotas & privileges for `GET /api/v1/tiers`."""
    policy = build_tier_policy_table(settings)
    items = [
        TierSpecItem(
            tier=tier_id,
            qa_limit=qa_limit,
            upload_limit=upload_limit,
            upload_priority=priority,
            ad_free=tier_id in ("supporter_1", "supporter_2"),
        )
        for tier_id, (qa_limit, upload_limit, priority) in policy.items()
    ]
    return TiersPolicyResponse(tiers=items)


class QuotaExceededError(Exception):
    """Raised when an atomic daily KST quota reservation finds 0 remaining capacity."""

    def __init__(self, *, kind: QuotaKind, limit: int, kst_date: date, tier: AccountTier) -> None:
        self.kind = kind
        self.limit = limit
        self.kst_date = kst_date
        self.tier = tier
        super().__init__(f"Daily {kind} quota exceeded ({limit}) on {kst_date.isoformat()}")


def kst_today(now: datetime | None = None) -> date:
    """Return current calendar date in Asia/Seoul (KST)."""
    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    return ref.astimezone(KST).date()


def kst_next_midnight(kst_date_val: date) -> datetime:
    """Return timezone-aware KST midnight when daily quota resets."""
    return datetime.combine(kst_date_val + timedelta(days=1), time.min, tzinfo=KST)


def resolve_limits_and_ads(
    user: UserProfile | None,
    *,
    ads_enabled_flag: bool = False,
    settings: Settings | None = None,
) -> tuple[AccountTier, int, int, int, AdPolicy]:
    """Compute tier limits, upload priority, and server-authoritative ad switches."""
    tier: AccountTier = user.tier if user is not None else "guest"
    policy = build_tier_policy_table(settings)
    qa_limit, upload_limit, priority = policy[tier]
    tier_has_ads = tier in ("guest", "member") and not (
        user is not None and user.ads_removed_forever
    )
    banner_enabled = bool(ads_enabled_flag and tier_has_ads)
    preroll_enabled = bool(ads_enabled_flag and tier_has_ads)
    return (
        tier,
        qa_limit,
        upload_limit,
        priority,
        AdPolicy(
            banner_enabled=banner_enabled,
            preroll_enabled=preroll_enabled,
            ads_enabled_flag=ads_enabled_flag,
        ),
    )


def create_session_token(
    user_id: str,
    *,
    secret: str,
    ttl_seconds: int = 60 * 60 * 24 * 30,
    now_ts: int | None = None,
) -> str:
    """Sign compact HMAC-SHA256 session cookie token."""
    issued = int(now_ts if now_ts is not None else datetime.now(UTC).timestamp())
    payload = json.dumps({"uid": user_id, "exp": issued + ttl_seconds}, separators=(",", ":"))
    b64 = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session_token(
    token: str | None,
    *,
    secret: str,
    now_ts: int | None = None,
) -> str | None:
    """Verify HMAC-SHA256 session cookie and return user_id if valid and unexpired."""
    if not token or "." not in token:
        return None
    b64, sig = token.split(".", 1)
    expected = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        padded = b64 + ("=" * ((4 - len(b64) % 4) % 4))
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        uid = str(data.get("uid") or "")
        exp = int(data.get("exp") or 0)
    except Exception:
        return None
    current = int(now_ts if now_ts is not None else datetime.now(UTC).timestamp())
    if not uid or exp < current:
        return None
    return uid


class AccountStore(ABC):
    """Persistence contract for users, atomic KST quotas, played games, and usage logs."""

    @abstractmethod
    def upsert_user(
        self,
        *,
        user_id: str,
        display_name: str,
        email: str | None = None,
        avatar_url: str | None = None,
        google_sub: str | None = None,
        tier: AccountTier = "member",
        ads_removed_forever: bool = False,
        ui_locale: Locale = "ko",
    ) -> UserProfile:
        """Insert or update a user profile."""

    @abstractmethod
    def get_user(self, user_id: str) -> UserProfile | None:
        """Fetch user profile by user_id."""

    @abstractmethod
    def get_user_by_google_sub(self, google_sub: str) -> UserProfile | None:
        """Fetch user profile by Google sub claim."""

    @abstractmethod
    def build_me_response(
        self,
        user_id: str | None,
        *,
        ads_enabled_flag: bool = False,
        admin_emails: list[str] | None = None,
        now: datetime | None = None,
    ) -> MeResponse:
        """Build authoritative /api/v1/me response for guest or signed-in account."""

    @abstractmethod
    def reserve_quota(
        self,
        *,
        user_id: str,
        kind: QuotaKind,
        resource_id: str,
        now: datetime | None = None,
    ) -> QuotaReservation:
        """Atomically reserve 1 daily quota unit on current KST date."""

    @abstractmethod
    def commit_reservation(self, *, kind: QuotaKind, resource_id: str) -> bool:
        """Mark reserved quota unit committed after successful generation."""

    @abstractmethod
    def refund_reservation(
        self,
        *,
        kind: QuotaKind,
        resource_id: str,
        judge_fail: bool = False,
    ) -> bool:
        """Idempotently refund reserved quota on exact original kst_date upon failure."""

    @abstractmethod
    def get_played_games(self, user_id: str) -> list[PlayedGameEntry]:
        """Return user's synced mastered/played library."""

    @abstractmethod
    def save_played_games(
        self,
        user_id: str,
        games: list[PlayedGameEntry],
    ) -> list[PlayedGameEntry]:
        """Replace user's synced mastered/played library."""

    @abstractmethod
    def record_llm_usage(
        self,
        *,
        purpose: str,
        query_id: str | None,
        game_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_creation_tokens: int,
        cache_read_tokens: int,
        estimated_cost_usd: float,
        estimated_cost_krw: float,
    ) -> None:
        """Persist LLM token usage telemetry."""

    @abstractmethod
    def list_llm_usage(self, limit: int = 50) -> list[dict[str, Any]]:
        """List recent LLM usage logs."""

    @abstractmethod
    def record_search_miss(
        self,
        *,
        query_text: str,
        locale: Locale,
        result_count: int,
    ) -> None:
        """Record 0-result client search telemetry."""

    @abstractmethod
    def list_search_misses(self, limit: int = 50) -> list[dict[str, Any]]:
        """List recent 0-result search logs."""

    @abstractmethod
    def reset_all(self) -> dict[str, int]:
        """Clear all user accounts, sessions/quotas, played games, and telemetry logs."""


class InMemoryAccountStore(AccountStore):
    """Thread-safe in-memory account and atomic KST quota ledger for tests/local mode."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings
        self._lock = threading.Lock()
        self._users: dict[str, UserProfile] = {}
        self._google_sub_index: dict[str, str] = {}
        self._daily_used: dict[tuple[str, date], dict[QuotaKind, int]] = {}
        self._reservations_by_resource: dict[tuple[QuotaKind, str], QuotaReservation] = {}
        self._played_games: dict[str, list[PlayedGameEntry]] = {}
        self._llm_usage: list[dict[str, Any]] = []
        self._search_misses: list[dict[str, Any]] = []

    def upsert_user(
        self,
        *,
        user_id: str,
        display_name: str,
        email: str | None = None,
        avatar_url: str | None = None,
        google_sub: str | None = None,
        tier: AccountTier = "member",
        ads_removed_forever: bool = False,
        ui_locale: Locale = "ko",
    ) -> UserProfile:
        with self._lock:
            existing = self._users.get(user_id)
            profile = UserProfile(
                user_id=user_id,
                email=email if email is not None else (existing.email if existing else None),
                display_name=display_name,
                avatar_url=avatar_url if avatar_url is not None else (
                    existing.avatar_url if existing else None
                ),
                tier=tier,
                ads_removed_forever=(
                    ads_removed_forever or (existing.ads_removed_forever if existing else False)
                ),
                ui_locale=ui_locale,
            )
            self._users[user_id] = profile
            if google_sub:
                self._google_sub_index[google_sub] = user_id
            return profile

    def get_user(self, user_id: str) -> UserProfile | None:
        with self._lock:
            return self._users.get(user_id)

    def get_user_by_google_sub(self, google_sub: str) -> UserProfile | None:
        with self._lock:
            uid = self._google_sub_index.get(google_sub)
            return self._users.get(uid) if uid else None

    def build_me_response(
        self,
        user_id: str | None,
        *,
        ads_enabled_flag: bool = False,
        admin_emails: list[str] | None = None,
        now: datetime | None = None,
    ) -> MeResponse:
        today_kst = kst_today(now)
        resets_at = kst_next_midnight(today_kst)
        with self._lock:
            user = self._users.get(user_id) if user_id else None
            tier, qa_limit, upload_limit, _, ads = resolve_limits_and_ads(
                user,
                ads_enabled_flag=ads_enabled_flag,
                settings=self.settings,
            )
            counts = (
                self._daily_used.get((user.user_id, today_kst), {"qa": 0, "upload": 0})
                if user is not None
                else {"qa": 0, "upload": 0}
            )
            qa_used = counts["qa"]
            upload_used = counts["upload"]

        admin_set = {e.strip().lower() for e in (admin_emails or []) if e.strip()}
        is_admin = bool(user and user.email and user.email.strip().lower() in admin_set)
        return MeResponse(
            authenticated=user is not None,
            tier=tier,
            user=user,
            ads=ads,
            quota=QuotaSnapshot(
                kst_date=today_kst,
                qa_used=qa_used,
                qa_limit=qa_limit,
                qa_remaining=max(0, qa_limit - qa_used),
                upload_used=upload_used,
                upload_limit=upload_limit,
                upload_remaining=max(0, upload_limit - upload_used),
                resets_at_kst=resets_at,
            ),
            is_admin=is_admin,
        )

    def reserve_quota(
        self,
        *,
        user_id: str,
        kind: QuotaKind,
        resource_id: str,
        now: datetime | None = None,
    ) -> QuotaReservation:
        today_kst = kst_today(now)
        with self._lock:
            user = self._users.get(user_id)
            if user is None:
                raise QuotaExceededError(kind=kind, limit=0, kst_date=today_kst, tier="guest")
            tier, qa_limit, upload_limit, _, _ = resolve_limits_and_ads(
                user, settings=self.settings
            )
            limit = qa_limit if kind == "qa" else upload_limit
            key = (user_id, today_kst)
            counts = self._daily_used.setdefault(key, {"qa": 0, "upload": 0})
            if counts[kind] >= limit:
                raise QuotaExceededError(kind=kind, limit=limit, kst_date=today_kst, tier=tier)
            counts[kind] += 1
            reservation = QuotaReservation(
                reservation_id=uuid.uuid4().hex,
                user_id=user_id,
                kst_date=today_kst,
                kind=kind,
                resource_id=resource_id,
                status="reserved",
            )
            self._reservations_by_resource[(kind, resource_id)] = reservation
            return reservation

    def commit_reservation(self, *, kind: QuotaKind, resource_id: str) -> bool:
        with self._lock:
            res = self._reservations_by_resource.get((kind, resource_id))
            if res is None or res.status != "reserved":
                return False
            self._reservations_by_resource[(kind, resource_id)] = res.model_copy(
                update={"status": "committed"}
            )
            return True

    def refund_reservation(
        self,
        *,
        kind: QuotaKind,
        resource_id: str,
        judge_fail: bool = False,
    ) -> bool:
        with self._lock:
            res = self._reservations_by_resource.get((kind, resource_id))
            if res is None or res.status != "reserved":
                return False
            if judge_fail:
                cap = (
                    self.settings.qa_judge_fail_refund_daily_cap
                    if self.settings is not None
                    else 5
                )
                prior_judge_refunds = sum(
                    1
                    for item in self._reservations_by_resource.values()
                    if item.user_id == res.user_id
                    and item.kst_date == res.kst_date
                    and item.status == "refunded_judge"
                )
                if prior_judge_refunds >= cap:
                    self._reservations_by_resource[(kind, resource_id)] = res.model_copy(
                        update={"status": "committed"}
                    )
                    return False
            counts = self._daily_used.get((res.user_id, res.kst_date))
            if counts is not None and counts[kind] > 0:
                counts[kind] -= 1
            self._reservations_by_resource[(kind, resource_id)] = res.model_copy(
                update={"status": "refunded_judge" if judge_fail else "refunded"}
            )
            return True

    def get_played_games(self, user_id: str) -> list[PlayedGameEntry]:
        with self._lock:
            return list(self._played_games.get(user_id, []))

    def save_played_games(
        self,
        user_id: str,
        games: list[PlayedGameEntry],
    ) -> list[PlayedGameEntry]:
        with self._lock:
            self._played_games[user_id] = list(games)
            return list(games)

    def record_llm_usage(
        self,
        *,
        purpose: str,
        query_id: str | None,
        game_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_creation_tokens: int,
        cache_read_tokens: int,
        estimated_cost_usd: float,
        estimated_cost_krw: float,
    ) -> None:
        with self._lock:
            self._llm_usage.append(
                {
                    "recorded_at": datetime.now(UTC).isoformat(),
                    "purpose": purpose,
                    "query_id": query_id,
                    "game_id": game_id,
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cache_creation_tokens": cache_creation_tokens,
                    "cache_read_tokens": cache_read_tokens,
                    "estimated_cost_usd": estimated_cost_usd,
                    "estimated_cost_krw": estimated_cost_krw,
                }
            )

    def list_llm_usage(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(self._llm_usage[-limit:]))

    def record_search_miss(
        self,
        *,
        query_text: str,
        locale: Locale,
        result_count: int,
    ) -> None:
        with self._lock:
            self._search_misses.append(
                {
                    "recorded_at": datetime.now(UTC).isoformat(),
                    "query_text": query_text,
                    "locale": locale,
                    "result_count": result_count,
                }
            )

    def list_search_misses(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(self._search_misses[-limit:]))

    def reset_all(self) -> dict[str, int]:
        with self._lock:
            counts = {
                "users": len(self._users),
                "daily_quotas": len(self._daily_used),
                "quota_reservations": len(self._reservations_by_resource),
                "played_games": sum(len(v) for v in self._played_games.values()),
                "llm_usage": len(self._llm_usage),
                "search_misses": len(self._search_misses),
            }
            self._users.clear()
            self._google_sub_index.clear()
            self._daily_used.clear()
            self._reservations_by_resource.clear()
            self._played_games.clear()
            self._llm_usage.clear()
            self._search_misses.clear()
            return counts


class PostgresAccountStore(AccountStore):
    """PostgreSQL-backed account & atomic KST quota ledger."""

    def __init__(self, dsn: str, settings: Settings | None = None) -> None:
        self.dsn = dsn
        self.settings = settings

    def _connection(self) -> Any:
        import psycopg

        return psycopg.connect(self.dsn, connect_timeout=5)

    def upsert_user(
        self,
        *,
        user_id: str,
        display_name: str,
        email: str | None = None,
        avatar_url: str | None = None,
        google_sub: str | None = None,
        tier: AccountTier = "member",
        ads_removed_forever: bool = False,
        ui_locale: Locale = "ko",
    ) -> UserProfile:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.users (
                    user_id, google_sub, email, display_name, avatar_url,
                    tier, ads_removed_forever, ui_locale
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    google_sub = COALESCE(EXCLUDED.google_sub, public.users.google_sub),
                    email = COALESCE(EXCLUDED.email, public.users.email),
                    display_name = EXCLUDED.display_name,
                    avatar_url = COALESCE(EXCLUDED.avatar_url, public.users.avatar_url),
                    tier = EXCLUDED.tier,
                    ads_removed_forever = (
                        public.users.ads_removed_forever OR EXCLUDED.ads_removed_forever
                    ),
                    ui_locale = EXCLUDED.ui_locale,
                    updated_at = NOW()
                RETURNING user_id, email, display_name, avatar_url, tier,
                    ads_removed_forever, ui_locale
                """,
                (
                    user_id,
                    google_sub,
                    email,
                    display_name,
                    avatar_url,
                    tier,
                    ads_removed_forever,
                    ui_locale,
                ),
            )
            row = cur.fetchone()
            conn.commit()
        if row is None:
            raise RuntimeError("Failed to upsert user record")
        return UserProfile(
            user_id=str(row[0]),
            email=row[1],
            display_name=str(row[2]),
            avatar_url=row[3],
            tier=row[4],
            ads_removed_forever=bool(row[5]),
            ui_locale=row[6],
        )

    def get_user(self, user_id: str) -> UserProfile | None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, email, display_name, avatar_url, tier,
                    ads_removed_forever, ui_locale
                FROM public.users
                WHERE user_id = %s
                """,
                (user_id,),
            )
            row = cur.fetchone()
        if not row:
            return None
        return UserProfile(
            user_id=str(row[0]),
            email=row[1],
            display_name=str(row[2]),
            avatar_url=row[3],
            tier=row[4],
            ads_removed_forever=bool(row[5]),
            ui_locale=row[6],
        )

    def get_user_by_google_sub(self, google_sub: str) -> UserProfile | None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, email, display_name, avatar_url, tier,
                    ads_removed_forever, ui_locale
                FROM public.users
                WHERE google_sub = %s
                """,
                (google_sub,),
            )
            row = cur.fetchone()
        if not row:
            return None
        return UserProfile(
            user_id=str(row[0]),
            email=row[1],
            display_name=str(row[2]),
            avatar_url=row[3],
            tier=row[4],
            ads_removed_forever=bool(row[5]),
            ui_locale=row[6],
        )

    def build_me_response(
        self,
        user_id: str | None,
        *,
        ads_enabled_flag: bool = False,
        admin_emails: list[str] | None = None,
        now: datetime | None = None,
    ) -> MeResponse:
        today_kst = kst_today(now)
        resets_at = kst_next_midnight(today_kst)
        user = self.get_user(user_id) if user_id else None
        tier, qa_limit, upload_limit, _, ads = resolve_limits_and_ads(
            user,
            ads_enabled_flag=ads_enabled_flag,
            settings=self.settings,
        )
        qa_used = 0
        upload_used = 0
        if user is not None:
            with self._connection() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT qa_used, upload_used
                    FROM public.daily_quotas
                    WHERE user_id = %s AND kst_date = %s
                    """,
                    (user.user_id, today_kst),
                )
                row = cur.fetchone()
            if row:
                qa_used = int(row[0])
                upload_used = int(row[1])

        admin_set = {e.strip().lower() for e in (admin_emails or []) if e.strip()}
        is_admin = bool(user and user.email and user.email.strip().lower() in admin_set)
        return MeResponse(
            authenticated=user is not None,
            tier=tier,
            user=user,
            ads=ads,
            quota=QuotaSnapshot(
                kst_date=today_kst,
                qa_used=qa_used,
                qa_limit=qa_limit,
                qa_remaining=max(0, qa_limit - qa_used),
                upload_used=upload_used,
                upload_limit=upload_limit,
                upload_remaining=max(0, upload_limit - upload_used),
                resets_at_kst=resets_at,
            ),
            is_admin=is_admin,
        )

    def reserve_quota(
        self,
        *,
        user_id: str,
        kind: QuotaKind,
        resource_id: str,
        now: datetime | None = None,
    ) -> QuotaReservation:
        today_kst = kst_today(now)
        user = self.get_user(user_id)
        if user is None:
            raise QuotaExceededError(kind=kind, limit=0, kst_date=today_kst, tier="guest")
        tier, qa_limit, upload_limit, _, _ = resolve_limits_and_ads(
            user, settings=self.settings
        )
        limit = qa_limit if kind == "qa" else upload_limit
        res_id = uuid.uuid4().hex

        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.daily_quotas (user_id, kst_date, qa_used, upload_used)
                VALUES (%s, %s, 0, 0)
                ON CONFLICT (user_id, kst_date) DO NOTHING
                """,
                (user_id, today_kst),
            )
            if kind == "qa":
                cur.execute(
                    """
                    UPDATE public.daily_quotas
                    SET qa_used = qa_used + 1
                    WHERE user_id = %s AND kst_date = %s AND qa_used < %s
                    RETURNING qa_used
                    """,
                    (user_id, today_kst, limit),
                )
            else:
                cur.execute(
                    """
                    UPDATE public.daily_quotas
                    SET upload_used = upload_used + 1
                    WHERE user_id = %s AND kst_date = %s AND upload_used < %s
                    RETURNING upload_used
                    """,
                    (user_id, today_kst, limit),
                )
            updated = cur.fetchone()
            if updated is None:
                conn.rollback()
                raise QuotaExceededError(kind=kind, limit=limit, kst_date=today_kst, tier=tier)

            cur.execute(
                """
                INSERT INTO public.quota_reservations (
                    reservation_id, user_id, kst_date, kind, resource_id, status
                )
                VALUES (%s, %s, %s, %s, %s, 'reserved')
                """,
                (res_id, user_id, today_kst, kind, resource_id),
            )
            conn.commit()
        return QuotaReservation(
            reservation_id=res_id,
            user_id=user_id,
            kst_date=today_kst,
            kind=kind,
            resource_id=resource_id,
            status="reserved",
        )

    def commit_reservation(self, *, kind: QuotaKind, resource_id: str) -> bool:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.quota_reservations
                SET status = 'committed', updated_at = NOW()
                WHERE kind = %s AND resource_id = %s AND status = 'reserved'
                RETURNING reservation_id
                """,
                (kind, resource_id),
            )
            row = cur.fetchone()
            conn.commit()
        return row is not None

    def refund_reservation(
        self,
        *,
        kind: QuotaKind,
        resource_id: str,
        judge_fail: bool = False,
    ) -> bool:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT user_id, kst_date, status
                FROM public.quota_reservations
                WHERE kind = %s AND resource_id = %s AND status = 'reserved'
                FOR UPDATE
                """,
                (kind, resource_id),
            )
            res_row = cur.fetchone()
            if res_row is None or str(res_row[2]) != "reserved":
                conn.rollback()
                return False
            res_user_id, res_kst_date = str(res_row[0]), res_row[1]

            if judge_fail:
                cap = (
                    self.settings.qa_judge_fail_refund_daily_cap
                    if self.settings is not None
                    else 5
                )
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM public.quota_reservations
                    WHERE user_id = %s AND kst_date = %s AND status = 'refunded_judge'
                    """,
                    (res_user_id, res_kst_date),
                )
                prior_row = cur.fetchone()
                prior_count = int(prior_row[0]) if prior_row else 0
                if prior_count >= cap:
                    cur.execute(
                        """
                        UPDATE public.quota_reservations
                        SET status = 'committed', updated_at = NOW()
                        WHERE kind = %s AND resource_id = %s AND status = 'reserved'
                        """,
                        (kind, resource_id),
                    )
                    conn.commit()
                    return False

            next_status = "refunded_judge" if judge_fail else "refunded"
            cur.execute(
                """
                UPDATE public.quota_reservations
                SET status = %s, updated_at = NOW()
                WHERE kind = %s AND resource_id = %s AND status = 'reserved'
                RETURNING user_id, kst_date
                """,
                (next_status, kind, resource_id),
            )
            row = cur.fetchone()
            if row is None:
                conn.rollback()
                return False
            if kind == "qa":
                cur.execute(
                    """
                    UPDATE public.daily_quotas
                    SET qa_used = GREATEST(0, qa_used - 1)
                    WHERE user_id = %s AND kst_date = %s
                    """,
                    (row[0], row[1]),
                )
            else:
                cur.execute(
                    """
                    UPDATE public.daily_quotas
                    SET upload_used = GREATEST(0, upload_used - 1)
                    WHERE user_id = %s AND kst_date = %s
                    """,
                    (row[0], row[1]),
                )
            conn.commit()
        return True

    def get_played_games(self, user_id: str) -> list[PlayedGameEntry]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT game_id, skill_level, play_count, title, bgg_id, original_name, in_catalog
                FROM public.user_played_games
                WHERE user_id = %s
                ORDER BY updated_at DESC
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        return [
            PlayedGameEntry(
                game_id=str(row[0]),
                title=str(row[3] or row[0]),
                skill_level=SkillLevel(str(row[1])),
                play_count=int(row[2]),
                bgg_id=int(row[4]) if row[4] is not None else None,
                original_name=str(row[5]) if row[5] is not None else None,
                in_catalog=bool(row[6]) if row[6] is not None else True,
            )
            for row in rows
        ]

    def save_played_games(
        self,
        user_id: str,
        games: list[PlayedGameEntry],
    ) -> list[PlayedGameEntry]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM public.user_played_games WHERE user_id = %s", (user_id,))
            for item in games:
                cur.execute(
                    """
                    INSERT INTO public.user_played_games (
                        user_id, game_id, skill_level, play_count,
                        title, bgg_id, original_name, in_catalog
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, game_id) DO UPDATE SET
                        skill_level = EXCLUDED.skill_level,
                        play_count = EXCLUDED.play_count,
                        title = EXCLUDED.title,
                        bgg_id = EXCLUDED.bgg_id,
                        original_name = EXCLUDED.original_name,
                        in_catalog = EXCLUDED.in_catalog,
                        updated_at = NOW()
                    """,
                    (
                        user_id,
                        item.game_id,
                        item.skill_level.value,
                        item.play_count,
                        item.title,
                        item.bgg_id,
                        item.original_name,
                        item.in_catalog,
                    ),
                )
            conn.commit()
        return list(games)

    def record_llm_usage(
        self,
        *,
        purpose: str,
        query_id: str | None,
        game_id: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_creation_tokens: int,
        cache_read_tokens: int,
        estimated_cost_usd: float,
        estimated_cost_krw: float,
    ) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.llm_usage_logs (
                    purpose, query_id, game_id, model, input_tokens, output_tokens,
                    cache_creation_tokens, cache_read_tokens, estimated_cost_usd,
                    estimated_cost_krw
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    purpose,
                    query_id,
                    game_id,
                    model,
                    input_tokens,
                    output_tokens,
                    cache_creation_tokens,
                    cache_read_tokens,
                    estimated_cost_usd,
                    estimated_cost_krw,
                ),
            )
            conn.commit()

    def list_llm_usage(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT recorded_at, purpose, query_id, game_id, model, input_tokens,
                    output_tokens, cache_creation_tokens, cache_read_tokens,
                    estimated_cost_usd, estimated_cost_krw
                FROM public.llm_usage_logs
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
        return [
            {
                "recorded_at": row[0].isoformat() if row[0] else None,
                "purpose": row[1],
                "query_id": row[2],
                "game_id": row[3],
                "model": row[4],
                "input_tokens": int(row[5]),
                "output_tokens": int(row[6]),
                "cache_creation_tokens": int(row[7]),
                "cache_read_tokens": int(row[8]),
                "estimated_cost_usd": float(row[9]),
                "estimated_cost_krw": float(row[10]),
            }
            for row in rows
        ]

    def record_search_miss(
        self,
        *,
        query_text: str,
        locale: Locale,
        result_count: int,
    ) -> None:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.search_miss_logs (query_text, locale, result_count)
                VALUES (%s, %s, %s)
                """,
                (query_text, locale, result_count),
            )
            conn.commit()

    def list_search_misses(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT created_at, query_text, locale, result_count
                FROM public.search_miss_logs
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
        return [
            {
                "recorded_at": row[0].isoformat() if row[0] else None,
                "query_text": row[1],
                "locale": row[2],
                "result_count": int(row[3]),
            }
            for row in rows
        ]

    def reset_all(self) -> dict[str, int]:
        tables = (
            ("quota_reservations", "public.quota_reservations"),
            ("daily_quotas", "public.daily_quotas"),
            ("played_games", "public.user_played_games"),
            ("users", "public.users"),
            ("llm_usage", "public.llm_usage_logs"),
            ("search_misses", "public.search_miss_logs"),
            ("qa_feedback", "public.qa_feedback_logs"),
        )
        counts: dict[str, int] = {}
        with self._connection() as conn, conn.cursor() as cur:
            for key, qualified in tables:
                cur.execute(f"DELETE FROM {qualified}")  # noqa: S608
                counts[key] = max(0, int(cur.rowcount or 0))
            conn.commit()
        return counts


def build_account_store(settings: Settings) -> AccountStore:
    """Instantiate PostgreSQL or in-memory account & KST quota store."""
    if settings.graph_backend == "postgres":
        return PostgresAccountStore(settings.database_url, settings=settings)
    return InMemoryAccountStore(settings=settings)
