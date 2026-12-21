package com.cryptoautotrader.api.entity;

import jakarta.persistence.AttributeConverter;
import jakarta.persistence.Converter;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

@Converter(autoApply = false)
public class ExitReasonAttributeConverter implements AttributeConverter<ExitReason, String> {
    private static final Logger log = LoggerFactory.getLogger(ExitReasonAttributeConverter.class);

    @Override
    public String convertToDatabaseColumn(ExitReason attribute) {
        return attribute == null ? null : attribute.name();
    }

    @Override
    public ExitReason convertToEntityAttribute(String value) {
        if (value == null || value.isBlank()) return null;
        String trimmed = value.trim();
        try {
            return ExitReason.valueOf(trimmed);
        } catch (IllegalArgumentException unknown) {
            log.warn("Unknown exit_reason '{}'; loading as UNKNOWN", trimmed);
            return ExitReason.UNKNOWN;
        }
    }
}
