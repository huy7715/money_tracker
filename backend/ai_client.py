"""Thin client for the FreeGG gateway (OpenAI-compatible Responses API).

The gateway used to expose ``POST /v1/chat/completions``; that endpoint is now
retired and only ``POST /v1/responses`` is served, so this module speaks the
Responses API and normalises the reply back to plain text.

Configuration comes from the environment (see ``.env.example``):

    FREEGG_API_KEY   bearer token (required)
    FREEGG_BASE_URL  defaults to https://freegg.app/v1
    FREEGG_MODEL     defaults to gpt-6.1-sol
    FREEGG_TIMEOUT   request timeout in seconds, defaults to 60

Only the standard library is used, so nothing extra needs to be installed.
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE_URL = 'https://freegg.app/v1'
DEFAULT_MODEL = 'gpt-6.1-sol'
DEFAULT_TIMEOUT = 60.0

# The gateway sits behind Cloudflare, which rejects Python's default urllib
# User-Agent with "error code: 1010". Always send a real one.
USER_AGENT = 'money-tracker/1.0'

VALID_ROLES = ('system', 'developer', 'user', 'assistant')


class AiClientError(RuntimeError):
    """Raised when the provider is unreachable, rejects the request or returns nothing."""

    def __init__(self, message, status=None, code=None, request_id=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.request_id = request_id

    def to_dict(self):
        return {
            'success': False,
            'error': str(self),
            'status': self.status,
            'code': self.code,
            'request_id': self.request_id,
        }


def _timeout_from_env():
    raw = (os.getenv('FREEGG_TIMEOUT') or '').strip()
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT
    return value if value > 0 else DEFAULT_TIMEOUT


def get_config():
    """Read the gateway settings from the environment (safe to call repeatedly)."""
    return {
        'api_key': (os.getenv('FREEGG_API_KEY') or '').strip(),
        'base_url': (os.getenv('FREEGG_BASE_URL') or DEFAULT_BASE_URL).strip().rstrip('/'),
        'model': (os.getenv('FREEGG_MODEL') or DEFAULT_MODEL).strip(),
        'timeout': _timeout_from_env(),
    }


def is_configured():
    return bool(get_config()['api_key'])


def mask_key(api_key):
    """Show enough of a key to recognise it without leaking the secret."""
    if not api_key:
        return ''
    if len(api_key) <= 12:
        return 'sk-***'
    return f"{api_key[:6]}...{api_key[-4:]}"


def status():
    """Non-network description of the current configuration (used by /api/ai/status)."""
    config = get_config()
    return {
        'configured': bool(config['api_key']),
        'base_url': config['base_url'],
        'endpoint': f"{config['base_url']}/responses",
        'model': config['model'],
        'timeout': config['timeout'],
        'api_key': mask_key(config['api_key']),
    }


def normalize_messages(messages):
    """Validate/normalise chat-style messages into Responses API input items."""
    if not isinstance(messages, list) or not messages:
        raise ValueError('messages phải là danh sách không rỗng gồm {"role", "content"}')

    cleaned = []
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise ValueError(f'messages[{index}] phải là object có role/content')
        role = str(message.get('role') or '').strip().lower()
        if role not in VALID_ROLES:
            raise ValueError(f'messages[{index}].role không hợp lệ: {role!r}')
        content = message.get('content')
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f'messages[{index}].content phải là chuỗi không rỗng')
        cleaned.append({'role': role, 'content': content.strip()})
    return cleaned


def extract_text(payload):
    """Pull the assistant text out of a Responses payload (chat-completions shape tolerated)."""
    if not isinstance(payload, dict):
        return ''

    # Responses API exposes this convenience field when the output is plain text
    direct = payload.get('output_text')
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    chunks = []
    for item in payload.get('output') or []:
        if not isinstance(item, dict):
            continue
        for part in item.get('content') or []:
            if not isinstance(part, dict):
                continue
            text = part.get('text')
            if isinstance(text, str) and text.strip():
                chunks.append(text.strip())
    if chunks:
        return '\n'.join(chunks).strip()

    # Legacy chat-completions shape, in case a channel still answers with it
    for choice in payload.get('choices') or []:
        if not isinstance(choice, dict):
            continue
        message = choice.get('message') or {}
        content = message.get('content')
        if isinstance(content, str) and content.strip():
            return content.strip()
    return ''


def _post_json(url, headers, payload, timeout):
    """POST a JSON body, returning ``(status, headers, body text)``.

    Module-level so tests can swap it out and run without network access.
    """
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        method='POST',
        headers=headers,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode('utf-8', 'replace')
            return response.status, dict(response.headers), body
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', 'replace')
        return exc.code, dict(exc.headers or {}), body
    except urllib.error.URLError as exc:
        raise AiClientError(f'Không kết nối được {url}: {exc.reason}') from exc
    except OSError as exc:
        raise AiClientError(f'Không kết nối được {url}: {exc}') from exc


def _error_from_response(status, body):
    """Turn a provider error body into an AiClientError with an actionable hint."""
    code = None
    message = (body or '').strip() or f'HTTP {status}'
    request_id = None

    try:
        payload = json.loads(body)
    except (TypeError, ValueError):
        payload = None

    if isinstance(payload, dict):
        error = payload.get('error')
        if isinstance(error, dict):
            code = error.get('code') or error.get('type')
            message = error.get('message') or message
            request_id = error.get('request_id')
        elif isinstance(error, str):
            message = error
        code = code or payload.get('code')
        request_id = request_id or payload.get('request_id')

    hints = {
        401: 'Kiểm tra lại FREEGG_API_KEY trong file .env.',
        402: 'Tài khoản FreeGG đã hết quota/số dư.',
        404: 'Gateway này chỉ phục vụ POST /v1/responses (chat/completions đã bị gỡ).',
        429: 'Bị giới hạn tốc độ, thử lại sau ít phút.',
        503: 'Không có channel nào phục vụ model này cho nhóm token của bạn.',
    }
    hint = hints.get(status)

    if code == 'endpoint_retired':
        hint = 'Chat Completions đã bị gỡ, dùng POST /v1/responses.'
    elif code == 'model_not_found' or 'No available channel' in message:
        hint = ('Model chưa được bật cho key này. Mở FreeGG console > Tokens để xem '
                'nhóm (group) của token rồi chọn model thuộc nhóm đó.')
    elif 'error code: 1010' in message:
        hint = 'Cloudflare chặn request: phải gửi header User-Agent.'

    text = message if not hint else f'{message} ({hint})'
    return AiClientError(text, status=status, code=code, request_id=request_id)


def create_response(messages=None, prompt=None, model=None, max_output_tokens=None,
                    temperature=None, timeout=None):
    """Call ``POST /v1/responses`` and return ``{'text', 'model', 'response_id', 'usage'}``.

    ``messages`` is a chat-style list; ``prompt`` is a shortcut for a single user turn.
    """
    config = get_config()
    if not config['api_key']:
        raise AiClientError(
            'Chưa cấu hình FREEGG_API_KEY. Copy .env.example thành .env rồi điền key.',
            code='missing_api_key',
        )

    if messages is None:
        if not prompt or not str(prompt).strip():
            raise ValueError('Cần truyền prompt hoặc messages')
        messages = [{'role': 'user', 'content': str(prompt)}]
    messages = normalize_messages(messages)

    payload = {
        'model': (model or config['model']).strip(),
        'input': messages,
        'store': False,
    }
    if max_output_tokens:
        payload['max_output_tokens'] = int(max_output_tokens)
    if temperature is not None:
        payload['temperature'] = float(temperature)

    url = f"{config['base_url']}/responses"
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': USER_AGENT,
        'Authorization': f"Bearer {config['api_key']}",
    }

    call_timeout = timeout if timeout else config['timeout']
    http_status, _, body = _post_json(url, headers, payload, call_timeout)

    data = None
    try:
        data = json.loads(body) if body and body.strip() else None
    except (TypeError, ValueError):
        data = None

    if http_status >= 400 or not isinstance(data, dict) or data.get('error'):
        raise _error_from_response(http_status, body)

    reply = extract_text(data)
    if not reply:
        raise AiClientError(
            'Provider không trả về nội dung văn bản nào.',
            status=http_status,
            code='empty_output',
            request_id=data.get('id'),
        )

    return {
        'text': reply,
        'model': data.get('model') or payload['model'],
        'response_id': data.get('id'),
        'usage': data.get('usage') or {},
    }


def chat(messages, **kwargs):
    """Convenience wrapper: like ``create_response`` but messages-first and text-only."""
    return create_response(messages=messages, **kwargs)['text']
