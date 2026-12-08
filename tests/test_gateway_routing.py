import json
import unittest
from deploy import native_runner


class GatewayRoutingTests(unittest.TestCase):
    def test_provider_parameter_error_does_not_blame_user_input_length(self):
        classify = getattr(native_runner, 'completion_error_message', None)
        self.assertIsNotNone(classify)
        message = classify({'choices': [{'finish_reason': 'error'}],
                            'hermes': {'error': "HTTP 400: Unsupported parameter: 'max_tokens'", 'failed': True}})
        self.assertIn('요청 형식', message)
        self.assertNotIn('나누', message)
        self.assertIn('한도', classify({'choices': [{'finish_reason': 'length'}]}))

    def test_member_key_request_gateway_configuration(self):
        route = getattr(native_runner, 'gateway_route', None)
        self.assertIsNotNone(route, 'Production routing must support authenticated AI Gateway')
        env = {'SENIOR_AI_GATEWAY_ENABLED': 'true',
               'SENIOR_AI_GATEWAY_ACCOUNT_ID': '0123456789abcdef0123456789abcdef',
               'SENIOR_AI_GATEWAY_ID': 'senior-instructor',
               'SENIOR_AI_GATEWAY_TOKEN': 'synthetic-gateway-token-for-test-only'}
        base, headers = route(env, 'fixture-request')
        self.assertEqual(base, 'https://gateway.ai.cloudflare.com/v1/0123456789abcdef0123456789abcdef/senior-instructor/openai')
        self.assertEqual(headers['cf-aig-authorization'], 'Bearer synthetic-gateway-token-for-test-only')
        self.assertNotIn('Authorization', headers)
        self.assertEqual(headers['cf-aig-collect-log'], 'true')
        self.assertEqual(headers['cf-aig-collect-log-payload'], 'true')
        self.assertEqual(headers['cf-aig-skip-cache'], 'true')
        self.assertEqual(headers['cf-aig-no-wholesale'], 'true')
        self.assertEqual(json.loads(headers['cf-aig-metadata'])['request_id'], 'fixture-request')

    def test_enabled_gateway_missing_or_bad_values_fail_closed(self):
        good = {'SENIOR_AI_GATEWAY_ENABLED': 'true',
                'SENIOR_AI_GATEWAY_ACCOUNT_ID': '0123456789abcdef0123456789abcdef',
                'SENIOR_AI_GATEWAY_ID': 'senior-instructor',
                'SENIOR_AI_GATEWAY_TOKEN': 'synthetic-gateway-token-for-test-only'}
        for change in [{'SENIOR_AI_GATEWAY_TOKEN': ''}, {'SENIOR_AI_GATEWAY_ACCOUNT_ID': 'bad'},
                       {'SENIOR_AI_GATEWAY_ID': '../other'}, {'SENIOR_AI_GATEWAY_TOKEN': 'synthetic-token\r\nInjected: yes'}]:
            with self.subTest(fields=list(change)):
                with self.assertRaises(native_runner.AgentUnavailable):
                    native_runner.gateway_route({**good, **change}, 'fixture')

    def test_disabled_gateway_preserves_explicit_direct_mode(self):
        self.assertEqual(native_runner.gateway_route({}, 'fixture'), (native_runner.OPENAI, {}))
