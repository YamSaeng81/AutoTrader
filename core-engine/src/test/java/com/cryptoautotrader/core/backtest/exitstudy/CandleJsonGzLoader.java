package com.cryptoautotrader.core.backtest.exitstudy;

import com.cryptoautotrader.strategy.Candle;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.GZIPInputStream;

/**
 * {@code scripts/exit_study/cache/*.json.gz} 캔들 파일과
 * {@code scripts/exit_study/frozen/roster_freeze.json} 동결 로스터를
 * 외부 JSON 의존성 없이 JDK 표준 스트리밍 API로 읽어 들이는 로더.
 */
public final class CandleJsonGzLoader {

    private static final Pattern CANDLE_LINE_PATTERN = Pattern.compile(
            "\\{\"t\":\"([^\"]+)\",\"o\":\"([^\"]+)\",\"h\":\"([^\"]+)\",\"l\":\"([^\"]+)\",\"c\":\"([^\"]+)\",\"v\":\"([^\"]+)\"\\}");

    private static final Pattern STRING_FIELD_PATTERN = Pattern.compile(
            "^\\s*\"([^\"]+)\"\\s*:\\s*\"([^\"]*)\"");

    private CandleJsonGzLoader() {}

    /**
     * 단일 종목 캐시 데이터셋.
     *
     * @param market  마켓 코드 (예: {@code KRW-BTC})
     * @param panel   패널 구분 ({@code G} 또는 {@code M})
     * @param status  수집 상태 ({@code OK} 또는 {@code DELISTED_OR_404})
     * @param candles 시간 오름차순 H1 캔들 목록
     */
    public record MarketDataset(
            String market,
            String panel,
            String status,
            List<Candle> candles
    ) {}

    /**
     * 사전 동결된 구간별 통과 로스터 및 파일 해시 맵.
     *
     * @param panelGDev      Dev 구간 Panel G 통과 코인 목록
     * @param panelGHoldout  Hold-out 구간 Panel G 통과 코인 목록
     * @param panelMDev      Dev 구간 Panel M 통과 코인 목록
     * @param panelMHoldout  Hold-out 구간 Panel M 통과 코인 목록
     * @param cacheSha256    캐시 파일명 → SHA-256 해시 맵
     */
    public record FrozenRoster(
            List<String> panelGDev,
            List<String> panelGHoldout,
            List<String> panelMDev,
            List<String> panelMHoldout,
            Map<String, String> cacheSha256
    ) {}

    /**
     * {@code .json.gz} 캐시 파일에서 메타정보와 H1 캔들 목록을 스트리밍으로 읽는다.
     *
     * @param gzPath {@code scripts/exit_study/cache/{MARKET}.json.gz} 경로
     * @return 파싱된 종목 데이터셋
     * @throws IOException 파일 읽기 또는 형식 오류 시
     */
    public static MarketDataset loadMarketGz(Path gzPath) throws IOException {
        String market = null;
        String panel = null;
        String status = null;
        List<Candle> candles = new ArrayList<>(45000);

        try (GZIPInputStream gzis = new GZIPInputStream(Files.newInputStream(gzPath));
             BufferedReader br = new BufferedReader(new InputStreamReader(gzis, StandardCharsets.UTF_8))) {
            String line;
            while ((line = br.readLine()) != null) {
                Matcher cm = CANDLE_LINE_PATTERN.matcher(line);
                if (cm.find()) {
                    candles.add(Candle.builder()
                            .time(Instant.parse(cm.group(1)))
                            .open(new BigDecimal(cm.group(2)))
                            .high(new BigDecimal(cm.group(3)))
                            .low(new BigDecimal(cm.group(4)))
                            .close(new BigDecimal(cm.group(5)))
                            .volume(new BigDecimal(cm.group(6)))
                            .build());
                    continue;
                }
                Matcher sm = STRING_FIELD_PATTERN.matcher(line);
                if (sm.find()) {
                    String key = sm.group(1);
                    String val = sm.group(2);
                    switch (key) {
                        case "market" -> market = val;
                        case "panel" -> panel = val;
                        case "status" -> status = val;
                        default -> {}
                    }
                }
            }
        }

        if (market == null || status == null) {
            throw new IOException("캐시 파일 메타데이터 누락: " + gzPath);
        }
        candles.sort(Comparator.comparing(Candle::getTime));
        return new MarketDataset(market, panel == null ? "" : panel, status, List.copyOf(candles));
    }

    /**
     * {@code roster_freeze.json} 파일에서 동결된 Dev/Hold-out 통과 로스터와 해시 정보를 읽는다.
     *
     * @param rosterPath {@code scripts/exit_study/frozen/roster_freeze.json} 경로
     * @return 동결된 로스터 객체
     * @throws IOException 파일 읽기 또는 필수 키 누락 시
     */
    public static FrozenRoster loadRoster(Path rosterPath) throws IOException {
        String json = Files.readString(rosterPath, StandardCharsets.UTF_8);
        List<String> panelGDev = extractStringArray(json, "panel_g_dev");
        List<String> panelGHoldout = extractStringArray(json, "panel_g_holdout");
        List<String> panelMDev = extractStringArray(json, "panel_m_dev");
        List<String> panelMHoldout = extractStringArray(json, "panel_m_holdout");
        Map<String, String> shaMap = extractStringObject(json, "cache_sha256");
        return new FrozenRoster(panelGDev, panelGHoldout, panelMDev, panelMHoldout, shaMap);
    }

    private static List<String> extractStringArray(String json, String key) throws IOException {
        Pattern p = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*\\[(.*?)\\]", Pattern.DOTALL);
        Matcher m = p.matcher(json);
        if (!m.find()) {
            throw new IOException("roster_freeze.json에 배열 키 없음: " + key);
        }
        String body = m.group(1);
        List<String> result = new ArrayList<>();
        Matcher itemMatcher = Pattern.compile("\"([^\"]+)\"").matcher(body);
        while (itemMatcher.find()) {
            result.add(itemMatcher.group(1));
        }
        return List.copyOf(result);
    }

    private static Map<String, String> extractStringObject(String json, String key) throws IOException {
        Pattern p = Pattern.compile("\"" + Pattern.quote(key) + "\"\\s*:\\s*\\{(.*?)\\}", Pattern.DOTALL);
        Matcher m = p.matcher(json);
        if (!m.find()) {
            throw new IOException("roster_freeze.json에 객체 키 없음: " + key);
        }
        String body = m.group(1);
        Map<String, String> map = new LinkedHashMap<>();
        Matcher kvMatcher = Pattern.compile("\"([^\"]+)\"\\s*:\\s*\"([^\"]+)\"").matcher(body);
        while (kvMatcher.find()) {
            map.put(kvMatcher.group(1), kvMatcher.group(2));
        }
        return Map.copyOf(map);
    }
}
