# -*- coding: utf-8 -*-
"""Smoke-test the FreeGG AI endpoint that the money tracker uses.

Reads the same .env as the Flask app, sends one prompt to POST /v1/responses and
prints the reply, so you can confirm the key + model work before touching the UI.

Usage:
    py tools/check_ai.py
    py tools/check_ai.py --prompt "Xin chao bang mot cau."
    py tools/check_ai.py --model gpt-5 --curl
    py tools/check_ai.py --probe gpt-5,gpt-4o,claude-sonnet-4-5
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)                  # the money_tracker package folder
sys.path.insert(0, os.path.dirname(PROJECT_DIR))     # its parent, so `import money_tracker` works

# Windows consoles cannot encode every Vietnamese character - never crash on print
try:
    sys.stdout.reconfigure(errors='replace')
except (AttributeError, ValueError):
    pass

from money_tracker.backend import ai_client

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


def env_candidates():
    """The app (web/app.py) looks next to the DB, users usually keep .env in the repo."""
    return [
        os.path.join(PROJECT_DIR, '.env'),
        os.path.join(os.path.dirname(PROJECT_DIR), '.env'),
    ]


def load_env():
    if load_dotenv is None:
        if any(os.path.exists(path) for path in env_candidates()):
            print('! python-dotenv chua cai, bo qua .env (pip install -r requirements.txt)')
        return
    for env_path in env_candidates():
        if os.path.exists(env_path):
            load_dotenv(env_path, override=False)
            print(f'Da nap {env_path}')
            return
    print('! Khong thay .env - copy .env.example thanh .env roi dien key')


def curl_command(prompt, model=None):
    """Print the equivalent curl call (uses $FREEGG_API_KEY so the secret stays out of history)."""
    config = ai_client.get_config()
    body = {
        'model': model or config['model'],
        'input': [{'role': 'user', 'content': prompt}],
    }
    return (
        f"curl {config['base_url']}/responses \\\n"
        '  -H "Content-Type: application/json" \\\n'
        '  -H "User-Agent: money-tracker/1.0" \\\n'
        '  -H "Authorization: Bearer $FREEGG_API_KEY" \\\n'
        f"  -d '{json.dumps(body, ensure_ascii=False)}'"
    )


def run_once(prompt, model=None):
    result = ai_client.create_response(prompt=prompt, model=model)
    print('\n--- reply ---')
    print(result['text'])
    print('\n--- meta ---')
    print('model={0} id={1} usage={2}'.format(
        result['model'], result['response_id'], result['usage'] or '-'))
    return True


def probe(models, prompt):
    available = []
    for model in models:
        try:
            result = ai_client.create_response(prompt=prompt, model=model, timeout=45)
            available.append(model)
            print('OK    {0} -> {1!r}'.format(model, result['text'][:70]))
        except ai_client.AiClientError as exc:
            print('FAIL  {0} -> {1}'.format(model, exc))
    print('\nKha dung: ' + (', '.join(available) if available else 'khong co model nao'))
    return bool(available)


def main():
    parser = argparse.ArgumentParser(description='Kiem tra ket noi FreeGG Responses API')
    parser.add_argument('--prompt', default='Say hello in one sentence.')
    parser.add_argument('--model', help='ghi de FREEGG_MODEL cho lan chay nay')
    parser.add_argument('--probe', help='danh sach model cach nhau boi dau phay de do model kha dung')
    parser.add_argument('--curl', action='store_true', help='chi in lenh curl tuong duong roi thoat')
    args = parser.parse_args()

    load_env()
    config = ai_client.get_config()

    print('\n--- cau hinh ---')
    for key, value in ai_client.status().items():
        print('{0}: {1}'.format(key, value))

    if args.curl:
        print('\n--- curl ---')
        print(curl_command(args.prompt, args.model))
        return 0

    if not config['api_key']:
        print('\nX Thieu FREEGG_API_KEY - dung o day.')
        return 1

    try:
        if args.probe:
            models = [m.strip() for m in args.probe.split(',') if m.strip()]
            return 0 if probe(models, args.prompt) else 1
        run_once(args.prompt, args.model)
        return 0
    except ai_client.AiClientError as exc:
        print('\nX Loi provider')
        print('  message : {0}'.format(exc))
        print('  status  : {0}'.format(exc.status))
        print('  code    : {0}'.format(exc.code))
        if exc.request_id:
            print('  request : {0}'.format(exc.request_id))
        return 1
    except ValueError as exc:
        print('\nX Du lieu khong hop le: {0}'.format(exc))
        return 1


if __name__ == '__main__':
    sys.exit(main())
