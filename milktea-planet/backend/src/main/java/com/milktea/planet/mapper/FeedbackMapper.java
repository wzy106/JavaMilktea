package com.milktea.planet.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface FeedbackMapper {

    int upsert(@Param("chatHistoryId") Long chatHistoryId,
               @Param("memberId") Long memberId,
               @Param("rating") int rating,
               @Param("comment") String comment);
}
