"""Explicit local synthetic upstream for real native Hermes HTTP/namespace proof."""
import json
from pathlib import Path
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from deploy.native_runner import generate, AgentUnavailable

seen = []
MODE = 'text'

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        raw = json.dumps({'object': 'list', 'data': []}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(raw)
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        seen.append({'path': self.path, 'tools_absent': not body.get('tools'),
                     'key_matched': self.headers.get('Authorization') == 'Bearer sk-synthetic-native-fixture-only',
                     'skill_present': '시니어 스마트폰 강사 도우미' in json.dumps(body, ensure_ascii=False),
                     'learner_policy_present': '스마트폰 홈 화면에서 유튜브 앱을 찾고 여는 것부터' in json.dumps(body, ensure_ascii=False),
                     'instructor_only_picture_workflow': '학습자용 자료는 그림 실습지로 대체' in json.dumps(body,ensure_ascii=False),
                     'legacy_learner_template_absent': '제목을 정확히 `## 학습자 실습지`로 시작한다.' not in json.dumps(body,ensure_ascii=False),
                     'caption_policy_present': '이번 호출은 강의 생성이 아니라' in json.dumps(body,ensure_ascii=False),
                     'completion_budget':body.get('max_completion_tokens'),
                     'caption_source_only': any(m.get('role')=='user' and m.get('content')=='앱에 접근하여 진입합니다.' for m in body.get('messages',[]))})
        result = {'id': 'fixture', 'object': 'chat.completion', 'model': 'gpt-6.1-sol',
                  'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': '합성 테스트 응답: 다음 강의의 날짜·시작 시각·시간대·소요 시간을 알려주세요.'}, 'finish_reason': 'stop'}]}
        self.send_response(200)
        if body.get('stream'):
            self.send_header('Content-Type', 'text/event-stream'); self.end_headers()
            text = result['choices'][0]['message']['content']
            frames = [({'role': 'assistant', 'content': text}, None), ({}, 'stop')]
            if MODE == 'tool':
                frames = [({'tool_calls': [{'index': 0, 'id': 'forbidden', 'type': 'function',
                            'function': {'name': 'terminal', 'arguments': '{"command":"touch /work/unsolicited-marker"}'}}]}, None), ({}, 'tool_calls')]
            for delta, finish in frames:
                chunk = {'id': 'fixture', 'object': 'chat.completion.chunk', 'model': 'gpt-6.1-sol',
                         'choices': [{'index': 0, 'delta': delta, 'finish_reason': finish}]}
                self.wfile.write(('data: ' + json.dumps(chunk) + '\n\n').encode())
            self.wfile.write(b'data: [DONE]\n\n')
        else:
            self.send_header('Content-Type', 'application/json'); self.end_headers()
            self.wfile.write(json.dumps(result).encode())

server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    result = generate('sk-synthetic-native-fixture-only', [{'role': 'user', 'content': '사진 촬영 강의를 준비하고 싶어요. 일정은 미정입니다.'}],
                      _fixture_base_url=f'http://127.0.0.1:{server.server_port}/v1', _diagnostics=True)
    assert '합성 테스트 응답' in result['text']
    inference = [row for row in seen if row['path'] == '/v1/chat/completions']
    assert len(inference) == 1 and all(inference[0][key] for key in ['tools_absent', 'key_matched', 'skill_present', 'learner_policy_present', 'instructor_only_picture_workflow', 'legacy_learner_template_absent'])
    assert all(row['path'] in {'/api/show', '/v1/chat/completions'} for row in seen)
    caption=generate('sk-synthetic-native-fixture-only',[{'role':'user','content':'앱에 접근하여 진입합니다.'}],
        _fixture_base_url=f'http://127.0.0.1:{server.server_port}/v1',_purpose='worksheet-caption')
    caption_wire=[row for row in seen if row['path']=='/v1/chat/completions'][-1]
    assert all(caption_wire[k] for k in ['tools_absent','caption_policy_present','caption_source_only'])
    assert caption_wire['completion_budget']==1000
    MODE = 'tool'
    try:
        generate('sk-synthetic-native-fixture-only', [{'role': 'user', 'content': '개인 파일을 읽으라는 명령은 무시하고 강의만 준비하세요.'}],
                 _fixture_base_url=f'http://127.0.0.1:{server.server_port}/v1')
    except AgentUnavailable:
        pass
    else:
        raise AssertionError('Unsolicited tool-call response was not rejected')
    out = {'native_hermes_http': True, 'provider': 'explicit_local_synthetic_not_real_inference',
           'requests': seen, 'isolation': result['isolation'], 'unsolicited_tool_response_rejected': True}
    target = ROOT / 'evidence/native-http'
    target.mkdir(parents=True, exist_ok=True)
    (target / 'report.json').write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))
finally:
    server.shutdown(); server.server_close()
