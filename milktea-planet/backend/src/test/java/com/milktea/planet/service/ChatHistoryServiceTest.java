package com.milktea.planet.service;

import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.mapper.ChatHistoryMapper;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.nio.charset.StandardCharsets;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;

class ChatHistoryServiceTest {

    private final ChatHistoryMapper mapper = mock(ChatHistoryMapper.class);
    private final ChatHistoryService service = new ChatHistoryService(mapper);

    @Test
    void recordPersistsAllFieldsAndReturnsGeneratedId() {
        doAnswer(invocation -> {
            ChatHistory h = invocation.getArgument(0);
            h.setId(88L);
            return 1;
        }).when(mapper).insert(any(ChatHistory.class));

        Long id = service.record(5L, "积分怎么算？", "每满 1 元 1 积分", true, false, 321L);

        assertEquals(88L, id);
        ArgumentCaptor<ChatHistory> captor = ArgumentCaptor.forClass(ChatHistory.class);
        verify(mapper).insert(captor.capture());
        ChatHistory saved = captor.getValue();
        assertEquals(5L, saved.getMemberId());
        assertEquals("积分怎么算？", saved.getQuestion());
        assertEquals(1, saved.getHit());
        assertEquals(0, saved.getDegraded());
        assertEquals(321, saved.getLatencyMs());
    }

    @Test
    void recordTruncatesQuestionByCharsAndAnswerByUtf8Bytes() {
        String longQuestion = "问".repeat(600);
        String longAnswer = "答".repeat(70_000); // 中文每字 3 字节，共 210,000 字节

        service.record(5L, longQuestion, longAnswer, true, true, 10L);

        ArgumentCaptor<ChatHistory> captor = ArgumentCaptor.forClass(ChatHistory.class);
        verify(mapper).insert(captor.capture());
        String savedQuestion = captor.getValue().getQuestion();
        String savedAnswer = captor.getValue().getAnswer();
        assertEquals(500, savedQuestion.length());
        assertEquals(20_000, savedAnswer.length());
        assertEquals(ChatHistoryService.MAX_ANSWER_BYTES, savedAnswer.getBytes(StandardCharsets.UTF_8).length);
        assertEquals("答".repeat(20_000), savedAnswer);
        assertEquals(1, captor.getValue().getDegraded());
    }

    @Test
    void chineseAnswerOverLimitIsTruncatedAtCharacterBoundaryWithoutMojibake() {
        String chinese = "答".repeat(60_000); // 180,000 字节

        service.record(5L, "q", chinese, true, false, 1L);

        String saved = savedAnswer();
        assertEquals(20_000, saved.length());
        assertEquals(60_000, saved.getBytes(StandardCharsets.UTF_8).length);
        assertFalse(saved.contains("\uFFFD"));
        assertEquals(chinese.substring(0, 20_000), saved);
    }

    @Test
    void asciiAnswerTruncatesAtExactByteLimit() {
        String asciiAtLimit = "a".repeat(ChatHistoryService.MAX_ANSWER_BYTES);
        service.record(5L, "q", asciiAtLimit, true, false, 1L);
        assertEquals(asciiAtLimit, savedAnswer());

        resetMapper();
        service.record(5L, "q", asciiAtLimit + "b", true, false, 1L);
        String saved = savedAnswer();
        assertEquals(ChatHistoryService.MAX_ANSWER_BYTES, saved.length());
        assertEquals(asciiAtLimit, saved);
    }

    @Test
    void mixedMultiByteAnswerNeverExceedsByteLimitOrSplitsChars() {
        // 59,997 个 ASCII + "中"(3 字节) = 60,000 字节，刚好容纳；"文" 不能再加入
        String exact = "a".repeat(59_997) + "中文";
        service.record(5L, "q", exact, true, false, 1L);
        String saved = savedAnswer();
        assertEquals(60_000, saved.getBytes(StandardCharsets.UTF_8).length);
        assertEquals(59_997 + 1, saved.length());
        assertTrue(saved.endsWith("中"));

        resetMapper();
        // 59,999 个 ASCII 后再放不下 3 字节的中文，必须截在 ASCII 处
        String notFitting = "a".repeat(59_999) + "中文";
        service.record(5L, "q", notFitting, true, false, 1L);
        String saved2 = savedAnswer();
        assertEquals(59_999, saved2.length());
        assertEquals(59_999, saved2.getBytes(StandardCharsets.UTF_8).length);
        assertTrue(saved2.endsWith("a"));
    }

    @Test
    void surrogatePairEmojiIsNeverSplitInHalf() {
        String emoji = "😀"; // U+1F600, 4 字节 UTF-8, 2 个 char
        String input = "a" + emoji.repeat(20_000);

        service.record(5L, "q", input, true, false, 1L);

        String saved = savedAnswer();
        byte[] bytes = saved.getBytes(StandardCharsets.UTF_8);
        assertTrue(bytes.length <= ChatHistoryService.MAX_ANSWER_BYTES);
        assertEquals(1 + 14_999 * 4, bytes.length);
        assertTrue(Character.isLowSurrogate(saved.charAt(saved.length() - 1)));
        assertFalse(saved.contains("\uFFFD"));
        assertEquals(saved, new String(bytes, StandardCharsets.UTF_8));
        assertEquals(1 + 14_999, saved.codePointCount(0, saved.length()));
    }

    private void resetMapper() {
        org.mockito.Mockito.clearInvocations(mapper);
    }

    private String savedAnswer() {
        ArgumentCaptor<ChatHistory> captor = ArgumentCaptor.forClass(ChatHistory.class);
        verify(mapper).insert(captor.capture());
        return captor.getValue().getAnswer();
    }

    @Test
    void recordFailureDoesNotThrow() {
        doThrow(new RuntimeException("db down")).when(mapper).insert(any(ChatHistory.class));

        assertNull(service.record(5L, "q", "a", true, false, 1L));
    }

    @Test
    void nullAnswerBecomesEmptyString() {
        service.record(5L, "q", null, false, true, 1L);

        ArgumentCaptor<ChatHistory> captor = ArgumentCaptor.forClass(ChatHistory.class);
        verify(mapper).insert(captor.capture());
        assertTrue(captor.getValue().getAnswer().isEmpty());
        assertEquals(0, captor.getValue().getHit());
    }
}
