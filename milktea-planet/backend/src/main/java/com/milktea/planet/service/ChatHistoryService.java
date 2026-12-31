package com.milktea.planet.service;

import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.mapper.ChatHistoryMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;

/**
 * 聊天记录落库（非流式与流式共用）；写入失败只记日志，不影响问答主流程。
 */
@Service
public class ChatHistoryService {

    private static final Logger log = LoggerFactory.getLogger(ChatHistoryService.class);
    private static final int MAX_QUESTION_CHARS = 500;
    /** answer 列为 MySQL TEXT（上限 65,535 字节，按 UTF-8 字节计），留足余量后按字节截断 */
    static final int MAX_ANSWER_BYTES = 60_000;

    private final ChatHistoryMapper chatHistoryMapper;

    public ChatHistoryService(ChatHistoryMapper chatHistoryMapper) {
        this.chatHistoryMapper = chatHistoryMapper;
    }

    /**
     * @return 新插入的 chat_history.id；失败时返回 null
     */
    public Long record(Long memberId, String question, String answer,
                       boolean hit, boolean degraded, long latencyMs) {
        if (memberId == null) {
            return null;
        }
        try {
            ChatHistory history = new ChatHistory();
            history.setMemberId(memberId);
            history.setQuestion(truncateChars(question, MAX_QUESTION_CHARS));
            history.setAnswer(truncateUtf8Bytes(answer, MAX_ANSWER_BYTES));
            history.setHit(hit ? 1 : 0);
            history.setDegraded(degraded ? 1 : 0);
            history.setLatencyMs((int) Math.min(Integer.MAX_VALUE, Math.max(0, latencyMs)));
            chatHistoryMapper.insert(history);
            return history.getId();
        } catch (Exception e) {
            log.warn("保存聊天记录失败 memberId={}：{}", memberId, e.getMessage());
            return null;
        }
    }

    public ChatHistory findById(Long id) {
        return chatHistoryMapper.selectById(id);
    }

    private String truncateChars(String text, int maxChars) {
        if (text == null) {
            return "";
        }
        return text.length() <= maxChars ? text : text.substring(0, maxChars);
    }

    /**
     * 按 UTF-8 编码字节数截断，按完整码点累计，不会截断在多字节字符或代理对中间，
     * 保证结果编码后字节数不超过 maxBytes 且为合法 UTF-8。
     */
    private String truncateUtf8Bytes(String text, int maxBytes) {
        if (text == null) {
            return "";
        }
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        if (bytes.length <= maxBytes) {
            return text;
        }
        int byteCount = 0;
        int endIndex = 0;
        while (endIndex < text.length()) {
            char c = text.charAt(endIndex);
            int codePoint;
            int charCount;
            if (Character.isHighSurrogate(c) && endIndex + 1 < text.length()
                    && Character.isLowSurrogate(text.charAt(endIndex + 1))) {
                codePoint = Character.toCodePoint(c, text.charAt(endIndex + 1));
                charCount = 2;
            } else if (Character.isSurrogate(c)) {
                // 孤立代理项在 UTF-8 编码时会被替换为 '?'（1 字节）
                codePoint = -1;
                charCount = 1;
            } else {
                codePoint = c;
                charCount = 1;
            }
            int encodedBytes = codePoint < 0 ? 1 : utf8Length(codePoint);
            if (byteCount + encodedBytes > maxBytes) {
                break;
            }
            byteCount += encodedBytes;
            endIndex += charCount;
        }
        return text.substring(0, endIndex);
    }

    private static int utf8Length(int codePoint) {
        if (codePoint <= 0x7F) {
            return 1;
        }
        if (codePoint <= 0x7FF) {
            return 2;
        }
        if (codePoint <= 0xFFFF) {
            return 3;
        }
        return 4;
    }
}
