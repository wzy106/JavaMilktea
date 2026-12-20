package com.milktea.planet.mapper;

import com.milktea.planet.entity.OutboxMessage;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.time.LocalDateTime;
import java.util.List;

@Mapper
public interface OutboxMapper {

    int insert(OutboxMessage message);

    OutboxMessage selectById(@Param("id") Long id);

    OutboxMessage selectByMessageId(@Param("messageId") String messageId);

    List<OutboxMessage> selectDuePending(@Param("now") LocalDateTime now, @Param("limit") int limit);

    int markSent(@Param("id") Long id);

    int markFailed(@Param("id") Long id,
                   @Param("status") String status,
                   @Param("retryCount") int retryCount,
                   @Param("nextRetryAt") LocalDateTime nextRetryAt);
}
