"""Request and response models for the authentication API."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field

#: Length of the one-time sign-in code emailed to the user.
SIGN_IN_CODE_PATTERN = r"^\d{6}$"


class EmailCodeRequest(BaseModel):
    """Start a passwordless sign-in by emailing a one-time code."""

    email: EmailStr
    # Used only when the address is new and an account is created from this request.
    name: Optional[str] = Field(default=None, max_length=120)
    # Cloudflare Turnstile token. Required only when Turnstile is configured
    # (see GET /api/auth/captcha-config); ignored otherwise.
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)


class CaptchaConfigResponse(BaseModel):
    """Returned by ``GET /api/auth/captcha-config``.

    ``site_key`` is the public Turnstile key the browser renders the widget
    with; it is present only when ``enabled`` is true.
    """

    enabled: bool
    site_key: Optional[str] = None


class EmailChangeRequest(BaseModel):
    """Start an email change: a one-time code is sent to the new address."""

    new_email: EmailStr
    turnstile_token: Optional[str] = Field(default=None, max_length=4096)


class EmailChangeVerifyRequest(BaseModel):
    """Confirm an email change with the code sent to the new address."""

    code: str = Field(..., min_length=6, max_length=6, pattern=SIGN_IN_CODE_PATTERN)


class SessionInfo(BaseModel):
    """One signed-in session (refresh-token family) of the caller.

    ``created_at`` / ``last_seen_at`` / ``user_agent`` are null for sessions
    issued before session metadata was recorded. No token material and no
    IP address are ever included.
    """

    id: str
    created_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    user_agent: Optional[str] = None
    current: bool = False


class VerifyLoginOtpRequest(BaseModel):
    """Exchange an emailed one-time code for a session.

    The acceptance fields are required only when the code creates a new account. The
    versions must match the documents currently in force, as the person saw them.
    """

    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6, pattern=SIGN_IN_CODE_PATTERN)
    terms_accepted: bool = False
    privacy_accepted: bool = False
    marketing_consent: bool = False
    terms_version: Optional[str] = Field(default=None, max_length=64)
    privacy_version: Optional[str] = Field(default=None, max_length=64)


class LoginRequest(BaseModel):
    """Development-only password sign-in (see ``ALLOW_DEV_PASSWORD_LOGIN``)."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=256)


class RefreshTokenRequest(BaseModel):
    """Refresh-token body. A browser session may rely on the httpOnly cookie instead."""

    refresh_token: Optional[str] = Field(default=None, min_length=1)


class UpdateProfileRequest(BaseModel):
    """Change the signed-in user's display name."""

    full_name: str = Field(..., min_length=1, max_length=120)


class SessionResponse(BaseModel):
    """Public sign-in/refresh response.

    Session tokens travel only in httpOnly cookies and are never returned in
    the JSON body, so page scripts (and any XSS) cannot read them.
    """

    token_type: str = "Bearer"
    expires_in: int


class TokensResponse(BaseModel):
    """Internal token pair. Never serialised to clients; see SessionResponse."""

    access_token: str
    id_token: str
    refresh_token: Optional[str] = None
    token_type: str = "Bearer"
    expires_in: int


class UserProfile(BaseModel):
    """Public profile of the signed-in user."""

    userId: str
    email: EmailStr
    name: str
    role: str = "user"
    platform_role: str = "user"
    plan: str = "free"
    status: str = "active"
    createdAt: Optional[datetime] = None
    lastLogin: Optional[datetime] = None


class MessageResponse(BaseModel):
    """A short human-readable confirmation."""

    message: str


class IdentityUser(BaseModel):
    """User record inside the identity payload."""

    id: str
    auth_subject: str
    email: EmailStr
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    role: str
    platform_role: str
    status: str
    created_at: datetime
    last_login_at: Optional[datetime] = None


class IdentityOrganization(BaseModel):
    """Organization record inside the identity payload."""

    id: str
    name: str
    slug: str
    plan: str
    owner_user_id: str
    created_at: datetime


class IdentityMembership(BaseModel):
    """Membership record inside the identity payload."""

    id: str
    organization_id: str
    user_id: str
    role: str
    status: str
    joined_at: Optional[datetime] = None


class IdentityResponse(BaseModel):
    """Returned by ``GET /api/auth/identity``: created on the first call, reused after."""

    user: IdentityUser
    organization: IdentityOrganization
    membership: IdentityMembership
    is_new_user: bool


class DeleteAccountRequest(BaseModel):
    """Confirmed account deletion: re-type the account email and ``DELETE``."""

    confirm_email: EmailStr
    confirmation: str = Field(..., pattern=r"^DELETE$")


class ExportedAccount(BaseModel):
    """The caller's account record inside a data export (never any secret)."""

    id: str
    email: EmailStr
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    role: str
    status: str
    is_email_verified: bool
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None


class ExportedConsent(BaseModel):
    """One recorded signup-consent answer inside a data export."""

    document: str
    version: str
    granted: bool
    recorded_at: datetime


class ExportedProject(BaseModel):
    """Project summary inside a data export."""

    id: str
    name: str
    slug: str
    status: str
    is_default: bool
    created_at: Optional[datetime] = None


class ExportedOrganization(BaseModel):
    """Organization and the caller's membership of it, inside a data export."""

    id: str
    name: str
    slug: str
    plan: str
    is_owner: bool
    membership_role: str
    membership_status: str
    joined_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    projects: list[ExportedProject] = Field(default_factory=list)


class AccountExportResponse(BaseModel):
    """Returned by ``GET /api/auth/account/export``.

    ``scope`` and ``excluded`` state plainly what the export does and does
    not contain, so it never over-claims completeness.
    """

    format_version: int = 1
    exported_at: datetime
    account: ExportedAccount
    signup_consents: list[ExportedConsent] = Field(default_factory=list)
    organizations: list[ExportedOrganization] = Field(default_factory=list)
    scope: list[str] = Field(default_factory=list)
    excluded: list[str] = Field(default_factory=list)


class DeleteAccountResponse(BaseModel):
    """Returned by ``DELETE /api/auth/account`` after deletion commits."""

    message: str
    deleted_at: datetime
    organizations_deleted: int
    memberships_removed: int
    api_keys_revoked: int
    invitations_revoked: int
    retention_note: str
