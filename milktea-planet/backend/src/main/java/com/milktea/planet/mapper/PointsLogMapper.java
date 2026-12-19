package com.milktea.planet.mapper;

import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface PointsLogMapper {

    int insertIgnore(@Param("memberId") Long memberId,
                     @Param("orderId") Long orderId,
                     @Param("messageId") String messageId,
                     @Param("delta") int delta,
                     @Param("reason") String reason);
}
