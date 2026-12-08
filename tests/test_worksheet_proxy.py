import unittest
from deploy.reconcile_public_route import ROUTE

class WorksheetProxyTests(unittest.TestCase):
    def test_only_image_upload_path_has_large_body_allowance(self):
        handlers=ROUTE['handle']
        self.assertEqual(handlers[0]['handler'],'subroute')
        routes=handlers[0]['routes']
        self.assertEqual(routes[0]['match'],[{'path':['/worksheets/*/upload/']}])
        self.assertEqual(routes[0]['handle'][0]['max_size'],10*1024*1024)
        self.assertEqual(routes[1]['handle'][0]['max_size'],1024*1024)
        self.assertEqual(routes[2]['handle'][0]['handler'],'reverse_proxy')
        self.assertEqual(routes[2]['handle'][0]['upstreams'],[{'dial':'127.0.0.1:8784'}])
