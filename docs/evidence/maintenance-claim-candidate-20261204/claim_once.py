"""Candidate primitive only: one predecessor, one maintenance claim.

No grant API, no runner integration, no deletion/retry/recovery. A successful
claim is NOT permission to trade: the future caller must implement the complete
reviewed runtime/evidence gate and user-direct execution protocol.
"""
import hashlib,json,os,pathlib,re
import datetime as dt
from decimal import Decimal

class Refused(RuntimeError):pass

class PredecessorAlreadyConsumed(Refused):
    """Typed refusal so callers need not infer consumption from the text."""
    consumed = True
    def __init__(self):super().__init__('PREDECESSOR_ALREADY_CONSUMED')

class ClaimFailure(Refused):
    """Classified failure; consumed paths must never be removed or retried."""
    def __init__(self, stage, consumed, folder=None):
        self.stage, self.consumed, self.folder = stage, consumed, folder
        super().__init__('CLAIM_FAILURE:%s:consumed=%s' % (stage, consumed))


def digest(raw):return hashlib.sha256(raw).hexdigest()

def strict_json(raw):
    def pairs(items):
        out={}
        for k,v in items:
            if k in out:raise Refused('DUPLICATE_KEY')
            out[k]=v
        return out
    def reject(_):raise Refused('JSON_CONSTANT_REJECTED')
    try:return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject,parse_float=Decimal)
    except (ValueError,TypeError,UnicodeError) as exc:raise Refused('JSON_INVALID') from exc

def exact_epoch(v):
    if not isinstance(v,str) or not re.fullmatch(r'[0-9]{10}(\.[0-9]{1,6})?',v):
        raise Refused('TIME_INVALID')
    return Decimal(v)

def validate(record_raw,approval_raw):
    rec,ap=strict_json(record_raw),strict_json(approval_raw)
    fields={'schema','predecessor','successor','started_epoch','prior_boot','next_boot',
            'review_pin','source_sha','image_sha','previous_evidence_sha256'}
    if not isinstance(rec,dict) or set(rec)!=fields or rec['schema']!='maintenance-claim-record/1':
        raise Refused('RECORD_SHAPE')
    for k in ('predecessor','successor'):
        if not isinstance(rec[k],str) or not re.fullmatch(r'pair94-cont-2026[0-9]{4}-r[1-9][0-9]?',rec[k]):
            raise Refused('BATCH_INVALID')
        try:dt.datetime.strptime(rec[k].split('-')[2],'%Y%m%d')
        except ValueError as exc:raise Refused('BATCH_DATE_INVALID') from exc
    if rec['predecessor']==rec['successor']:raise Refused('SAME_BATCH')
    exact_epoch(rec['started_epoch'])
    for k,n in [('review_pin',64),('source_sha',40),('image_sha',64),('previous_evidence_sha256',64)]:
        if not isinstance(rec[k],str) or not re.fullmatch('[0-9a-f]{%d}'%n,rec[k]):raise Refused('PIN_INVALID')
    for k in ('prior_boot','next_boot'):
        if not isinstance(rec[k],str) or not re.fullmatch(r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}',rec[k]):
            raise Refused('BOOT_INVALID')
    if rec['prior_boot']==rec['next_boot']:raise Refused('BOOT_NOT_CHANGED')
    if not isinstance(ap,dict) or set(ap)!={'schema','record_sha256','nonce','approved_at_epoch','expires_at_epoch','user_statement'}:
        raise Refused('APPROVAL_SHAPE')
    if ap['schema']!='maintenance-user-approval/1' or ap['record_sha256']!=digest(record_raw):
        raise Refused('APPROVAL_BINDING')
    if not isinstance(ap['nonce'],str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',ap['nonce']):raise Refused('NONCE_INVALID')
    if not isinstance(ap['user_statement'],str) or not ap['user_statement'].strip():raise Refused('STATEMENT_REQUIRED')
    begin,end=exact_epoch(ap['approved_at_epoch']),exact_epoch(ap['expires_at_epoch'])
    if not 0<end-begin<=3600:raise Refused('APPROVAL_WINDOW')
    return rec,ap

def check_live(rec,ap,gate,clock):
    now=exact_epoch(clock())
    if not exact_epoch(ap['approved_at_epoch'])<=now<exact_epoch(ap['expires_at_epoch']):
        raise Refused('APPROVAL_EXPIRED_OR_FUTURE')
    # The caller supplies an independent runtime/evidence check, never a value
    # taken from the approval JSON. This primitive cannot establish that trust.
    try: accepted=gate(dict(rec))
    except Refused: raise
    except Exception as exc: raise Refused('LIVE_GATE_EXCEPTION') from exc
    if accepted is not True:raise Refused('LIVE_GATE_REFUSED')
    after=exact_epoch(clock())
    if not exact_epoch(ap['approved_at_epoch'])<=after<exact_epoch(ap['expires_at_epoch']):
        raise Refused('APPROVAL_EXPIRED_OR_FUTURE')

def write_exclusive(path,raw):
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,'wb') as out:
        out.write(raw);out.flush();os.fsync(out.fileno())

def claim_once(parent,record_raw,approval_raw,gate,clock):
    """Returns a receipt only after BOTH live checks. Failure after mkdir consumes
    the predecessor permanently in this namespace; no caller may remove/retry it.
    Parent is a dedicated, trusted local directory; not an adversarial filesystem.
    """
    if type(record_raw) is not bytes or type(approval_raw) is not bytes:raise Refused('RAW_BYTES_REQUIRED')
    rec,ap=validate(record_raw,approval_raw)
    check_live(rec,ap,gate,clock)
    parent=pathlib.Path(parent)
    if parent.is_symlink() or not parent.is_dir():raise Refused('CLAIM_PARENT_UNCONFIRMED')
    # Independent of successor, nonce, approval hash or boot: two approvals for
    # the SAME predecessor execution must compete for the SAME directory.
    identity=json.dumps([rec['predecessor'],format(exact_epoch(rec['started_epoch']),'.6f')],separators=(',',':')).encode()
    folder=parent/('CLAIM-'+digest(identity))
    try:folder.mkdir(mode=0o700)
    except FileExistsError as exc:raise PredecessorAlreadyConsumed() from exc
    except OSError as exc:raise ClaimFailure('mkdir', None, str(folder)) from exc
    stage='record'
    try:
        write_exclusive(folder/'record.json',record_raw)
        stage='approval'
        write_exclusive(folder/'approval.json',approval_raw)
        stage='post_claim_gate'
        check_live(rec,ap,gate,clock)
        receipt={'status':'CLAIM_RECORDED_NOT_A_LEASE','record_sha256':digest(record_raw),
                 'approval_sha256':digest(approval_raw),'predecessor':rec['predecessor'],
                 'successor':rec['successor'],'started_epoch':rec['started_epoch']}
        stage='receipt'
        write_exclusive(folder/'receipt.json',json.dumps(receipt,sort_keys=True,separators=(',',':')).encode())
    except BaseException as exc:
        if not isinstance(exc, Exception):
            # Preserve cancellation control flow while attaching consumed-state
            # metadata. A caller catching Refused must not swallow Ctrl+C/exit.
            exc.stage, exc.consumed, exc.folder = stage, True, str(folder)
            exc.add_note('Consumed claim preserved; never retry or remove: ' + str(folder))
            raise
        raise ClaimFailure(stage, True, str(folder)) from exc
    return receipt
