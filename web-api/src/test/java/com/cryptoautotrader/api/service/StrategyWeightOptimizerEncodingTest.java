package com.cryptoautotrader.api.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.lang.reflect.Field;
import java.nio.ByteBuffer;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * 소스 인코딩과 시간봉 구분자 값을 검증하여 NUL 이스케이프 치환의 회귀를 방지한다.
 */
class StrategyWeightOptimizerEncodingTest {

    @Test
    @DisplayName("최적화기 소스는 NUL 바이트와 대체 문자 없이 유효한 UTF-8이다")
    void sourceContainsNoNulAndIsValidUtf8() throws Exception {
        Path source = Path.of("src/main/java/com/cryptoautotrader/api/service/StrategyWeightOptimizer.java");
        byte[] bytes = Files.readAllBytes(source);

        assertThat(bytes).doesNotContain((byte) 0);
        String decoded = StandardCharsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes)).toString();
        assertThat(decoded).doesNotContain("\uFFFD");
    }

    @Test
    @DisplayName("시간봉 구분자 상수는 런타임에서 정수값 0인 NUL 문자다")
    void timeframeSeparatorRemainsNul() throws Exception {
        Field separator = StrategyWeightOptimizer.class.getDeclaredField("TF_SEP");
        separator.setAccessible(true);

        char value = separator.getChar(null);
        assertThat(value).isEqualTo('\0');
        assertThat((int) value).isZero();
    }
}
