"""Knowledge Base & Documents API (Phase 6).

Endpoints
---------
* ``POST   /api/knowledge-bases``         — create a knowledge base
* ``GET    /api/knowledge-bases``         — list (paginated, searchable)
* ``GET    /api/knowledge-bases/{id}``    — get one
* ``PUT    /api/knowledge-bases/{id}``    — partial update
* ``DELETE /api/knowledge-bases/{id}``    — soft delete (owner/admin)
* ``POST   /api/documents/upload``        — multipart upload (writes to local storage)
* ``GET    /api/documents``               — list (paginated, filterable)
* ``GET    /api/documents/{id}``          — get one
* ``DELETE /api/documents/{id}``          — soft delete (owner/admin)
* ``GET    /api/knowledge/stats``         — dashboard counters

Implementation split into ``bases`` (knowledge-base CRUD),
``documents`` (upload/list/process/stats) and ``helpers``; this
module assembles the router and re-exports the endpoint functions
so existing imports keep working.
"""

from fastapi import APIRouter

from app.api.knowledge import bases, documents
from app.api.knowledge.bases import (
    create_knowledge_base,
    delete_knowledge_base,
    get_knowledge_base,
    list_knowledge_bases,
    update_knowledge_base,
)
from app.api.knowledge.documents import (
    delete_document,
    get_document,
    knowledge_stats,
    list_chunks,
    list_documents,
    process_document_endpoint,
    upload_document,
)
from app.api.knowledge.helpers import (
    _chunk_count_for_doc,
    _chunk_counts_for_doc,
    _doc_count_for_kb,
    _doc_for_org,
    _doc_to_read,
    _kb_for_org,
    _parse_enum,
)

router = APIRouter(tags=["knowledge"])
router.include_router(bases.router)
router.include_router(documents.router)

__all__ = [
    "_chunk_count_for_doc",
    "_chunk_counts_for_doc",
    "_doc_count_for_kb",
    "_doc_for_org",
    "_doc_to_read",
    "_kb_for_org",
    "_parse_enum",
    "create_knowledge_base",
    "delete_document",
    "delete_knowledge_base",
    "get_document",
    "get_knowledge_base",
    "knowledge_stats",
    "list_chunks",
    "list_documents",
    "list_knowledge_bases",
    "process_document_endpoint",
    "router",
    "update_knowledge_base",
    "upload_document",
]
