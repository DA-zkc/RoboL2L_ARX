import contextlib,io,json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import archive_reader,live,workspace_data as wd
from test_live import Source
RID='0123456789abcdef'*2
REQ='abcdef0123456789'*2
class Physical(Source):
    def __init__(self):
        super().__init__();self.run={'session_id':RID,'synthetic':False,'status':'waiting_reset','versions':[{'version':'v00','programs':[{'program_id':'c001','source':'first()'},{'program_id':'c002','source':'second()','feedback':{'ok':True}}]}],'authorization':'must never leak','initial':{'images':[{'file':'initial-0.jpg'}]},'replays':[]}
    def obj(self,k,q=None):
        if k=='experiment/state':return self.run
        if k=='experiment/records':return {'records':[dict(session_id=RID,synthetic=False)]}
        if k=='experiment/record':return self.run
        return super().obj(k)
class Evidence(unittest.TestCase):
    def setUp(self):
        self.src=Physical();self.reader=live.Live(self.src)
    def test_revisions_source_and_receipts(self):
        e=self.reader.snapshot()['experiment'];self.assertEqual(e['versions'][0]['revisions'],2)
        d=self.reader.record(RID);self.assertEqual(d['versions'][0]['programs'][1]['source'],'second()');self.assertNotIn('authorization',d)
    def test_archived_full_receipt_is_read_on_demand(self):
        original=self.src.obj
        def obj(key,query=None):
            if key=='experiment/record':
                self.assertEqual(query,{'id':RID})
                return dict(self.src.run,versions=[{'version':'v00','programs':[{'program_id':'c002','feedback':{'full':True}}]}])
            return original(key,query)
        self.src.obj=obj
        self.assertEqual(self.reader.record(RID,full=True)['versions'][0]['programs'][0]['feedback'],{'full':True})
    def test_reject_other_run(self):
        with self.assertRaises(live.Unavailable):self.reader.record('not-an-allowed-run')
    def test_reject_synthetic_details(self):
        self.src.run['synthetic']=True
        with self.assertRaises(ValueError):self.reader.record(RID)
    def test_reject_unregistered_video(self):
        with self.assertRaises(live.Unavailable),self.reader.download(RID,'video','wrong.mp4'):pass
    def test_unregistered_observation(self):
        with self.assertRaises(live.Unavailable):self.reader.observed_image('another-frame','global','rgb')
    def test_no_profile_secrets(self):
        value=wd.project('experiment/settings',{'profiles':{'p':{'model':'one','api_key':'PRIVATE','base_url':'PRIVATE'}}})
        self.assertNotIn('PRIVATE',repr(value));self.assertEqual(value['profiles']['p']['model'],'one')
    def test_archive_input_index_and_binding(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(archive_reader,'ROOT',Path(tmp)):
            folder=Path(tmp)/RID/'model-requests';folder.mkdir(parents=True)
            (folder/(REQ+'.json')).write_text(json.dumps({'request_id':REQ,'messages':[{'role':'user','content':'original'}],'authorization':'PRIVATE'}))
            self.assertEqual(self.reader.requests(RID)['requests'],[REQ]);d=self.reader.requests(RID,REQ);self.assertNotIn('PRIVATE',repr(d))
            self.assertEqual(d['messages'][0]['content'],'original')
            for bad in ('../other','symlink','experiment-model-settings'):
                with self.assertRaises((ValueError,live.Unavailable)):self.reader.requests(RID,bad)
            link=folder/('a'*32+'.json');link.symlink_to(folder/(REQ+'.json'))
            with self.assertRaises(OSError):self.reader.requests(RID,'a'*32)
    def test_faults_keep_hold_and_inspection_separate(self):
        d=wd.safety({'recovery_requires_inspection':True,'robot':{'native_fault':True,'arms':{'left':{'holding':True,'holding_verified':False}}}}, {'software_stop':{'latched':True}}, {})
        self.assertTrue(d['health']['recovery_requires_inspection']);self.assertFalse(d['arms']['left']['holding_verified']);self.assertTrue(d['stop']['latched'])
    def test_positioning_uses_current_experiment_and_preserves_unknown(self):
        src={'teach':{'active':True,'side':'right'},'reset':{'kind':'experiment','available':True,'session_id':RID,'receipt':{'command_completed':False}}}
        self.assertIsNone(wd.positioning(src,'other'))
        self.assertIsNone(wd.positioning(None,RID))
        out=wd.positioning(src,RID);self.assertTrue(out['teach']['active']);self.assertFalse(out['reset']['receipt']['command_completed'])
        self.assertNotIn('session_id',out['reset'])
    def test_review_window_exposes_flag_only_while_reviewing(self):
        d=wd.experiment({'status':'reviewing','review_preparation_token':'test-window'})
        self.assertTrue(d['review_preparation_available']);self.assertNotIn('test-window',repr(d))
        self.assertFalse(wd.experiment({'status':'executing','review_preparation_token':'test-window'})['review_preparation_available'])

    def test_native_preset_record_and_guidance_countdown_reach_preview(self):
        preset={'record':'global,right_wrist','speed':.04,'reset_speed_multiplier':.5,'skills':'Reference A'}
        self.assertEqual(wd.project('experiment/presets',{'presets':[preset]})['presets'][0],preset)
        out=wd.positioning({'teach':{'countdown_s':4},'reset':{'kind':'fixed'}},None)
        self.assertEqual(out['teach']['countdown_s'],4)
