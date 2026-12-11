package com.cryptoautotrader.api.service;

import com.cryptoautotrader.api.dto.OrderView;
import com.cryptoautotrader.api.repository.OrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Locale;
import java.util.Set;

/**
 * 세션 주문 페이지 조회 — LIVE·DYNAMIC 공용 (읽기 API 1단계, 2026-11-29).
 *
 * <ul>
 *   <li>🔴 <b>{@code (session_kind, session_id)} 쌍으로만</b> 조회한다. 두 세션 표의 숫자 ID 는 겹칠 수 있다. 종류는 호출자가 세션 행에서 정한다
 *       (LIVE 는 {@code LIVE}, DYNAMIC 은 {@link DynamicTradingService#sessionKind}).</li>
 *   <li>입력 검증: {@code page ≥ 0}, {@code 1 ≤ size ≤ }{@value #MAX_SIZE}, 정렬 키는 {@code createdAt}·{@code id}, 방향은 {@code asc}·{@code desc}.
 *       위반은 {@link IllegalArgumentException} — 빈 목록으로 바꾸지 않는다.</li>
 *   <li>동률은 같은 방향의 {@code id} 로 끊는다(결정적 순서). 기본은 {@code createdAt,desc} — 기존 LIVE 응답 순서와 같다.</li>
 *   <li>엔티티는 이 경계를 넘지 않는다 — 결과는 {@link OrderView} 페이지.</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
public class SessionOrderPages {

    public static final int MAX_SIZE = 100;
    public static final String DEFAULT_SORT = "createdAt,desc";
    static final Set<String> SORT_KEYS = Set.of("createdAt", "id");

    private final OrderRepository orderRepository;

    @Transactional(readOnly = true)
    public Page<OrderView> page(String sessionKind, Long sessionId, int page, int size, String sort) {
        if (sessionKind == null || sessionKind.isBlank() || sessionId == null) {
            throw new IllegalArgumentException("세션 종류와 ID 가 필요하다");
        }
        PageRequest request = request(page, size, sort);
        return orderRepository.findBySessionKindAndSessionId(sessionKind, sessionId, request).map(OrderView::from);
    }

    /** 입력 검증 + 결정적 정렬. 위반은 {@link IllegalArgumentException}. */
    public static PageRequest request(int page, int size, String sort) {
        if (page < 0) {
            throw new IllegalArgumentException("page 는 0 이상이어야 한다: " + page);
        }
        if (size < 1 || size > MAX_SIZE) {
            throw new IllegalArgumentException("size 는 1~" + MAX_SIZE + " 이어야 한다: " + size);
        }
        String raw = sort == null || sort.isBlank() ? DEFAULT_SORT : sort.strip();
        String[] parts = raw.split(",", -1);
        if (parts.length > 2) {
            throw new IllegalArgumentException("sort 형식은 <키>[,asc|desc]: " + raw);
        }
        String key = parts[0].strip();
        if (!SORT_KEYS.contains(key)) {
            throw new IllegalArgumentException("허용 정렬 키는 " + SORT_KEYS + " 이다: " + key);
        }
        Sort.Direction dir;
        String d = parts.length == 2 ? parts[1].strip().toLowerCase(Locale.ROOT) : "desc";
        if ("asc".equals(d)) {
            dir = Sort.Direction.ASC;
        } else if ("desc".equals(d)) {
            dir = Sort.Direction.DESC;
        } else {
            throw new IllegalArgumentException("정렬 방향은 asc 또는 desc 이다: " + parts[1]);
        }
        Sort s = "id".equals(key) ? Sort.by(dir, "id") : Sort.by(dir, key).and(Sort.by(dir, "id"));
        return PageRequest.of(page, size, s);
    }
}
