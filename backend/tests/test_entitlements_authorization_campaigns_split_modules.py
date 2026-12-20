"""Entitlements/authorization/campaigns split: ownership + re-export identity."""

from __future__ import annotations

import importlib
import inspect
import time

import pytest
from fastapi import status

from app.services import (
    authorization,
    contact_policy_service,
    entitlements,
    metrics,
    quotas,
)
from app.services import cache as cache_module
from app.services.marketing import campaigns
from app.services.outreach_policy import check_outbound

ENTITLEMENTS_OWNERSHIP = {
    "_seed_missing_products": "app.services.entitlements.catalog",
    "_seed_missing_products_inner": "app.services.entitlements.catalog",
    "list_products": "app.services.entitlements.catalog",
    "get_product": "app.services.entitlements.catalog",
    "product_to_dict": "app.services.entitlements.catalog",
    "set_product": "app.services.entitlements.catalog",
    "log": "app.services.entitlements.common",
    "_DEFAULT_PRODUCTS": "app.services.entitlements.common",
    "_FEATURE_PARENT": "app.services.entitlements.common",
    "_DEFAULT_PARENT_PRODUCT": "app.services.entitlements.common",
    "_feature_parent": "app.services.entitlements.common",
    "_CACHE_TTL_SECONDS": "app.services.entitlements.common",
    "_cache": "app.services.entitlements.common",
    "_cache_get": "app.services.entitlements.common",
    "_cache_set": "app.services.entitlements.common",
    "invalidate_org": "app.services.entitlements.common",
    "invalidate_all": "app.services.entitlements.common",
    "_HTTP": "app.services.entitlements.common",
    "_rollout_bucket": "app.services.entitlements.features",
    "_flag_enabled_for_org": "app.services.entitlements.features",
    "_resolve_raw_features": "app.services.entitlements.features",
    "evaluate_features": "app.services.entitlements.features",
    "require_product": "app.services.entitlements.guards",
    "require_feature": "app.services.entitlements.guards",
    "status_is_usable": "app.services.entitlements.resolution",
    "_effective_product_enabled": "app.services.entitlements.resolution",
    "_load_overrides": "app.services.entitlements.resolution",
    "get_org_products": "app.services.entitlements.resolution",
    "set_org_entitlement": "app.services.entitlements.resolution",
    "entitlement_overview": "app.services.entitlements.resolution",
    "_build_snapshot": "app.services.entitlements.snapshot",
    "get_cached_snapshot": "app.services.entitlements.snapshot",
    "entitlements_snapshot": "app.services.entitlements.snapshot",
    "record_access_request": "app.services.entitlements.snapshot",
}

AUTHORIZATION_OWNERSHIP = {
    "log": "app.services.authorization.common",
    "_flag": "app.services.authorization.common",
    "_enforce_flag": "app.services.authorization.common",
    "ENFORCE_SUBSCRIPTION": "app.services.authorization.common",
    "ENFORCE_QUOTAS": "app.services.authorization.common",
    "AuthzOutcome": "app.services.authorization.common",
    "OUTCOME_STATUS": "app.services.authorization.common",
    "_DENIED_OUTCOMES": "app.services.authorization.common",
    "PolicyResult": "app.services.authorization.common",
    "PolicyEval": "app.services.authorization.common",
    "AuthzDecision": "app.services.authorization.common",
    "_allow": "app.services.authorization.common",
    "_deny": "app.services.authorization.common",
    "_subscription_state": "app.services.authorization.context",
    "AuthorizationContext": "app.services.authorization.context",
    "build_context": "app.services.authorization.context",
    "_run_policies": "app.services.authorization.engine",
    "authorize": "app.services.authorization.engine",
    "require_product": "app.services.authorization.engine",
    "require_feature": "app.services.authorization.engine",
    "require_permission": "app.services.authorization.engine",
    "require_authorization": "app.services.authorization.engine",
    "Policy": "app.services.authorization.policies",
    "AuthenticationPolicy": "app.services.authorization.policies",
    "SubscriptionPolicy": "app.services.authorization.policies",
    "MaintenancePolicy": "app.services.authorization.policies",
    "EntitlementPolicy": "app.services.authorization.policies",
    "FeaturePolicy": "app.services.authorization.policies",
    "PermissionPolicy": "app.services.authorization.policies",
    "QuotaPolicy": "app.services.authorization.policies",
    "DEFAULT_POLICIES": "app.services.authorization.policies",
}

