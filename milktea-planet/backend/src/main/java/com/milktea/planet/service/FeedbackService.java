package com.milktea.planet.service;

import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.dto.AiFeedbackRequest;
import com.milktea.planet.entity.ChatHistory;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.FeedbackMapper;
import com.milktea.planet.metrics.AiMetrics;
import org.springframework.stereotype.Service;

/**
 * 用户反馈闭环（第 30 课）：校验归属 → 幂等 upsert → 指标打点。
 */
@Service
public class FeedbackService {

    private final FeedbackMapper feedbackMapper;
    private final ChatHistoryService chatHistoryService;
    private final AiMetrics aiMetrics;

    public FeedbackService(FeedbackMapper feedbackMapper,
                           ChatHistoryService chatHistoryService,
                           AiMetrics aiMetrics) {
        this.feedbackMapper = feedbackMapper;
        this.chatHistoryService = chatHistoryService;
        this.aiMetrics = aiMetrics;
    }

    public void submit(Long memberId, AiFeedbackRequest request) {
        Integer rating = request.rating();
        if (rating == null || (rating != 1 && rating != -1)) {
            throw new BusinessException(ErrorCode.BAD_REQUEST, "rating 只能是 1（赞）或 -1（踩）");
        }
        ChatHistory history = chatHistoryService.findById(request.chatHistoryId());
        if (history == null) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "聊天记录不存在");
        }
        if (!history.getMemberId().equals(memberId)) {
            throw new BusinessException(ErrorCode.FORBIDDEN, "无权评价他人对话");
        }
        String comment = request.comment();
        if (comment != null) {
            comment = comment.trim();
            if (comment.isEmpty()) {
                comment = null;
            }
        }
        feedbackMapper.upsert(request.chatHistoryId(), memberId, rating, comment);
        aiMetrics.recordFeedback(rating);
    }
}
