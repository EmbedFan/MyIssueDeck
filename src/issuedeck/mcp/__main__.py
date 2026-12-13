"""MCP stdio entry point. Run with: python -m issuedeck.mcp"""
from __future__ import annotations

from fastmcp import FastMCP

from issuedeck.mcp import tools

mcp_server = FastMCP("issuedeck")

for fn in (
    tools.list_projects,
    tools.get_project_config,
    tools.create_item,
    tools.update_item,
    tools.bulk_update_items,
    tools.ship_item,
    tools.append_item_event,
    tools.delete_item,
    tools.get_item,
    tools.list_items,
    tools.search_items,
    tools.add_relationship,
    tools.remove_relationship,
    tools.start_work_session,
    tools.list_work_sessions,
    tools.get_work_session,
    tools.update_work_session,
    tools.finish_work_session,
    tools.upload_image,
    tools.upload_image_data,
    tools.list_images,
    tools.get_image,
    tools.delete_image,
    tools.create_document,
    tools.get_document,
    tools.list_documents,
    tools.update_document,
    tools.delete_document,
    tools.list_document_revisions,
    tools.link_document,
    tools.unlink_document,
    tools.list_item_documents,
):
    mcp_server.tool()(fn)


def run() -> int:
    mcp_server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
