package com.milktea.planet.config;

import org.junit.jupiter.api.Test;
import org.springframework.core.task.TaskRejectedException;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;

import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

class AsyncConfigTest {

    @Test
    void streamingExecutorUsesAbortPolicyAndThrowsTaskRejectedWhenRejected() {
        AsyncConfig config = new AsyncConfig();
        ThreadPoolTaskExecutor executor = config.streamingExecutor();
        try {
            ThreadPoolExecutor pool = executor.getThreadPoolExecutor();
            assertTrue(pool.getRejectedExecutionHandler() instanceof ThreadPoolExecutor.AbortPolicy,
                    "流式线程池应使用 AbortPolicy，不能回退到 Tomcat 请求线程执行");
            assertThrows(RejectedExecutionException.class,
                    () -> pool.getRejectedExecutionHandler().rejectedExecution(() -> { }, pool));

            // 线程池关闭后提交任务，ThreadPoolTaskExecutor 会把 RejectedExecutionException 包装为 TaskRejectedException
            executor.shutdown();
            assertThrows(TaskRejectedException.class, () -> executor.execute(() -> { }));
        } finally {
            executor.shutdown();
        }
    }
}
