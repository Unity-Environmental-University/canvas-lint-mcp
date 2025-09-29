canvas-lint-mcp (MVP)

Purpose
- Standalone MCP server to lint Canvas HTML bodies from a local cache.
- Read-only by default. No Canvas API access required.
- Optional: can add read-only fetch later using a signed config (not enabled yet).

Usage
- Start server (stdio):
  - python -m canvas_lint_mcp.mcp_server
- Configure cache path:
  - Set CANVAS_CACHE_PATH to the directory containing assignments/<course>/<id>.html and pages/<course>/*.html.
  - If unset, it tries ../lisa_brain/.local_context/cache/canvas (sibling), else ~/.unity/canvas/cache/canvas.

Methods (JSON-RPC)
- list_cached_items {course_id, scope='assignments'|'pages'|'all'} -> items[]
- analyze_body {course_id, item_id, kind='assignment'|'page'} -> facts
- lint_course {course_id, scope, only_ids[]} -> results[]

Facts captured
- has_banner, h1_text, section flags (what, instructions, intro, initial_post, responses),
  mark_done_count, rubric_cta, due_phrases, banner_img_alt_ok, tokens_present.

Decoupled & safe
- No dependency on lisa_brain code; reads files only.
- No Canvas API calls.
- If you later want read-only fetch, add a signed canvas.yaml in this repo and use an HMAC sidecar; mirror allowlist policy (DEV_/BP_ prefixes).

Env vars
- CANVAS_CACHE_PATH: path to cache root (preferred)
- CONFIG_GUARD_KEY: HMAC key path for future config signing (not used by lint-only mode)

