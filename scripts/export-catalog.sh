#!/usr/bin/env bash
# Export current, non-archived documents from supported database schemas.
set -euo pipefail
export NEON_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$NEON_ROOT"
export NEON_PORT="${NEON_PORT:-8096}"
source core/scripts/common.sh
docker compose exec -T app python - <<'PY'
import json
from neon_core import db
from neon_explain import catalog, product
with db.transaction() as c:
    if product.SCHEMA_VERSION==1:
        pages=[catalog.search(c,limit=catalog.CATALOG_LIMIT)]
        for page in pages:
            for item in page:
                print(json.dumps(catalog.get(c,item['id'])['document'],ensure_ascii=False,separators=(',',':')))
    else:
        offset=0
        while True:
            page=catalog.search(c,limit=catalog.CATALOG_LIMIT,offset=offset)
            for item in page:
                print(json.dumps(catalog.get(c,item['id'])['document'],ensure_ascii=False,separators=(',',':')))
            if len(page)<catalog.CATALOG_LIMIT: break
            offset+=len(page)
PY
