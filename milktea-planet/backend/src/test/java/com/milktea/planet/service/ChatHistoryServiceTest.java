package com.milktea.planet.service;

import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.mapper.ChatHistoryMapper;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import static org.junit.jupiter.api.Assertions.assertEquals;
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
    void recordTruncatesQuestionAndAnswerToColumnLimits() {
        String longQuestion = "问".repeat(600);
        String longAnswer = "答".repeat(70_000);

        service.record(5L, longQuestion, longAnswer, true, true, 10L);

        ArgumentCaptor<ChatHistory> captor = ArgumentCaptor.forClass(ChatHistory.class);
        verify(mapper).insert(captor.capture());
        assertEquals(500, captor.getValue().getQuestion().length());
        assertEquals(60_000, captor.getValue().getAnswer().length());
        assertEquals(1, captor.getValue().getDegraded());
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
