"""Pick the Store backend from settings (TELESCORE_STORE=memory|firestore)."""

from telescore.core.config import Settings, StoreBackend
from telescore.storage.base import Store
from telescore.storage.memory import InMemoryStore


def make_store(settings: Settings) -> Store:
    """Return the Store named in settings. Firestore is imported only when chosen."""
    if settings.store_backend is StoreBackend.FIRESTORE:
        from telescore.storage.firestore import FirestoreStore

        return FirestoreStore(project=settings.google_cloud_project)
    return InMemoryStore()
