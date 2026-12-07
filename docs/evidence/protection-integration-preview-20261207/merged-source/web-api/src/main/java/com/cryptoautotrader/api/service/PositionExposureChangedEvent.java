package com.cryptoautotrader.api.service;

/** Published only after a positive position-size change is committed. */
public record PositionExposureChangedEvent(String sessionKind, String coinPair) {}
