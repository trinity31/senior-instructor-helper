"""Real Hermes/native HTTP with a local synthetic AI Gateway, no live keys/cost."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deploy.native_runner import generate, gateway_route

received = []
KEYS = ['sk-synthetic-member-a-12345678901234567890', 'sk-synthetic-member-b-12345678901234567890']
GATEWAY_TOKEN = 'synthetic-gateway-token-12345678901234567890'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(b'{"data":[]}')
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if not self.path.endswith('/chat/completions'):
            self.send_response(200); self.end_headers(); self.wfile.write(b'{}'); return
        if 'max_tokens' in body:
            self.send_response(400); self.send_header('Content-Type', 'application/json'); self.end_headers()
            self.wfile.write(json.dumps({'error': {'message': "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.",
                                      'type': 'invalid_request_error', 'param': 'max_tokens', 'code': 'unsupported_parameter'}}).encode())
            return
        assert body.get('max_completion_tokens') == 6000, 'Wrong model output budget field'
        index = len(received)
        received.append({
            'member_key_matched': self.headers.get('Authorization') == 'Bearer ' + KEYS[index],
            'gateway_token_matched': self.headers.get('cf-aig-authorization') == 'Bearer ' + GATEWAY_TOKEN,
            'log_enabled': self.headers.get('cf-aig-collect-log') == 'true',
            'payload_log_enabled': self.headers.get('cf-aig-collect-log-payload') == 'true',
            'cache_skipped': self.headers.get('cf-aig-skip-cache') == 'true',
            'no_shared_billing_fallback': self.headers.get('cf-aig-no-wholesale') == 'true',
            'metadata_matched': json.loads(self.headers['cf-aig-metadata'])['request_id'] == f'turn-{index}',
            'no_keys_in_model_body': not any(s in json.dumps(body) for s in [*KEYS, GATEWAY_TOKEN]),
            'tools_absent': not body.get('tools'),
            'wire_keys': sorted(body.keys()),
            'wire_options': {k: body[k] for k in ['model', 'temperature', 'max_tokens', 'max_completion_tokens', 'reasoning_effort', 'reasoning', 'stream'] if k in body},
        })
        self.send_response(200); self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
        for delta, finish in [({'role': 'assistant', 'content': '합성 게이트웨이 응답 확인'}, None), ({}, 'stop')]:
            chunk = {'id': 'fixture', 'object': 'chat.completion.chunk', 'model': 'gpt-6.1-sol',
                     'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}
            self.wfile.write(('data: ' + json.dumps(chunk) + '\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')


server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    for index, key in enumerate(KEYS):
        _, headers = gateway_route({'SENIOR_AI_GATEWAY_ENABLED': 'true',
            'SENIOR_AI_GATEWAY_ACCOUNT_ID': '0123456789abcdef0123456789abcdef',
            'SENIOR_AI_GATEWAY_ID': 'senior-instructor', 'SENIOR_AI_GATEWAY_TOKEN': GATEWAY_TOKEN}, f'turn-{index}')
        result = generate(key, [{'role': 'user', 'content': '사진 촬영 강의를 준비하고 싶어요.'}],
            request_id=f'turn-{index}', _fixture_base_url=f'http://127.0.0.1:{server.server_port}/v1/account/senior-instructor/openai',
            _fixture_gateway_headers=headers, _diagnostics=True)
        assert result['text'] == '합성 게이트웨이 응답 확인'
    assert len(received) == 2 and all(all(row.values()) for row in received)
    report = {'real_native_hermes_http': True, 'gateway_and_provider': 'local_synthetic_not_live',
              'two_distinct_member_keys_sent_per_request': True, 'requests': received}
    out = ROOT / 'evidence/gateway-native'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False, indent=2))
finally:
    server.shutdown(); server.server_close()
