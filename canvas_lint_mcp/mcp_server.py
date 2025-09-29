#!/usr/bin/env python3
"""Canvas Lint MCP (stdio JSON-RPC, minimal)

Reads cached HTML bodies from a sibling lisa_brain repo and lints structure.
No network, no Canvas writes. Safe for agents.
"""
from __future__ import annotations
import os, sys, json, re
from pathlib import Path
from typing import Any, Dict, List, Tuple


def _resolve_cache_root() -> Path:
    """Resolve the cache directory containing Canvas HTML bodies.
    Order:
    - CANVAS_CACHE_PATH env (preferred)
    - lisa_brain/.local_context/cache/canvas if present as a sibling
    - ~/.unity/canvas/cache/canvas (default)
    """
    env = (os.environ.get('CANVAS_CACHE_PATH') or '').strip()
    if env:
        return Path(os.path.expanduser(env)).resolve()
    # Sibling lisa_brain fallback for developer convenience
    here = Path(__file__).resolve()
    for up in (here.parents[3], here.parents[4] if len(here.parents) > 4 else here.parents[3]):
        cand = up / 'lisa_brain' / '.local_context' / 'cache' / 'canvas'
        if cand.exists():
            return cand
    # Default user cache path
    return Path(os.path.expanduser('~/.unity/canvas/cache/canvas')).resolve()


CACHE = _resolve_cache_root()


def _read_json(p: Path) -> Any:
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return None


def list_cached_items(params: Dict[str, Any]) -> Dict[str, Any]:
    course = str(params.get('course_id') or '')
    scope = (params.get('scope') or 'assignments').lower()
    out: List[Dict[str, Any]] = []
    if scope in ('assignments', 'all'):
        a_file = CACHE / f'assignments-{course}.json'
        items = _read_json(a_file) or []
        for a in items:
            out.append({'id': a.get('id'), 'type': 'assignment', 'title': a.get('name'), 'path': str(CACHE / 'assignments' / course / f"{a.get('id')}.html")})
    if scope in ('pages', 'all'):
        p_file = CACHE / f'pages-{course}.json'
        items = _read_json(p_file) or []
        for p in items:
            fn = f"{(p.get('url') or p.get('id'))}.html"
            out.append({'id': p.get('id') or p.get('url'), 'type': 'page', 'title': p.get('title'), 'path': str(CACHE / 'pages' / course / fn)})
    return {'items': out}


