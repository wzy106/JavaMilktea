package com.milktea.planet.mapper;

import com.milktea.planet.entity.Member;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;

@Mapper
public interface MemberMapper {

    Member selectByPhone(@Param("phone") String phone);

    int countByPhone(@Param("phone") String phone);

    int insert(Member member);

    Member selectById(@Param("id") Long id);

    int addPoints(@Param("memberId") Long memberId, @Param("delta") int delta);
}
