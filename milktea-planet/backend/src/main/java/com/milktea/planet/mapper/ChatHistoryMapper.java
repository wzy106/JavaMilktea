package com.milktea.planet.mapper;

import com.milktea.planet.entity.ChatHistory;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

import java.util.List;

@Mapper
public interface ChatHistoryMapper {

    int insert(ChatHistory chatHistory);

    ChatHistory selectById(@Param("id") Long id);

    List<ChatHistory> selectByMemberId(@Param("memberId") Long memberId);
}
