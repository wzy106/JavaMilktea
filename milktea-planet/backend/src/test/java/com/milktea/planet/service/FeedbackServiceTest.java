package com.milktea.planet.service;

import com.milktea.planet.dto.AiFeedbackRequest;
import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.FeedbackMapper;
import com.milktea.planet.metrics.AiMetrics;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class FeedbackServiceTest {

    private final FeedbackMapper feedbackMapper = mock(FeedbackMapper.class);
    private final ChatHistoryService chatHistoryService = mock(ChatHistoryService.class);
    private final AiMetrics aiMetrics = mock(AiMetrics.class);
    private final FeedbackService service = new FeedbackService(feedbackMapper, chatHistoryService, aiMetrics);

    private ChatHistory historyOf(long id, long memberId) {
        ChatHistory h = new ChatHistory();
        h.setId(id);
        h.setMemberId(memberId);
        return h;
    }

    @Test
    void rejectsInvalidRating() {
        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.submit(1L, new AiFeedbackRequest(10L, 2, null)));
        assertEquals(400, ex.getCode());
        verify(feedbackMapper, never()).upsert(any(), any(), anyInt(), any());
    }

    @Test
    void rejectsMissingHistory() {
        when(chatHistoryService.findById(999L)).thenReturn(null);

        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.submit(1L, new AiFeedbackRequest(999L, 1, null)));
        assertEquals(404, ex.getCode());
    }

    @Test
    void rejectsForeignHistory() {
        when(chatHistoryService.findById(10L)).thenReturn(historyOf(10L, 2L));

        BusinessException ex = assertThrows(BusinessException.class,
                () -> service.submit(1L, new AiFeedbackRequest(10L, 1, "好")));
        assertEquals(403, ex.getCode());
        verify(feedbackMapper, never()).upsert(any(), any(), anyInt(), any());
    }

    @Test
    void upsertsAndRecordsMetric() {
        when(chatHistoryService.findById(10L)).thenReturn(historyOf(10L, 1L));

        service.submit(1L, new AiFeedbackRequest(10L, -1, "  答非所问  "));

        verify(feedbackMapper).upsert(eq(10L), eq(1L), eq(-1), eq("答非所问"));
        verify(aiMetrics).recordFeedback(-1);
    }

    @Test
    void blankCommentBecomesNull() {
        when(chatHistoryService.findById(10L)).thenReturn(historyOf(10L, 1L));

        service.submit(1L, new AiFeedbackRequest(10L, 1, "   "));

        verify(feedbackMapper).upsert(eq(10L), eq(1L), eq(1), isNull());
    }
}
