package com.milktea.planet.controller;

import com.milktea.planet.client.RagStreamClient;
import com.milktea.planet.common.GlobalExceptionHandler;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.service.AiResilienceService;
import com.milktea.planet.service.ChatHistoryService;
import com.milktea.planet.service.FeedbackService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.core.MethodParameter;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.support.WebDataBinderFactory;
import org.springframework.web.context.request.NativeWebRequest;
import org.springframework.web.method.support.HandlerMethodArgumentResolver;
import org.springframework.web.method.support.ModelAndViewContainer;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.content;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.request;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class AiChatControllerTest {

    private static final long MEMBER_ID = 42L;

    private AiResilienceService aiResilienceService;
    private RagStreamClient ragStreamClient;
    private StringRedisTemplate redis;
    private ChatHistoryService chatHistoryService;
    private FeedbackService feedbackService;
    private ThreadPoolTaskExecutor streamingExecutor;
    private AiChatController controller;
    private MockMvc mockMvc;

    @BeforeEach
    void setUp() {
        aiResilienceService = mock(AiResilienceService.class);
        ragStreamClient = mock(RagStreamClient.class);
        redis = mock(StringRedisTemplate.class);
        chatHistoryService = mock(ChatHistoryService.class);
        feedbackService = mock(FeedbackService.class);
        streamingExecutor = mock(ThreadPoolTaskExecutor.class);
        controller = new AiChatController(aiResilienceService, ragStreamClient, redis,
                chatHistoryService, feedbackService, streamingExecutor);
        mockMvc = MockMvcBuilders.standaloneSetup(controller)
                .setControllerAdvice(new GlobalExceptionHandler())
                .setCustomArgumentResolvers(MEMBER_ID_RESOLVER)
                .build();
    }

    @Test
    void streamMappingHasNoProducesConstraint() throws Exception {
        GetMapping mapping = AiChatController.class
                .getMethod("streamChat", String.class, String.class, String.class, Long.class,
                        jakarta.servlet.http.HttpServletResponse.class)
                .getAnnotation(GetMapping.class);
        assertNotNull(mapping);
        assertEquals(0, mapping.produces().length,
                "不能声明 produces=text/event-stream，否则异常时 GlobalExceptionHandler 的 JSON 无法写回（406）");
    }

    @Test
    void invalidQuestionReturns400JsonInsteadOf406() throws Exception {
        mockMvc.perform(get("/api/ai/chat/stream").param("question", "问".repeat(501)))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value(400));
        verifyNoInteractions(streamingExecutor);
    }

    @Test
    void blankQuestionThrows400BusinessException() {
        BusinessException ex = assertThrows(BusinessException.class,
                () -> controller.streamChat("   ", null, null, MEMBER_ID, new MockHttpServletResponse()));
        assertEquals(400, ex.getCode());
        verifyNoInteractions(streamingExecutor);
    }

    @Test
    void sessionIdTooLongReturns400() throws Exception {
        mockMvc.perform(get("/api/ai/chat/stream")
                        .param("question", "你好")
                        .param("sessionId", " s".repeat(40)))
                .andExpect(status().isBadRequest())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value(400));
        verifyNoInteractions(streamingExecutor);
    }

    @Test
    void rateLimitedReturns429Json() throws Exception {
        doReturn(11L).when(redis).execute(any(RedisScript.class), anyList(), anyString());

        mockMvc.perform(get("/api/ai/chat/stream").param("question", "你好"))
                .andExpect(status().isTooManyRequests())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value(429));
        verifyNoInteractions(streamingExecutor);
    }

    @Test
    void executorRejectedReturns503Json() throws Exception {
        doThrow(new TaskRejectedException("pool full"))
                .when(streamingExecutor).execute(any(Runnable.class));

        mockMvc.perform(get("/api/ai/chat/stream").param("question", "你好"))
                .andExpect(status().isServiceUnavailable())
                .andExpect(content().contentTypeCompatibleWith(MediaType.APPLICATION_JSON))
                .andExpect(jsonPath("$.code").value(503))
                .andExpect(jsonPath("$.message").value("AI 客服当前繁忙，请稍后再试"));
    }

    @Test
    void successfulStreamReturnsSseEmitterWithEventStreamContentType() throws Exception {
        MvcResult result = mockMvc.perform(get("/api/ai/chat/stream")
                        .param("question", "优惠券怎么用")
                        .param("sessionId", "sid-1"))
                .andExpect(request().asyncStarted())
                .andExpect(status().isOk())
                .andReturn();

        String contentType = result.getResponse().getContentType();
        assertNotNull(contentType);
        assertTrue(MediaType.parseMediaType(contentType).isCompatibleWith(MediaType.TEXT_EVENT_STREAM),
                "正常场景仍应返回 text/event-stream，实际=" + contentType);
        assertEquals("no", result.getResponse().getHeader("X-Accel-Buffering"));
        verify(streamingExecutor).execute(any(Runnable.class));
    }

    @Test
    void successfulStreamSubmitsTaskAndResolvesSessionIds() {
        controller.streamChat(" 优惠券怎么用 ", null, " sid-2 ", MEMBER_ID, new MockHttpServletResponse());

        ArgumentCaptor<Runnable> taskCaptor = ArgumentCaptor.forClass(Runnable.class);
        verify(streamingExecutor).execute(taskCaptor.capture());
        taskCaptor.getValue().run();
        verify(ragStreamClient).streamChat(eq(MEMBER_ID), eq("优惠券怎么用"), eq("sid-2"), any(SseEmitter.class));
    }

    @Test
    void directInvalidQuestionThrows400BeforeRateLimit() {
        BusinessException ex = assertThrows(BusinessException.class,
                () -> controller.streamChat("a".repeat(501), null, null, MEMBER_ID, new MockHttpServletResponse()));
        assertEquals(400, ex.getCode());
        assertTrue(ex.getMessage().contains("500"));
        verify(redis, never()).execute(any(RedisScript.class), anyList(), anyString());
    }

    private static final HandlerMethodArgumentResolver MEMBER_ID_RESOLVER = new HandlerMethodArgumentResolver() {
        @Override
        public boolean supportsParameter(MethodParameter parameter) {
            return parameter.hasParameterAnnotation(AuthenticationPrincipal.class)
                    && Long.class.equals(parameter.getParameterType());
        }

        @Override
        public Object resolveArgument(MethodParameter parameter, ModelAndViewContainer mavContainer,
                                      NativeWebRequest webRequest, WebDataBinderFactory binderFactory) {
            return MEMBER_ID;
        }
    };
}
