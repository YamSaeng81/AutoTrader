# test_segments_r5 1회차 — 실패 3건 (출력 파일 미저장)

1회차 출력은 화면 끝부분만 확인했고 파일로 저장하지 않았다. 화면에 보인 실패는 다음 3건이며 32건 중 29건 통과였다.

| 시험 | 원인 | 조치 |
|---|---|---|
| test_non_overlapping_pieces_are_not_joined | 시험 기대값 오류 — 행 0,50,100,150 의 세 번째 조각 [150,190] 도 맞는 입증인데 기대에서 빠뜨림 | 기대값을 3조각으로 수정 |
| test_failed_row_breaks_chain_but_bounds_previous | 시험 기대값 오류 — 실패 행 1개 양옆 구간 [130,220]·[220,280] 은 220 에서 맞닿아 실제로 연속 | 시험을 '실패 1행은 이웃이 묶는다'(130~280)와 '실패 2행은 실제 공백'(130~220, 250~340) 둘로 나눔 |
| test_first_grant_in_middle_starts_new_piece | **코드 결함** — row_intervals 에서 끊어도 merge_ivs 가 겹치는 조각을 다시 합쳤다 | 처리 시각 상한(다음 행 at)이 앞 입증 끝 안이면 '최초 부여'는 자료 모순 → 그 작업 행 전체를 입증에서 뺌. 공백 뒤 최초 부여는 새 조각(시험 2건) |

2회차: [test_segments_r5-run2.log](test_segments_r5-run2.log) 32/32 통과.