def _load_html(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8')
    except Exception:
        return ''


def _has(cls: str, html: str) -> bool:
    # Quick class presence check
    return re.search(rf'class=["\'][^"\']*\b{re.escape(cls)}\b', html) is not None


def analyze_body(params: Dict[str, Any]) -> Dict[str, Any]:
    course = str(params.get('course_id') or '')
    item = str(params.get('item_id') or '')
    kind = (params.get('kind') or 'assignment').lower()
    if kind == 'assignment':
        path = CACHE / 'assignments' / course / f'{item}.html'
    else:
        path = CACHE / 'pages' / course / f'{item}.html'
    html = _load_html(path)
    facts: Dict[str, Any] = {
        'path': str(path),
        'exists': bool(html),
    }
    if not html:
        return {'facts': facts}
    # Banner + H1
    facts['has_banner'] = _has('cbt-banner', html) and _has('cbt-image-banner', html)
    h1m = re.search(r'<h1[^>]*>(.*?)</h1>', html, flags=re.I | re.S)
    facts['h1_text'] = (re.sub('<[^<]+?>', '', h1m.group(1)).strip() if h1m else '')
    # Sections
    def has_heading(text: str) -> bool:
        return re.search(rf'<h[23][^>]*>\s*{text}\s*</h[23]>', html, flags=re.I) is not None
    facts['sections'] = {
        'what': has_heading(r"what\s*you'?re\s*doing"),
        'instructions': has_heading('instructions'),
        'intro': has_heading('introduction'),
        'initial_post': has_heading('initial\s*post'),
        'responses': has_heading('responses'),
    }
    # Discussion controls
    facts['mark_done_count'] = len(re.findall(r'class=["\'][^"\']*\bcbt-manual-mark-btn\b', html))
    # Rubric CTA
    m = re.search(r'<a[^>]+href=["\'][^"\']*/assignments/(\d+)[^>]*>\s*([^<]*rubric[^<]*)</a>', html, flags=re.I)
    facts['rubric_cta'] = {'present': bool(m), 'assignment_id': int(m.group(1)) if m else None}
    # Due phrases
    def extract_due(label: str) -> str | None:
        sec = re.search(rf'(<h[23][^>]*>\s*{label}\s*</h[23]>)(.*?)(<h[23]|$)', html, flags=re.I | re.S)
        if not sec: return None
        text = re.sub('<[^<]+?>', ' ', sec.group(2))
        dm = re.search(r'\b(\d{1,2}\s*(AM|PM))\s*ET\b.*\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b', text, flags=re.I)
        return dm.group(0) if dm else None
    facts['due_phrases'] = {
        'initial': extract_due('initial\s*post'),
        'responses': extract_due('responses'),
    }
    # Tokens
    facts['tokens_present'] = bool(re.search(r'\b(verifier|X-Amz-Signature|token)=', html, flags=re.I))
    # Alt on banner image
    im = re.search(r'<div[^>]*cbt-banner-image[^>]*>.*?<img([^>]*)>', html, flags=re.I | re.S)
    alt_ok = False
    if im:
        attrs = im.group(1)
        am = re.search(r'alt=(["\'])(.*?)\1', attrs, flags=re.I)
        alt_ok = bool(am and am.group(2).strip())
    facts['banner_img_alt_ok'] = alt_ok
    return {'facts': facts}


def lint_course(params: Dict[str, Any]) -> Dict[str, Any]:
    course = str(params.get('course_id') or '')
    scope = (params.get('scope') or 'assignments').lower()
    only_ids = set(str(x) for x in (params.get('only_ids') or []))
    listed = list_cached_items({'course_id': course, 'scope': scope})['items']
    results: List[Dict[str, Any]] = []
    for it in listed:
        if only_ids and str(it['id']) not in only_ids:
            continue
        facts = analyze_body({'course_id': course, 'item_id': it['id'], 'kind': it['type']}).get('facts') or {}
        errs: List[Dict[str, str]] = []
        warns: List[Dict[str, str]] = []
        if not facts.get('exists'):
            errs.append({'code': 'missing_body', 'msg': 'No cached HTML body'})
        else:
            if not (facts.get('has_banner') or facts.get('h1_text')):
                errs.append({'code': 'no_title', 'msg': 'Missing banner and H1 title'})
            secs = facts.get('sections') or {}
            if it['type'] == 'assignment':
                # If graded discussion, expect discussion sections; else assignment sections
                # Heuristic: look for rubric CTA and mark-done placeholders
                if facts.get('mark_done_count', 0) >= 1:
                    # Treat as discussion
                    for key, label in [('intro', 'Introduction'), ('initial_post', 'Initial Post'), ('responses', 'Responses')]:
                        if not secs.get(key):
                            errs.append({'code': f'missing_{key}', 'msg': f'Missing section: {label}'})
                    if facts.get('mark_done_count') != 2:
                        errs.append({'code': 'mark_done_count', 'msg': f'Found {facts.get("mark_done_count")} mark-done blocks; need exactly 2'})
                    if not (facts.get('rubric_cta') or {}).get('present'):
                        warns.append({'code': 'rubric_cta', 'msg': 'Rubric CTA not found'})
                    dp = facts.get('due_phrases') or {}
                    if not dp.get('initial'):
                        warns.append({'code': 'due_initial', 'msg': 'Initial Post due phrase missing'})
                    if not dp.get('responses'):
                        warns.append({'code': 'due_responses', 'msg': 'Responses due phrase missing'})
                else:
                    # Treat as assignment
                    if not secs.get('what'):
                        errs.append({'code': 'missing_what', 'msg': "Missing section: 'What you're doing'"})
                    if not secs.get('instructions'):
                        errs.append({'code': 'missing_instructions', 'msg': 'Missing section: Instructions'})
            if not facts.get('banner_img_alt_ok'):
                warns.append({'code': 'banner_alt', 'msg': 'Banner image alt is empty or missing'})
            if facts.get('tokens_present'):
                warns.append({'code': 'token_params', 'msg': 'Token-like query parameters present in URLs'})
        results.append({'id': it['id'], 'type': it['type'], 'title': it.get('title'), 'errors': errs, 'warnings': warns, 'facts': facts})
    return {'results': results}


class Server:
    def __init__(self) -> None:
        self.methods = {
            'list_cached_items': list_cached_items,
            'analyze_body': analyze_body,
            'lint_course': lint_course,
        }

    def handle(self, req: Dict[str, Any]) -> Dict[str, Any]:
        if req.get('method') == 'initialize':
            return {'jsonrpc': '2.0', 'id': req.get('id'), 'result': {'serverInfo': {'name': 'canvas-lint-mcp', 'version': '0.1.0'}}}
        name = req.get('method')
        params = req.get('params') or {}
        fn = self.methods.get(name)
        if not fn:
            return {'jsonrpc': '2.0', 'id': req.get('id'), 'error': {'code': -32601, 'message': f'Method not found: {name}'}}
        try:
            result = fn(params)
            return {'jsonrpc': '2.0', 'id': req.get('id'), 'result': result}
        except Exception as e:
            return {'jsonrpc': '2.0', 'id': req.get('id'), 'error': {'code': -32000, 'message': str(e)}}


def main() -> None:
    server = Server()
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        resp = server.handle(req)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == '__main__':
    main()
