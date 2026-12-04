package p;
import java.util.*;
import org.springframework.context.annotation.*;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.transaction.*;
import org.springframework.transaction.annotation.EnableTransactionManagement;
import org.springframework.transaction.event.*;
import org.springframework.transaction.support.*;
/** Offline repro: does an AFTER_COMMIT @TransactionalEventListener receive an event published from inside another afterCommit callback? No DB/network. */
public class Repro {
  public record Ev(String tag) {}
  public static class Tm extends AbstractPlatformTransactionManager {
    protected Object doGetTransaction(){return new Object();}
    protected void doBegin(Object t, TransactionDefinition d){}
    protected void doCommit(DefaultTransactionStatus s){}
    protected void doRollback(DefaultTransactionStatus s){}
  }
  public static class L { public final List<String> got = Collections.synchronizedList(new ArrayList<>());
    @TransactionalEventListener(phase=TransactionPhase.AFTER_COMMIT, fallbackExecution=true) public void on(Ev e){got.add(e.tag());} }
  @Configuration @EnableTransactionManagement public static class Cfg {
    @Bean public PlatformTransactionManager tm(){return new Tm();}
    @Bean public L l(){return new L();} }
  public static void main(String[] a){
    try (var ctx=new AnnotationConfigApplicationContext(Cfg.class)) {
      ApplicationEventPublisher pub=ctx; L l=ctx.getBean(L.class); var tt=new TransactionTemplate(ctx.getBean(PlatformTransactionManager.class));
      pub.publishEvent(new Ev("C1_no_tx"));
      tt.executeWithoutResult(s->pub.publishEvent(new Ev("C2_inside_tx")));
      tt.executeWithoutResult(s->TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization(){
        public void afterCommit(){ pub.publishEvent(new Ev("Q_from_afterCommit")); }}));
      System.out.println("received="+l.got);
      System.out.println("Q_from_afterCommit delivered="+l.got.contains("Q_from_afterCommit"));
    }
  }
}
