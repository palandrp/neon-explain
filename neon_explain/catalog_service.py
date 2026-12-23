"""Local catalog port implementation; owns transaction and audit composition."""
import logging

from . import catalog, agent_outcome
from .catalog_contract import Conflict, NotFound, SourceLanguageConflict
from .schema import ValidationError


SAVE_ERRORS = {
    SourceLanguageConflict: 'canonical_language_change_blocked',
    Conflict: 'save_conflict',
    ValidationError: 'save_validation_failed',
    NotFound: 'save_reference_missing',
}


class LocalCatalogReader:
    """Read adapter bound to a caller-owned transaction (Core authorization/snapshot)."""
    def __init__(self, connection):
        self._connection = connection

    def search(self, query='', limit=30, offset=0, include_archived=False, *, grouped=False):
        return catalog.search(self._connection, query, limit, offset, include_archived, grouped=grouped)

    def search_archived(self, query='', limit=30, offset=0, *, grouped=False):
        return catalog.search(self._connection, query, limit, offset, grouped=grouped, archived_only=True)

    def describe(self, ident, revision=None):
        return catalog.describe(self._connection, ident, revision)

    def revision_document(self, ident, revision):
        return catalog.get(self._connection, ident, revision)['document']

    def display(self):
        return catalog.display(self._connection)

    def active(self):
        return catalog.active(self._connection)

    def revisions(self, ident, limit=30, offset=0):
        return catalog.revisions(self._connection, ident, limit, offset)


class LocalCatalog:
    """One transaction per operation; audit commits or rolls back with mutations."""
    def __init__(self, transaction, audit):
        self._transaction = transaction
        self._audit = audit

    def _read(self, operation, *args, **kwargs):
        with self._transaction() as connection:
            return operation(connection, *args, **kwargs)

    def _write(self, operation, *args, metadata=False, **kwargs):
        with self._transaction(write=True) as connection:
            turn = agent_outcome.TURN_ID.get()
            if turn is not None:
                actor=agent_outcome.require_active(connection, turn)
                if operation is catalog.save: kwargs['owner_id']=actor

            if operation is catalog.promote_to_english:
                agent_outcome.require_promotion(connection, turn, *args)

            def audit(entity, ident, action, before, after):
                self._audit(connection, entity, ident, action, before, after)
                if turn is not None:
                    agent_outcome.record_mutation(connection, self._audit, turn, entity, ident, action, after)

            result = operation(connection, *args, audit, **kwargs)
            return catalog.metadata(result) if metadata else result

    def search(self, query='', limit=30, offset=0, include_archived=False, *, grouped=False):
        return self._read(catalog.search, query, limit, offset, include_archived, grouped=grouped)

    def search_archived(self, query='', limit=30, offset=0):
        # The bearer is a service credential, not an authenticated user.
        # Read the current account role in the same snapshot as the results.
        with self._transaction() as connection:
            agent_outcome.require_archive_reader(connection)
            return catalog.search(connection, query, limit, offset, archived_only=True)

    def describe(self, ident, revision=None):
        return self._read(catalog.describe, ident, revision)

    def display(self):
        turn = agent_outcome.TURN_ID.get()
        if turn is None:
            return self._read(catalog.display)
        with self._transaction(write=True) as connection:
            result = catalog.display(connection)
            agent_outcome.record_probe(connection, self._audit, turn, present=result['id'] is not None)
            return result

    def active(self):
        return self._read(catalog.active)

    def revisions(self, ident, limit=30, offset=0):
        return self._read(catalog.revisions, ident, limit, offset)

    def save(self, document, expected_revision):
        try:
            return self._write(catalog.save, document, expected_revision, metadata=True, agent=True)
        except (Conflict, ValidationError, NotFound) as exc:
            # The failed write has rolled back. Never commit its transaction for diagnostics.
            turn = agent_outcome.TURN_ID.get()
            code = SAVE_ERRORS.get(type(exc))
            if turn is not None and code is not None:
                try:
                    with self._transaction(write=True) as connection:
                        agent_outcome.record_once(connection, self._audit, turn, code)
                except Conflict:
                    pass  # Closed or expired turn.
                except Exception as error:
                    logging.getLogger(__name__).warning('Save diagnostic unavailable: %s', type(error).__name__)
            raise

    def promote_to_english(self, document, expected_revision):
        return self._write(catalog.promote_to_english, document, expected_revision)

    def replace_tile(self, ident, tile, expected_revision):
        return self._write(catalog.replace_tile, ident, tile, expected_revision, metadata=True, agent=True)

    def archive(self, ident, expected_revision):
        return self._write(catalog.archive, ident, expected_revision, metadata=True)

    def restore(self, ident, revision, expected_revision):
        return self._write(catalog.restore, ident, revision, expected_revision, metadata=True)

    def show(self, ident, expected_revision):
        return self._write(catalog.show, ident, expected_revision, agent=True)

    def clear(self):
        return self._write(catalog.clear)
