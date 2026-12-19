package com.milktea.planet.aspect;

import com.milktea.planet.annotation.OperationLog;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.Arrays;

@Aspect
@Component
public class OperationLogAspect {

    private static final Logger log = LoggerFactory.getLogger(OperationLogAspect.class);

    @Around("@annotation(operationLog)")
    public Object recordOperation(ProceedingJoinPoint pjp, OperationLog operationLog) throws Throwable {
        long start = System.currentTimeMillis();
        Authentication auth = SecurityContextHolder.getContext().getAuthentication();
        Object operator = auth != null ? auth.getPrincipal() : "anonymous";
        String methodName = pjp.getSignature().toShortString();

        boolean success = true;
        String error = null;
        try {
            return pjp.proceed();
        } catch (Throwable e) {
            success = false;
            error = e.getMessage();
            throw e;
        } finally {
            long cost = System.currentTimeMillis() - start;
            String args = operationLog.logArgs() ? Arrays.toString(pjp.getArgs()) : "-";
            log.info("[AUDIT] time={} operator={} action={} method={} args={} success={} cost={}ms error={}",
                    LocalDateTime.now(), operator, operationLog.value(), methodName,
                    args, success, cost, error);
        }
    }
}
