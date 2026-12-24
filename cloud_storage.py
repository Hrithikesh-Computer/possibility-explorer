from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import streamlit as st


def stable_owner_id(subject: str) -> str:
    """Return a non-reversible, stable Firestore document key for an OIDC subject."""
    if not subject or not subject.strip():
        raise ValueError("A verified OIDC subject is required.")
    return hashlib.sha256(subject.encode("utf-8")).hexdigest()


class FirestoreConfigurationError(RuntimeError):
    """Safe, user-facing Firestore configuration diagnostic."""


class FirestoreHistoryStore:
    """Per-user history and atomic rolling quotas backed by Google Cloud Firestore.

    Credentials are loaded from Streamlit secrets or Application Default Credentials.
    The raw OIDC subject, email, and provider tokens are never written to Firestore.
    """

    def __init__(self, client: Any | None = None):
        if client is None:
            try:
                from google.cloud import firestore
                from google.oauth2 import service_account

                credentials_info = self._secret("FIRESTORE_SERVICE_ACCOUNT_JSON")
                project_id = (
                    self._secret("FIRESTORE_PROJECT_ID")
                    or os.getenv("GOOGLE_CLOUD_PROJECT")
                )

                if not project_id:
                    raise FirestoreConfigurationError(
                        "FIRESTORE_PROJECT_ID is missing. Set it to the Google Cloud project ID."
                    )
                if not credentials_info:
                    raise FirestoreConfigurationError(
                        "FIRESTORE_SERVICE_ACCOUNT_JSON is missing or empty. "
                        "Set the complete service-account JSON as a top-level Streamlit secret."
                    )

                if isinstance(credentials_info, str):
                    try:
                        credentials_info = json.loads(credentials_info)
                    except json.JSONDecodeError:
                        raise FirestoreConfigurationError(
                            "FIRESTORE_SERVICE_ACCOUNT_JSON is not valid JSON."
                        ) from None
                if not isinstance(credentials_info, dict):
                    raise FirestoreConfigurationError(
                        "FIRESTORE_SERVICE_ACCOUNT_JSON must contain a JSON object."
                    )

                required_fields = ("type", "project_id", "client_email", "private_key")
                missing_fields = [
                    field for field in required_fields if not credentials_info.get(field)
                ]
                if missing_fields:
                    raise FirestoreConfigurationError(
                        "The service-account JSON is incomplete. Missing required fields: "
                        + ", ".join(missing_fields)
                        + "."
                    )
                if credentials_info.get("type") != "service_account":
                    raise FirestoreConfigurationError(
                        "The supplied JSON is not a Google service-account key."
                    )
                if str(credentials_info["project_id"]).strip() != str(project_id).strip():
                    raise FirestoreConfigurationError(
                        "FIRESTORE_PROJECT_ID does not match the project_id inside the service-account JSON."
                    )

                try:
                    credentials = service_account.Credentials.from_service_account_info(
                        credentials_info
                    )
                except (TypeError, ValueError):
                    raise FirestoreConfigurationError(
                        "Google rejected the service-account key format. Check that the complete, current JSON key was copied."
                    ) from None

                client = firestore.Client(project=project_id, credentials=credentials)
            except FirestoreConfigurationError:
                raise
            except Exception as exc:
                # Report only the exception class. Provider errors can contain
                # request metadata, so never expose raw exception text or secrets.
                raise FirestoreConfigurationError(
                    f"Firestore client creation failed ({type(exc).__name__}). "
                    "Check the installed Firestore dependency and server credentials."
                ) from None
        self.client = client

    @staticmethod
    def _secret(name: str) -> Any:
        try:
            return st.secrets.get(name)
        except Exception:
            return os.getenv(name)

    def _user(self, owner_id: str):
        if not owner_id:
            raise ValueError("A user owner is required.")
        return self.client.collection("possibility_explorer_users").document(owner_id)

    def save(
        self,
        owner_id: str,
        problem: str,
        context: str,
        model: str,
        result: dict[str, Any],
    ) -> str:
        record = {
            "created_at": datetime.now(timezone.utc),
            "problem": problem,
            "context": context,
            "model": model,
            "result": result,
        }
        reference = self._user(owner_id).collection("explorations").document()
        reference.set(record)
        return reference.id

    def list_recent(self, owner_id: str, limit: int = 30) -> list[dict[str, Any]]:
        bounded_limit = max(1, min(int(limit), 100))
        query = (
            self._user(owner_id)
            .collection("explorations")
            .order_by("created_at", direction="DESCENDING")
            .limit(bounded_limit)
        )
        records = []
        for snapshot in query.stream():
            record = snapshot.to_dict() or {}
            created_at = record.get("created_at")
            if isinstance(created_at, datetime):
                created_at = created_at.astimezone(timezone.utc).isoformat(timespec="seconds")
            records.append(
                {
                    "id": snapshot.id,
                    "created_at": str(created_at or ""),
                    "problem": str(record.get("problem", "")),
                    "context": str(record.get("context", "")),
                    "model": str(record.get("model", "")),
                    "result": record.get("result", {}),
                }
            )
        return records

    def consume_quota(
        self,
        owner_id: str,
        limit: int = 5,
        window_seconds: int = 3600,
    ) -> bool:
        from google.cloud import firestore

        bounded_limit = max(1, min(int(limit), 100))
        bounded_window = max(60, min(int(window_seconds), 86400))
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=bounded_window)
        retention_cutoff = now - timedelta(days=1)
        events = self._user(owner_id).collection("usage_events")
        transaction = self.client.transaction()

        @firestore.transactional
        def reserve(tx):
            stale_query = events.where("created_at", "<", retention_cutoff).limit(100)
            stale_events = list(tx.get(stale_query))
            active_query = (
                events.where("created_at", ">=", cutoff)
                .order_by("created_at")
                .limit(bounded_limit)
            )
            active = list(tx.get(active_query))
            if len(active) >= bounded_limit:
                return False
            for stale in stale_events:
                tx.delete(stale.reference)
            tx.create(events.document(), {"created_at": now, "expires_at": now + timedelta(days=1)})
            return True

        return bool(reserve(transaction))
