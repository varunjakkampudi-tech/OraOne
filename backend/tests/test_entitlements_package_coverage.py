"""Unit tests for the split entitlements package's DB-facing paths.

Companion to ``test_entitlements.py`` (pure resolution logic): these cover
catalog seeding/administration, feature resolution, per-org overrides, the
adoption overview, snapshot caching and the FastAPI guards. Every session is
a fake queueing canned ``scalars``/``scalar``/``execute`` results — no real
DB, Redis or network is touched.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from app.database.models.organization_entitlement import OrganizationEntitlement
from app.database.models.product import Product, ProductStatus, ProductVisibility
from app.middleware.org_context import OrgContext
from app.services import authorization
from app.services.entitlements import catalog, common, features, guards
from app.services.entitlements import resolution, snapshot


# --------------------------------------------------------------------------- #
# Fakes / factories                                                            #
# --------------------------------------------------------------------------- #
class _Rows:
    """Stand-in for a SQLAlchemy result: only ``.all()`` is used."""

    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)


class FakeSession:
    """AsyncSession double returning queued results in call order."""

    def __init__(self, *, scalars=(), scalar=(), execute=()):
        self._scalars = [_Rows(rows) for rows in scalars]
        self._scalar = list(scalar)
        self._execute = [_Rows(rows) for rows in execute]
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.refreshed = []
        self.commit_error = None

    async def scalars(self, _statement):
        return self._scalars.pop(0)

    async def scalar(self, _statement):
        return self._scalar.pop(0)

    async def execute(self, _statement):
        return self._execute.pop(0)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        if self.commit_error is not None:
            raise self.commit_error
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    async def refresh(self, obj):
        self.refreshed.append(obj)


def make_product(**overrides):
    fields = {
        "id": uuid.uuid4(),
        "key": "ai_platform",
        "slug": "ai-platform",
        "name": "OraOne AI Platform",
        "display_name": "AI Platform",
        "description": "Agents and workflows",
        "icon": "Bot",
        "route_prefix": "/app",
        "documentation_url": "https://docs.example.test/ai",
        "status": ProductStatus.GA,
        "visibility": ProductVisibility.VISIBLE,
        "version": "2.0.0",
        "release_notes": "Notes",
        "default_features": ["chat_agents"],
        "default_enabled": True,
        "sort_order": 0,
        "updated_at": datetime(2026, 12, 20, tzinfo=UTC),
    }
    fields.update(overrides)
    return Product(**fields)


def make_flag(name, *, enabled=True, rollout=100, organization_id=None):
    return SimpleNamespace(
        name=name,
        enabled=enabled,
        rollout_percentage=rollout,
        organization_id=organization_id,
    )


def make_ctx():
    return OrgContext(
        user_id=uuid.uuid4(),
        auth_subject="subject-1",
        organization_id=uuid.uuid4(),
        membership_role="owner",
    )


# --------------------------------------------------------------------------- #
# common: cache backends + feature parents                                     #
# --------------------------------------------------------------------------- #
class _NativeTtlCache:
    """Distributed-style backend that owns expiry (raw snapshot values)."""

    native_ttl = True

    def __init__(self):
        self.store = {}
        self.set_calls = []

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ttl_seconds=None):
        self.set_calls.append((key, value, ttl_seconds))
        self.store[key] = value

    def delete(self, key):
        self.store.pop(key, None)

    def clear(self):
        self.store.clear()


def test_cache_native_ttl_backend_stores_raw_snapshot(monkeypatch):
    backend = _NativeTtlCache()
    monkeypatch.setattr(common, "_cache", backend)
    org = uuid.uuid4()
    snap = {"products": {"ai_platform": True}}

    assert common._cache_get(org) is None
    common._cache_set(org, snap)
    # Raw snapshot (no expiry wrapper) with the TTL handed to the backend.
    assert backend.set_calls == [(str(org), snap, common._CACHE_TTL_SECONDS)]
    assert common._cache_get(org) == snap

    common.invalidate_org(str(org))  # string ids are accepted too
    assert common._cache_get(org) is None
    common._cache_set(org, snap)
    common.invalidate_all()
    assert backend.store == {}


def test_feature_parent_known_and_default_catalog_shape():
    assert common._feature_parent("crm") == "ai_platform"
    assert common._feature_parent("never_seen") == common._DEFAULT_PARENT_PRODUCT
    (spec,) = common._DEFAULT_PRODUCTS
    assert spec["key"] == "ai_platform"
    assert spec["default_enabled"] is True
    assert set(spec["default_features"]) <= set(common._FEATURE_PARENT)


# --------------------------------------------------------------------------- #
# catalog: seeding                                                             #
# --------------------------------------------------------------------------- #
async def test_seed_missing_products_uses_scoped_service_context(monkeypatch):
    seen = {}

    @asynccontextmanager
    async def fake_scope(session, context, *, reason):
        seen.update(session=session, context=context, reason=reason)
        yield

    inner = AsyncMock()
    monkeypatch.setattr(catalog, "scoped_rls_context", fake_scope)
    monkeypatch.setattr(catalog, "_seed_missing_products_inner", inner)
    session = FakeSession()

    await catalog._seed_missing_products(session)

    assert seen["session"] is session
    assert seen["context"].service_bypass is True
    assert seen["reason"] == "product_catalogue_seed"
    inner.assert_awaited_once_with(session)


async def test_seed_inner_creates_missing_default_and_invalidates(monkeypatch):
    invalidate = Mock()
    monkeypatch.setattr(catalog, "invalidate_all", invalidate)
    session = FakeSession(scalars=[[]])

    await catalog._seed_missing_products_inner(session)

    (created,) = session.added
    spec = common._DEFAULT_PRODUCTS[0]
    assert created.key == spec["key"]
    assert created.slug == spec["slug"]
    assert created.display_name == spec["display_name"]
    assert created.status == ProductStatus.GA
    assert created.visibility == ProductVisibility.VISIBLE
    assert created.default_features == spec["default_features"]
    assert created.default_enabled is True
    assert session.commits == 1
    invalidate.assert_called_once_with()


async def test_seed_inner_is_idempotent_when_catalog_present(monkeypatch):
    invalidate = Mock()
    monkeypatch.setattr(catalog, "invalidate_all", invalidate)
    session = FakeSession(scalars=[[make_product()]])

    await catalog._seed_missing_products_inner(session)

    assert session.added == []
    assert session.commits == 0
    invalidate.assert_not_called()


async def test_seed_inner_rolls_back_on_commit_race(monkeypatch):
    invalidate = Mock()
    monkeypatch.setattr(catalog, "invalidate_all", invalidate)
    session = FakeSession(scalars=[[]])
    session.commit_error = RuntimeError("unique violation")

    await catalog._seed_missing_products_inner(session)  # must not raise

    assert session.rollbacks == 1
    invalidate.assert_not_called()


# --------------------------------------------------------------------------- #
# catalog: reads + serialisation                                               #
# --------------------------------------------------------------------------- #
async def test_list_products_seeds_then_returns_rows(monkeypatch):
    seed = AsyncMock()
    monkeypatch.setattr(catalog, "_seed_missing_products", seed)
    first, second = (
        make_product(sort_order=0),
        make_product(key="other", slug="other", sort_order=1),
    )
    session = FakeSession(scalars=[[first, second]])

    assert await catalog.list_products(session) == [first, second]
    seed.assert_awaited_once_with(session)


async def test_get_product_found_and_missing():
    product = make_product()
    assert await catalog.get_product(FakeSession(scalar=[product]), "ai_platform") is (
        product
    )
    assert await catalog.get_product(FakeSession(scalar=[None]), "nope") is None


def test_product_to_dict_full_and_nullable_fields():
    product = make_product()
    result = catalog.product_to_dict(product)
    assert result == {
        "id": str(product.id),
        "key": "ai_platform",
        "slug": "ai-platform",
        "name": "OraOne AI Platform",
        "display_name": "AI Platform",
        "description": "Agents and workflows",
        "icon": "Bot",
        "route_prefix": "/app",
        "documentation_url": "https://docs.example.test/ai",
        "status": ProductStatus.GA,
        "visibility": ProductVisibility.VISIBLE,
        "version": "2.0.0",
        "release_notes": "Notes",
        "default_features": ["chat_agents"],
        "default_enabled": True,
        "sort_order": 0,
        "updated_at": "2026-12-20T00:00:00+00:00",
    }
    # The returned feature list is a copy, not the model's list.
    result["default_features"].append("crm")
    assert product.default_features == ["chat_agents"]

    bare = catalog.product_to_dict(
        make_product(
            description=None,
            release_notes=None,
            default_features=None,
            default_enabled=False,
            sort_order=3,
            updated_at=None,
        )
    )
    assert bare["description"] == ""
    assert bare["release_notes"] == ""
    assert bare["default_features"] == []
    assert bare["default_enabled"] is False
    assert bare["sort_order"] == 3
    assert bare["updated_at"] is None


# --------------------------------------------------------------------------- #
# catalog: set_product                                                         #
# --------------------------------------------------------------------------- #
@pytest.fixture
def catalog_writes(monkeypatch):
    """Stub seeding + cache invalidation around catalog mutations."""
    seed = AsyncMock()
    invalidate = Mock()
    monkeypatch.setattr(catalog, "_seed_missing_products", seed)
    monkeypatch.setattr(catalog, "invalidate_all", invalidate)
    return seed, invalidate


async def test_set_product_unknown_key_returns_none(catalog_writes):
    session = FakeSession(scalar=[None])
    assert await catalog.set_product(session, "nope", status=ProductStatus.BETA) is None
    assert session.commits == 0


@pytest.mark.parametrize(
    "kwargs, fragment",
    [
        ({"status": "launched"}, "Invalid status 'launched'"),
        ({"visibility": "public"}, "Invalid visibility 'public'"),
    ],
)
async def test_set_product_rejects_invalid_status_and_visibility(
    catalog_writes, kwargs, fragment
):
    session = FakeSession(scalar=[make_product()])
    with pytest.raises(HTTPException) as excinfo:
        await catalog.set_product(session, "ai_platform", **kwargs)
    assert excinfo.value.status_code == 422
    assert fragment in excinfo.value.detail
    assert session.commits == 0


async def test_set_product_updates_every_field_with_trimming(catalog_writes):
    _, invalidate = catalog_writes
    product = make_product()
    session = FakeSession(scalar=[product])

    result = await catalog.set_product(
        session,
        "ai_platform",
        status=ProductStatus.MAINTENANCE,
        visibility=ProductVisibility.HIDDEN,
        version="  3.0.0  ",
        release_notes="Down for upgrade",
        default_enabled=False,
        display_name="  Platform  ",
        description="d" * 600,
        icon="  Sparkles  ",
        documentation_url="  https://docs.example.test/new  ",
        sort_order=7,
    )

    assert result["before"]["status"] == ProductStatus.GA
    assert result["before"]["default_enabled"] is True
    after = result["after"]
    assert after["status"] == ProductStatus.MAINTENANCE
    assert after["visibility"] == ProductVisibility.HIDDEN
    assert after["version"] == "3.0.0"
    assert after["release_notes"] == "Down for upgrade"
    assert after["default_enabled"] is False
    assert after["display_name"] == "Platform"
    assert after["description"] == "d" * 500  # truncated to column width
    assert after["icon"] == "Sparkles"
    assert after["documentation_url"] == "https://docs.example.test/new"
    assert after["sort_order"] == 7
    assert session.commits == 1
    assert session.refreshed == [product]
    invalidate.assert_called_once_with()


async def test_set_product_blank_strings_keep_or_clear_fields(catalog_writes):
    product = make_product()
    session = FakeSession(scalar=[product])

    result = await catalog.set_product(
        session,
        "ai_platform",
        version="   ",
        display_name="",
        icon="  ",
        documentation_url="",
    )

    after = result["after"]
    assert after["version"] == "2.0.0"  # blank keeps the current value
    assert after["display_name"] == "AI Platform"
    assert after["icon"] is None  # optional fields clear instead
    assert after["documentation_url"] is None
    assert session.commits == 1


async def test_set_product_no_changes_still_commits_and_invalidates(catalog_writes):
    _, invalidate = catalog_writes
    product = make_product()
    session = FakeSession(scalar=[product])

    result = await catalog.set_product(session, "ai_platform")

    assert result["before"] == result["after"]
    assert session.commits == 1
    invalidate.assert_called_once_with()


# --------------------------------------------------------------------------- #
# features: flag evaluation + raw resolution                                   #
# --------------------------------------------------------------------------- #
def test_flag_enabled_rollout_edges(monkeypatch):
    org = uuid.uuid4()
    assert features._flag_enabled_for_org(make_flag("f", rollout=None), org) is True
    assert features._flag_enabled_for_org(make_flag("f", rollout=150), org) is True
    assert features._flag_enabled_for_org(make_flag("f", rollout=-5), org) is False
    # Partial rollout is a strict bucket < percentage comparison.
    monkeypatch.setattr(features, "_rollout_bucket", lambda _org, _name: 49)
    assert features._flag_enabled_for_org(make_flag("f", rollout=50), org) is True
    monkeypatch.setattr(features, "_rollout_bucket", lambda _org, _name: 50)
    assert features._flag_enabled_for_org(make_flag("f", rollout=50), org) is False


async def test_resolve_raw_features_org_rows_override_global():
    org = uuid.uuid4()
    rows = [
        make_flag("chat_agents", enabled=True, rollout=100),
        # Org row wins over the global row and ignores rollout entirely.
        make_flag("chat_agents", enabled=False, rollout=100, organization_id=org),
        make_flag("crm", enabled=True, rollout=0),
        make_flag("crm", enabled=True, rollout=0, organization_id=org),
        make_flag("analytics", enabled=False, rollout=100),
        make_flag("memory", enabled=True, rollout=100),
    ]
    resolved = await features._resolve_raw_features(FakeSession(scalars=[rows]), org)
    assert resolved == {
        "chat_agents": False,
        "crm": True,
        "analytics": False,
        "memory": True,
    }


async def test_resolve_raw_features_no_flags():
    assert (
        await features._resolve_raw_features(FakeSession(scalars=[[]]), uuid.uuid4())
        == {}
    )


async def test_evaluate_features_gates_on_parent_product():
    org = uuid.uuid4()
    rows = [
        make_flag("chat_agents"),
        make_flag("brand_new_feature"),  # unknown -> ai_platform parent
        make_flag("crm", enabled=False),
    ]
    gated = await features.evaluate_features(
        FakeSession(scalars=[rows]), org, product_enabled={"ai_platform": False}
    )
    assert gated == {"chat_agents": False, "brand_new_feature": False, "crm": False}

    # Parent absent from the catalog map: the feature stands alone.
    ungated = await features.evaluate_features(
        FakeSession(scalars=[rows]), org, product_enabled={}
    )
    assert ungated == {"chat_agents": True, "brand_new_feature": True, "crm": False}


async def test_evaluate_features_computes_product_map_when_not_supplied(monkeypatch):
    org = uuid.uuid4()
    get_org_products = AsyncMock(
        return_value=[{"key": "ai_platform", "enabled": False}]
    )
    monkeypatch.setattr(features, "get_org_products", get_org_products)
    session = FakeSession(scalars=[[make_flag("chat_agents")]])

    gated = await features.evaluate_features(session, org)

    assert gated == {"chat_agents": False}
    get_org_products.assert_awaited_once_with(session, org)


# --------------------------------------------------------------------------- #
# resolution: overrides + per-org products                                     #
# --------------------------------------------------------------------------- #
async def test_load_overrides_maps_by_product_key():
    org = uuid.uuid4()
    rows = [
        OrganizationEntitlement(
            organization_id=org, product_key="ai_platform", enabled=False
        ),
        OrganizationEntitlement(organization_id=org, product_key="other", enabled=True),
    ]
    overrides = await resolution._load_overrides(FakeSession(scalars=[rows]), org)
    assert overrides == {row.product_key: row for row in rows}
    assert await resolution._load_overrides(FakeSession(scalars=[[]]), org) == {}


async def test_get_org_products_applies_overrides_and_status_flags(monkeypatch):
    org = uuid.uuid4()
    products = [
        make_product(),  # GA, default on, overridden off below
        make_product(
            key="beta_tool",
            slug="beta-tool",
            status=ProductStatus.BETA,
            default_enabled=False,
            sort_order=1,
        ),
        make_product(
            key="soon_tool",
            slug="soon-tool",
            status=ProductStatus.COMING_SOON,
            sort_order=2,
        ),
        make_product(
            key="maint_tool",
            slug="maint-tool",
            status=ProductStatus.MAINTENANCE,
            sort_order=3,
        ),
        make_product(
            key="old_tool",
            slug="old-tool",
            status=ProductStatus.DEPRECATED,
            sort_order=4,
        ),
        make_product(
            key="preview_tool",
            slug="preview-tool",
            status=ProductStatus.PREVIEW,
            sort_order=5,
        ),
    ]
    monkeypatch.setattr(resolution, "list_products", AsyncMock(return_value=products))
    overrides = [
        OrganizationEntitlement(
            organization_id=org, product_key="ai_platform", enabled=False
        ),
        OrganizationEntitlement(
            organization_id=org, product_key="beta_tool", enabled=True
        ),
        # Even an explicit grant cannot beat a non-usable lifecycle status.
        OrganizationEntitlement(
            organization_id=org, product_key="soon_tool", enabled=True
        ),
    ]
    session = FakeSession(scalars=[overrides])

    detailed = await resolution.get_org_products(session, org)
    by_key = {p["key"]: p for p in detailed}

    assert by_key["ai_platform"]["enabled"] is False
    assert by_key["ai_platform"]["has_override"] is True
    assert by_key["ai_platform"]["override_enabled"] is False
    assert by_key["beta_tool"]["enabled"] is True
    assert by_key["beta_tool"]["beta"] is True
    assert by_key["soon_tool"]["enabled"] is False
    assert by_key["soon_tool"]["coming_soon"] is True
    assert by_key["maint_tool"]["enabled"] is False
    assert by_key["maint_tool"]["maintenance"] is True
    assert by_key["maint_tool"]["has_override"] is False
    assert by_key["maint_tool"]["override_enabled"] is None
    assert by_key["old_tool"]["enabled"] is True  # deprecated stays usable
    assert by_key["old_tool"]["deprecated"] is True
    assert by_key["preview_tool"]["enabled"] is True
    assert by_key["preview_tool"]["preview"] is True


# --------------------------------------------------------------------------- #
# resolution: set_org_entitlement                                              #
# --------------------------------------------------------------------------- #
async def test_set_org_entitlement_creates_override(monkeypatch):
    invalidate = Mock()
    monkeypatch.setattr(resolution, "invalidate_org", invalidate)
    org, admin = uuid.uuid4(), uuid.uuid4()
    session = FakeSession(scalar=[None])

    result = await resolution.set_org_entitlement(
        session, org, "ai_platform", False, admin_user_id=admin
    )

    (row,) = session.added
    assert isinstance(row, OrganizationEntitlement)
    assert row.organization_id == org
    assert row.product_key == "ai_platform"
    assert row.enabled is False
    assert row.updated_by_user_id == admin
    assert session.commits == 1
    assert session.refreshed == [row]
    invalidate.assert_called_once_with(org)
    assert result == {
        "organization_id": str(org),
        "product_key": "ai_platform",
        "enabled": False,
        "before": None,
        "after": {"product_key": "ai_platform", "enabled": False},
    }


async def test_set_org_entitlement_updates_existing_override(monkeypatch):
    invalidate = Mock()
    monkeypatch.setattr(resolution, "invalidate_org", invalidate)
    org, admin = uuid.uuid4(), uuid.uuid4()
    row = OrganizationEntitlement(
        organization_id=org, product_key="ai_platform", enabled=True
    )
    session = FakeSession(scalar=[row])

    result = await resolution.set_org_entitlement(
        session, org, "ai_platform", False, admin_user_id=admin
    )

    assert session.added == []
    assert row.enabled is False
    assert row.updated_by_user_id == admin
    assert result["before"] == {"product_key": "ai_platform", "enabled": True}
    assert result["after"] == {"product_key": "ai_platform", "enabled": False}
    assert result["enabled"] is False
    invalidate.assert_called_once_with(org)


# --------------------------------------------------------------------------- #
# resolution: entitlement_overview                                             #
# --------------------------------------------------------------------------- #
async def test_entitlement_overview_counts_effective_adoption(monkeypatch):
    products = [
        # GA + default on: 2 granted, 1 denied, remaining 7 inherit default.
        make_product(),
        # Default off: only explicit grants count.
        make_product(
            key="opt_in",
            slug="opt-in",
            display_name="",
            name="Opt In",
            default_enabled=False,
            sort_order=1,
        ),
        # Maintenance: default does not count, nobody is effectively enabled.
        make_product(
            key="maint_tool",
            slug="maint-tool",
            status=ProductStatus.MAINTENANCE,
            sort_order=2,
        ),
    ]
    monkeypatch.setattr(resolution, "list_products", AsyncMock(return_value=products))
    override_rows = [
        ("ai_platform", True, 2),
        ("ai_platform", False, 1),
        ("opt_in", True, 3),
        ("maint_tool", False, 4),
    ]
    session = FakeSession(scalar=[10], execute=[override_rows])

    overview = await resolution.entitlement_overview(session)

    assert overview["total_orgs"] == 10
    by_key = {p["key"]: p for p in overview["products"]}
    assert by_key["ai_platform"] == {
        "key": "ai_platform",
        "name": "AI Platform",
        "status": ProductStatus.GA,
        "version": "2.0.0",
        "default_enabled": True,
        "total_orgs": 10,
        "enabled_orgs": 9,
        "disabled_orgs": 1,
        "overrides": 3,
        "overrides_enabled": 2,
        "overrides_disabled": 1,
    }
    assert by_key["opt_in"]["name"] == "Opt In"  # display_name fallback
    assert by_key["opt_in"]["enabled_orgs"] == 3
    assert by_key["opt_in"]["disabled_orgs"] == 7
    assert by_key["maint_tool"]["enabled_orgs"] == 0
    assert by_key["maint_tool"]["disabled_orgs"] == 10
    assert by_key["maint_tool"]["overrides_disabled"] == 4


async def test_entitlement_overview_no_orgs_and_override_overflow(monkeypatch):
    monkeypatch.setattr(
        resolution, "list_products", AsyncMock(return_value=[make_product()])
    )
    # COUNT returns NULL on an empty table -> treated as zero orgs, and stale
    # override rows can never push enabled_orgs above the org total.
    session = FakeSession(scalar=[None], execute=[[("ai_platform", True, 5)]])

    overview = await resolution.entitlement_overview(session)

    assert overview["total_orgs"] == 0
    (item,) = overview["products"]
    assert item["enabled_orgs"] == 0
    assert item["disabled_orgs"] == 0
    assert item["overrides"] == 5


# --------------------------------------------------------------------------- #
# snapshot: build, cache, access requests                                      #
# --------------------------------------------------------------------------- #
def _detailed_product(**overrides):
    base = {
        "key": "ai_platform",
        "slug": "ai-platform",
        "name": "OraOne AI Platform",
        "display_name": "AI Platform",
        "description": "Agents",
        "icon": "Bot",
        "route_prefix": "/app",
        "documentation_url": None,
        "version": "2.0.0",
        "status": ProductStatus.GA,
        "visibility": ProductVisibility.VISIBLE,
        "enabled": True,
        "maintenance": False,
        "coming_soon": False,
        "beta": False,
        "preview": False,
        "deprecated": False,
    }
    base.update(overrides)
    return base


async def test_build_snapshot_shapes_maps_and_catalog(monkeypatch):
    org = uuid.uuid4()
    detailed = [
        _detailed_product(),
        _detailed_product(
            key="maint_tool",
            slug="maint-tool",
            display_name="",
            name="Maintenance Tool",
            status=ProductStatus.MAINTENANCE,
            enabled=False,
            maintenance=True,
        ),
    ]
    evaluate = AsyncMock(return_value={"chat_agents": True})
    monkeypatch.setattr(snapshot, "get_org_products", AsyncMock(return_value=detailed))
    monkeypatch.setattr(snapshot, "evaluate_features", evaluate)
    session = FakeSession()

    result = await snapshot._build_snapshot(session, org)

    assert result["products"] == {"ai_platform": True, "maint_tool": False}
    assert result["maintenance"] == {"ai_platform": False, "maint_tool": True}
    assert result["statuses"] == {
        "ai_platform": ProductStatus.GA,
        "maint_tool": ProductStatus.MAINTENANCE,
    }
    assert result["features"] == {"chat_agents": True}
    # Features are gated by the same product map the snapshot exposes.
    evaluate.assert_awaited_once_with(
        session, org, product_enabled={"ai_platform": True, "maint_tool": False}
    )
    assert [entry["name"] for entry in result["catalog"]] == [
        "AI Platform",
        "Maintenance Tool",  # display_name fallback
    ]
    assert result["catalog"][1]["maintenance"] is True
    assert result["catalog"][0]["route_prefix"] == "/app"


async def test_get_cached_snapshot_hit_skips_build(monkeypatch):
    org = uuid.uuid4()
    cached = {"products": {"ai_platform": True}}
    build = AsyncMock()
    inc = Mock()
    monkeypatch.setattr(snapshot, "_cache_get", Mock(return_value=cached))
    monkeypatch.setattr(snapshot, "_build_snapshot", build)
    monkeypatch.setattr(snapshot.metrics, "inc", inc)

    assert await snapshot.get_cached_snapshot(FakeSession(), org) is cached
    build.assert_not_awaited()
    inc.assert_called_once_with("entitlement_cache_hits_total")


async def test_get_cached_snapshot_miss_builds_and_caches(monkeypatch):
    org = uuid.uuid4()
    built = {"products": {"ai_platform": False}}
    cache_set = Mock()
    inc = Mock()
    session = FakeSession()
    monkeypatch.setattr(snapshot, "_cache_get", Mock(return_value=None))
    monkeypatch.setattr(snapshot, "_build_snapshot", AsyncMock(return_value=built))
    monkeypatch.setattr(snapshot, "_cache_set", cache_set)
    monkeypatch.setattr(snapshot.metrics, "inc", inc)

    assert await snapshot.get_cached_snapshot(session, org) is built
    cache_set.assert_called_once_with(org, built)
    inc.assert_called_once_with("entitlement_cache_misses_total")


async def test_entitlements_snapshot_delegates_to_cached(monkeypatch):
    org = uuid.uuid4()
    session = FakeSession()
    expected = {"products": {}}
    cached = AsyncMock(return_value=expected)
    monkeypatch.setattr(snapshot, "get_cached_snapshot", cached)

    assert await snapshot.entitlements_snapshot(session, org) is expected
    cached.assert_awaited_once_with(session, org)


async def test_record_access_request_normalises_reason():
    ctx = make_ctx()
    session = FakeSession()

    result = await snapshot.record_access_request(
        session, ctx, "ai_platform", reason="  need it for support  "
    )
    assert result == {
        "product_key": "ai_platform",
        "organization_id": str(ctx.organization_id),
        "user_id": str(ctx.user_id),
        "reason": "need it for support",
        "status": "received",
    }

    for blank in (None, "", "   "):
        result = await snapshot.record_access_request(
            session, ctx, "ai_platform", reason=blank
        )
        assert result["reason"] is None

    long_reason = await snapshot.record_access_request(
        session, ctx, "ai_platform", reason="x" * 600
    )
    assert long_reason["reason"] == "x" * 500


# --------------------------------------------------------------------------- #
# guards: dependency factories route through authorization                     #
# --------------------------------------------------------------------------- #
async def test_require_product_allows_and_returns_ctx(monkeypatch):
    ctx, session = make_ctx(), FakeSession()
    decision = Mock()
    authorize = AsyncMock(return_value=decision)
    monkeypatch.setattr(authorization, "authorize", authorize)

    checker = guards.require_product("ai_platform")
    assert await checker(ctx=ctx, session=session) is ctx
    authorize.assert_awaited_once_with(session, ctx, product="ai_platform")
    decision.raise_for_denied.assert_called_once_with()


async def test_require_product_denial_propagates(monkeypatch):
    ctx, session = make_ctx(), FakeSession()
    decision = Mock()
    decision.raise_for_denied.side_effect = HTTPException(
        status_code=503, detail="maintenance"
    )
    monkeypatch.setattr(authorization, "authorize", AsyncMock(return_value=decision))

    checker = guards.require_product("ai_platform")
    with pytest.raises(HTTPException) as excinfo:
        await checker(ctx=ctx, session=session)
    assert excinfo.value.status_code == 503


async def test_require_feature_allows_and_denies(monkeypatch):
    ctx, session = make_ctx(), FakeSession()
    decision = Mock()
    authorize = AsyncMock(return_value=decision)
    monkeypatch.setattr(authorization, "authorize", authorize)

    checker = guards.require_feature("chat_agents")
    assert await checker(ctx=ctx, session=session) is ctx
    authorize.assert_awaited_once_with(session, ctx, feature="chat_agents")

    decision.raise_for_denied.side_effect = HTTPException(
        status_code=403, detail="feature disabled"
    )
    with pytest.raises(HTTPException) as excinfo:
        await checker(ctx=ctx, session=session)
    assert excinfo.value.status_code == 403


def test_guard_checkers_carry_fastapi_dependencies():
    import inspect

    for checker in (guards.require_product("p"), guards.require_feature("f")):
        params = inspect.signature(checker).parameters
        assert set(params) == {"ctx", "session"}
        # Defaults are Depends(...) markers resolved by FastAPI at runtime.
        assert params["ctx"].default.dependency is not None
        assert params["session"].default.dependency is not None
