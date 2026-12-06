"""Historical link check only: not a current execution/admission/lease gate."""
import base64, hashlib, json, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parent
def check(raw, record):
    def require(ok, reason):
        if not ok:raise ValueError(reason)
    old=json.loads(raw)
    pred=record['predecessor']; spec=old['spec']
    require(hashlib.sha256(raw).hexdigest()==pred['handover_consumed_sha256'],'CONSUMED_BYTES_CHANGED')
    require(pathlib.PurePosixPath(spec['batch_root']).name==pred['batch'],'PREDECESSOR_CHANGED')
    require(pathlib.PurePosixPath(spec['predecessor_root']).name==record['origin']['batch'],'ORIGIN_CHANGED')
    require(spec['record_sha256']==pred['handover_record_sha256'],'RECORD_CHANGED')
    require(spec['approval_sha256']==pred['handover_approval_sha256'],'APPROVAL_CHANGED')
    require(type(old['markers']) is list and len(old['markers'])==2 and len(set(old['markers']))==2,'MARKERS_INVALID')
    require(old['markers'][1]=='HANDOVER-APPROVAL-'+spec['approval_sha256'],'APPROVAL_MARKER_CHANGED')
    require(old['markers'][0]=='HANDOVER-'+record['origin']['batch']+'-DYNAMIC-94-'+record['execution']['started_epoch'],'EXECUTION_MARKER_CHANGED')
    for name,digest in spec['block_dir_expected'].items():
        require(record['block_dir'].get(name)==digest,'BLOCK_LINK_CHANGED')
    for name in old['markers']:
        require(spec['block_dir_expected'].get(name)==old['marker_sha256'],'CONSUMPTION_MARKER_CHANGED')
    return 'HISTORICAL_LINK_MATCHES_NOT_ADMISSION'
def sources():
    saved=json.loads((ROOT/'weekend-saved.json').read_bytes())
    item=saved['raw_files']['pair94-cont-20261204-r1/transition-record.json']
    raw=base64.b64decode(item['base64'],validate=True)
    if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('TRANSITION_BYTES_CHANGED')
    return (ROOT/'predecessor-handover-consumed.raw.json').read_bytes(),json.loads(raw)
class LinkTests(unittest.TestCase):
    def test_preserved_link(self):self.assertEqual(check(*sources()),'HISTORICAL_LINK_MATCHES_NOT_ADMISSION')
    def test_reserialization_refused(self):
        raw,record=sources()
        with self.assertRaisesRegex(ValueError,'CONSUMED_BYTES_CHANGED'):check(json.dumps(json.loads(raw),indent=2).encode(),record)
    def test_record_binding_refused(self):
        raw,record=sources();record['predecessor']['handover_record_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'RECORD_CHANGED'):check(raw,record)
    def test_marker_binding_refused(self):
        raw,record=sources();record['block_dir']['RUN-LOCK']='0'*64
        with self.assertRaisesRegex(ValueError,'BLOCK_LINK_CHANGED'):check(raw,record)
    def test_predecessor_refused(self):
        raw,record=sources();record['predecessor']['batch']='pair94-cont-20261203-r2'
        with self.assertRaisesRegex(ValueError,'PREDECESSOR_CHANGED'):check(raw,record)
if __name__=='__main__':unittest.main(verbosity=2)
