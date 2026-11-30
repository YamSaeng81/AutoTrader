package com.cryptoautotrader.api.zz;

import org.junit.jupiter.api.Test;

/**
 * 재현 전용 탐침(후보에 커밋하지 않음). 스프링 컨텍스트 없이 15초 머문다.
 * 앞 클래스의 캐시된 컨텍스트가 예약 작업으로 외부 연결을 시도하면 NET-GUARD 확장이 이 클래스 afterAll 에서 실패시킨다.
 */
class ZzSchedulerLeakProbeTest {
    @Test
    void 관측창_15초() throws Exception {
        Thread.sleep(15_000);
    }
}
