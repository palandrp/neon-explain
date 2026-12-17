"""Local catalog port implementation; owns transaction and audit composition."""
from . import catalog, agent_outcome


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
            agent_outcome.record_probe(connection, self._audit, turn)
            return result

    def active(self):
        return self._read(catalog.active)

    def revisions(self, ident, limit=30, offset=0):
        return self._read(catalog.revisions, ident, limit, offset)

    def save(self, document, expected_revision):
        return self._write(catalog.save, document, expected_revision, metadata=True, agent=True)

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
