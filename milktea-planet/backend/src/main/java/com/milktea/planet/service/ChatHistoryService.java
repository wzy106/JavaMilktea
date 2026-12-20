package com.milktea.planet.service;

import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.mapper.ChatHistoryMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * 聊天记录落库（非流式与流式共用）；写入失败只记日志，不影响问答主流程。
 */
@Service
public class ChatHistoryService {

    private static final Logger log = LoggerFactory.getLogger(ChatHistoryService.class);
    private static final int MAX_QUESTION_CHARS = 500;
    private static final int MAX_ANSWER_CHARS = 60_000;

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
            history.setQuestion(truncate(question, MAX_QUESTION_CHARS));
            history.setAnswer(truncate(answer, MAX_ANSWER_CHARS));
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

    private String truncate(String text, int maxChars) {
        if (text == null) {
            return "";
        }
        return text.length() <= maxChars ? text : text.substring(0, maxChars);
    }
}
