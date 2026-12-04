import subprocess,pathlib,tempfile,hashlib,json,difflib
HERE=pathlib.Path(__file__).resolve().parent
PIN='bf2514f5a'
BASE='web-api/src/main/java/com/cryptoautotrader/api/service/'
def source(name):return subprocess.check_output(['git','show',PIN+':'+BASE+name]).decode('utf-8')
def method(src,name):
 start=src.index('    private void '+name+'('); left=src.index('{',start);level=1;i=left+1
 while level:
  if src[i]=='{':level+=1
  if src[i]=='}':level-=1
  i+=1
 return src[start:i]
src=source('DynamicTradingService.java');original=method(src,'doOnRealtimePriceEvent')
old1='''                executeSell(session, pos, price,
                        "실시간 익절(WS) — 현재가 " + price + " ≥ " + pos.getTakeProfitPrice(),
                        ExitReason.TAKE_PROFIT);'''
old2='''                executeSell(session, pos, price, "실시간 손절 — pnl " + pnlPct + "%", ExitReason.STOP_LOSS);'''
assert original.count(old1)==original.count(old2)==1
new1=old1.replace('executeSell(', 'if (!executeSell(',1).replace('ExitReason.TAKE_PROFIT);','ExitReason.TAKE_PROFIT)) {\n                    next.add(pos.getAvgPrice(), pos.getStopLossPrice(), session.getStopLossPct(), pos.getTakeProfitPrice());\n                }')
new2=old2.replace('executeSell(', 'if (!executeSell(',1).replace('ExitReason.STOP_LOSS);','ExitReason.STOP_LOSS)) {\n                    next.add(pos.getAvgPrice(), pos.getStopLossPrice(), session.getStopLossPct(), pos.getTakeProfitPrice());\n                }')
candidate=original.replace(old1,new1).replace(old2,new2)
patched=src.replace(original,candidate)
(HERE/'HYPOTHETICAL-NOT-ACCEPTED.patch').write_text(''.join(difflib.unified_diff(src.splitlines(True),patched.splitlines(True),fromfile='a/'+BASE+'DynamicTradingService.java',tofile='b/'+BASE+'DynamicTradingService.java')),encoding='utf-8')
lines=source('RealtimeProtectLines.java')
pre=r'''package com.cryptoautotrader.api.service;
import java.math.*; import java.time.*; import java.util.*; import java.security.Permission;
public class Probe {
 static long fakeNow=10000; int attempts=0, checks=0; boolean sellSuccess=false, open=true;
 final Map<String,Long> rtCheckLastMs=new HashMap<>(); static final long RT_CHECK_INTERVAL_MS=5000;
 final RealtimeProtectLines rtProtect=new RealtimeProtectLines();
 final MarkPriceBook markPriceBook=new MarkPriceBook(); final Log log=new Log(); final Telegram telegramService=new Telegram();
 final Repo dynamicSessionRepo=new Repo(); final Positions positionRepository=new Positions();
 static class Log {void debug(String s,Object...v){} void warn(String s,Object...v){} void info(String s,Object...v){}}
 static class Telegram {void notifyStopLoss(Object...v){}}
 static class MarkPriceBook {boolean isStale(Instant a,Instant b){return a.equals(Instant.EPOCH);} static boolean isPrice(BigDecimal p){return p!=null && p.signum()>0;}}
 record RealtimePriceEvent(BigDecimal price,Instant observedAt){String getCoinCode(){return "BTC";} BigDecimal getPrice(){return price;} Instant getObservedAt(){return observedAt;} String getSource(){return "REST";}}
 static class DynamicSessionEntity {Long getId(){return 94L;} Long getCurrentPositionId(){return 1L;} String getCurrentCoinPair(){return "BTC";} BigDecimal getStopLossPct(){return new BigDecimal("5");}}
 static class PositionEntity {BigDecimal getAvgPrice(){return new BigDecimal("300");} BigDecimal getTakeProfitPrice(){return new BigDecimal("330");} BigDecimal getStopLossPrice(){return new BigDecimal("285");}}
 class Repo {List<DynamicSessionEntity> findByStatus(String s){return List.of(new DynamicSessionEntity());}}
 class Positions {List<PositionEntity> findBySessionKindAndSessionIdAndCoinPairAndStatusList(Object...a){return open?List.of(new PositionEntity()):List.of();}}
 enum ExitReason {TAKE_PROFIT,STOP_LOSS}
 String sessionKind(DynamicSessionEntity s){return "DYNAMIC";}
 Optional<PositionEntity> pickMonitoredPosition(Object a,Object b,List<PositionEntity> p){return p.stream().findFirst();}
 void recordSlCheck(Long id){checks++;}
 boolean protectFirstCross(String c,BigDecimal p){return rtProtect.firstHit(c,p);}
 boolean executeSell(Object...a){attempts++;if(sellSuccess)open=false;return sellSuccess;}
 void tick(String price){doOnRealtimePriceEvent(new RealtimePriceEvent(price==null?null:new BigDecimal(price),Instant.now()));}
 static void eq(int got,int want,String name){if(got!=want)throw new AssertionError(name+" got="+got+" expected="+want);}
'''
post=r'''
 public static void main(String[] args){
  System.setSecurityManager(new SecurityManager(){public void checkPermission(Permission p){} public void checkConnect(String h,int p){throw new AssertionError("EXTERNAL_SOCKET");} public void checkExec(String c){throw new AssertionError("EXTERNAL_PROCESS");}});
  boolean fixed=Boolean.parseBoolean(args[0]);
  try {System.getSecurityManager().checkConnect("blocked",443);throw new AssertionError();}catch(AssertionError e){if(!"EXTERNAL_SOCKET".equals(e.getMessage()))throw e;}
  for(String trigger:List.of("280","340")){
   fakeNow=10000;Probe p=new Probe();p.tick("300");fakeNow++;p.tick(trigger);eq(p.attempts,1,"first crossing");
   fakeNow++;p.tick("300");fakeNow++;p.tick(trigger);eq(p.attempts,fixed?2:1,"failed sale recovery recross");
   p.tick(trigger);eq(p.attempts,fixed?2:1,"bounded sustained crossing");
   fakeNow+=5000;p.tick(trigger);eq(p.attempts,fixed?3:2,"next periodic check");
  }
  fakeNow=10000;Probe p=new Probe();p.tick("300");fakeNow++;p.sellSuccess=true;p.tick("280");p.tick("300");p.tick("280");eq(p.attempts,1,"successful sale no duplicate");
  fakeNow=10000;p=new Probe();p.tick(null);p.tick("0");p.tick("-1");eq(p.checks,0,"invalid prices no SL check");
  p.doOnRealtimePriceEvent(new RealtimePriceEvent(new BigDecimal("280"),Instant.EPOCH));eq(p.checks,0,"stale REST no SL check");
  System.out.println("PASS fixed="+fixed+" scenarios=5; no network/DB/app startup; actual pinned handler + cache; clock and dependencies doubled");
 }
}
'''
results={}
with tempfile.TemporaryDirectory() as tmp:
 root=pathlib.Path(tmp)
 (root/'RealtimeProtectLines.java').write_text(lines,encoding='utf-8')
 for tag,body in [('before',original),('candidate',candidate)]:
  (root/'Probe.java').write_text(pre+body.replace('System.currentTimeMillis()','fakeNow')+post,encoding='utf-8')
  built=subprocess.run(['javac','-encoding','UTF-8','-d',str(root),str(root/'RealtimeProtectLines.java'),str(root/'Probe.java')],capture_output=True,text=True)
  assert built.returncode==0,built.stderr
  run=subprocess.run(['java','-cp',str(root),'com.cryptoautotrader.api.service.Probe','true'],capture_output=True,text=True)
  (HERE/(tag+'.txt')).write_text(run.stdout+run.stderr,encoding='utf-8')
  results[tag]={'exit_code':run.returncode,'stdout':run.stdout,'handler_sha256':hashlib.sha256(body.encode()).hexdigest()}
  assert run.returncode==(1 if tag=='before' else 0),run.stderr
results['source']={'pin':PIN,'service_sha256':hashlib.sha256(src.encode()).hexdigest(),'cache_sha256':hashlib.sha256(lines.encode()).hexdigest()}
(HERE/'result.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
print(json.dumps(results,indent=2))
