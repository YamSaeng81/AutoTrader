"""Independent negative checks: absent source sections must not become confirmed zeros."""
import copy,json,pathlib,sys
R=pathlib.Path(__file__).resolve().parent;E=R.parent
sys.path.insert(0,str(E/'claude-cause-r5-20261203/cause-r5'));import segments
spec=json.loads((E/'claude-cause-r5-20261203/cause-r5/sources-20261203-r5.json').read_bytes())['timeline']['decisions']
counts=json.loads((E/spec['counts']['path']).read_bytes())['db']
details=json.loads((E/spec['details']['path']).read_bytes())['db']
rows=[]
for label,which,key in [('missing_decisions','counts','decisions'),('null_after_user_grant','details','after_user_grant'),('missing_new_orders','counts','new_orders')]:
 c,d=copy.deepcopy(counts),copy.deepcopy(details)
 obj=c if which=='counts' else d
 if label.startswith('null'):obj[key]=None
 else:obj.pop(key)
 try:
  v=segments.decide(c,d,spec)
  observed=v['day']['DYNAMIC:94']['signals'] if key=='decisions' else v['after_split']['signals'] if key=='after_user_grant' else v['new_order_rows']['DYNAMIC:94']
  rows.append({'case':label,'raised':False,'output':observed,'missing_section_was_accepted_as_zero':True})
 except Exception as ex:rows.append({'case':label,'raised':True,'category':type(ex).__name__})
(R/'missing-section-counterexamples.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
print(json.dumps(rows,ensure_ascii=False))