CAMPAIGNS_OWNERSHIP = {
    "log": "app.services.marketing.campaigns.common",
    "MAX_RECIPIENTS": "app.services.marketing.campaigns.common",
    "SEND_BATCH_SIZE": "app.services.marketing.campaigns.common",
    "SENDING_CLAIM_TIMEOUT": "app.services.marketing.campaigns.common",
    "MAX_NAME_LENGTH": "app.services.marketing.campaigns.common",
    "MAX_SUBJECT_LENGTH": "app.services.marketing.campaigns.common",
    "MAX_BODY_LENGTH": "app.services.marketing.campaigns.common",
    "EMAIL_NO_PROVIDER_REASON": "app.services.marketing.campaigns.common",
    "UNSUBSCRIBE_UNAVAILABLE_REASON": "app.services.marketing.campaigns.common",
    "PROVIDER_REFUSED_REASON": "app.services.marketing.campaigns.common",
    "_EMAIL_SHAPE": "app.services.marketing.campaigns.common",
    "_CONSENT_STATES": "app.services.marketing.campaigns.common",
    "_PLAIN_REASONS": "app.services.marketing.campaigns.common",
    "CampaignError": "app.services.marketing.campaigns.common",
    "CampaignNotFound": "app.services.marketing.campaigns.common",
    "CampaignConflict": "app.services.marketing.campaigns.common",
    "_utcnow": "app.services.marketing.campaigns.common",
    "validate_campaign_input": "app.services.marketing.campaigns.common",
    "address_for": "app.services.marketing.campaigns.common",
    "policy_reasons": "app.services.marketing.campaigns.common",
    "attempts_last_24h": "app.services.marketing.campaigns.common",
    "MarketingDeliveryStatus": "app.services.marketing.campaigns.delivery",
    "_as_message_id": "app.services.marketing.campaigns.delivery",
    "receipt_advances": "app.services.marketing.campaigns.delivery",
    "apply_delivery_receipt": "app.services.marketing.campaigns.delivery",
    "_message_text": "app.services.marketing.campaigns.delivery",
    "_deliver": "app.services.marketing.campaigns.delivery",
    "get_campaign": "app.services.marketing.campaigns.planning",
    "create_campaign": "app.services.marketing.campaigns.planning",
    "list_campaigns": "app.services.marketing.campaigns.planning",
    "get_campaign_with_recipients": "app.services.marketing.campaigns.planning",
    "begin_send": "app.services.marketing.campaigns.sending",
    "_already_done_message": "app.services.marketing.campaigns.sending",
    "_load_recipient_pair": "app.services.marketing.campaigns.sending",
    "send_next_batch": "app.services.marketing.campaigns.sending",
    "complete_campaign": "app.services.marketing.campaigns.sending",
    "cancel_campaign": "app.services.marketing.campaigns.sending",
}


PACKAGES = [
    (entitlements, ENTITLEMENTS_OWNERSHIP),
    (authorization, AUTHORIZATION_OWNERSHIP),
    (campaigns, CAMPAIGNS_OWNERSHIP),
]


@pytest.mark.parametrize(
    "package,ownership", PACKAGES, ids=lambda value: getattr(value, "__name__", "map")
)
def test_split_ownership_and_reexport_identity(package, ownership) -> None:
    for name, module_name in ownership.items():
        owner = importlib.import_module(module_name)
        owned = getattr(owner, name)
        # Defined in the owning submodule (functions/classes carry __module__) ...
        if inspect.isfunction(owned) or inspect.isclass(owned):
            assert owned.__module__ == module_name
        # ... and re-exported by identity from the package, so every
        # pre-split import path keeps working.
        assert getattr(package, name) is owned
        assert name in package.__all__


def test_entitlements_reexports_shared_dependencies() -> None:
    assert entitlements.time is time
    assert entitlements.cache is cache_module
    assert entitlements._HTTP is status


def test_authorization_reexports_shared_dependencies() -> None:
    # Tests patch azm.ent.get_cached_snapshot / azm.quotas.check_quota through
    # these module attributes; they must stay the shared module objects.
    assert authorization.ent is entitlements
    assert authorization.quotas is quotas
    assert authorization.metrics is metrics


def test_authorization_default_policy_order() -> None:
    assert [type(policy).__name__ for policy in authorization.DEFAULT_POLICIES] == [
        "AuthenticationPolicy",
        "SubscriptionPolicy",
        "MaintenancePolicy",
        "EntitlementPolicy",
        "FeaturePolicy",
        "PermissionPolicy",
        "QuotaPolicy",
    ]


def test_campaigns_reexports_shared_dependencies() -> None:
    assert campaigns.check_outbound is check_outbound
    assert campaigns.contact_policy_service is contact_policy_service
