package com.milktea.planet.entity;

import java.time.LocalDateTime;

public class ChatHistory {

    private Long id;
    private Long memberId;
    private String question;
    private String answer;
    private Integer hit;
    private Integer degraded;
    private Integer latencyMs;
    private LocalDateTime createdAt;

    public Long getId() { return id; }
    public void setId(Long id) { this.id = id; }
    public Long getMemberId() { return memberId; }
    public void setMemberId(Long memberId) { this.memberId = memberId; }
    public String getQuestion() { return question; }
    public void setQuestion(String question) { this.question = question; }
    public String getAnswer() { return answer; }
    public void setAnswer(String answer) { this.answer = answer; }
    public Integer getHit() { return hit; }
    public void setHit(Integer hit) { this.hit = hit; }
    public Integer getDegraded() { return degraded; }
    public void setDegraded(Integer degraded) { this.degraded = degraded; }
    public Integer getLatencyMs() { return latencyMs; }
    public void setLatencyMs(Integer latencyMs) { this.latencyMs = latencyMs; }
    public LocalDateTime getCreatedAt() { return createdAt; }
    public void setCreatedAt(LocalDateTime createdAt) { this.createdAt = createdAt; }
}
