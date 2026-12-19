"""Direct review through real official CLIs against local protocol fixtures."""
import base64
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from test_official_agent_cli import Handler
from robol2l_deploy.cap.official_agent import OfficialCodingAgent


@unittest.skipUnless(os.environ.get('ROBOL2L_TEST_OFFICIAL_CLI')=='1','opt-in local CLI fixture')
class ReviewCLITests(unittest.TestCase):
    def test_direct_review_has_images_and_feedback_in_first_request(self):
        import cv2
        import numpy as np
        encoded=cv2.imencode('.jpg',np.zeros((24,24,3),dtype=np.uint8))[1]
        image='data:image/jpeg;base64,'+base64.b64encode(encoded).decode()
        for provider,name in [('openai','gpt-5.4'),('claude','claude-sonnet-4-6')]:
            with self.subTest(provider=provider), ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
                server.provider,server.requests,server.paths,server.tool_names=provider,[],[],set()
                fields=dict(kind='program',reason='fixture needs revision',post='Measured IK failure, no task completion')
                server.steps=[('submit_decision',fields)]
                thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    profile=dict(provider=provider,model=name,connection_mode='direct',api_key='fixture-only',
                                 base_url=f'http://127.0.0.1:{server.server_port}/v1')
                    model=OfficialCodingAgent(dict(provider=provider,reasoning='low',profiles={provider:profile}))
                    model.decision_phase='review';model.timeout_s=25
                    content=[dict(type='text',text='unique-complete-review-feedback-123'),dict(type='image_url',image_url=dict(url=image))]
                    with patch.dict(os.environ,{'NO_PROXY':'127.0.0.1','no_proxy':'127.0.0.1'}):
                        result=model.decide([dict(role='user',content=content)])
                    self.assertEqual(result,dict(fields,source=''))
                    first=json.dumps(server.requests[0])
                    self.assertIn('unique-complete-review-feedback-123',first)
                    self.assertTrue('input_image' in first if provider=='openai' else 'image/jpeg' in first)
                    # Claude ends at the accepted submit_decision (claude/endTurn).
                    self.assertEqual(len(server.requests),1 if provider == 'claude' else 2)
                    self.assertEqual([x['tool'] for x in model.agent_trace['tools']],['submit_decision'])
                    self.assertTrue(model.agent_trace['completion']['completed'])
                    print(json.dumps(dict(provider=provider,requests=len(server.requests),direct_image=True,
                                          tools=[x['tool'] for x in model.agent_trace['tools']])))
                finally:server.shutdown();thread.join(2)


if __name__=='__main__':unittest.main()
